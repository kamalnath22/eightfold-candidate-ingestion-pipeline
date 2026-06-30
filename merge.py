import logging
import uuid
from typing import Any, List, Dict, Optional
from models import CandidateProfile, RawRecord

logger = logging.getLogger(__name__)


def records_match(rec1: RawRecord, rec2: RawRecord) -> bool:
    """Determines if two RawRecords belong to the same candidate using deterministic rules."""
    # Rule 1: Email Match
    email_set1 = {e.lower() for e in rec1.emails if e}
    email_set2 = {e.lower() for e in rec2.emails if e}
    if email_set1 and email_set2 and not email_set1.isdisjoint(email_set2):
        return True

    # Rule 2: Phone Match
    phone_set1 = {p for p in rec1.phones if p}
    phone_set2 = {p for p in rec2.phones if p}
    if phone_set1 and phone_set2 and not phone_set1.isdisjoint(phone_set2):
        return True

    # Rule 3: Name + Company Match (Case-insensitive, stripped)
    if (
        rec1.full_name
        and rec2.full_name
        and rec1.current_company
        and rec2.current_company
    ):
        name1 = " ".join(rec1.full_name.lower().split())
        name2 = " ".join(rec2.full_name.lower().split())
        comp1 = " ".join(rec1.current_company.lower().split())
        comp2 = " ".join(rec2.current_company.lower().split())
        if name1 == name2 and comp1 == comp2:
            return True

    return False


def group_records_into_buckets(records: List[RawRecord]) -> List[List[RawRecord]]:
    """Groups RawRecords into buckets of matching candidates using Union-Find/Disjoint Set logic."""
    buckets: List[List[RawRecord]] = []

    for record in records:
        matching_bucket_indices = []
        for idx, bucket in enumerate(buckets):
            # If the record matches any record in the bucket, it belongs to this candidate
            if any(records_match(record, existing_rec) for existing_rec in bucket):
                matching_bucket_indices.append(idx)

        if not matching_bucket_indices:
            # Create a new bucket
            buckets.append([record])
        elif len(matching_bucket_indices) == 1:
            # Add to the single matching bucket
            buckets[matching_bucket_indices[0]].append(record)
        else:
            # Merge all matching buckets together
            combined_bucket = [record]
            for idx in sorted(matching_bucket_indices, reverse=True):
                combined_bucket.extend(buckets.pop(idx))
            buckets.append(combined_bucket)

    return buckets


def parse_location_string(location_str: str) -> Dict[str, Optional[str]]:
    """Parses a location string like 'City, Region, Country' into a structured dictionary."""
    loc = {"city": None, "region": None, "country": None}
    if not location_str:
        return loc
    parts = [p.strip() for p in location_str.split(",") if p.strip()]
    if len(parts) >= 3:
        loc["city"] = parts[0]
        loc["region"] = parts[1]
        loc["country"] = parts[2]
    elif len(parts) == 2:
        loc["city"] = parts[0]
        loc["region"] = parts[1]
    elif len(parts) == 1:
        loc["city"] = parts[0]
    return loc


def categorize_links(links: List[str]) -> Dict[str, Any]:
    """Categorizes raw URLs into linkedin, github, portfolio, and other list."""
    structured_links = {"linkedin": None, "github": None, "portfolio": None, "other": []}
    for link in links:
        lower_link = link.lower()
        if "linkedin.com" in lower_link and not structured_links["linkedin"]:
            structured_links["linkedin"] = link
        elif "github.com" in lower_link and not structured_links["github"]:
            structured_links["github"] = link
        elif ("portfolio" in lower_link or "personal" in lower_link) and not structured_links["portfolio"]:
            structured_links["portfolio"] = link
        else:
            if link not in structured_links["other"]:
                # If portfolio is still empty, let the first non-github/linkedin URL be portfolio
                if not structured_links["linkedin"] and "linkedin.com" not in lower_link and not structured_links["portfolio"] and not structured_links["github"] and "github.com" not in lower_link:
                    structured_links["portfolio"] = link
                else:
                    structured_links["other"].append(link)
    return structured_links


def merge_list_field(
    csv_recs: List[RawRecord],
    resume_recs: List[RawRecord],
    field_name: str,
    provenance: List[Dict[str, str]],
    field_confidences: Dict[str, float],
) -> List[Any]:
    """Merges a list field (emails, phones) from CSV and Resume records with confidence and provenance."""
    csv_vals = []
    resume_vals = []
    for r in csv_recs:
        csv_vals.extend(getattr(r, field_name))
    for r in resume_recs:
        resume_vals.extend(getattr(r, field_name))

    all_vals = []
    for val in dict.fromkeys(csv_vals + resume_vals):
        all_vals.append(val)
        in_csv = val in csv_vals
        in_resume = val in resume_vals

        if in_csv and in_resume:
            provenance.append({
                "field": field_name,
                "source": f"{csv_recs[0].source}, {resume_recs[0].source}",
                "method": "exact_match_merge",
            })
        elif in_csv:
            provenance.append({
                "field": field_name,
                "source": csv_recs[0].source,
                "method": "csv_ingest",
            })
        else:
            provenance.append({
                "field": field_name,
                "source": resume_recs[0].source,
                "method": "regex_heuristics",
            })

    if all_vals:
        has_overlap = bool(set(csv_vals) & set(resume_vals))
        if has_overlap:
            field_confidences[field_name] = 1.0
        elif csv_vals:
            field_confidences[field_name] = 0.9
        else:
            field_confidences[field_name] = 0.6

    return all_vals


def merge_bucket_to_profile(bucket: List[RawRecord]) -> CandidateProfile:
    """Merges a bucket of RawRecords belonging to the same candidate into a single CandidateProfile."""
    # Split records by source type
    csv_recs = [r for r in bucket if r.source_type == "csv"]
    resume_recs = [r for r in bucket if r.source_type == "resume"]

    profile = CandidateProfile(candidate_id=str(uuid.uuid4()))
    provenance = []
    field_confidences: Dict[str, float] = {}

    # 1. Full Name
    csv_name = csv_recs[0].full_name if csv_recs and csv_recs[0].full_name else None
    resume_name = resume_recs[0].full_name if resume_recs and resume_recs[0].full_name else None

    if csv_name:
        profile.full_name = csv_name
        provenance.append({"field": "full_name", "source": csv_recs[0].source, "method": "csv_ingest"})
        if resume_name:
            if csv_name.lower() == resume_name.lower():
                field_confidences["full_name"] = 1.0
                provenance.append({"field": "full_name", "source": resume_recs[0].source, "method": "exact_match_merge"})
            else:
                field_confidences["full_name"] = 0.9
        else:
            field_confidences["full_name"] = 0.9
    elif resume_name:
        profile.full_name = resume_name
        field_confidences["full_name"] = 0.6
        provenance.append({"field": "full_name", "source": resume_recs[0].source, "method": "regex_heuristics"})

    # 2. Emails (Union)
    profile.emails = merge_list_field(csv_recs, resume_recs, "emails", provenance, field_confidences)

    # 3. Phones (Union)
    profile.phones = merge_list_field(csv_recs, resume_recs, "phones", provenance, field_confidences)

    # 4. Location (Resume Only)
    resume_loc = resume_recs[0].location if resume_recs and resume_recs[0].location else None
    if resume_loc:
        profile.location = parse_location_string(resume_loc)
        field_confidences["location"] = 0.6
        provenance.append({"field": "location", "source": resume_recs[0].source, "method": "regex_heuristics"})

    # 5. Links (Resume Only)
    resume_links = []
    for r in resume_recs:
        resume_links.extend(r.links)
    if resume_links:
        profile.links = categorize_links(dict.fromkeys(resume_links))
        field_confidences["links"] = 0.6
        provenance.append({"field": "links", "source": resume_recs[0].source, "method": "regex_heuristics"})

    # 6. Headline (Resume Only)
    resume_headline = resume_recs[0].headline if resume_recs and resume_recs[0].headline else None
    if resume_headline:
        profile.headline = resume_headline
        field_confidences["headline"] = 0.6
        provenance.append({"field": "headline", "source": resume_recs[0].source, "method": "regex_heuristics"})

    # 7. Years Experience (Resume Only)
    resume_years = resume_recs[0].years_experience if resume_recs and resume_recs[0].years_experience is not None else None
    if resume_years is not None:
        profile.years_experience = resume_years
        field_confidences["years_experience"] = 0.6
        provenance.append({"field": "years_experience", "source": resume_recs[0].source, "method": "regex_heuristics"})

    # 8. Skills (Resume Only, union of skills across resume records)
    all_skills = []
    for r in resume_recs:
        all_skills.extend(r.skills)
    
    unique_skills = list(dict.fromkeys(all_skills))
    skills_list = []
    for sk in unique_skills:
        sources = [r.source for r in resume_recs if sk in r.skills]
        skills_list.append({"name": sk, "confidence": 0.6, "sources": sources})
        provenance.append({"field": f"skills[{sk}]", "source": ", ".join(sources), "method": "regex_heuristics"})
    
    profile.skills = skills_list
    if skills_list:
        field_confidences["skills"] = 0.6

    # 9. Experience (Resume Only)
    all_exp = []
    for r in resume_recs:
        all_exp.extend(r.experience)
    if all_exp:
        # Avoid duplicate experience items if identical
        seen_exp = []
        for exp in all_exp:
            if exp not in seen_exp:
                seen_exp.append(exp)
        profile.experience = seen_exp
        field_confidences["experience"] = 0.6
        provenance.append({"field": "experience", "source": ", ".join([r.source for r in resume_recs]), "method": "regex_heuristics"})

    # 10. Education (Resume Only)
    all_edu = []
    for r in resume_recs:
        all_edu.extend(r.education)
    if all_edu:
        seen_edu = []
        for edu in all_edu:
            if edu not in seen_edu:
                seen_edu.append(edu)
        profile.education = seen_edu
        field_confidences["education"] = 0.6
        provenance.append({"field": "education", "source": ", ".join([r.source for r in resume_recs]), "method": "regex_heuristics"})

    # Compute overall confidence (simple average of populated field confidences)
    profile.provenance = provenance
    if field_confidences:
        profile.overall_confidence = round(sum(field_confidences.values()) / len(field_confidences), 2)
    else:
        profile.overall_confidence = 0.0

    return profile


def merge_records(records: List[RawRecord]) -> List[CandidateProfile]:
    """Resolves and merges multiple RawRecords into canonical CandidateProfiles."""
    buckets = group_records_into_buckets(records)
    profiles = []
    for bucket in buckets:
        profiles.append(merge_bucket_to_profile(bucket))
    return profiles
