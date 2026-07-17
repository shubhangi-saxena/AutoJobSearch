import os
import sys
from dotenv import load_dotenv

from ai_job_agent import build_agent
from resume_utils import build_job_search_terms, find_resume_path, read_resume_text


def main() -> None:
    load_dotenv()
    desired_salary = int(os.getenv("DESIRED_SALARY_INR", "3000000"))

    try:
        resume_path = find_resume_path(os.getenv("RESUME_PATH"))
    except FileNotFoundError as exc:
        print(str(exc))
        sys.exit(1)

    resume_text = read_resume_text(resume_path)
    profile = build_job_search_terms(resume_text, desired_salary_inr=desired_salary)
    agent = build_agent()
    plan = agent.build_application_plan(
        job_title="Python Developer",
        company="Example Company",
        job_description="Build backend services with Python, FastAPI, AWS and SQL.",
        resume_path=resume_path,
    )

    print("Resume profile:")
    print("- Skills:", ", ".join(profile["keywords"]))
    print("- Desired salary:", desired_salary)
    print("\nAI plan:")
    print("- Summary:", plan.get("summary"))
    print("- Matching keywords:", ", ".join(plan.get("matching_keywords", [])))
    print("- Cover letter excerpt:", plan.get("cover_letter_excerpt"))


if __name__ == "__main__":
    main()
