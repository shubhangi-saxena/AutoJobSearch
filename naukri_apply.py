import os
import re
import time
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from job_apply_utils import (
    append_external_link,
    read_bool_env,
    salary_meets_user_target,
    salary_text_to_inr_annual,
)


def is_internal_naukri(url: str) -> bool:
    try:
        return "naukri.com" in urlparse(url).netloc.lower()
    except Exception:
        return False


def is_closed_error(ex: Exception) -> bool:
    msg = str(ex).lower()
    return "target page" in msg or "targetclosederror" in msg or "has been closed" in msg


def looks_logged_in(page) -> bool:
    if page.is_closed():
        return False

    url = (page.url or "").lower()
    if "nlogin/login" in url:
        return False

    try:
        if page.locator('input[type="password"]:visible').count() > 0:
            return False
    except Exception:
        return False

    markers = [
        'a:has-text("My Naukri")',
        'a:has-text("View profile")',
        'div.nI-gNb-drawer',
    ]
    for sel in markers:
        try:
            if page.locator(sel).count() > 0:
                return True
        except Exception:
            continue
    return "naukri.com" in url


def force_fill_field(page, selectors: str, value: str, keywords=None) -> bool:
    try:
        fields = page.locator(selectors)
        for i in range(fields.count()):
            field = fields.nth(i)
            if not field.is_visible():
                continue

            meta = ""
            try:
                meta = (
                    (field.get_attribute("id") or "")
                    + " "
                    + (field.get_attribute("name") or "")
                    + " "
                    + (field.get_attribute("placeholder") or "")
                    + " "
                    + (field.get_attribute("aria-label") or "")
                ).lower()
            except Exception:
                meta = ""

            if keywords and not any(k in meta for k in keywords):
                continue

            field.click()
            field.fill(value)
            if (field.input_value() or "").strip() == "":
                field.type(value, delay=20)

            if (field.input_value() or "").strip() == "":
                handle = field.element_handle()
                if handle:
                    page.evaluate(
                        """
                        (el, val) => {
                            el.focus();
                            el.value = val;
                            el.dispatchEvent(new Event('input', { bubbles: true }));
                            el.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                        """,
                        handle,
                        value,
                    )

            if (field.input_value() or "").strip() != "":
                return True
    except Exception:
        return False
    return False


def login_naukri(page, email: str, password: str, login_wait: int) -> bool:
    try:
        for _ in range(2):
            page.goto("https://www.naukri.com/nlogin/login", wait_until="domcontentloaded")
            page.wait_for_timeout(6500)

            email_ok = force_fill_field(
                page,
                'input[placeholder*="Email ID / Username" i]:visible, '
                'input[placeholder*="Email ID" i]:visible, '
                'input[placeholder*="Username" i]:visible, '
                'input[id*="email" i]:visible, '
                'input[name*="email" i]:visible, '
                'input[name*="username" i]:visible, '
                'input[type="email"]:visible, '
                'input[type="text"]:visible',
                email,
                keywords=["email", "username", "user", "id", "login"],
            )
            password_ok = force_fill_field(
                page,
                'input[type="password"]:visible',
                password,
                keywords=["password", "pass"],
            )

            if not email_ok or not password_ok:
                continue

            page.wait_for_timeout(2000)
            login_btn = page.locator('button[type="submit"]:visible, button:has-text("Login"):visible').first
            login_btn.click()
            page.wait_for_timeout(1200)

            blank_error = page.locator('text=Email ID / Username cannot be left blank, text=Email ID/Username cannot be left blank')
            if blank_error.count() > 0:
                print("[NAUKRI] Login form reported blank Email ID/Username. Retrying.")
                continue

            page.wait_for_timeout(login_wait * 1000)
            if looks_logged_in(page):
                return True

        page.goto("https://www.naukri.com/python-jobs?jobAge=1", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        return page.locator('input[type="password"]:visible').count() == 0
    except Exception as ex:
        if is_closed_error(ex):
            print("[NAUKRI] Browser/tab was closed. Stopping script cleanly.")
        return False


def ensure_initial_session(page, context, email: str, password: str, login_wait: int, state_path: str) -> bool:
    try:
        page.goto("https://www.naukri.com/mnjuser/homepage", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
    except Exception:
        pass

    if looks_logged_in(page):
        print(f"[NAUKRI] Using saved login session from {state_path}")
        return True

    print("[NAUKRI] Saved session not valid. Logging in again.")
    ok = login_naukri(page, email, password, login_wait)
    if ok:
        try:
            context.storage_state(path=state_path)
            print(f"[NAUKRI] Saved fresh login session to {state_path}")
        except Exception:
            pass
    return ok


def ensure_logged_in(page, email: str, password: str, login_wait: int) -> bool:
    if looks_logged_in(page):
        return True
    print("[NAUKRI] Session not logged in. Re-running login flow.")
    return login_naukri(page, email, password, login_wait)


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


def apply_last_24h_filter(page):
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
        'label:has-text("1 Day")',
        'span:has-text("1 Day")',
        'label:has-text("24 hours")',
        'span:has-text("24 hours")',
    ]:
        loc = page.locator(opt)
        if loc.count() > 0:
            try:
                loc.first.click()
                page.wait_for_timeout(1200)
                return
            except Exception:
                continue


def parse_exp_bounds_years(text: str):
    t = (text or "").lower()
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if not nums or ("yr" not in t and "year" not in t):
        return None
    vals = [float(n) for n in nums]
    if "+" in t:
        return vals[0], 999.0
    if len(vals) >= 2:
        return min(vals[0], vals[1]), max(vals[0], vals[1])
    return vals[0], vals[0]


def parse_salary_bounds_lpa(text: str):
    t = (text or "").lower().replace(",", "")
    if not any(k in t for k in ["lac", "lakh", "lpa", "cr", "crore"]):
        return None
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if not nums:
        return None
    vals = [float(n) for n in nums]
    mult = 100.0 if ("cr" in t or "crore" in t) else 1.0
    vals = [v * mult for v in vals]
    if "+" in t:
        return vals[0], 1000.0
    if len(vals) >= 2:
        return min(vals[0], vals[1]), max(vals[0], vals[1])
    return vals[0], vals[0]


def click_matching_filter_labels(page, matcher, max_clicks=12):
    labels = page.locator("label:visible")
    clicked = 0
    seen = set()
    for i in range(labels.count()):
        if clicked >= max_clicks:
            break
        lb = labels.nth(i)
        text = (lb.inner_text() or "").strip().lower()
        if not text or text in seen:
            continue
        seen.add(text)
        if not matcher(text):
            continue
        try:
            cb = lb.locator('input[type="checkbox"]')
            checked = cb.count() > 0 and cb.first.is_checked()
        except Exception:
            checked = False
        if not checked:
            try:
                lb.click()
                page.wait_for_timeout(350)
                clicked += 1
            except Exception:
                continue
    return clicked


def apply_experience_filter_under_8(page):
    def matcher(t):
        b = parse_exp_bounds_years(t)
        return bool(b) and b[1] <= 8.0

    c = click_matching_filter_labels(page, matcher, max_clicks=8)
    if c:
        page.wait_for_timeout(1200)
    print(f"[NAUKRI] Experience filter selections (<=8 years): {c}")


def apply_salary_filter_lpa_range(page, min_lpa=25.0, max_lpa=1000.0):
    def matcher(t):
        b = parse_salary_bounds_lpa(t)
        if bool(b) and b[0] >= min_lpa and b[0] <= max_lpa:
            return True
        # Some filter labels use raw INR ranges like "2,500,000-5,000,000" —
        # try parsing an INR annual amount and compare against min_lpa.
        try:
            inr_amt = salary_text_to_inr_annual(t)
            if inr_amt is not None:
                return inr_amt >= (min_lpa * 100000)
        except Exception:
            pass
        return False

    c = click_matching_filter_labels(page, matcher, max_clicks=12)
    if c:
        page.wait_for_timeout(1200)
    print(f"[NAUKRI] Salary filter selections (>= {min_lpa} LPA): {c}")


def is_last_24h_posting(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return False
    if any(x in t for x in ["today", "few hours", "just now", "24 hours", "last 24", "1 day", "hour"]):
        return True
    m = re.search(r"(\d+)\s*day", t)
    return bool(m and int(m.group(1)) <= 1)


def fill_naukri_questions(page):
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

        answer = None
        if "phone" in label or "mobile" in label:
            answer = values["phone"]
        elif "experience" in label or "year" in label:
            answer = values["experience"]
        elif "notice" in label:
            answer = values["notice"]
        elif "current" in label or "ctc" in label:
            answer = values["current"]
        elif "expect" in label:
            answer = values["expected"]
        elif "name" in label:
            answer = values["name"]

        if answer:
            try:
                f.fill(answer)
            except Exception:
                pass

    yes = page.locator('label:has-text("Yes"), span:has-text("Yes")')
    if yes.count() > 0:
        try:
            yes.first.click()
        except Exception:
            pass


def run():
    load_dotenv()

    email = os.getenv("NAUKRI_EMAIL", "")
    password = os.getenv("NAUKRI_PASSWORD", "")
    min_salary = float(os.getenv("MIN_SALARY_INR", "2500000"))
    max_experience_years = float(os.getenv("MAX_EXPERIENCE_YEARS", "8"))
    max_jobs = int(os.getenv("MAX_JOBS_PER_PLATFORM", "30"))
    csv_path = os.getenv("EXTERNAL_CSV_PATH", "external_apply_links.csv")
    state_path = os.getenv("NAUKRI_STATE_PATH", ".naukri_storage_state.json")
    login_wait = int(os.getenv("LOGIN_WAIT_SECONDS", "35"))
    headless = read_bool_env("HEADLESS", False)

    if not email or not password:
        raise ValueError("Set NAUKRI_EMAIL and NAUKRI_PASSWORD in .env")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(storage_state=state_path) if os.path.exists(state_path) else browser.new_context()
        page = context.new_page()

        if not ensure_initial_session(page, context, email, password, login_wait, state_path):
            print("[NAUKRI] Login could not be verified. Complete login in browser and rerun.")
            return

        page.goto("https://www.naukri.com/python-jobs?jobAge=1", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        apply_last_24h_filter(page)
        apply_experience_filter_under_8(page)
        apply_salary_filter_lpa_range(page, min_lpa=25.0, max_lpa=1000.0)

        processed = 0
        page_index = 1
        applied_count = 0

        while processed < max_jobs:
            cards = page.locator("article.jobTuple, div.jobTuple, div.srp-jobtuple-wrapper, div.cust-job-tuple")
            if cards.count() == 0:
                page.mouse.wheel(0, 2200)
                page.wait_for_timeout(1200)

            card_count = cards.count()
            if card_count == 0:
                break

            total = min(card_count, max_jobs - processed)
            print(f"[NAUKRI] Page {page_index}: found {card_count} cards, processing {total}.")

            for i in range(total):
                processed += 1
                if not ensure_logged_in(page, email, password, login_wait):
                    print("[NAUKRI] Re-login failed. Stopping script.")
                    return

                card = cards.nth(i)
                if card.locator('text=Applied').count() > 0 or card.locator('text=Already Applied').count() > 0:
                    continue

                title = card.locator("a.title, a.jobTupleHeader").first.inner_text(timeout=1000) if card.locator("a.title, a.jobTupleHeader").count() else "Unknown"
                company = card.locator("a.subTitle, span.companyName").first.inner_text(timeout=1000) if card.locator("a.subTitle, span.companyName").count() else "Unknown"
                location = card.locator("span.locWdth, li.location span").first.inner_text(timeout=1000) if card.locator("span.locWdth, li.location span").count() else "Unknown"
                salary = card.locator("span.sal, li.salary span").first.inner_text(timeout=1000) if card.locator("span.sal, li.salary span").count() else ""
                experience_text = card.locator("span.expwdth, li.experience span, span.experience").first.inner_text(timeout=1000) if card.locator("span.expwdth, li.experience span, span.experience").count() else ""
                posted = card.locator("span.job-post-day, span.job-post-day span, span.job-post-day-time, div.jobTupleFooter span").first.inner_text(timeout=1000) if card.locator("span.job-post-day, span.job-post-day span, span.job-post-day-time, div.jobTupleFooter span").count() else ""

                # Debug: show card metadata before filters
                print(f"[NAUKRI] Opening card {i + 1}/{total}: {title} | {company} | posted: {posted}")
                print(f"[NAUKRI][DEBUG] Salary: '{salary}' | Experience: '{experience_text}' | Location: '{location}'")

                if not is_last_24h_posting(posted):
                    print(f"[NAUKRI][SKIP] Not last-24h posting: {posted}")
                    continue

                exp_bounds = parse_exp_bounds_years(experience_text)
                if exp_bounds and exp_bounds[1] > max_experience_years:
                    print(f"[NAUKRI][SKIP] Experience {exp_bounds} exceeds max {max_experience_years}")
                    continue

                if salary and not salary_meets_user_target(salary, location, min_salary):
                    print(f"[NAUKRI][SKIP] Salary '{salary}' does not meet min {min_salary} INR annual")
                    continue

                href = card.locator("a.title, a.jobTupleHeader").first.get_attribute("href") or ""
                if not href:
                    continue

                detail = context.new_page()
                try:
                    detail.goto(href, wait_until="domcontentloaded")
                    detail.wait_for_timeout(2000)
                except Exception as ex:
                    if is_closed_error(ex):
                        print("[NAUKRI] Browser/tab was closed. Stopping script cleanly.")
                        return
                    if not detail.is_closed():
                        detail.close()
                    continue

                detail_salary = detail.locator("span.sal, li.salary span, span.salary, div.salary").first.inner_text(timeout=1000) if detail.locator("span.sal, li.salary span, span.salary, div.salary").count() else ""
                detail_exp = detail.locator("span.expwdth, li.experience span, span.experience, div.exp, div.experience").first.inner_text(timeout=1000) if detail.locator("span.expwdth, li.experience span, span.experience, div.exp, div.experience").count() else ""
                detail_exp_bounds = parse_exp_bounds_years(detail_exp)
                if detail_exp_bounds and detail_exp_bounds[1] > max_experience_years:
                    print(f"[NAUKRI][SKIP] Detail experience {detail_exp_bounds} exceeds max {max_experience_years}")
                    detail.close()
                    continue

                effective_salary = salary or detail_salary
                if effective_salary and not salary_meets_user_target(effective_salary, location, min_salary):
                    print(f"[NAUKRI][SKIP] Effective salary '{effective_salary}' does not meet min {min_salary} INR annual")
                    detail.close()
                    continue

                apply_btn = first_visible(
                    detail,
                    [
                        'button:has-text("Apply on company site")',
                        'a:has-text("Apply on company site")',
                        'button:has-text("Apply")',
                        'a:has-text("Apply")',
                        '[class*="apply"]',
                    ],
                )
                if not apply_btn:
                    print(f"[NAUKRI][SKIP] No direct apply button on detail page: {detail.url}")
                    append_external_link(csv_path, "naukri", title, company, location, detail.url, "No direct apply button")
                    detail.close()
                    continue

                btn_text = (apply_btn.inner_text() or "").lower()
                if "company site" in btn_text:
                    print(f"[NAUKRI][SKIP] Apply directs to company site: {detail.url}")
                    append_external_link(csv_path, "naukri", title, company, location, detail.url, "Apply on company site button (skipped)")
                    detail.close()
                    continue
                if "applied" in btn_text:
                    detail.close()
                    continue

                if not is_internal_naukri(detail.url):
                    print(f"[NAUKRI][SKIP] External job page: {detail.url}")
                    append_external_link(csv_path, "naukri", title, company, location, detail.url, "External job page")
                    detail.close()
                    continue

                try:
                    print(f"[NAUKRI] Clicking Apply: {title} | {company}")
                    apply_btn.click()
                    detail.wait_for_timeout(3000)
                    fill_naukri_questions(detail)

                    second_step = first_visible(
                        detail,
                        [
                            'button:has-text("Submit")',
                            'button:has-text("Apply")',
                            'button:has-text("Confirm")',
                            'button:has-text("Proceed")',
                        ],
                    )
                    if second_step:
                        second_text = (second_step.inner_text() or "").strip().lower()
                        if second_text not in {"applied", "already applied"}:
                            second_step.click()
                            detail.wait_for_timeout(2500)

                    if not is_internal_naukri(detail.url):
                        append_external_link(csv_path, "naukri", title, company, location, detail.url, "Redirected to external apply")
                    elif detail.locator('text=Applied').count() > 0 or detail.locator('text=Already Applied').count() > 0:
                        applied_count += 1
                        print(f"[NAUKRI] Applied: {title} | {company} | {salary}")
                    else:
                        append_external_link(csv_path, "naukri", title, company, location, detail.url, "Apply clicked but no applied confirmation")
                except PlaywrightTimeoutError:
                    append_external_link(csv_path, "naukri", title, company, location, detail.url, "Apply timeout")
                except Exception as ex:
                    if is_closed_error(ex):
                        print("[NAUKRI] Browser/tab was closed. Stopping script cleanly.")
                        return
                    append_external_link(csv_path, "naukri", title, company, location, detail.url, f"Apply error: {ex}")

                if not detail.is_closed():
                    detail.close()
                time.sleep(1)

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
            except Exception as ex:
                if is_closed_error(ex):
                    print("[NAUKRI] Browser/tab was closed. Stopping script cleanly.")
                    return
                break

        print(f"[NAUKRI] Run complete. Confirmed applied jobs: {applied_count}")
        browser.close()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("[NAUKRI] Stopped by user.")
