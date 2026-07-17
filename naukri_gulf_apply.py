import os
import time
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from job_apply_utils import append_external_link, read_bool_env, salary_text_to_annual_amount_and_currency


GULF_BASE_URL = "https://www.naukrigulf.com/browse-jobs-in-gulf"


def is_internal_naukri(url: str) -> bool:
    try:
        return "naukrigulf.com" in urlparse(url).netloc.lower()
    except Exception:
        return False


def is_closed_error(ex: Exception) -> bool:
    msg = str(ex).lower()
    return "target page" in msg or "targetclosederror" in msg or "has been closed" in msg


def looks_logged_in_gulf(page) -> bool:
    if page.is_closed():
        return False

    url = (page.url or "").lower()
    if any(x in url for x in ["/candidate/login", "/register", "signup"]):
        return False

    try:
        if page.locator('input[type="password"]:visible').count() > 0:
            return False
    except Exception:
        return False

    markers = [
        'a:has-text("My Profile")',
        'a:has-text("Profile")',
        'a:has-text("Logout")',
        'button:has-text("Logout")',
    ]
    for sel in markers:
        try:
            if page.locator(sel).count() > 0:
                return True
        except Exception:
            continue

    return "naukrigulf.com" in url


def pause_before_exit(page, seconds: int, reason: str):
    if page is None or page.is_closed() or seconds <= 0:
        return
    print(f"[NAUKRI_GULF] {reason}. Keeping browser open for {seconds}s for inspection.")
    try:
        page.wait_for_timeout(seconds * 1000)
    except Exception:
        pass


def goto_homepage_with_retries(page, attempts: int = 4) -> bool:
    for i in range(1, attempts + 1):
        try:
            page.goto(GULF_BASE_URL, wait_until="commit", timeout=45000)
            page.wait_for_timeout(5000)
            current = page.url or ""
            print(f"[NAUKRI_GULF] Homepage nav attempt {i}: {current}")
            if "naukrigulf.com" in current.lower() and "about:blank" not in current.lower():
                return True
        except Exception as ex:
            print(f"[NAUKRI_GULF] Homepage nav attempt {i} failed: {ex}")
            try:
                page.wait_for_timeout(3000)
            except Exception:
                pass
    return False


def first_visible(page, selectors):
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                loc.first.wait_for(state="visible", timeout=1500)
                return loc.first
        except Exception:
            continue
    return None


def search_python_jobs(page):
    if not goto_homepage_with_retries(page):
        return False

    search_input = first_visible(
        page,
        [
            'input[placeholder*="Keyword" i]',
            'input[placeholder*="keyword" i]',
            'input[placeholder*="skill" i]',
            'input[placeholder*="job" i]',
            'input[placeholder*="title" i]',
            'input[name*="keyword" i]',
            'input[name*="search" i]',
            'input[name*="query" i]',
            'input[id*="keyword" i]',
            'input[id*="search" i]',
            'input[type="search"]',
        ],
    )

    if not search_input:
        try:
            all_inputs = page.locator('input[type="text"], input[type="search"]')
            for i in range(all_inputs.count()):
                cand = all_inputs.nth(i)
                if not cand.is_visible():
                    continue
                meta = (
                    (cand.get_attribute("placeholder") or "")
                    + " "
                    + (cand.get_attribute("name") or "")
                    + " "
                    + (cand.get_attribute("id") or "")
                    + " "
                    + (cand.get_attribute("aria-label") or "")
                ).lower()
                if any(k in meta for k in ["keyword", "search", "job", "title", "skill", "query"]):
                    search_input = cand
                    break
        except Exception:
            search_input = None

    if not search_input:
        return False

    try:
        search_input.click()
        search_input.fill("python")
        if (search_input.input_value() or "").strip() == "":
            search_input.type("python", delay=20)

        submit_btn = first_visible(
            page,
            [
                'button:has-text("Search")',
                'button[type="submit"]',
                'button:has-text("Find Jobs")',
            ],
        )
        if submit_btn:
            submit_btn.click()
        else:
            try:
                search_input.press("Enter")
            except Exception:
                pass

        page.wait_for_timeout(5000)
        return True
    except Exception:
        return False


def has_easy_apply_marker(scope) -> bool:
    checks = [
        'text=Easy Apply',
        'text=Easy apply',
        'text=EASY APPLY',
    ]
    for sel in checks:
        try:
            if scope.locator(sel).count() > 0:
                return True
        except Exception:
            continue
    return False


def find_easy_apply_button(scope):
    return first_visible(
        scope,
        [
            'button:has-text("Easy Apply")',
            'a:has-text("Easy Apply")',
            'button:has-text("EASY APPLY")',
            'a:has-text("EASY APPLY")',
        ],
    )


def salary_passes_gulf_threshold(salary_text: str) -> bool:
    details = salary_text_to_annual_amount_and_currency(salary_text)
    if not details:
        return False

    annual_amount, currency = details
    if currency == "INR":
        return annual_amount >= 5_000_000
    if currency == "AED":
        return annual_amount >= 300_000
    return False


def force_login_view(page):
    # Auth pages can default to register; switch to existing-user login if needed.
    for sel in [
        'a:has-text("Existing User")',
        'button:has-text("Existing User")',
        'a:has-text("Sign in")',
        'button:has-text("Sign in")',
        'a:has-text("Login")',
        'button:has-text("Login")',
        'a[href*="login" i]',
    ]:
        try:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                loc.first.click()
                page.wait_for_timeout(800)
                break
        except Exception:
            continue


def login_gulf(context, email: str, password: str, login_wait: int):
    for attempt in range(1, 4):
        page = context.new_page()
        try:
            # Use only homepage URL, then click Login tab.
            if not goto_homepage_with_retries(page):
                print(f"[NAUKRI_GULF] Attempt {attempt}: homepage navigation failed.")
                if not page.is_closed():
                    page.close()
                continue

            login_link = first_visible(
                page,
                [
                    'a:has-text("Login")',
                    'button:has-text("Login")',
                    'a[href*="login" i]',
                    'button[aria-label*="login" i]',
                    'a[title*="login" i]',
                ],
            )
            if login_link:
                login_link.click()
                page.wait_for_timeout(5000)
                print(f"[NAUKRI_GULF] Attempt {attempt}: after Login click URL => {page.url}")
            else:
                print(f"[NAUKRI_GULF] Attempt {attempt}: Login tab not found on homepage.")
                continue

            force_login_view(page)

            email_input = first_visible(
                page,
                [
                    'input[type="email"]',
                    'input[name*="email" i]',
                    'input[id*="email" i]',
                    'input[placeholder*="Email" i]',
                    'input[autocomplete*="email" i]',
                    'input[type="text"]',
                ],
            )
            if not email_input:
                print(f"[NAUKRI_GULF] Attempt {attempt}: email input not found.")
                continue

            email_input.click()
            email_input.fill(email)
            if (email_input.input_value() or "").strip() == "":
                email_input.type(email, delay=20)

            continue_btn = first_visible(
                page,
                [
                    'button:has-text("Continue")',
                    'button[type="submit"]',
                    'button:has-text("Next")',
                    'a:has-text("Continue")',
                ],
            )
            if continue_btn:
                continue_btn.click()

            # User requested 5 seconds between continue and password steps.
            page.wait_for_timeout(5000)
            force_login_view(page)

            password_input = first_visible(
                page,
                [
                    'input[type="password"]',
                    'input[name*="password" i]',
                    'input[id*="password" i]',
                    'input[autocomplete*="current-password" i]',
                ],
            )
            login_btn = first_visible(
                page,
                [
                    'button[type="submit"]',
                    'button:has-text("Login")',
                    'button:has-text("Sign in")',
                    'a:has-text("Login")',
                ],
            )
            if not password_input or not login_btn:
                print(f"[NAUKRI_GULF] Attempt {attempt}: password/login button not found.")
                continue

            password_input.click()
            password_input.fill(password)
            if (password_input.input_value() or "").strip() == "":
                password_input.type(password, delay=20)

            # User requested a 5 second wait before and after login submit.
            page.wait_for_timeout(5000)
            login_btn.click()
            page.wait_for_timeout(5000)
            if login_wait > 5:
                page.wait_for_timeout((login_wait - 5) * 1000)

            if looks_logged_in_gulf(page):
                return page

            print(f"[NAUKRI_GULF] Attempt {attempt}: login submit done but not verified.")
            if not page.is_closed():
                page.close()
        except Exception as ex:
            if is_closed_error(ex):
                print(f"[NAUKRI_GULF] Attempt {attempt}: browser/tab was closed during login.")
                continue
            print(f"[NAUKRI_GULF] Attempt {attempt}: login error: {ex}")
            if not page.is_closed():
                page.close()

    return None


def ensure_initial_session(page, context, email: str, password: str, login_wait: int, state_path: str) -> bool:
    try:
        page.goto("https://www.naukrigulf.com", wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        if page.locator('input[type="password"]:visible').count() == 0:
            print(f"[NAUKRI_GULF] Using saved login session from {state_path}")
            return True
    except Exception:
        pass

    print("[NAUKRI_GULF] Saved session invalid. Logging in again.")
    login_page = login_gulf(context, email, password, login_wait)
    ok = login_page is not None
    if ok:
        try:
            context.storage_state(path=state_path)
        except Exception:
            pass
        if login_page and not login_page.is_closed():
            login_page.close()
    return ok


def apply_dubai_abudhabi_filters(page):
    # Freshness 24h.
    for trigger in [
        'span:has-text("Date Posted")',
        'div:has-text("Date Posted")',
        'span:has-text("Freshness")',
        'div:has-text("Freshness")',
    ]:
        loc = page.locator(trigger)
        if loc.count() > 0:
            try:
                loc.first.click()
                page.wait_for_timeout(500)
                break
            except Exception:
                pass

    for opt in [
        'label:has-text("Last 1 day")',
        'span:has-text("Last 1 day")',
        'label:has-text("24 hours")',
        'span:has-text("24 hours")',
        'label:has-text("1 Day")',
        'span:has-text("1 Day")',
    ]:
        loc = page.locator(opt)
        if loc.count() > 0:
            try:
                loc.first.click()
                page.wait_for_timeout(1000)
                break
            except Exception:
                pass

    # Location multiselect: Dubai + Abu Dhabi.
    for trigger in [
        'span:has-text("Location")',
        'div:has-text("Location")',
    ]:
        loc = page.locator(trigger)
        if loc.count() > 0:
            try:
                loc.first.click()
                page.wait_for_timeout(500)
                break
            except Exception:
                pass

    for city in ["Dubai", "Abu Dhabi"]:
        for opt in [f'label:has-text("{city}")', f'span:has-text("{city}")']:
            loc = page.locator(opt)
            if loc.count() > 0:
                try:
                    loc.first.click()
                    page.wait_for_timeout(500)
                    break
                except Exception:
                    continue


def fill_common_questions(page):
    values = {
        "name": os.getenv("APPLICANT_NAME", ""),
        "phone": os.getenv("APPLICANT_PHONE", ""),
        "experience": os.getenv("APPLICANT_TOTAL_EXPERIENCE_YEARS", ""),
        "notice": os.getenv("APPLICANT_NOTICE_PERIOD_DAYS", ""),
        "current": os.getenv("APPLICANT_CURRENT_CTC_LPA", ""),
        "expected": os.getenv("APPLICANT_EXPECTED_CTC_LPA", ""),
    }

    fields = page.locator('input[type="text"], input[type="tel"], input[type="number"], textarea')
    for i in range(fields.count()):
        f = fields.nth(i)
        try:
            label = (
                (f.get_attribute("aria-label") or "")
                + " "
                + (f.get_attribute("placeholder") or "")
                + " "
                + (f.get_attribute("name") or "")
            ).lower()
        except Exception:
            label = ""

        ans = None
        if "phone" in label or "mobile" in label:
            ans = values["phone"]
        elif "experience" in label or "year" in label:
            ans = values["experience"]
        elif "notice" in label:
            ans = values["notice"]
        elif "current" in label or "ctc" in label:
            ans = values["current"]
        elif "expect" in label:
            ans = values["expected"]
        elif "name" in label:
            ans = values["name"]

        if ans:
            try:
                f.fill(ans)
            except Exception:
                pass


def try_apply_detail(detail, csv_path, title, company, location):
    salary_text = ""
    if detail.locator("span.sal, li.salary span, span.salary, div.salary").count() > 0:
        try:
            salary_text = detail.locator("span.sal, li.salary span, span.salary, div.salary").first.inner_text(timeout=1200)
        except Exception:
            salary_text = ""

    if not salary_passes_gulf_threshold(salary_text):
        return False

    if not has_easy_apply_marker(detail):
        return False

    apply_btn = find_easy_apply_button(detail)

    if not apply_btn:
        append_external_link(csv_path, "naukri_gulf", title, company, location, detail.url, "No Easy Apply button")
        return False

    btn_text = (apply_btn.inner_text() or "").lower()
    if "easy apply" not in btn_text:
        append_external_link(csv_path, "naukri_gulf", title, company, location, detail.url, "Non-easy-apply button (skipped)")
        return False

    if not is_internal_naukri(detail.url):
        append_external_link(csv_path, "naukri_gulf", title, company, location, detail.url, "External page (skipped)")
        return False

    try:
        apply_btn.click()
        detail.wait_for_timeout(2500)
        fill_common_questions(detail)

        submit_btn = first_visible(
            detail,
            [
                'button:has-text("Submit")',
                'button:has-text("Apply")',
                'button:has-text("Confirm")',
                'button:has-text("Proceed")',
            ],
        )
        if submit_btn:
            txt = (submit_btn.inner_text() or "").lower().strip()
            if txt not in {"applied", "already applied"}:
                submit_btn.click()
                detail.wait_for_timeout(2200)

        if not is_internal_naukri(detail.url):
            append_external_link(csv_path, "naukri_gulf", title, company, location, detail.url, "Redirected external after apply")
            return False

        if detail.locator('text=Applied').count() > 0 or detail.locator('text=Already Applied').count() > 0:
            print(f"[NAUKRI_GULF] Applied: {title} | {company} | {location}")
            return True

        append_external_link(csv_path, "naukri_gulf", title, company, location, detail.url, "Apply clicked but no confirmation")
        return False
    except PlaywrightTimeoutError:
        append_external_link(csv_path, "naukri_gulf", title, company, location, detail.url, "Apply timeout")
        return False


def collect_similar_links(detail):
    similar = []
    links = detail.locator('a[href*="/job" i], a[href*="jobs" i]')
    for i in range(min(links.count(), 12)):
        try:
            href = links.nth(i).get_attribute("href") or ""
            if not href:
                continue
            if href.startswith("/"):
                href = "https://www.naukrigulf.com" + href
            if "naukrigulf.com" in href and href not in similar:
                similar.append(href)
        except Exception:
            continue
    return similar


def launch_gulf_browser(playwright_obj, headless: bool):
    preferred_channel = (os.getenv("GULF_BROWSER_CHANNEL", "msedge") or "").strip().lower()
    tried = []
    channels = []
    if preferred_channel:
        channels.append(preferred_channel)
    for ch in ["msedge", "chrome"]:
        if ch not in channels:
            channels.append(ch)
    channels.append(None)

    for ch in channels:
        try:
            launch_kwargs = {
                "headless": headless,
                "slow_mo": 120,
            }
            if ch:
                launch_kwargs["channel"] = ch
            browser = playwright_obj.chromium.launch(**launch_kwargs)
            used = ch or "bundled-chromium"
            print(f"[NAUKRI_GULF] Browser launched with: {used}")
            return browser
        except Exception as ex:
            used = ch or "bundled-chromium"
            tried.append(f"{used}: {ex}")

    print("[NAUKRI_GULF] Failed to launch browser with all channels.")
    for msg in tried:
        print(f"[NAUKRI_GULF] Launch error -> {msg}")
    return None


def run():
    load_dotenv()

    email = os.getenv("NAUKRI_GULF_EMAIL", "") or os.getenv("NAUKRI_EMAIL", "")
    password = os.getenv("NAUKRI_GULF_PASSWORD", "") or os.getenv("NAUKRI_PASSWORD", "")
    max_jobs = int(os.getenv("MAX_JOBS_PER_PLATFORM", "30"))
    csv_path = os.getenv("EXTERNAL_CSV_PATH", "external_apply_links.csv")
    state_path = os.getenv("NAUKRI_GULF_STATE_PATH", ".naukri_gulf_storage_state.json")
    login_wait = int(os.getenv("LOGIN_WAIT_SECONDS", "35"))
    debug_pause_seconds = int(os.getenv("GULF_DEBUG_PAUSE_SECONDS", "30"))
    headless = read_bool_env("HEADLESS", False)

    if not email or not password:
        raise ValueError("Set NAUKRI_GULF_EMAIL/NAUKRI_GULF_PASSWORD (or NAUKRI_EMAIL/NAUKRI_PASSWORD) in .env")

    with sync_playwright() as p:
        browser = launch_gulf_browser(p, headless=headless)
        if browser is None:
            print("[NAUKRI_GULF] Browser launch failed.")
            return
        context = browser.new_context(storage_state=state_path) if os.path.exists(state_path) else browser.new_context()
        page = None

        # Always perform a fresh login flow for Naukri Gulf.
        page = login_gulf(context, email, password, login_wait)
        if page is None:
            print("[NAUKRI_GULF] Login failed. Complete login and rerun.")
            pause_before_exit(page, debug_pause_seconds, "Login flow failed")
            return
        try:
            context.storage_state(path=state_path)
        except Exception:
            pass

        used_search = search_python_jobs(page)
        if not used_search:
            print("[NAUKRI_GULF] Could not find homepage search box for python.")
            pause_before_exit(page, debug_pause_seconds, "Homepage search box not available")
            return

        apply_dubai_abudhabi_filters(page)

        seen_links = set()
        applied = 0
        page_index = 1
        processed = 0

        while processed < max_jobs:
            cards = page.locator("article, div.job-card, div.jobTuple, div.srp-jobtuple-wrapper")
            count = cards.count()
            if count == 0:
                break

            take = min(count, max_jobs - processed)
            print(f"[NAUKRI_GULF] Page {page_index}: found {count} cards, processing {take}.")

            for i in range(take):
                processed += 1
                card = cards.nth(i)

                title = card.locator("a").first.inner_text(timeout=1000) if card.locator("a").count() else "Unknown"
                company = card.locator("span.companyName, a.subTitle").first.inner_text(timeout=1000) if card.locator("span.companyName, a.subTitle").count() else "Unknown"
                location = card.locator("span.locWdth, div.location, span.location").first.inner_text(timeout=1000) if card.locator("span.locWdth, div.location, span.location").count() else "Unknown"
                salary = card.locator("span.sal, li.salary span, span.salary, div.salary").first.inner_text(timeout=1000) if card.locator("span.sal, li.salary span, span.salary, div.salary").count() else ""

                # Hard location guard.
                loc_lower = location.lower()
                if "dubai" not in loc_lower and "abu dhabi" not in loc_lower:
                    continue

                if not has_easy_apply_marker(card):
                    continue
                if not find_easy_apply_button(card):
                    continue
                if not salary_passes_gulf_threshold(salary):
                    continue

                href = card.locator("a").first.get_attribute("href") if card.locator("a").count() else ""
                if not href:
                    continue
                if href.startswith("/"):
                    href = "https://www.naukrigulf.com" + href
                if href in seen_links:
                    continue
                seen_links.add(href)

                detail = context.new_page()
                try:
                    detail.goto(href, wait_until="domcontentloaded")
                    detail.wait_for_timeout(1500)
                except Exception as ex:
                    if is_closed_error(ex):
                        print("[NAUKRI_GULF] Browser/tab was closed. Stopping script cleanly.")
                        return
                    if not detail.is_closed():
                        detail.close()
                    continue

                if try_apply_detail(detail, csv_path, title, company, location):
                    applied += 1

                # Also apply similar jobs shown on detail page.
                for s_link in collect_similar_links(detail):
                    if s_link in seen_links:
                        continue
                    seen_links.add(s_link)

                    s_page = context.new_page()
                    try:
                        s_page.goto(s_link, wait_until="domcontentloaded")
                        s_page.wait_for_timeout(1200)
                        s_title = s_page.locator("h1").first.inner_text(timeout=1000) if s_page.locator("h1").count() else "Unknown"
                        s_company = s_page.locator("a.subTitle, span.companyName").first.inner_text(timeout=1000) if s_page.locator("a.subTitle, span.companyName").count() else company
                        s_location = s_page.locator("span.locWdth, div.location, span.location").first.inner_text(timeout=1000) if s_page.locator("span.locWdth, div.location, span.location").count() else location
                        s_salary = s_page.locator("span.sal, li.salary span, span.salary, div.salary").first.inner_text(timeout=1000) if s_page.locator("span.sal, li.salary span, span.salary, div.salary").count() else ""
                        sl = s_location.lower()
                        if ("dubai" in sl or "abu dhabi" in sl) and has_easy_apply_marker(s_page) and find_easy_apply_button(s_page) and salary_passes_gulf_threshold(s_salary):
                            if try_apply_detail(s_page, csv_path, s_title, s_company, s_location):
                                applied += 1
                    except Exception:
                        pass
                    finally:
                        if not s_page.is_closed():
                            s_page.close()

                if not detail.is_closed():
                    detail.close()
                time.sleep(0.6)

            next_btn = first_visible(
                page,
                [
                    'a:has-text("Next")',
                    'button:has-text("Next")',
                    'a[aria-label*="next" i]',
                    'a[title*="next" i]',
                ],
            )
            if not next_btn:
                break
            try:
                next_btn.click()
                page.wait_for_timeout(2200)
                page_index += 1
            except Exception:
                break

        print(f"[NAUKRI_GULF] Run complete. Confirmed applied jobs: {applied}")
        browser.close()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("[NAUKRI_GULF] Stopped by user.")
