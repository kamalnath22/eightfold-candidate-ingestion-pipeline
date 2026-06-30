import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Optional

from parser import parse_recruiter_csv, parse_resume_text
from normalize import normalize_raw_record
from merge import merge_records
from project import project_profile, validate_projected_json

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stderr,
)
logger = logging.getLogger("pipeline")


def load_config(config_path: Path) -> dict:
    """Loads and returns the JSON runtime configuration."""
    if not config_path.exists():
        logger.error(f"Configuration file not found: {config_path}")
        sys.exit(1)
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to parse configuration JSON: {e}")
        sys.exit(1)


def run_pipeline(
    csv_path: Optional[Path],
    resumes_dir: Optional[Path],
    config_path: Path,
    output_path: Path,
) -> None:
    """Runs the full ingestion pipeline from raw inputs to validated JSON output."""
    # 1. Load config
    logger.info(f"Loading runtime config from {config_path}")
    config = load_config(config_path)

    raw_records = []

    # 2. Parse CSV
    if csv_path:
        logger.info(f"Parsing CSV records from {csv_path}")
        csv_records = parse_recruiter_csv(csv_path)
        logger.info(f"Extracted {len(csv_records)} raw records from CSV")
        raw_records.extend(csv_records)
    else:
        logger.warning("No CSV source file provided")

    # 3. Parse Resumes
    if resumes_dir and resumes_dir.exists():
        logger.info(f"Parsing Resume files from directory {resumes_dir}")
        resume_count = 0
        for txt_file in resumes_dir.glob("*.txt"):
            record = parse_resume_text(txt_file)
            if record:
                raw_records.append(record)
                resume_count += 1
        logger.info(f"Extracted {resume_count} raw records from resumes")
    elif resumes_dir:
        logger.warning(f"Resumes directory not found: {resumes_dir}")
    else:
        logger.warning("No resumes directory provided")

    if not raw_records:
        logger.warning("No raw records extracted. Exiting pipeline.")
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump([], f)
        return

    # 4. Normalize
    logger.info("Normalizing raw records")
    normalized_records = []
    for record in raw_records:
        try:
            normalized_records.append(normalize_raw_record(record))
        except Exception as e:
            logger.warning(f"Failed to normalize record from {record.source}: {e}. Skipping record.")

    # 5. Merge (Entity Resolution + Conflict Resolution + Provenance + Confidence)
    logger.info(f"Merging {len(normalized_records)} normalized records")
    profiles = merge_records(normalized_records)
    logger.info(f"Resolved into {len(profiles)} unique candidate profiles")

    # 6. Project & 7. Validate
    output_profiles = []
    for profile in profiles:
        try:
            # Project profile using config
            projected = project_profile(profile, config)
            # Validate output JSON matching schema
            validate_projected_json(projected, config)
            output_profiles.append(projected)
        except Exception as e:
            logger.error(
                f"Candidate profile {profile.candidate_id} failed projection or validation: {e}. Skipping."
            )

    # 8. Write JSON Output
    logger.info(f"Writing {len(output_profiles)} structured profiles to {output_path}")
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output_profiles, f, indent=2)
        logger.info("Pipeline run completed successfully.")
    except Exception as e:
        logger.error(f"Failed to write output JSON to {output_path}: {e}")
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest, normalize, merge, and project candidate profile records."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        help="Path to the recruiter CSV file.",
        default=None,
    )
    parser.add_argument(
        "--resumes-dir",
        type=Path,
        help="Path to the directory containing text resumes.",
        default=None,
    )
    parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help="Path to the runtime configuration JSON file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Path where output JSON results will be written.",
    )

    args = parser.parse_args()
    run_pipeline(args.csv, args.resumes_dir, args.config, args.output)


if __name__ == "__main__":
    main()
