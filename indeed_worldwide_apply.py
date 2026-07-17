import os
import time
from urllib.parse import quote, urlparse

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from ai_job_agent import build_agent
from job_apply_utils import ask_for_missing_answer, append_external_link, read_bool_env, salary_meets_user_target
from resume_utils import build_job_search_terms, find_resume_path, read_resume_text

INDEED_DOMAINS = [
    "in.indeed.com",
    "www.indeed.com",
    "ca.indeed.com",
    "my.indeed.com",
    "sg.indeed.com",
    "jp.indeed.com",
    "ae.indeed.com",
    "om.indeed.com",
    "ch.indeed.com",
    "lu.indeed.com",
]


def get_resume_job_context():
    load_dotenv()
    resume_path = find_resume_path(os.getenv("RESUME_PATH"))
    resume_text = read_resume_text(resume_path)
    desired_salary = int(os.getenv("DESIRED_SALARY_INR", os.getenv("MIN_SALARY_INR", "2500000")))
    terms = build_job_search_terms(resume_text, desired_salary_inr=desired_salary)
    return resume_path, terms


def is_resume_relevant(title: str, company: str, location: str, salary_text: str, keywords) -> bool:
    if not keywords:
        return True
    haystack = " ".join([title, company, location, salary_text]).lower()
    return any(keyword.lower() in haystack for keyword in keywords)


def is_internal_indeed(url: str) -> bool:
    try:
        host = urlparse(url).netloc.lower()
        return "indeed." in host
    except Exception:
        return False


def is_closed_error(ex: Exception) -> bool:
    msg = str(ex).lower()
    return "has been closed" in msg or "target page" in msg or "targetclosederror" in msg


def fill_indeed_questions(page, csv_path: str):
    inputs = page.locator('input[type="text"], input[type="tel"], input[type="number"], textarea, select')
    for i in range(inputs.count()):
        field = inputs.nth(i)
        try:
            if not field.is_visible():
                continue
        except Exception:
            continue

        label = ""
        try:
            label = (field.get_attribute("aria-label") or "") + " " + (field.get_attribute("placeholder") or "") + " " + (field.get_attribute("name") or "")
        except Exception:
            pass
        label = label.strip()
        if not label:
            continue

        if field.evaluate("el => el.tagName.toLowerCase()") == "select":
            continue

        answer = ask_for_missing_answer(label, csv_path=csv_path)
        if answer:
            try:
                field.fill(answer)
            except Exception:
                pass


def click_visible_button_by_exact_text(page, text: str) -> bool:
    candidates = page.locator("button:visible, a:visible")
    for i in range(candidates.count()):
        item = candidates.nth(i)
        try:
            label = (item.inner_text() or "").strip().lower()
            if label == text.strip().lower():
                item.click()
                return True
        except Exception:
            continue
    return False


def click_passkey_cta(page) -> bool:
    selectors = [
        'button:has-text("Sign in with passkey")',
        'a:has-text("Sign in with passkey")',
        'button:has-text("Sign in with a passkey")',
        'a:has-text("Sign in with a passkey")',
        'button:has-text("passkey")',
        'a:has-text("passkey")',
        '[role="button"]:has-text("passkey")',
    ]

    for sel in selectors:
        try:
            loc = page.locator(f"{sel}:visible")
            if loc.count() > 0:
                try:
                    loc.first.click(timeout=3000)
                except Exception:
                    loc.first.click(timeout=3000, force=True)
                return True
        except Exception:
            continue

    candidates = page.locator("button:visible, a:visible, [role='button']:visible")
    for i in range(candidates.count()):
        item = candidates.nth(i)
        try:
            label = (item.inner_text() or "").strip().lower()
            if "passkey" in label:
                try:
                    item.click(timeout=3000)
                except Exception:
                    item.click(timeout=3000, force=True)
                return True
        except Exception:
            continue
    return False


def looks_logged_in(page) -> bool:
    current = page.url.lower()
    if "/account/login" not in current and "signin" not in current:
        return True

    # Common signed-in navigation markers.
    checks = [
        'a:has-text("My jobs")',
        'a:has-text("Profile")',
        'button:has-text("Sign out")',
        '[data-testid="user-menu"]',
    ]
    for sel in checks:
        try:
            if page.locator(sel).count() > 0:
                return True
        except Exception:
            continue
    return False


def verify_login_state(page) -> bool:
    try:
        page.goto("https://secure.indeed.com/account", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)

        if page.locator('input[type="email"]:visible, #ifl-InputFormField-3:visible').count() > 0:
            return False

        positive_markers = [
            'a:has-text("Profile")',
            'a:has-text("My jobs")',
            'button:has-text("Sign out")',
            '[data-testid="user-menu"]',
            'a[href*="/account/settings"]',
            'a[href*="/profile"]',
        ]
        for sel in positive_markers:
            if page.locator(sel).count() > 0:
                return True

        return looks_logged_in(page)
    except Exception:
        return False


def should_reauth(page) -> bool:
    if page.is_closed():
        return True
    try:
        email_prompt = page.locator('input[type="email"]:visible, #ifl-InputFormField-3:visible')
        if email_prompt.count() > 0:
            return True
    except Exception:
        return True
    return not looks_logged_in(page)


def login_indeed(page, email: str, password: str, passkey: str, wait_seconds: int):
    page.goto("https://secure.indeed.com/account/login", wait_until="domcontentloaded")
    email_input = page.locator('input[type="email"]:visible, #ifl-InputFormField-3:visible').first

    if email_input.count() > 0:
        email_input.fill(email)
        # Click only plain "Continue" (not Google/Apple sign-in buttons).
        clicked_continue = click_visible_button_by_exact_text(page, "Continue")

        if not clicked_continue:
            email_input.press("Enter")
        page.wait_for_timeout(1200)

    # Required flow: click "Sign in with passkey" and let user enter passkey manually.
    if passkey:
        clicked_passkey_cta = click_passkey_cta(page)
        if clicked_passkey_cta:
            page.wait_for_timeout(800)
        else:
            print("[INDEED] Could not auto-click passkey button. Please click it manually.")
        print("[INDEED] Enter passkey manually, then click Sign in/Verify in the browser.")
        page.wait_for_timeout(wait_seconds * 1000)
        if verify_login_state(page):
            print("[INDEED] Passkey login verified successfully.")
        else:
            print("[INDEED] Passkey login not verified yet. Complete login manually in the browser.")
    else:
        password_inputs = page.locator('input[type="password"]:visible')
        if password_inputs.count() > 0 and password:
            password_inputs.first.fill(password)
            page.locator('button[type="submit"]:visible, button:has-text("Sign in"):visible').first.click()

    # Allow OTP/CAPTCHA/manual challenge.
    page.wait_for_timeout(wait_seconds * 1000)

    if verify_login_state(page):
        print("[INDEED] Login verification passed.")
    else:
        print("[INDEED] Login verification failed after wait window.")


def ensure_logged_in(page, email: str, password: str, passkey: str, wait_seconds: int):
    if should_reauth(page):
        print("[INDEED] Session requires login again. Re-running login flow.")
        login_indeed(page, email, password, passkey, wait_seconds)


def ensure_initial_indeed_session(page, context, email: str, password: str, passkey: str, wait_seconds: int, state_path: str) -> bool:
    try:
        page.goto("https://secure.indeed.com/account", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
    except Exception as ex:
        if is_closed_error(ex):
            print("[INDEED] Browser/tab was closed. Stopping script cleanly.")
            return False

    if verify_login_state(page):
        print(f"[INDEED] Using saved login session from {state_path}")
        return True

    login_indeed(page, email, password, passkey, wait_seconds)
    ok = verify_login_state(page)
    if ok:
        try:
            context.storage_state(path=state_path)
            print(f"[INDEED] Saved fresh login session to {state_path}")
        except Exception:
            pass
    return ok


def run():
    load_dotenv()

    email = os.getenv("INDEED_EMAIL", "")
    password = os.getenv("INDEED_PASSWORD", "")
    passkey = os.getenv("INDEED_PASSKEY", "")
    min_salary = float(os.getenv("DESIRED_SALARY_INR", os.getenv("MIN_SALARY_INR", "2500000")))
    max_jobs = int(os.getenv("MAX_JOBS_PER_PLATFORM", "30"))
    csv_path = os.getenv("EXTERNAL_CSV_PATH", "external_apply_links.csv")
    state_path = os.getenv("INDEED_STATE_PATH", ".indeed_storage_state.json")
    login_wait = int(os.getenv("LOGIN_WAIT_SECONDS", "35"))
    headless = read_bool_env("HEADLESS", False)
    resume_path, resume_terms = get_resume_job_context()
    keywords = resume_terms["keywords"]
    agent = build_agent()

    if not email:
        raise ValueError("Set INDEED_EMAIL in .env")
    if not passkey and not password:
        raise ValueError("Set INDEED_PASSKEY or INDEED_PASSWORD in .env")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        if os.path.exists(state_path):
            context = browser.new_context(storage_state=state_path)
        else:
            context = browser.new_context()
        page = context.new_page()

        if not ensure_initial_indeed_session(page, context, email, password, passkey, login_wait, state_path):
            print("[INDEED] Login could not be verified. Complete login in browser and rerun.")
            return

        for domain in INDEED_DOMAINS:
            search_terms = " ".join(keywords[:4]) if keywords else "python"
            search_url = f"https://{domain}/jobs?q={quote(search_terms)}"
            print(f"[INDEED] Scanning {domain}")
            try:
                if page.is_closed():
                    page = context.new_page()
                # Verify authentication once per domain, not for every job.
                ensure_logged_in(page, email, password, passkey, login_wait)
                if not verify_login_state(page):
                    print(f"[INDEED:{domain}] Login not verified. Skipping domain.")
                    continue
                page.goto(search_url, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
            except Exception as ex:
                if is_closed_error(ex):
                    print("[INDEED] Browser/tab was closed. Stopping script cleanly.")
                    return
                continue

            cards = page.locator("div.job_seen_beacon, div.slider_item")
            total = min(cards.count(), max_jobs)
            for i in range(total):
                try:
                    if page.is_closed():
                        break
                    card = cards.nth(i)
                    title = card.locator("h2 a span, h2.jobTitle span").first.inner_text(timeout=1000) if card.locator("h2 a span, h2.jobTitle span").count() else "Unknown"
                    company = card.locator('span[data-testid="company-name"], span.companyName').first.inner_text(timeout=1000) if card.locator('span[data-testid="company-name"], span.companyName').count() else "Unknown"
                    location = card.locator('div[data-testid="text-location"], div.companyLocation').first.inner_text(timeout=1000) if card.locator('div[data-testid="text-location"], div.companyLocation').count() else "Unknown"
                    salary = card.locator('div[data-testid="attribute_snippet_testid"], div.salary-snippet').first.inner_text(timeout=1000) if card.locator('div[data-testid="attribute_snippet_testid"], div.salary-snippet').count() else ""
                except Exception:
                    continue

                if not is_resume_relevant(title, company, location, salary, keywords):
                    print(f"[INDEED][SKIP] Resume keywords not present: {title} | {company}")
                    continue

                if salary and not salary_meets_user_target(salary, location, min_salary):
                    continue

                plan = agent.build_application_plan(title, company, salary or "", resume_path)
                print(f"[INDEED][AI] {plan.get('summary')} | keywords: {', '.join(plan.get('matching_keywords', [])[:4])}")

                job_link = card.locator("h2 a, a.jcs-JobTitle")
                href = job_link.first.get_attribute("href") if job_link.count() else ""
                if not href:
                    continue

                if href.startswith("/"):
                    href = f"https://{domain}{href}"

                detail = context.new_page()
                try:
                    detail.goto(href, wait_until="domcontentloaded")
                    if detail.is_closed():
                        continue
                    detail.wait_for_timeout(1200)
                except Exception as ex:
                    if is_closed_error(ex):
                        print("[INDEED] Browser/tab was closed. Stopping script cleanly.")
                        return
                    if not detail.is_closed():
                        detail.close()
                    continue

                apply_with_indeed = detail.locator(
                    'button:has-text("Apply with Indeed"), '
                    'a:has-text("Apply with Indeed"), '
                    'button:has-text("Apply with your Indeed"), '
                    'a:has-text("Apply with your Indeed")'
                )
                if apply_with_indeed.count() > 0:
                    try:
                        apply_with_indeed.first.click()
                        # Wait for apply flow page/modal to fully load.
                        detail.wait_for_timeout(10000)

                        if not is_internal_indeed(detail.url):
                            append_external_link(csv_path, "indeed", title, company, location, detail.url, "Redirected to external apply")
                        else:
                            submit_btn = detail.locator(
                                'button:has-text("Submit your application"), '
                                'button:has-text("Submit application"), '
                                'button:has-text("Submit")'
                            )
                            if submit_btn.count() > 0:
                                fill_indeed_questions(detail, csv_path)
                                submit_btn.first.click()
                                detail.wait_for_timeout(2000)
                                print(f"[INDEED:{domain}] Submitted: {title} | {company} | {salary}")
                            else:
                                multi_form_markers = detail.locator(
                                    'input:visible, select:visible, textarea:visible, '
                                    'button:has-text("Next"), button:has-text("Continue"), button:has-text("Review")'
                                )
                                if multi_form_markers.count() > 0:
                                    append_external_link(
                                        csv_path,
                                        "indeed",
                                        title,
                                        company,
                                        location,
                                        detail.url,
                                        "Multiple forms/questions require manual completion",
                                    )
                                else:
                                    append_external_link(
                                        csv_path,
                                        "indeed",
                                        title,
                                        company,
                                        location,
                                        detail.url,
                                        "Apply with Indeed opened but submit button not found",
                                    )
                    except PlaywrightTimeoutError:
                        append_external_link(csv_path, "indeed", title, company, location, detail.url, "Apply timeout")
                    except Exception as ex:
                        if is_closed_error(ex):
                            print("[INDEED] Browser/tab was closed. Stopping script cleanly.")
                            return
                        append_external_link(csv_path, "indeed", title, company, location, detail.url, f"Apply error: {ex}")
                else:
                    append_external_link(csv_path, "indeed", title, company, location, detail.url, "No Apply with Indeed button (not applied)")

                if not detail.is_closed():
                    detail.close()
                time.sleep(0.8)

        browser.close()


if __name__ == "__main__":
    run()
