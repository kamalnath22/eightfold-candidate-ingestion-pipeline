from dataclasses import dataclass, field
from typing import Any, Optional, List, Dict

@dataclass
class RawRecord:
    """Represents a single record extracted from a data source before normalization."""
    source: str
    source_type: str  # 'csv' or 'resume'
    full_name: Optional[str] = None
    emails: List[str] = field(default_factory=list)
    phones: List[str] = field(default_factory=list)
    current_company: Optional[str] = None
    title: Optional[str] = None
    location: Optional[str] = None
    headline: Optional[str] = None
    years_experience: Optional[float] = None
    skills: List[str] = field(default_factory=list)
    experience: List[Dict[str, Any]] = field(default_factory=list)
    education: List[Dict[str, Any]] = field(default_factory=list)
    links: List[str] = field(default_factory=list)


@dataclass
class CandidateProfile:
    """Represents the unified, canonical profile of a candidate."""
    candidate_id: str
    full_name: Optional[str] = None
    emails: List[str] = field(default_factory=list)
    phones: List[str] = field(default_factory=list)
    # location keys: 'city', 'region', 'country'
    location: Dict[str, Optional[str]] = field(
        default_factory=lambda: {"city": None, "region": None, "country": None}
    )
    # links keys: 'linkedin', 'github', 'portfolio', 'other' (list of str)
    links: Dict[str, Any] = field(
        default_factory=lambda: {
            "linkedin": None,
            "github": None,
            "portfolio": None,
            "other": [],
        }
    )
    headline: Optional[str] = None
    years_experience: Optional[float] = None
    # skills items: {"name": str, "confidence": float, "sources": list[str]}
    skills: List[Dict[str, Any]] = field(default_factory=list)
    # experience items: {"company": str | None, "title": str | None, "start": str | None, "end": str | None, "summary": str | None}
    experience: List[Dict[str, Any]] = field(default_factory=list)
    # education items: {"institution": str | None, "degree": str | None, "field": str | None, "end_year": int | None}
    education: List[Dict[str, Any]] = field(default_factory=list)
    # provenance items: {"field": str, "source": str, "method": str}
    provenance: List[Dict[str, str]] = field(default_factory=list)
    overall_confidence: float = 0.0
