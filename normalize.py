import re

# Common abbreviation maps for skill normalization
SKILL_MAPPING = {
    "aws": "AWS",
    "sql": "SQL",
    "css": "CSS",
    "html": "HTML",
    "api": "API",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "git": "Git",
}

# Month mapping for date normalization
MONTHS = {
    "jan": "01", "feb": "02", "mar": "03", "apr": "04", "may": "05", "jun": "06",
    "jul": "07", "aug": "08", "sep": "09", "oct": "10", "nov": "11", "dec": "12",
    "january": "01", "february": "02", "march": "03", "april": "04", "june": "06",
    "july": "07", "august": "08", "september": "09", "october": "10",
    "november": "11", "december": "12"
}


def normalize_email(email: str) -> str:
    """Normalizes an email address to lowercase and strips outer whitespace."""
    return email.strip().lower() if email else ""


def normalize_phone(phone: str) -> str:
    """Normalizes a phone number to standard E.164 representation where possible."""
    if not phone:
        return ""
    # Strip spaces, hyphens, parenthesis, keeping digits and leading '+'
    cleaned = "".join(c for c in phone if c.isdigit() or c == "+")
    if not cleaned:
        return ""
    
    # If it starts with '+', it is already likely in E.164 shape
    if cleaned.startswith("+"):
        return cleaned

    # Extract raw digits to format
    digits = "".join(c for c in cleaned if c.isdigit())
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    
    return f"+{digits}" if digits else cleaned


def normalize_name(name: str) -> str:
    """Normalizes candidate name: trims whitespace and formats in Title Case."""
    if not name:
        return ""
    cleaned = " ".join(name.split())
    return cleaned.title()


def normalize_skill(skill: str) -> str:
    """Normalizes skill names to standard capitalization format."""
    if not skill:
        return ""
    cleaned = skill.strip().lower()
    if cleaned in SKILL_MAPPING:
        return SKILL_MAPPING[cleaned]
    # Default to capitalizing each word
    return " ".join(word.capitalize() for word in cleaned.split())


def normalize_date(date_str: str) -> str:
    """Normalizes dates into consistent YYYY-MM or YYYY format. Returns 'Present' if relevant."""
    if not date_str:
        return ""
    cleaned = date_str.strip().lower()
    
    if cleaned in ("present", "current", "now"):
        return "Present"
        
    # Pattern 1: YYYY-MM or YYYY/MM
    match_ym = re.match(r"^(\d{4})[-/](\d{1,2})$", cleaned)
    if match_ym:
        return f"{match_ym.group(1)}-{match_ym.group(2).zfill(2)}"
        
    # Pattern 2: MM/YYYY or MM-YYYY
    match_my = re.match(r"^(\d{1,2})[-/](\d{4})$", cleaned)
    if match_my:
        return f"{match_my.group(2)}-{match_my.group(1).zfill(2)}"
        
    # Pattern 3: "Month YYYY" (e.g. "June 2021" or "Jun 2021")
    match_text = re.match(r"^([a-z]+)\s+(\d{4})$", cleaned)
    if match_text:
        month, year = match_text.groups()
        if month in MONTHS:
            return f"{year}-{MONTHS[month]}"
            
    # Pattern 4: just YYYY
    match_y = re.match(r"^(\d{4})$", cleaned)
    if match_y:
        return match_y.group(1)
        
    return date_str.strip().title()


def normalize_raw_record(record: "RawRecord") -> "RawRecord":
    """Normalizes all fields in a RawRecord to prepare it for merging."""
    # Prevent circular import if any, or just import models locally
    from models import RawRecord

    normalized_experience = []
    for exp in record.experience:
        normalized_experience.append({
            "company": normalize_name(exp.get("company")) if exp.get("company") else None,
            "title": exp.get("title").strip() if exp.get("title") else None,
            "start": normalize_date(exp.get("start")) if exp.get("start") else None,
            "end": normalize_date(exp.get("end")) if exp.get("end") else None,
            "summary": exp.get("summary").strip() if exp.get("summary") else None,
        })

    normalized_education = []
    for edu in record.education:
        end_yr_str = edu.get("end_year")
        end_yr = None
        if end_yr_str:
            # Try to extract the 4 digit year
            match_yr = re.search(r"(\d{4})", str(end_yr_str))
            if match_yr:
                try:
                    end_yr = int(match_yr.group(1))
                except ValueError:
                    pass
        normalized_education.append({
            "institution": normalize_name(edu.get("institution")) if edu.get("institution") else None,
            "degree": edu.get("degree").strip() if edu.get("degree") else None,
            "field": edu.get("field").strip() if edu.get("field") else None,
            "end_year": end_yr,
        })

    return RawRecord(
        source=record.source,
        source_type=record.source_type,
        full_name=normalize_name(record.full_name) if record.full_name else None,
        emails=[normalize_email(e) for e in record.emails if e],
        phones=[normalize_phone(p) for p in record.phones if p],
        current_company=normalize_name(record.current_company) if record.current_company else None,
        title=record.title.strip() if record.title else None,
        location=normalize_name(record.location) if record.location else None,
        headline=record.headline.strip() if record.headline else None,
        years_experience=record.years_experience,
        skills=[normalize_skill(s) for s in record.skills if s],
        experience=normalized_experience,
        education=normalized_education,
        links=record.links,  # Links parsed as raw urls
    )

