# Candidate Ingestion Pipeline

A lightweight, deterministic candidate ingestion pipeline designed as a take-home assignment submission for an Eightfold AI backend internship. The pipeline ingests candidate data from structured (CSV) and unstructured (txt resumes) sources, performs entity resolution, merges details using prioritized conflict resolution, and projects the results using a dynamic runtime configuration.

Built using **Python 3.12** standard library only.

---

## 1. System Architecture & Flow

The pipeline executes as a clean sequence of Single Responsibility steps:

```
[Load Config]
     ↓
[Parse CSV]  ──(RawRecord list)──► [Parse Resumes]
                                         ↓
[Normalize]   ◄──(RawRecord list)────────┘
     ↓
[Merge (Entity Resolution + Conflict Resolution + Provenance)]
     ↓
[Project (Config-driven)]
     ↓
[Validate Output JSON]
     ↓
[JSON Output]
```

### Component Structure
- [models.py](file:///Users/kamalnathu/EIGHTFOLD/models.py): Defines `RawRecord` (intermediate container) and `CandidateProfile` (canonical data model) using `@dataclass`.
- [parser.py](file:///Users/kamalnathu/EIGHTFOLD/parser.py): Responsible *only* for extracting raw strings from CSV rows and Resume text. Does not normalize or validate.
- [normalize.py](file:///Users/kamalnathu/EIGHTFOLD/normalize.py): Deterministically cleans and standardizes emails, phones, names, skills, and dates.
- [merge.py](file:///Users/kamalnathu/EIGHTFOLD/merge.py): Evaluates candidate matching, groups records into candidate buckets, overrides values based on source trust, and aggregates field-level provenance/confidence.
- [project.py](file:///Users/kamalnathu/EIGHTFOLD/project.py): Dynamically shapes candidate data and validates the final JSON structure against config rules.
- [cli.py](file:///Users/kamalnathu/EIGHTFOLD/cli.py): CLI interface using `argparse` to run the pipeline.

---

## 2. Design Decisions & Rationale

### A. Why Parsing is Separated from Normalization
- **Decision**: Parsers ([parser.py](file:///Users/kamalnathu/EIGHTFOLD/parser.py)) strictly extract raw strings, while normalizers ([normalize.py](file:///Users/kamalnathu/EIGHTFOLD/normalize.py)) convert strings to standard representations.
- **Why**: Separating these steps maintains the Single Responsibility Principle. If parsing and normalization are coupled, changing a normalization rule (such as phone formatting or date representation) would require modifying every individual template parser. Keeping them independent makes the codebase much easier to extend with new raw inputs without breaking existing canonical formats.

### B. Why Deterministic Matching (No Fuzzy Matching)
- **Decision**: Entity resolution matches candidates strictly by matching emails, matching phone numbers, or exact name + company equality.
- **Why**: Fuzzy matching libraries (e.g. Levenshtein distance) introduce non-deterministic merging behavior and make it hard to explain why two profiles merged. In recruiting, false positive merges (e.g., merging "John Smith" at Google and "John Smith" at Microsoft) cause severe data contamination. Strict deterministic rules prevent false positives and make merging explainable and debuggable.

### C. Why Structured Data (CSV) has Priority Over Unstructured Resumes
- **Decision**: In conflict resolution, values from the recruiter CSV take priority over values parsed from resumes.
- **Why**: Recruiter CSV columns represent structured, direct input entered by agents into standard fields. Resumes are unstructured documents parsed using regular expressions and heuristics. Because structured collection has a cleaner provenance and is less error-prone, we treat it as the higher-fidelity source.

### D. Why Validation Happens After Projection
- **Decision**: The system transforms the canonical profile first, and validates the resulting projected JSON object rather than validating the canonical object itself.
- **Why**: The runtime configuration dictates the schema of the final JSON output. If we validated the internal canonical model, we would fail to catch errors in the actual API contract (e.g., if a field is required in the configuration, but `on_missing` was set to `omit` for that field, the output JSON would be missing the required key). Validating the target JSON guarantees compliance with the runtime configuration contract.

### E. Why Confidence Scoring is Intentionally Simple
- **Decision**: Field confidences reflect static source trust (CSV=0.9, Resume=0.6, overlap=1.0) and overall confidence is a simple average of these scores.
- **Why**: A production pipeline might use complex statistical weights. However, introducing statistical models or complex weighting functions adds substantial code footprint and unnecessary complexity for a backend pipeline task. A simple, deterministic average proves the data-quality feedback loop cleanly and is easy to explain during an interview.

### F. Nested Plain Structures over Dataclass Proliferation
- **Decision**: Sub-objects like `experience`, `education`, and `location` are stored as native Python lists and dictionaries inside `CandidateProfile`, rather than nested dataclasses.
- **Why**: Eliminates helper boilerplate code and keeps serialization simple. Using standard Python collections lets our projection layer query attributes using dotted paths (e.g. `emails[0]`, `location[city]`) cleanly using string replacements, instead of writing custom reflective object getters.

---

## 3. Ingestion Heuristics & Assumptions

### CSV Parser Heuristics
- Expects headers: `name`, `email`, `phone`, `current_company`, `title`.
- Skips malformed rows that lack both name and email, logging a warning to `stderr`.

### Resume Parser Heuristics
- **Name Extraction**: Assumed to be the first non-empty line of the file (if it's under 50 characters).
- **Phone Extraction**: Regex matching standard 10-digit formats (with optional country codes) to avoid false positive matching of 4-digit years.
- **Structured Fields (Experience/Education)**: Parsed by searching for markers (like `Company:`, `Start:`, `Institution:`, `Degree:`) under the respective section headers (`Experience`, `Education`, `Skills`).
- **Experience Summary**: A `Summary:` line appearing *inside* an Experience block is captured as `experience[].summary`, not as the profile headline.
- **Headline (multi-line)**: If the `Summary:` or `Headline:` section header has no inline value (bare `Summary:` on its own line), the immediately following non-empty line is captured as the candidate headline.
- **Missing sections**: Skipped gracefully without terminating the pipeline.
- **Section header detection**: Uses word-boundary matching (`\bexperience\b`) to prevent false positives from content lines like `"Experienced backend engineer..."` triggering section transitions.

---

## 4. Conflict, Confidence, and Provenance

### Conflict Resolution
- Structured source (CSV) has higher priority than Resume text.
- If CSV has a value, it is preferred.
- If CSV is missing the field, it falls back to the value from the resume.

### Confidence Scoring
- CSV source field trust = `0.9`
- Resume source field trust = `0.6`
- If both sources provide the same field value (exact or list overlap), the field confidence is promoted to `1.0`.
- `overall_confidence` is calculated as the simple average of the confidences of all populated fields in the profile.

### Provenance Tracking
- Stored inline during merging as a list of `{field, source, method}`.
- Tracks the specific source file and action type (e.g. `"csv_ingest"`, `"regex_heuristics"`, `"exact_match_merge"`).

---

## 5. How to Run & Verification

### Execution
Run the pipeline using the command line:

```bash
# Run with default configuration
python3 cli.py --csv sample_data/recruiter.csv --resumes-dir sample_data --config configs/default_config.json --output output/sample_output.json

# Run with custom configuration
python3 cli.py --csv sample_data/recruiter.csv --resumes-dir sample_data --config configs/custom_config.json --output output/sample_output_custom.json

# Run with assignment example configuration (demonstrates skills[].name, E164, provenance)
python3 cli.py --csv sample_data/recruiter.csv --resumes-dir sample_data --config configs/assignment_config.json --output output/sample_output_assignment.json
```

### Config: Supported Field Path Syntax

| Syntax | Example | Meaning |
|---|---|---|
| Simple attribute | `"full_name"` | Top-level profile field |
| Dot-nested | `"location.city"` | Key inside a nested dict |
| Indexed access | `"emails[0]"` | First element of a list |
| Array-map | `"skills[].name"` | Extract `name` from every element in `skills` |

### Config: Supported `normalize` Options

| Value | Effect |
|---|---|
| `lowercase` | Lowercases a string value |
| `uppercase` | Uppercases a string value |
| `title` | Title-cases a string value |
| `E164` | Reformats a phone string to E.164 via `normalize_phone` |
| `canonical` | Applies `normalize_skill` canonical mapping (e.g. `"aws"` → `"AWS"`) |

### Config: Optional Output Flags

| Key | Type | Default | Effect |
|---|---|---|---|
| `include_confidence` | bool | `false` | Appends `overall_confidence` to each output record |
| `on_missing` | string | `"null"` | `"null"` / `"omit"` / `"error"` — controls missing field behavior |

*Note: The candidate profile's `provenance` metadata can be projected in the output dynamically by adding it to the `fields` list (e.g. `{"path": "provenance", "from": "provenance", "type": "array"}`).*

### Running Tests
Execute the unit tests using `unittest`:

```bash
python3 -m unittest discover -s tests
```

---

## 6. Tradeoffs & Limitations
- **PDF/DOCX Parsing**: Descoped to avoid external dependencies. Production pipelines would implement pdfminer/pypdf at the text parser boundary.
- **No Fuzzy Name Matching**: Entity resolution matches name+company exactly. This prevents false positive mergers (e.g. merging "John Smith" at Google and "John Smith" at Meta) but might miss minor spelling variations.
- **Simple Confidence Averaging**: Overall confidence is a flat average of field-level confidence values. A weighted confidence calculation (e.g., placing higher weight on verified contact info) could be implemented in future iterations.
