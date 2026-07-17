import os
import re
import time
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from ai_job_agent import build_agent
from job_apply_utils import (
    ask_for_missing_answer,
    append_external_link,
    read_bool_env,
    salary_meets_user_target,
    salary_text_to_inr_annual,
)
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


def slugify_keywords(keywords) -> str:
    tokens = []
    for keyword in keywords[:4]:
        token = re.sub(r"[^a-z0-9]+", "-", str(keyword).strip().lower())
        token = token.strip("-")
        if token:
            tokens.append(token)
    return "-".join(tokens) or "python"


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


def looks_like_apply_button_text(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return False
    if "apply" in t:
        return True
    return False


def click_with_scroll(page, locator) -> bool:
    for _ in range(3):
        try:
            locator.scroll_into_view_if_needed()
            page.mouse.wheel(0, 400)
            locator.click(force=True, timeout=2000)
            return True
        except Exception:
            page.wait_for_timeout(500)
    return False


def build_next_search_url(current_url: str, next_page: int) -> str:
    parsed = urlparse(current_url)
    path = parsed.path.rstrip("/")
    if path.endswith(f"-{next_page - 1}"):
        base = path[: -(len(str(next_page - 1)) + 1)]
    else:
        base = path
    if base.endswith("-jobs"):
        base = base[:-5]
    if not base.endswith("jobs") and not base.endswith("-jobs"):
        base = base + "-jobs"
    if next_page == 1:
        return f"{parsed.scheme}://{parsed.netloc}{base}?{parsed.query}" if parsed.query else f"{parsed.scheme}://{parsed.netloc}{base}"
    return f"{parsed.scheme}://{parsed.netloc}{base}-{next_page}?{parsed.query}" if parsed.query else f"{parsed.scheme}://{parsed.netloc}{base}-{next_page}"


def get_job_cards(page):
    return page.locator("article.jobTuple, div.jobTuple, div.srp-jobtuple-wrapper, div.cust-job-tuple")


def apply_last_24h_filter(page):
    for trigger in [
        'span:has-text("Date Posted")',
        'div:has-text("Date Posted")',
        'span:has-text("Freshness")',
        'div:has-text("Freshness")',
    ]:
        loc = page.locator(trigger)
        if loc.count() > 0:
            if click_with_scroll(page, loc.first):
                page.wait_for_timeout(800)
                break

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
            if click_with_scroll(page, loc.first):
                page.wait_for_timeout(1200)
                return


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
    if not t:
        return None

    if re.search(r"\b\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?\b", t):
        nums = re.findall(r"\d+(?:\.\d+)?", t)
        if len(nums) >= 2:
            return float(nums[0]), float(nums[1])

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
    labels = page.locator("label:visible, span:visible")
    clicked = 0
    seen = set()
    for i in range(labels.count()):
        if clicked >= max_clicks:
            break
        lb = labels.nth(i)
        try:
            if not lb.is_visible():
                continue
        except Exception:
            continue

        text = (lb.inner_text() or "").strip()
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        if not matcher(text.lower()):
            continue
        try:
            cb = lb.locator('input[type="checkbox"]')
            checked = cb.count() > 0 and cb.first.is_checked()
        except Exception:
            checked = False
        if not checked:
            try:
                if click_with_scroll(page, lb):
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


def parse_salary_ranges_lpa(raw: str):
    if not raw:
        return [(25.0, 50.0), (50.0, 75.0)]

    ranges = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            low, high = part.split("-", 1)
            try:
                ranges.append((float(low.strip()), float(high.strip())))
            except Exception:
                continue
        else:
            try:
                value = float(part)
                ranges.append((value, value))
            except Exception:
                continue

    normalized = []
    for low, high in ranges:
        if high < low:
            low, high = high, low
        normalized.append((low, high))

    if not normalized:
        return [(25.0, 50.0), (50.0, 75.0)]

    return normalized


def salary_range_matches_selection(text: str, selected_ranges) -> bool:
    bounds = parse_salary_bounds_lpa(text)
    if not bounds:
        return False

    for low, high in selected_ranges:
        if bounds[0] < low - 1e-9:
            continue
        if bounds[1] > high + 1e-9:
            continue
        return True
    return False


def apply_salary_filter_lpa_range(page, ranges=None, max_clicks=12):
    selected_ranges = ranges or [(25.0, 50.0), (50.0, 75.0)]
    if not selected_ranges:
        selected_ranges = [(25.0, 50.0), (50.0, 75.0)]

    for trigger in [
        'span:has-text("Salary")',
        'div:has-text("Salary")',
        'span:has-text("Salary Range")',
        'div:has-text("Salary Range")',
    ]:
        loc = page.locator(trigger)
        if loc.count() > 0:
            click_with_scroll(page, loc.first)
            page.wait_for_timeout(500)
            break

    def matcher(t):
        return salary_range_matches_selection(t, selected_ranges)

    c = click_matching_filter_labels(page, matcher, max_clicks=max_clicks)
    if c:
        page.wait_for_timeout(1200)
    print(f"[NAUKRI] Salary filter selections: {selected_ranges} -> {c}")


def is_last_24h_posting(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return False
    if any(x in t for x in ["today", "few hours", "just now", "24 hours", "last 24", "1 day", "hour"]):
        return True
    m = re.search(r"(\d+)\s*day", t)
    return bool(m and int(m.group(1)) <= 1)


def fill_naukri_questions(page, csv_path: str):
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

        if not label and not answer:
            label = (f.get_attribute("placeholder") or "").strip()

        if answer:
            try:
                f.fill(answer)
            except Exception:
                pass
        else:
            label = (label or "").strip()
            if label:
                answer = ask_for_missing_answer(label, csv_path=csv_path)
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
    min_salary = float(os.getenv("DESIRED_SALARY_INR", os.getenv("MIN_SALARY_INR", "2500000")))
    max_experience_years = float(os.getenv("MAX_EXPERIENCE_YEARS", "8"))
    max_jobs = int(os.getenv("MAX_JOBS_PER_PLATFORM", "60"))
    csv_path = os.getenv("EXTERNAL_CSV_PATH", "external_apply_links.csv")
    state_path = os.getenv("NAUKRI_STATE_PATH", ".naukri_storage_state.json")
    login_wait = int(os.getenv("LOGIN_WAIT_SECONDS", "35"))
    headless = read_bool_env("HEADLESS", False)
    resume_path, resume_terms = get_resume_job_context()
    keywords = resume_terms["keywords"]
    agent = build_agent()

    if not email or not password:
        raise ValueError("Set NAUKRI_EMAIL and NAUKRI_PASSWORD in .env")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(storage_state=state_path) if os.path.exists(state_path) else browser.new_context()
        page = context.new_page()

        if not ensure_initial_session(page, context, email, password, login_wait, state_path):
            print("[NAUKRI] Login could not be verified. Complete login in browser and rerun.")
            return

        search_slug = slugify_keywords(keywords)
        page.goto(f"https://www.naukri.com/{search_slug}-jobs?jobAge=1", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        apply_last_24h_filter(page)
        salary_ranges = os.getenv("SALARY_RANGES_LPA", "25-50,50-75")
        apply_salary_filter_lpa_range(page, ranges=parse_salary_ranges_lpa(salary_ranges))

        processed = 0
        page_index = 1
        applied_count = 0

        while processed < max_jobs:
            cards = get_job_cards(page)
            if cards.count() == 0:
                page.mouse.wheel(0, 2200)
                page.wait_for_timeout(1200)
                cards = get_job_cards(page)

            if cards.count() == 0:
                print("[NAUKRI] No cards found on this page. Trying next page.")
                next_url = build_next_search_url(page.url, page_index + 1)
                try:
                    page.goto(next_url, wait_until="domcontentloaded")
                    page.wait_for_timeout(3000)
                    page_index += 1
                    continue
                except Exception:
                    break

            card_count = cards.count()
            if card_count == 0:
                break

            total = min(card_count, max_jobs - processed)
            print(f"[NAUKRI] Page {page_index}: found {card_count} cards, processing {total}.")

            for i in range(total):
                if not ensure_logged_in(page, email, password, login_wait):
                    print("[NAUKRI] Re-login failed. Stopping script.")
                    return

                cards = get_job_cards(page)
                if i >= cards.count():
                    break

                processed += 1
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

                # Experience filter disabled — proceed based on salary and freshness only

                if not is_resume_relevant(title, company, location, salary, keywords):
                    print(f"[NAUKRI][SKIP] Resume keywords not present in title/company: {title} | {company}")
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
                # Detailed experience check disabled

                effective_salary = salary or detail_salary
                if effective_salary and not salary_meets_user_target(effective_salary, location, min_salary):
                    print(f"[NAUKRI][SKIP] Effective salary '{effective_salary}' does not meet min {min_salary} INR annual")
                    detail.close()
                    continue

                plan = agent.build_application_plan(title, company, "", resume_path)
                print(f"[NAUKRI][AI] {plan.get('summary')} | keywords: {', '.join(plan.get('matching_keywords', [])[:4])}")

                apply_btn = None
                for selector in [
                    'button:has-text("Apply")',
                    'a:has-text("Apply")',
                    'button:has-text("Apply Now")',
                    'a:has-text("Apply Now")',
                    'button[class*="apply"]',
                    'a[class*="apply"]',
                    '[class*="apply"]',
                ]:
                    candidate = detail.locator(selector)
                    if candidate.count() == 0:
                        continue
                    for idx in range(min(candidate.count(), 6)):
                        el = candidate.nth(idx)
                        try:
                            if el.is_visible():
                                text = (el.inner_text() or "").strip()
                                if looks_like_apply_button_text(text) and "applied" not in text.lower():
                                    apply_btn = el
                                    break
                        except Exception:
                            continue
                    if apply_btn:
                        break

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
                    if not click_with_scroll(detail, apply_btn):
                        raise RuntimeError("apply button click failed")
                    detail.wait_for_timeout(4000)
                    fill_naukri_questions(detail, csv_path)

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
                finally:
                    if not detail.is_closed():
                        detail.close()
                    if not page.is_closed():
                        page.wait_for_timeout(1000)

            next_url = build_next_search_url(page.url, page_index + 1)
            print(f"[NAUKRI] Moving to page {page_index + 1}: {next_url}")
            try:
                page.goto(next_url, wait_until="domcontentloaded")
                if not page.is_closed():
                    page.wait_for_timeout(4000)
                apply_last_24h_filter(page)
                apply_salary_filter_lpa_range(page, ranges=parse_salary_ranges_lpa(salary_ranges))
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
