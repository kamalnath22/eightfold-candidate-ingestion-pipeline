# Design Document: Candidate Data Ingestion Pipeline

## 1. System Overview & Data Flow
This pipeline ingests candidate profiles from structured CSV files and unstructured text resumes, merges duplicates using deterministic entity resolution, and transforms outputs using a dynamic runtime configuration.

```
[Input Sources] ──► [Parsers] ──► [Normalizers] ──► [Merger] ──► [Projector] ──► [Validator] ──► [JSON Output]
```

### Flow Execution
1. **Parser**: Extracts raw strings into `RawRecord` instances. Skips malformed rows.
2. **Normalize**: Cleans strings (E.164 phone numbers, lowercase emails, title-case names, canonical skills).
3. **Merge**: Deduplicates records using Union-Find. Performs field merging (CSV priority), tracking confidence and provenance.
4. **Project & Validate**: Shapes attributes via the JSON config and validates types and required fields on the final JSON output.

---

## 2. Key Architecture Decisions

### A. Dynamic Projection & Separation of Concerns
- Separating extraction, normalization, merging, projection, and validation ensures a modular pipeline.
- Validation is run *post-projection* on the target JSON structure. This ensures that missing required fields or type mismatches are caught on the actual outbound structure.

### B. Standard Library Only & Minimal Classes
- Implemented strictly with Python 3.12 standard library. Avoids third-party dependencies (`Pydantic`, etc.) to guarantee zero setup time.
- Uses simple dictionaries for nested data (e.g. `experience`, `education`) in the `CandidateProfile` dataclass, avoiding dataclass nesting bloat.

### C. Entity Resolution Strategy
- **Priority**: Email match $\rightarrow$ Phone match $\rightarrow$ (Name + Company match).
- **Matching Style**: Strict, deterministic matching. No fuzzy/Levenshtein matching to prevent false positives in high-scale merges.

### D. Conflict Resolution & Confidence Model
- **Priority**: CSV (0.9 trust) overrides Resume (0.6 trust) for scalar fields.
- **Match Promotion**: If both sources provide the same value, the confidence for that field becomes 1.0.
- **Overall Confidence**: Simple average of populated fields.

---

## 3. Heuristics & Rules
- **Name Extraction**: First non-empty line of resume (length < 50 characters).
- **Phone Extraction**: Exact 10-digit capture ignoring years.
- **Resume Section Boundary**: Identified using headers like `Experience`, `Education`, `Skills`.

---

## 4. Run & Test Instructions

### Running the Pipeline
```bash
python3 cli.py --csv sample_data/recruiter.csv --resumes-dir sample_data --config configs/default_config.json --output output/sample_output.json
```

### Running Tests
```bash
python3 -m unittest discover -s tests
```

---

## 5. Architectural Tradeoffs & Future Scope
- **Fuzzy Deduplication**: Traded fuzzy matching for deterministic matching to ensure zero false merges. Future iterations could add double-metaphone or Levenshtein matching at the entity resolution layer.
- **Text Extraction Bounds**: Resume parser utilizes explicit text prefixes (`Company:`, etc.) to keep parsing simple and explainable. A production parser would wrap external parser boundaries (like `pypdf`) or integrate an LLM extraction interface.
