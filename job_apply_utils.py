import csv
import os
import re
from datetime import datetime
from typing import Optional, Tuple

from application_memory import get_answer_for_question, store_answer

INR_PER_UNIT = {
    "inr": 1.0,
    "rs": 1.0,
    "usd": 83.0,
    "eur": 90.0,
    "gbp": 106.0,
    "cad": 61.0,
    "aud": 55.0,
    "sgd": 62.0,
    "aed": 22.6,
    "myr": 17.6,
}

FOREIGN_MIN_ANNUAL = {
    "USD": 8_000 * 12,
    "EUR": 8_000 * 12,
    "AED": 20_000 * 12,
    "SGD": 9_000 * 12,
    "MYR": 9_000 * 12,
}


def read_bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name, str(default)).strip().lower()
    return raw in {"1", "true", "yes", "y", "on"}


def normalize_money_number(value: str) -> Optional[float]:
    cleaned = value.lower().replace(",", "").strip()
    if not cleaned:
        return None

    match = re.search(r"([0-9]+(?:\.[0-9]+)?)", cleaned)
    if not match:
        return None

    number = float(match.group(1))
    if "k" in cleaned:
        number *= 1_000
    if "m" in cleaned:
        number *= 1_000_000
    if "cr" in cleaned or "crore" in cleaned:
        number *= 10_000_000
    if "l" in cleaned or "lac" in cleaned or "lakh" in cleaned:
        number *= 100_000
    return number


def detect_currency(text: str) -> Optional[str]:
    lower = (text or "").lower()

    if any(token in lower for token in [" usd", "usd", "us$", "$", "dollar"]):
        return "USD"
    if any(token in lower for token in [" eur", "eur", "euro", "€"]):
        return "EUR"
    if any(token in lower for token in ["aed", "د.إ"]):
        return "AED"
    if "sgd" in lower:
        return "SGD"
    if "myr" in lower:
        return "MYR"
    if any(token in lower for token in ["inr", "rs", "₹", "rupee"]):
        return "INR"
    return None


def annualize_amount(amount: float, text: str) -> float:
    lower = text.lower()
    if "/month" in lower or "per month" in lower or "monthly" in lower:
        return amount * 12
    if "/week" in lower or "per week" in lower or "weekly" in lower:
        return amount * 52
    if "/day" in lower or "per day" in lower or "daily" in lower:
        return amount * 260
    if "/hour" in lower or "per hour" in lower or "hourly" in lower:
        return amount * 2080
    return amount


def salary_text_to_annual_amount_and_currency(salary_text: str) -> Optional[Tuple[float, str]]:
    if not salary_text:
        return None

    text = salary_text.lower()
    numbers = re.findall(r"[0-9]+(?:\.[0-9]+)?\s*(?:k|m|l|lac|lakh|cr|crore)?", text)
    if not numbers:
        return None

    parsed = [normalize_money_number(n) for n in numbers]
    parsed = [p for p in parsed if p is not None]
    if not parsed:
        return None

    amount = annualize_amount(max(parsed), text)
    currency = detect_currency(salary_text) or "INR"
    return amount, currency


def is_india_location(location: str) -> bool:
    return "india" in (location or "").lower()


def salary_text_to_inr_annual(salary_text: str) -> Optional[float]:
    details = salary_text_to_annual_amount_and_currency(salary_text)
    if not details:
        return None

    amount, currency = details
    rate_key = currency.lower()
    if rate_key not in INR_PER_UNIT:
        return None
    return amount * INR_PER_UNIT[rate_key]


def salary_meets_threshold(salary_text: str, min_salary_inr_annual: float) -> bool:
    amount = salary_text_to_inr_annual(salary_text)
    return amount is not None and amount >= min_salary_inr_annual


def salary_meets_user_target(salary_text: str, location: str, min_salary_inr_annual: float) -> bool:
    details = salary_text_to_annual_amount_and_currency(salary_text)
    if not details:
        return False

    annual_amount, currency = details

    if currency in FOREIGN_MIN_ANNUAL:
        return annual_amount >= FOREIGN_MIN_ANNUAL[currency]

    if currency == "INR":
        return annual_amount >= min_salary_inr_annual

    # For unsupported foreign currencies, skip auto-apply to avoid bad matches.
    if not is_india_location(location):
        return False

    inr_amount = salary_text_to_inr_annual(salary_text)
    return inr_amount is not None and inr_amount >= min_salary_inr_annual


def ask_for_missing_answer(question: str, csv_path: Optional[str] = None) -> str:
    existing = get_answer_for_question(question, csv_path=csv_path)
    if existing:
        print(f"[AI-ASK] Reused saved answer for: {question}")
        return existing

    print(f"[AI-ASK] New question detected: {question}")
    print("[AI-ASK] Please type your answer in the terminal and press Enter.")
    answer = input("Answer: ").strip()
    if answer:
        store_answer(question, answer, csv_path=csv_path)
        print(f"[AI-ASK] Saved answer for: {question}")
    return answer


def append_external_link(
    csv_path: str,
    platform: str,
    title: str,
    company: str,
    location: str,
    url: str,
    reason: str,
) -> None:
    file_exists = os.path.exists(csv_path)

    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(
                [
                    "timestamp",
                    "platform",
                    "title",
                    "company",
                    "location",
                    "url",
                    "reason",
                ]
            )
        writer.writerow(
            [
                datetime.now().isoformat(timespec="seconds"),
                platform,
                title,
                company,
                location,
                url,
                reason,
            ]
        )
