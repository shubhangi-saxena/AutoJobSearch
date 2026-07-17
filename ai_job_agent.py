import os
import re
from typing import Dict, List, Optional

from dotenv import load_dotenv

from resume_utils import build_job_search_terms, read_resume_text


class SimpleAIAgent:
    def __init__(self, api_key: Optional[str] = None, model: str = "gpt-4o-mini"):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    def build_application_plan(self, job_title: str, company: str, job_description: str, resume_path: str) -> Dict[str, object]:
        if not self.api_key:
            return self._rule_based_plan(job_title, company, job_description, resume_path)

        try:
            import openai  # type: ignore
        except Exception:
            return self._rule_based_plan(job_title, company, job_description, resume_path)

        resume_text = read_resume_text(resume_path)
        profile = build_job_search_terms(resume_text, desired_salary_inr=int(os.getenv("DESIRED_SALARY_INR", "3000000")))
        prompt = f"""
You are an AI recruiting assistant. Suggest a concise tailored application plan for this job.
Job title: {job_title}
Company: {company}
Description: {job_description}
Candidate profile keywords: {', '.join(profile['keywords'])}
Return JSON with keys: summary, matching_keywords, cover_letter_excerpt, why_fit.
"""
        client = openai.OpenAI(api_key=self.api_key)
        response = client.responses.create(model=self.model, input=prompt)
        text = response.output_text
        return self._parse_json(text, job_title, company, job_description, resume_path)

    def _rule_based_plan(self, job_title: str, company: str, job_description: str, resume_path: str) -> Dict[str, object]:
        resume_text = read_resume_text(resume_path)
        profile = build_job_search_terms(resume_text, desired_salary_inr=int(os.getenv("DESIRED_SALARY_INR", "3000000")))
        keywords = [kw for kw in profile["keywords"] if kw.lower() in (job_description.lower() + " " + job_title.lower())]
        if not keywords:
            keywords = profile["keywords"][:5]

        summary = f"Tailored for {job_title} at {company} using your resume profile."
        cover_letter_excerpt = (
            f"I am excited to apply for the {job_title} role at {company}. "
            f"My background in {', '.join(keywords[:3])} aligns well with this opportunity."
        )
        return {
            "summary": summary,
            "matching_keywords": keywords,
            "cover_letter_excerpt": cover_letter_excerpt,
            "why_fit": "Resume-driven match based on your experience and skills.",
        }

    def _parse_json(self, text: str, job_title: str, company: str, job_description: str, resume_path: str) -> Dict[str, object]:
        try:
            import json

            cleaned = text.strip()
            if cleaned.startswith("```"):
                cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
                cleaned = re.sub(r"\s*```$", "", cleaned)
            return json.loads(cleaned)
        except Exception:
            return self._rule_based_plan(job_title, company, job_description, resume_path)


def build_agent() -> SimpleAIAgent:
    load_dotenv()
    return SimpleAIAgent(api_key=os.getenv("OPENAI_API_KEY", ""), model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
