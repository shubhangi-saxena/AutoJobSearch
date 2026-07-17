import csv
import os
import re
from typing import Optional


def normalize_question(text: str) -> str:
    if not text:
        return ""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return " ".join(text.split())


def get_memory_path(csv_path: Optional[str] = None) -> str:
    return csv_path or os.getenv("APPLICATION_ANSWERS_CSV", "application_answers.csv")


def load_answers(csv_path: Optional[str] = None) -> dict:
    path = get_memory_path(csv_path)
    if not os.path.exists(path):
        return {}

    answers = {}
    with open(path, "r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            question = (row.get("question") or "").strip()
            answer = (row.get("answer") or "").strip()
            if question:
                answers[normalize_question(question)] = answer
    return answers


def store_answer(question: str, answer: str, csv_path: Optional[str] = None) -> None:
    path = get_memory_path(csv_path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    existing = load_answers(path)
    key = normalize_question(question)
    existing[key] = answer.strip()

    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["question", "answer"])
        writer.writeheader()
        for q, a in sorted(existing.items()):
            writer.writerow({"question": q, "answer": a})

    return None


def get_answer_for_question(question: str, csv_path: Optional[str] = None) -> Optional[str]:
    answers = load_answers(csv_path)
    return answers.get(normalize_question(question))
