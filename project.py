import logging
from typing import Any, List, Dict, Optional
from models import CandidateProfile
from normalize import normalize_phone, normalize_skill

logger = logging.getLogger(__name__)


def get_nested_val(obj: Any, path: str) -> Any:
    """Retrieves a value from an object/dict using dot or bracket-separated path.

    Supports:
      - Simple attribute access: 'full_name'
      - Dot-separated nesting: 'location.city'
      - Indexed access: 'emails[0]' or 'emails.0'
      - Array-map syntax: 'skills[].name'  (applies remaining path to every element)
    """
    normalized_path = path.replace("[", ".").replace("]", "")
    # Keep empty strings — an empty segment produced by '[]' signals array-map.
    parts = normalized_path.split(".")
    current = obj
    for i, part in enumerate(parts):
        if current is None:
            return None
        if part == "":
            # Array-map: apply the remaining path to every element and return the list.
            if isinstance(current, list):
                remaining = ".".join(p for p in parts[i + 1:] if p)
                return [get_nested_val(item, remaining) for item in current] if remaining else list(current)
            return None
        elif isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list):
            if part.isdigit():
                idx = int(part)
                current = current[idx] if 0 <= idx < len(current) else None
            else:
                return None
        elif hasattr(current, part):
            current = getattr(current, part)
        else:
            return None
    return current


def set_nested_val(d: Dict[str, Any], path: str, val: Any) -> None:
    """Sets a value in a dictionary at a dot or bracket-separated path, creating sub-dicts as needed."""
    normalized_path = path.replace("[", ".").replace("]", "")
    parts = [p for p in normalized_path.split(".") if p]
    current = d
    for part in parts[:-1]:
        if part not in current or not isinstance(current[part], dict):
            current[part] = {}
        current = current[part]
    current[parts[-1]] = val


def apply_projection_normalize(val: Any, method: Optional[str]) -> Any:
    """Applies normalization transforms during projection.

    Supported methods: lowercase, uppercase, title, E164, canonical.
    Unknown methods are silently ignored (value returned as-is).
    """
    if not method or val is None:
        return val
    if isinstance(val, str):
        cleaned = val.strip()
        if method == "uppercase":
            return cleaned.upper()
        if method == "lowercase":
            return cleaned.lower()
        if method == "title":
            return cleaned.title()
        if method == "E164":
            return normalize_phone(cleaned)
        if method == "canonical":
            return normalize_skill(cleaned)
    elif isinstance(val, list):
        return [apply_projection_normalize(item, method) for item in val]
    return val


def project_profile(profile: CandidateProfile, config: Dict[str, Any]) -> Dict[str, Any]:
    """Shapes a CandidateProfile into a target dictionary based on the runtime config rules."""
    projected: Dict[str, Any] = {}
    on_missing = config.get("on_missing", "null")
    fields = config.get("fields", [])

    for field_rule in fields:
        path = field_rule.get("path")
        from_field = field_rule.get("from")
        val_type = field_rule.get("type")
        normalize_method = field_rule.get("normalize")

        if not path or not from_field:
            continue

        raw_val = get_nested_val(profile, from_field)

        # A value is missing if it is None or an empty list/dictionary (depending on type)
        is_missing = raw_val is None
        if not is_missing and val_type == "array" and isinstance(raw_val, list) and not raw_val:
            is_missing = True

        if is_missing:
            if on_missing == "error":
                raise ValueError(
                    f"Candidate profile {profile.candidate_id} is missing field: '{from_field}'"
                )
            elif on_missing == "omit":
                continue
            else:  # 'null'
                set_nested_val(projected, path, None)
        else:
            normalized_val = apply_projection_normalize(raw_val, normalize_method)
            set_nested_val(projected, path, normalized_val)

    if config.get("include_confidence", False):
        projected["overall_confidence"] = profile.overall_confidence

    return projected


def validate_projected_json(projected: Dict[str, Any], config: Dict[str, Any]) -> None:
    """Validates the output JSON dictionary structure and types against config rules."""
    fields = config.get("fields", [])

    for field_rule in fields:
        path = field_rule.get("path")
        required = field_rule.get("required", False)
        expected_type = field_rule.get("type")

        if not path:
            continue

        # Extract projected value
        val = get_nested_val(projected, path)

        # Check required fields
        if required:
            # For lists/arrays, empty list is considered invalid/missing for required fields
            is_empty_array = expected_type == "array" and isinstance(val, list) and not val
            if val is None or is_empty_array:
                raise ValueError(f"Validation failed: Required field '{path}' is missing or empty.")

        if val is None:
            continue

        # Validate types
        if expected_type == "string" and not isinstance(val, str):
            raise TypeError(f"Validation failed: Field '{path}' must be a string, got {type(val).__name__}")
        elif expected_type == "array" and not isinstance(val, list):
            raise TypeError(f"Validation failed: Field '{path}' must be an array, got {type(val).__name__}")
        elif expected_type == "object" and not isinstance(val, dict):
            raise TypeError(f"Validation failed: Field '{path}' must be an object, got {type(val).__name__}")
        elif expected_type == "number" and not isinstance(val, (int, float)):
            raise TypeError(f"Validation failed: Field '{path}' must be a number, got {type(val).__name__}")
        elif expected_type == "integer" and not isinstance(val, int):
            raise TypeError(f"Validation failed: Field '{path}' must be an integer, got {type(val).__name__}")
        elif expected_type == "float" and not isinstance(val, float):
            raise TypeError(f"Validation failed: Field '{path}' must be a float, got {type(val).__name__}")
