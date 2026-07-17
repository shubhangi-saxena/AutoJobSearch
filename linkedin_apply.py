import os
import time
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlsplit, urlunsplit

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from ai_job_agent import build_agent
from job_apply_utils import ask_for_missing_answer, append_external_link, read_bool_env, salary_meets_user_target
from resume_utils import build_job_search_terms, find_resume_path, read_resume_text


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


def is_internal_linkedin(url: str) -> bool:
    try:
        host = urlparse(url).netloc.lower()
        return "linkedin.com" in host
    except Exception:
        return False


def is_closed_error(ex: Exception) -> bool:
    msg = str(ex).lower()
    return "has been closed" in msg or "target page" in msg or "targetclosederror" in msg


def looks_logged_in_linkedin(page) -> bool:
    if page.is_closed():
        return False

    current_url = (page.url or "").lower()
    if "/login" in current_url:
        return False

    checks = [
        '[data-control-name="nav.settings"]',
        'a[href*="/feed/"]',
        'button[aria-label*="Me" i]',
        'img.global-nav__me-photo',
    ]
    for sel in checks:
        try:
            if page.locator(sel).count() > 0:
                return True
        except Exception:
            continue
    return "linkedin.com" in current_url and "login" not in current_url


def ensure_initial_linkedin_session(page, context, email: str, password: str, login_wait: int, state_path: str) -> bool:
    try:
        page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
    except Exception as ex:
        if is_closed_error(ex):
            print("[LINKEDIN] Browser/tab was closed. Stopping script cleanly.")
            return False

    if looks_logged_in_linkedin(page):
        print(f"[LINKEDIN] Using saved login session from {state_path}")
        return True

    page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    try:
        email_input = page.locator('#username:visible, input[name="session_key"]:visible, input[type="email"]:visible').first
        password_input = page.locator('#password:visible, input[name="session_password"]:visible, input[type="password"]:visible').first

        email_input.wait_for(state="visible", timeout=20000)
        email_input.fill(email)
        password_input.fill(password)
        password_input.press("Enter")
    except Exception:
        print("[LINKEDIN] Auto login controls not usable. Complete login manually in the opened browser.")

    page.wait_for_timeout(login_wait * 1000)

    # If LinkedIn prompts for verification code/challenge, allow manual completion.
    verification_wait = int(os.getenv("LINKEDIN_VERIFICATION_WAIT_SECONDS", "180"))
    needs_verification = False
    verification_signals = [
        'input[name="pin"]',
        'input[autocomplete="one-time-code"]',
        'input[id*="verification" i]',
        'text=/verification|security check|enter the code|confirm it\'s you/i',
    ]
    for sel in verification_signals:
        try:
            if page.locator(sel).count() > 0:
                needs_verification = True
                break
        except Exception:
            continue

    if needs_verification and not looks_logged_in_linkedin(page):
        print("[LINKEDIN] Verification code required. Enter it in the browser, then continue there.")
        waited = 0
        while waited < verification_wait:
            page.wait_for_timeout(5000)
            waited += 5
            if looks_logged_in_linkedin(page):
                break

    ok = looks_logged_in_linkedin(page)
    if ok:
        try:
            context.storage_state(path=state_path)
            print(f"[LINKEDIN] Saved fresh login session to {state_path}")
        except Exception:
            pass
    return ok


def fill_common_questions(modal, csv_path: str):
    values = {
        "name": os.getenv("APPLICANT_NAME", ""),
        "phone": os.getenv("APPLICANT_PHONE", ""),
        "experience": os.getenv("APPLICANT_TOTAL_EXPERIENCE_YEARS", ""),
        "notice": os.getenv("APPLICANT_NOTICE_PERIOD_DAYS", ""),
        "current": os.getenv("APPLICANT_CURRENT_CTC_LPA", ""),
        "expected": os.getenv("APPLICANT_EXPECTED_CTC_LPA", ""),
    }

    inputs = modal.locator('input[type="text"], input[type="tel"], input[type="number"], textarea')
    for i in range(inputs.count()):
        inp = inputs.nth(i)
        label_text = ""
        try:
            label_text = (inp.get_attribute("aria-label") or "").lower()
        except Exception:
            pass

        to_fill = None
        if "phone" in label_text:
            to_fill = values["phone"]
        elif "experience" in label_text:
            to_fill = values["experience"]
        elif "notice" in label_text:
            to_fill = values["notice"]
        elif "current" in label_text or "ctc" in label_text:
            to_fill = values["current"]
        elif "expect" in label_text:
            to_fill = values["expected"]
        elif "name" in label_text:
            to_fill = values["name"]

        if to_fill:
            try:
                inp.fill(to_fill)
            except Exception:
                pass
        else:
            label_text = label_text.strip()
            if label_text:
                answer = ask_for_missing_answer(label_text, csv_path=csv_path)
                if answer:
                    try:
                        inp.fill(answer)
                    except Exception:
                        pass

    # Default answer yes where radio buttons exist.
    yes_options = modal.locator('label:has-text("Yes"), span:has-text("Yes")')
    if yes_options.count() > 0:
        try:
            yes_options.first.click()
        except Exception:
            pass


def run_easy_apply(modal, csv_path: str) -> bool:
    # Best-effort multi-step submit flow.
    for _ in range(8):
        fill_common_questions(modal, csv_path)
        for label in ["Next", "Review", "Submit application", "Submit"]:
            btn = modal.locator(f'button:has-text("{label}")')
            if btn.count() > 0:
                try:
                    btn.first.click()
                    modal.page.wait_for_timeout(1200)
                    if "submit" in label.lower():
                        return True
                    break
                except Exception:
                    continue
        else:
            return False
    return False


def get_linkedin_job_cards(page):
    selectors = [
        "li.jobs-search-results__list-item",
        "li.scaffold-layout__list-item",
        "div.job-card-container",
        "div[data-job-id]",
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                print(f"[LINKEDIN] Using card selector: {sel} | count={loc.count()}")
                return loc
        except Exception:
            continue
    return page.locator("li.jobs-search-results__list-item")


def click_easy_apply_filter(page):
    selectors = [
        'button:has-text("Easy Apply")',
        'label:has-text("Easy Apply")',
        'span:has-text("Easy Apply")',
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                loc.first.click()
                page.wait_for_timeout(1500)
                print("[LINKEDIN] Easy Apply filter clicked.")
                return True
        except Exception:
            continue
    return False


def get_card_key(card):
    attrs = ["data-job-id", "data-occludable-job-id", "id"]
    for attr in attrs:
        try:
            value = card.get_attribute(attr)
            if value:
                return value
        except Exception:
            continue
    try:
        link = card.locator('a[href*="/jobs/view/"]').first.get_attribute("href")
        if link:
            return link
    except Exception:
        pass
    return None


def build_linkedin_search_url(base_url: str, start: int) -> str:
    split = urlsplit(base_url)
    q = parse_qs(split.query)
    q["f_AL"] = ["true"]
    q["start"] = [str(start)]
    new_query = urlencode(q, doseq=True)
    return urlunsplit((split.scheme, split.netloc, split.path, new_query, split.fragment))


def easy_apply_surface_present(page) -> bool:
    surface_selectors = [
        'div[role="dialog"]',
        'div.jobs-easy-apply-modal',
        'form.jobs-easy-apply-form-section',
        'div.jobs-apply-form',
        'section.jobs-easy-apply-content',
        'button:has-text("Next")',
        'button:has-text("Review")',
        'button:has-text("Submit application")',
        'button:has-text("Submit")',
    ]
    for sel in surface_selectors:
        try:
            if page.locator(sel).count() > 0:
                return True
        except Exception:
            continue
    return False


def wait_for_manual_easy_apply_completion(page, title: str, company: str, wait_seconds: int) -> bool:
    print(f"[LINKEDIN] Easy Apply form detected. You can click Next/Review/Submit manually: {title} | {company}")
    waited = 0
    while waited < wait_seconds:
        page.wait_for_timeout(3000)
        waited += 3

        success_markers = page.locator('text=Application submitted, text=Application sent, text=Submitted')
        if success_markers.count() > 0:
            return True

        try:
            applied_state = page.locator('button:has-text("Applied"), span:has-text("Applied")')
            if applied_state.count() > 0:
                return True
        except Exception:
            pass

        # Some flows leave a completion prompt open; clicking Done/Close finalizes it.
        try:
            done_btn = page.locator('button:has-text("Done"), button:has-text("Close"), button[aria-label*="Dismiss" i]')
            if done_btn.count() > 0:
                done_btn.first.click()
                page.wait_for_timeout(500)
                return True
        except Exception:
            pass

        # Form/modal closed without explicit banner usually means flow ended.
        if not easy_apply_surface_present(page):
            return True

    return False


def run():
    load_dotenv()

    email = os.getenv("LINKEDIN_EMAIL", "")
    password = os.getenv("LINKEDIN_PASSWORD", "")
    min_salary = float(os.getenv("DESIRED_SALARY_INR", os.getenv("MIN_SALARY_INR", "2500000")))
    max_jobs = int(os.getenv("MAX_JOBS_PER_PLATFORM", "30"))
    csv_path = os.getenv("EXTERNAL_CSV_PATH", "external_apply_links.csv")
    state_path = os.getenv("LINKEDIN_STATE_PATH", ".linkedin_storage_state.json")
    login_wait = int(os.getenv("LOGIN_WAIT_SECONDS", "35"))
    manual_easy_apply_wait = int(os.getenv("LINKEDIN_MANUAL_EASY_APPLY_WAIT_SECONDS", "60"))
    headless = read_bool_env("HEADLESS", False)
    resume_path, resume_terms = get_resume_job_context()
    keywords = resume_terms["keywords"]
    agent = build_agent()

    if not email or not password:
        raise ValueError("Set LINKEDIN_EMAIL and LINKEDIN_PASSWORD in .env")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        if os.path.exists(state_path):
            context = browser.new_context(storage_state=state_path)
        else:
            context = browser.new_context()
        page = context.new_page()

        if not ensure_initial_linkedin_session(page, context, email, password, login_wait, state_path):
            print("[LINKEDIN] Login could not be verified. Complete login in browser and rerun.")
            return

        search_terms = " ".join(keywords[:4]) if keywords else "python"
        search_base_url = f"https://www.linkedin.com/jobs/search/?keywords={quote(search_terms)}&f_AL=true"
        processed = 0
        applied_count = 0
        seen_cards = set()

        # LinkedIn typically paginates at 25 jobs per page.
        for start in range(0, 1000, 25):
            if processed >= max_jobs:
                break

            page_url = build_linkedin_search_url(search_base_url, start)
            page.goto(page_url, wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            # URL enforces Easy Apply filter via f_AL=true. Avoid clicking filter repeatedly
            # because on some layouts it acts like a toggle.

            cards = get_linkedin_job_cards(page)
            if cards.count() == 0:
                for _ in range(5):
                    try:
                        page.mouse.wheel(0, 2200)
                    except Exception:
                        pass
                    page.wait_for_timeout(1200)
                    cards = get_linkedin_job_cards(page)
                    if cards.count() > 0:
                        break

            card_count = cards.count()
            if card_count == 0:
                print(f"[LINKEDIN] Page start={start}: found 0 cards.")
                continue

            remaining = max_jobs - processed
            total = min(card_count, remaining)
            print(f"[LINKEDIN] Page start={start}: found {card_count} cards, processing {total}.")

            for i in range(total):
                card = cards.nth(i)
                key = get_card_key(card)
                if key and key in seen_cards:
                    continue
                if key:
                    seen_cards.add(key)

                try:
                    card.click()
                    page.wait_for_timeout(1800)
                except Exception as ex:
                    if is_closed_error(ex):
                        print("[LINKEDIN] Browser/tab was closed. Stopping script cleanly.")
                        return
                    continue

                processed += 1

                title = page.locator("h1, h1.t-24, h1.job-details-jobs-unified-top-card__job-title").first.inner_text() if page.locator("h1, h1.t-24, h1.job-details-jobs-unified-top-card__job-title").count() else "Unknown"
                company = page.locator("a.topcard__org-name-link, span.topcard__flavor, a.jobs-unified-top-card__company-name, div.job-details-jobs-unified-top-card__company-name").first.inner_text() if page.locator("a.topcard__org-name-link, span.topcard__flavor, a.jobs-unified-top-card__company-name, div.job-details-jobs-unified-top-card__company-name").count() else "Unknown"
                location = page.locator("span.topcard__flavor--bullet, span.jobs-unified-top-card__bullet, div.jobs-unified-top-card__primary-description").first.inner_text() if page.locator("span.topcard__flavor--bullet, span.jobs-unified-top-card__bullet, div.jobs-unified-top-card__primary-description").count() else "Unknown"

                salary_text = ""
                salary_box = page.locator('span:has-text("Compensation"), span:has-text("salary"), span:has-text("pay")')
                if salary_box.count() > 0:
                    try:
                        salary_text = salary_box.first.inner_text()
                    except Exception:
                        salary_text = ""

                if not is_resume_relevant(title, company, location, salary_text, keywords):
                    print(f"[LINKEDIN][SKIP] Resume keywords not present: {title} | {company}")
                    continue

                if salary_text and not salary_meets_user_target(salary_text, location, min_salary):
                    continue

                plan = agent.build_application_plan(title, company, salary_text or "", resume_path)
                print(f"[LINKEDIN][AI] {plan.get('summary')} | keywords: {', '.join(plan.get('matching_keywords', [])[:4])}")

                easy_apply = page.locator('button:has-text("Easy Apply"), button.jobs-apply-button:has-text("Easy Apply")')
                external_apply = page.locator('a:has-text("Apply"), button:has-text("Apply")')

                if easy_apply.count() > 0:
                    try:
                        easy_apply.first.click()
                        page.wait_for_timeout(1800)

                        if easy_apply_surface_present(page):
                            completed = wait_for_manual_easy_apply_completion(
                                page,
                                title,
                                company,
                                manual_easy_apply_wait,
                            )
                            if completed:
                                applied_count += 1
                                print(f"[LINKEDIN] Applied or completed: {title} | {company}")
                            else:
                                print(f"[LINKEDIN] Easy Apply not confirmed within wait window: {title} | {company}")
                        else:
                            print(f"[LINKEDIN] Easy Apply clicked but form surface not detected: {title} | {company}")
                    except PlaywrightTimeoutError:
                        print(f"[LINKEDIN] Easy Apply timeout: {title} | {company}")
                    except Exception as ex:
                        if is_closed_error(ex):
                            print("[LINKEDIN] Browser/tab was closed. Stopping script cleanly.")
                            return
                        print(f"[LINKEDIN] Easy Apply error: {title} | {company} | {ex}")
                elif external_apply.count() > 0:
                    # Easy-Apply-only mode: skip silently when Easy Apply is not present.
                    print(f"[LINKEDIN] Skipped non-Easy-Apply job: {title} | {company}")

                time.sleep(1)

        print(f"[LINKEDIN] Run complete. Processed: {processed}, Applied: {applied_count}")

        browser.close()


if __name__ == "__main__":
    run()
