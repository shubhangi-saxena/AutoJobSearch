import os
import tempfile
import unittest
from unittest import mock

from resume_utils import analyze_resume_text, build_job_search_terms, find_resume_path


class ResumeUtilsTests(unittest.TestCase):
    def test_analyze_resume_text_extracts_skills_and_titles(self):
        text = """
        John Doe
        Senior Python Developer
        Skills: Python, FastAPI, AWS, Docker, PostgreSQL
        Experience: Built scalable APIs and data pipelines.
        Projects: Real-time analytics platform.
        """

        profile = analyze_resume_text(text)

        self.assertIn("python", profile["skills"])
        self.assertIn("fastapi", profile["skills"])
        self.assertIn("aws", profile["skills"])
        self.assertIn("senior python developer", profile["job_titles"])

    def test_build_job_search_terms_uses_resume_skills(self):
        text = """
        Skills: Python, Azure, SQL, Docker
        """
        terms = build_job_search_terms(text, desired_salary_inr=3000000)
        self.assertIn("python", terms["keywords"])
        self.assertIn("azure", terms["keywords"])
        self.assertEqual(3000000, terms["desired_salary_inr"])

    def test_find_resume_path_falls_back_to_resume_docx(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            resume_path = os.path.join(temp_dir, "Resume.docx")
            with open(resume_path, "w", encoding="utf-8") as fh:
                fh.write("placeholder")

            with mock.patch("os.getcwd", return_value=temp_dir):
                self.assertEqual(resume_path, find_resume_path(None))
