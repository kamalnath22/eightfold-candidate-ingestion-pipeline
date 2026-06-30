import csv
import logging
import re
from pathlib import Path
from typing import Any, List, Dict, Optional
from models import RawRecord

logger = logging.getLogger(__name__)

# Basic regex patterns for unstructured resume parsing
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_REGEX = re.compile(r"\+?\d{0,3}[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")
LINK_REGEX = re.compile(r"https?://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z0-9/-]+")


def parse_recruiter_csv(file_path: Path) -> List[RawRecord]:
    """Parses a recruiter CSV file, generating raw records for each row."""
    records = []
    if not file_path.exists():
        logger.warning(f"CSV file not found: {file_path}")
        return records

    try:
        with open(file_path, mode="r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            # Validate required headers
            required_headers = {"name", "email", "phone", "current_company", "title"}
            if not reader.fieldnames or not required_headers.issubset(set(reader.fieldnames)):
                logger.warning(
                    f"CSV file {file_path} is missing required headers. Found: {reader.fieldnames}"
                )
                return records

            for row_idx, row in enumerate(reader, start=2):
                name = row.get("name")
                email = row.get("email")
                # Basic row validity check
                if not name and not email:
                    logger.warning(f"Row {row_idx} in {file_path} skipped: missing both name and email")
                    continue

                records.append(
                    RawRecord(
                        source=file_path.name,
                        source_type="csv",
                        full_name=name,
                        emails=[email] if email else [],
                        phones=[row.get("phone")] if row.get("phone") else [],
                        current_company=row.get("current_company"),
                        title=row.get("title"),
                    )
                )
    except Exception as e:
        logger.warning(f"Error reading CSV file {file_path}: {e}")

    return records


def parse_resume_text(file_path: Path) -> Optional[RawRecord]:
    """Parses a plain-text resume by extracting raw candidate fields using heuristics."""
    if not file_path.exists():
        logger.warning(f"Resume file not found: {file_path}")
        return None

    try:
        text = file_path.read_text(encoding="utf-8")
    except Exception as e:
        logger.warning(f"Error reading resume file {file_path}: {e}")
        return None

    lines = [line.strip() for line in text.splitlines()]
    non_empty_lines = [line for line in lines if line]

    if not non_empty_lines:
        logger.warning(f"Resume file {file_path} is empty or contains only whitespace")
        return RawRecord(source=file_path.name, source_type="resume")

    # Heuristic 1: Name is usually the first non-empty line
    name = non_empty_lines[0] if len(non_empty_lines[0]) < 50 else None

    # Heuristic 2: Find all emails, phones, and links in the entire text
    emails = EMAIL_REGEX.findall(text)
    phones = PHONE_REGEX.findall(text)
    links = LINK_REGEX.findall(text)

    # Heuristic 3: Experience, Education, and Skills keyword block extraction
    skills: List[str] = []
    experience: List[Dict[str, Any]] = []
    education: List[Dict[str, Any]] = []
    headline: Optional[str] = None
    years_experience: Optional[float] = None

    # Helper parsing state variables
    current_section = None
    current_exp: Dict[str, Any] = {}
    current_edu: Dict[str, Any] = {}

    # Define common skills to search as fallback keyword matches
    common_skills = {"Python", "SQL", "Java", "C++", "Go", "Docker", "Kubernetes", "AWS", "Git", "React"}

    for line in lines:
        if not line:
            continue

        # Priority guard: handle experience-field Summary: BEFORE section-header detection.
        # Without this, "Summary: ..." inside an Experience block would be mistaken for
        # a top-level Summary/Headline section header (greedy 'summary' substring match).
        if current_section == "experience" and line.startswith("Summary:") and current_exp:
            current_exp["summary"] = line.replace("Summary:", "", 1).strip()
            continue


        # Look for section headers (word-boundary match prevents false positives like
        # "Experienced" triggering the Experience header, or "Summary:" inside an entry
        # being treated as the top-level Summary section).
        lower_line = line.lower()
        is_experience_header = bool(re.search(r"\b(experience|work history)\b", lower_line))
        is_education_header  = bool(re.search(r"\b(education|academic)\b", lower_line))
        is_skills_header     = bool(re.search(r"\b(skills|competencies)\b", lower_line))
        is_headline_header   = bool(re.search(r"\b(headline|summary)\b", lower_line))

        if is_experience_header:
            if current_edu:
                education.append(current_edu)
                current_edu = {}
            current_section = "experience"
            continue
        elif is_education_header:
            if current_exp:
                experience.append(current_exp)
                current_exp = {}
            current_section = "education"
            continue
        elif is_skills_header:
            if current_exp:
                experience.append(current_exp)
                current_exp = {}
            if current_edu:
                education.append(current_edu)
                current_edu = {}
            # Inline skill list parser: Skills: Python, Java, SQL
            if ":" in line:
                _, skill_list = line.split(":", 1)
                skills.extend([s.strip() for s in skill_list.split(",") if s.strip()])
            current_section = "skills"
            continue
        elif is_headline_header:
            if current_exp:
                experience.append(current_exp)
                current_exp = {}
            if current_edu:
                education.append(current_edu)
                current_edu = {}
            if ":" in line:
                _, headline_val = line.split(":", 1)
                headline = headline_val.strip()
            current_section = "headline"
            continue

        # Extract years of experience
        if "years of experience" in lower_line or "years' experience" in lower_line:
            match = re.search(r"(\d+(?:\.\d+)?)\s*(?:\+)?\s*years?", lower_line)
            if match:
                try:
                    years_experience = float(match.group(1))
                except ValueError:
                    pass

        # Section-specific field scanners
        if current_section == "headline" and not headline:
            # Capture the first content line following a bare "Summary:" / "Headline:" header.
            headline = line
            current_section = None

        elif current_section == "skills" and ":" not in line:
            skills.extend([s.strip() for s in line.split(",") if s.strip()])

        elif current_section == "experience":
            if line.startswith("Company:"):
                if current_exp:
                    experience.append(current_exp)
                current_exp = {"company": line.replace("Company:", "").strip()}
            elif line.startswith("Title:") and current_exp:
                current_exp["title"] = line.replace("Title:", "").strip()
            elif line.startswith("Start:") and current_exp:
                current_exp["start"] = line.replace("Start:", "").strip()
            elif line.startswith("End:") and current_exp:
                current_exp["end"] = line.replace("End:", "").strip()
            elif line.startswith("Summary:") and current_exp:
                current_exp["summary"] = line.replace("Summary:", "").strip()

        elif current_section == "education":
            if line.startswith("Institution:"):
                if current_edu:
                    education.append(current_edu)
                current_edu = {"institution": line.replace("Institution:", "").strip()}
            elif line.startswith("Degree:") and current_edu:
                current_edu["degree"] = line.replace("Degree:", "").strip()
            elif line.startswith("Field:") and current_edu:
                current_edu["field"] = line.replace("Field:", "").strip()
            elif line.startswith("End Year:") and current_edu:
                current_edu["end_year"] = line.replace("End Year:", "").strip()

    # Flush the last items in experience/education
    if current_exp:
        experience.append(current_exp)
    if current_edu:
        education.append(current_edu)

    # Keyword fallback: scan text for common skills
    for skill in common_skills:
        if re.search(rf"\b{re.escape(skill)}\b", text, re.IGNORECASE):
            if skill not in skills:
                skills.append(skill)

    return RawRecord(
        source=file_path.name,
        source_type="resume",
        full_name=name,
        emails=emails,
        phones=phones,
        headline=headline,
        years_experience=years_experience,
        skills=skills,
        experience=experience,
        education=education,
        links=links,
    )
