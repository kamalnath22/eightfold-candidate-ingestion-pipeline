import unittest
from pathlib import Path
import tempfile
import shutil

from models import RawRecord, CandidateProfile
from parser import parse_recruiter_csv, parse_resume_text
from normalize import (
    normalize_email,
    normalize_phone,
    normalize_name,
    normalize_skill,
    normalize_date,
    normalize_raw_record,
)
from merge import (
    records_match,
    group_records_into_buckets,
    merge_bucket_to_profile,
    merge_records,
)
from project import project_profile, validate_projected_json


class TestNormalizer(unittest.TestCase):
    def test_email_normalization(self):
        self.assertEqual(normalize_email(" ALICE@example.com  "), "alice@example.com")
        self.assertEqual(normalize_email(""), "")

    def test_phone_normalization(self):
        # E.164 conversion
        self.assertEqual(normalize_phone("555-019-9901"), "+15550199901")
        self.assertEqual(normalize_phone("+1 555-019-9901"), "+15550199901")
        self.assertEqual(normalize_phone("15550199901"), "+15550199901")
        self.assertEqual(normalize_phone(""), "")

    def test_name_normalization(self):
        self.assertEqual(normalize_name("  alice   smith  "), "Alice Smith")
        self.assertEqual(normalize_name("john doe-smith"), "John Doe-Smith")

    def test_skill_normalization(self):
        self.assertEqual(normalize_skill("aws"), "AWS")
        self.assertEqual(normalize_skill("sql"), "SQL")
        self.assertEqual(normalize_skill("python"), "Python")
        self.assertEqual(normalize_skill("git"), "Git")

    def test_date_normalization(self):
        self.assertEqual(normalize_date("June 2021"), "2021-06")
        self.assertEqual(normalize_date("06/2021"), "2021-06")
        self.assertEqual(normalize_date("2021-06"), "2021-06")
        self.assertEqual(normalize_date("2021"), "2021")
        self.assertEqual(normalize_date("Present"), "Present")


class TestParser(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_parse_csv_malformed_headers(self):
        csv_file = self.test_dir / "bad.csv"
        csv_file.write_text("wrong_col,email\nAlice,alice@example.com", encoding="utf-8")
        records = parse_recruiter_csv(csv_file)
        self.assertEqual(len(records), 0)

    def test_parse_csv_skipped_rows(self):
        csv_file = self.test_dir / "skipped.csv"
        csv_file.write_text(
            "name,email,phone,current_company,title\n"
            ",,,,",  # Empty row
            encoding="utf-8",
        )
        records = parse_recruiter_csv(csv_file)
        self.assertEqual(len(records), 0)

    def test_parse_empty_resume(self):
        resume_file = self.test_dir / "empty.txt"
        resume_file.write_text("   \n  \n", encoding="utf-8")
        record = parse_resume_text(resume_file)
        self.assertIsNotNone(record)
        self.assertEqual(record.full_name, None)
        self.assertEqual(len(record.emails), 0)


class TestMerger(unittest.TestCase):
    def test_records_match_email(self):
        rec1 = RawRecord(source="s1", source_type="csv", emails=["alice@example.com"])
        rec2 = RawRecord(source="s2", source_type="resume", emails=["ALICE@example.com"])
        self.assertTrue(records_match(rec1, rec2))

    def test_records_match_phone(self):
        rec1 = RawRecord(source="s1", source_type="csv", phones=["+15550199901"])
        rec2 = RawRecord(source="s2", source_type="resume", phones=["+15550199901"])
        self.assertTrue(records_match(rec1, rec2))

    def test_records_match_name_company(self):
        rec1 = RawRecord(
            source="s1",
            source_type="csv",
            full_name="Alice Smith",
            current_company="Google",
        )
        rec2 = RawRecord(
            source="s2",
            source_type="resume",
            full_name="alice smith",
            current_company="google",
        )
        self.assertTrue(records_match(rec1, rec2))

    def test_transitive_duplicate_resolution(self):
        # A matches B on email, B matches C on phone
        rec1 = RawRecord(
            source="s1",
            source_type="csv",
            emails=["alice@example.com"],
            phones=["+111111"],
        )
        rec2 = RawRecord(
            source="s2",
            source_type="resume",
            emails=["alice@example.com"],
            phones=["+222222"],
        )
        rec3 = RawRecord(
            source="s3",
            source_type="resume",
            emails=["bob@example.com"],
            phones=["+222222"],
        )

        buckets = group_records_into_buckets([rec1, rec2, rec3])
        self.assertEqual(len(buckets), 1)
        self.assertEqual(len(buckets[0]), 3)

    def test_conflict_resolution_and_confidence(self):
        csv_rec = normalize_raw_record(
            RawRecord(
                source="recruiter.csv",
                source_type="csv",
                full_name="Alice Smith",
                current_company="Google",
                title="Software Engineer",
                emails=["alice@example.com"],
            )
        )
        resume_rec = normalize_raw_record(
            RawRecord(
                source="resume.txt",
                source_type="resume",
                full_name="Alice Smith",
                current_company="Google",
                title="SWE II",
                emails=["alice@example.com"],
            )
        )

        profile = merge_bucket_to_profile([csv_rec, resume_rec])
        # CSV preferred for name
        self.assertEqual(profile.full_name, "Alice Smith")
        # Let's check provenance
        provenance_fields = [p["field"] for p in profile.provenance]
        self.assertIn("full_name", provenance_fields)


class TestProjector(unittest.TestCase):
    def setUp(self):
        self.profile = CandidateProfile(
            candidate_id="123",
            full_name="Alice Smith",
            emails=["alice@example.com"],
            overall_confidence=0.9,
        )

    def test_project_on_missing_null(self):
        config = {
            "fields": [
                {"path": "id", "from": "candidate_id", "type": "string", "required": True},
                {"path": "missing_field", "from": "headline", "type": "string", "required": False},
            ],
            "on_missing": "null",
        }
        res = project_profile(self.profile, config)
        self.assertIn("missing_field", res)
        self.assertIsNone(res["missing_field"])

    def test_project_on_missing_omit(self):
        config = {
            "fields": [
                {"path": "id", "from": "candidate_id", "type": "string", "required": True},
                {"path": "missing_field", "from": "headline", "type": "string", "required": False},
            ],
            "on_missing": "omit",
        }
        res = project_profile(self.profile, config)
        self.assertNotIn("missing_field", res)

    def test_project_on_missing_error(self):
        config = {
            "fields": [
                {"path": "id", "from": "candidate_id", "type": "string", "required": True},
                {"path": "missing_field", "from": "headline", "type": "string", "required": False},
            ],
            "on_missing": "error",
        }
        with self.assertRaises(ValueError):
            project_profile(self.profile, config)

    def test_validation_missing_required(self):
        config = {
            "fields": [
                {"path": "name", "from": "full_name", "type": "string", "required": True},
                {"path": "missing_req", "from": "headline", "type": "string", "required": True},
            ],
            "on_missing": "null",
        }
        # In null mode, missing_req will be projected as None. Then validate will fail.
        projected = project_profile(self.profile, config)
        with self.assertRaises(ValueError):
            validate_projected_json(projected, config)

    def test_bracket_indexing(self):
        config = {
            "fields": [
                {"path": "email_idx", "from": "emails[0]", "type": "string", "required": True},
                {"path": "city_bracket", "from": "location[city]", "type": "string", "required": False},
            ],
            "on_missing": "null",
        }
        self.profile.location = {"city": "San Francisco", "region": "CA", "country": "USA"}
        projected = project_profile(self.profile, config)
        self.assertEqual(projected["email_idx"], "alice@example.com")
        self.assertEqual(projected["city_bracket"], "San Francisco")


class TestCorrectionPass(unittest.TestCase):
    """Tests for bugs fixed in the correction pass (Fix 1–4)."""

    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    # --- Fix 1+3: Experience summary parsed correctly ---

    def test_experience_summary_parsed(self):
        """Summary: inside an Experience block must be captured as experience.summary,
        not as the candidate headline."""
        resume = self.test_dir / "r.txt"
        resume.write_text(
            "Jane Doe\njane@example.com\n\n"
            "Experience:\n"
            "Company: Acme Corp\n"
            "Title: Engineer\n"
            "Start: 2022-01\n"
            "End: Present\n"
            "Summary: Built distributed systems at scale.\n",
            encoding="utf-8",
        )
        record = parse_resume_text(resume)
        self.assertEqual(len(record.experience), 1)
        self.assertEqual(
            record.experience[0].get("summary"),
            "Built distributed systems at scale.",
        )
        # Headline must NOT be set to the experience summary
        self.assertNotEqual(
            record.headline, "Built distributed systems at scale."
        )

    # --- Fix 2: Multi-line headline captured ---

    def test_multiline_headline_captured(self):
        """When Summary: header has no inline value, the following line is the headline."""
        resume = self.test_dir / "r.txt"
        resume.write_text(
            "Jane Doe\njane@example.com\n\n"
            "Summary:\n"
            "Experienced backend engineer specializing in scalable systems.\n",
            encoding="utf-8",
        )
        record = parse_resume_text(resume)
        self.assertEqual(
            record.headline,
            "Experienced backend engineer specializing in scalable systems.",
        )

    def test_inline_headline_still_works(self):
        """Inline Summary: value (on the same line) is still captured as headline."""
        resume = self.test_dir / "r.txt"
        resume.write_text(
            "Jane Doe\njane@example.com\n\n"
            "Summary: Expert in cloud infrastructure.\n",
            encoding="utf-8",
        )
        record = parse_resume_text(resume)
        self.assertEqual(record.headline, "Expert in cloud infrastructure.")

    # --- Fix 3 (P1): skills[].name array-map in get_nested_val ---

    def test_array_map_skills_name(self):
        """get_nested_val must support skills[].name syntax, mapping over the list."""
        from project import get_nested_val

        profile = CandidateProfile(
            candidate_id="x",
            skills=[
                {"name": "Python", "confidence": 0.6, "sources": []},
                {"name": "SQL",    "confidence": 0.6, "sources": []},
            ],
        )
        result = get_nested_val(profile, "skills[].name")
        self.assertEqual(result, ["Python", "SQL"])

    def test_existing_indexed_access_unchanged(self):
        """emails[0] and location[city] must continue to work after array-map change."""
        from project import get_nested_val

        profile = CandidateProfile(
            candidate_id="x",
            emails=["alice@example.com"],
            location={"city": "San Francisco", "region": "CA", "country": "USA"},
        )
        self.assertEqual(get_nested_val(profile, "emails[0]"), "alice@example.com")
        self.assertEqual(get_nested_val(profile, "location[city]"), "San Francisco")

    # --- Fix 4 (P1): E164 / canonical projection normalization ---

    def test_normalize_E164_in_projection(self):
        """normalize: E164 must reformat a raw phone string via normalize_phone."""
        profile = CandidateProfile(
            candidate_id="x",
            phones=["555-019-9901"],
        )
        config = {
            "fields": [
                {"path": "phone", "from": "phones[0]", "type": "string",
                 "required": False, "normalize": "E164"},
            ],
            "on_missing": "omit",
        }
        result = project_profile(profile, config)
        self.assertEqual(result["phone"], "+15550199901")

    def test_normalize_canonical_in_projection(self):
        """normalize: canonical on an array of skill strings must apply normalize_skill."""
        from project import get_nested_val
        profile = CandidateProfile(
            candidate_id="x",
            skills=[
                {"name": "aws",  "confidence": 0.6, "sources": []},
                {"name": "javascript", "confidence": 0.6, "sources": []},
            ],
        )
        config = {
            "fields": [
                {"path": "skills", "from": "skills[].name", "type": "array",
                 "required": False, "normalize": "canonical"},
            ],
            "on_missing": "omit",
        }
        result = project_profile(profile, config)
        # normalize_skill("aws") → "AWS", normalize_skill("javascript") → "JavaScript"
        self.assertEqual(result["skills"], ["AWS", "JavaScript"])


if __name__ == "__main__":
    unittest.main()
