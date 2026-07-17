import os
import re
from typing import Dict, List, Optional, Tuple

try:
    import docx  # type: ignore
except Exception:  # pragma: no cover
    docx = None


def find_resume_path(resume_path: Optional[str]) -> str:
    candidates = []
    if resume_path:
        candidates.append(resume_path)
    candidates.extend([
        os.getenv("RESUME_PATH", ""),
        "Resume.docx",
        "resume.docx",
        "Resume.pdf",
        "resume.pdf",
        "./Resume.docx",
        "./resume.docx",
        "./Resume.pdf",
        "./resume.pdf",
    ])

    for candidate in candidates:
        if not candidate:
            continue
        if os.path.isabs(candidate):
            path = candidate
        else:
            path = os.path.join(os.getcwd(), candidate)
        if os.path.exists(path):
            return path

    cwd = os.getcwd()
    for name in ["Resume.docx", "resume.docx", "Resume.pdf", "resume.pdf"]:
        path = os.path.join(cwd, name)
        if os.path.exists(path):
            return path

    raise FileNotFoundError("Resume not found. Please set RESUME_PATH or add Resume.docx to the project folder.")


def read_resume_text(resume_path: Optional[str] = None) -> str:
    path = find_resume_path(resume_path)

    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        try:
            import PyPDF2  # type: ignore
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("PyPDF2 is required for PDF resume parsing") from exc

        with open(path, "rb") as fh:
            reader = PyPDF2.PdfReader(fh)
            pages = [page.extract_text() or "" for page in reader.pages]
            return "\n".join(pages)

    if ext == ".docx":
        try:
            if docx is None:
                raise RuntimeError("python-docx is required for DOCX resume parsing")
            document = docx.Document(path)
            return "\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())
        except Exception:
            try:
                import zipfile
                import xml.etree.ElementTree as ET

                with zipfile.ZipFile(path) as zf:
                    data = zf.read("word/document.xml")
                    root = ET.fromstring(data)
                    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                    parts = []
                    for node in root.findall(".//w:t", ns):
                        if node.text:
                            parts.append(node.text)
                    return "\n".join(parts)
            except Exception:
                return ""

    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read()


def normalize_token(token: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", token.lower())


def extract_skills(text: str) -> List[str]:
    text = text.lower()
    skills = [
        "python",
        "java",
        "javascript",
        "typescript",
        "c#",
        "c++",
        "go",
        "rust",
        "sql",
        "postgresql",
        "mysql",
        "mongodb",
        "redis",
        "aws",
        "azure",
        "gcp",
        "docker",
        "kubernetes",
        "fastapi",
        "flask",
        "django",
        "pandas",
        "numpy",
        "pytorch",
        "tensorflow",
        "spark",
        "airflow",
        "linux",
        "bash",
        "git",
        "jira",
        "html",
        "css",
        "react",
        "node",
        "express",
    ]
    found = []
    for skill in skills:
        if skill in text:
            found.append(skill)
    return found


def extract_job_titles(text: str) -> List[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    titles = []
    for line in lines:
        lowered = line.lower()
        if any(marker in lowered for marker in ["developer", "engineer", "analyst", "manager", "architect", "scientist", "designer"]):
            titles.append(lowered)
    return titles[:8]


def analyze_resume_text(text: str) -> Dict[str, object]:
    skills = extract_skills(text)
    titles = extract_job_titles(text)
    return {
        "skills": skills,
        "job_titles": titles,
        "summary": " ".join(titles[:3]) if titles else "",
    }


def build_job_search_terms(text: str, desired_salary_inr: int = 3_000_000) -> Dict[str, object]:
    profile = analyze_resume_text(text)
    skills = profile["skills"]
    titles = profile["job_titles"]

    role_priority = [
        "python backend developer",
        "python developer",
        "backend developer",
        "backend engineer",
        "data engineer",
        "genai engineer",
        "ai engineer",
        "full stack developer",
        "software engineer",
        "platform engineer",
        "cloud engineer",
        "analytics engineer",
        "etl engineer",
    ]

    role_terms = []
    role_terms.extend(skills)
    role_terms.extend([title for title in titles if title])

    expanded = []
    for term in role_terms:
        expanded.append(term)
        if "python" in term:
            expanded.extend(role_priority[:6])
        if "sql" in term or "postgres" in term or "postgresql" in term:
            expanded.extend(["data engineer", "backend developer", "database developer", "etl developer"])
        if "aws" in term or "azure" in term or "gcp" in term:
            expanded.extend(["cloud engineer", "platform engineer"])
        if "pandas" in term or "spark" in term or "airflow" in term:
            expanded.extend(["data engineer", "analytics engineer", "etl engineer"])
        if "fastapi" in term or "flask" in term or "django" in term:
            expanded.extend(["backend developer", "backend engineer", "full stack developer"])
        if "react" in term or "node" in term or "javascript" in term or "typescript" in term:
            expanded.extend(["full stack developer", "software engineer"])

    keywords = [k for k in expanded if k]
    keywords = list(dict.fromkeys(keywords))

    # Prefer role-family terms ahead of raw skills.
    ordered = []
    for role in role_priority:
        if role in keywords:
            ordered.append(role)
    ordered.extend([k for k in keywords if k not in ordered])

    return {
        "keywords": ordered[:16],
        "desired_salary_inr": desired_salary_inr,
        "profile": profile,
    }
