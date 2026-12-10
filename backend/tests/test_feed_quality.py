import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import db
import harvester
import prefs as prefs_mod
from models import Job
from normalize import classify_role_family, is_engineering_title
from ranker import score_job


class TestEngineeringTitles(unittest.TestCase):
    NOT_ENGINEERING = [
        "Commercial Account Executive - Benelux", "Enterprise Sales Engineer - France",
        "Applied Value Engineer - AI and Pre-Sales Consultant", "Founder's Associate",
        "AI Product Manager", "AI Trainer (Freelance)", "Head of Talent", "CEO",
        "Recruiting Coordinator", "Data Analyst", "Account Executive (Strategic)",
        "Growth Marketing Manager", "HR Business Partner", "Product Designer",
    ]
    ENGINEERING = {
        "Software Engineer": "swe", "Forward Deployed Engineer": "swe", "LLM Engineer": "ai_agentic",
        "Data Scientist": "ai_ml", "Finance Data Engineer": "data_eng", "Machine Learning Engineer": "ai_ml",
        "Backend Entwickler (m/w/d)": "swe", "Développeur Python IA": "swe", "Site Reliability Engineer (SRE)": "swe",
        "Research Scientist – Foundation Models": "ai_ml", "Marketing AI Engineer": "ai_ml",
    }

    def test_non_engineering_roles_never_get_a_tech_family(self):
        tech = {"ai_agentic", "ai_ml", "data_eng", "swe"}
        for title in self.NOT_ENGINEERING:
            self.assertFalse(is_engineering_title(title), title)
            # Even with an AI company's boilerplate in the description.
            fam = classify_role_family(title, "We build agentic GenAI with LLM agents and RAG.")
            self.assertNotIn(fam, tech, title)

    def test_engineering_roles_and_their_family(self):
        for title, fam in self.ENGINEERING.items():
            self.assertEqual(classify_role_family(title), fam, title)

    def test_keywords_match_whole_words_only(self):
        self.assertEqual(classify_role_family("Software Engineer", "Leverage our storage, promptly and on average."), "swe")

    def test_generic_title_needs_two_family_keywords_in_the_description(self):
        self.assertEqual(classify_role_family("Software Engineer", "We are an agentic company."), "swe")
        self.assertEqual(classify_role_family("Software Engineer", "Build LLM agents and RAG pipelines."), "ai_agentic")

    def test_sales_roles_score_low(self):
        desc = "Python, Kafka, Spark, LLM, RAG, Docker, Kubernetes, AWS, ETL pipelines."
        # For someone who picked data engineering, a sales title ranks far lower.
        sales, _ = score_job("Enterprise Account Executive", desc, families=["data_eng"])
        eng, _ = score_job("Data Engineer", desc, families=["data_eng"])
        self.assertGreater(eng, sales + 0.25)


def _job(jid, title, score, posted_days_ago=None, family="swe", seniority="mid", status="interested",
         last_seen_days_ago=0):
    now = datetime.now(timezone.utc)
    posted = (now - timedelta(days=posted_days_ago)).strftime("%Y-%m-%dT%H:%M:%S+00:00") \
        if posted_days_ago is not None else None
    last_seen = (now - timedelta(days=last_seen_days_ago)).isoformat()
    return (jid, "Acme", title, status, family, seniority, score, posted, last_seen)


class TestFeedFilter(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
        db.init_db(self.conn)
        rows = [
            _job("good", "Backend Engineer", 0.6, posted_days_ago=3),
            _job("low", "Backend Engineer", 0.1, posted_days_ago=3),
            _job("old", "Backend Engineer", 0.6, posted_days_ago=45),
            _job("sales", "Account Executive", 0.6, posted_days_ago=3, family=None),
            _job("ml", "ML Engineer", 0.6, posted_days_ago=3, family="ai_ml"),
            _job("undated_fresh", "Backend Engineer", 0.6, last_seen_days_ago=2),
            _job("undated_stale", "Backend Engineer", 0.6, last_seen_days_ago=50),
            _job("intern", "Software Engineer Intern", 0.6, posted_days_ago=3, seniority="intern"),
        ]
        self.conn.executemany(
            "INSERT INTO jobs (id, company, title, status, role_family, seniority, match_score, posted_at, last_seen) "
            "VALUES (?,?,?,?,?,?,?,?,?)", rows)
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def ids(self, level="suitable", **pref_overrides):
        prefs = {**prefs_mod.DEFAULTS, **pref_overrides}
        return {j["id"] for j in db.get_jobs(self.conn, level=level, feed=prefs_mod.feed_filters(prefs))}

    def test_defaults_hide_low_old_non_engineering_and_interns(self):
        self.assertEqual(self.ids(), {"good", "ml", "undated_fresh"})
        self.assertEqual(db.count_jobs(self.conn, level="suitable", feed=prefs_mod.feed_filters(prefs_mod.DEFAULTS)), 3)

    def test_preferences_loosen_or_tighten_it(self):
        self.assertEqual(self.ids(min_score=0, max_age_days=0),
                         {"good", "low", "old", "ml", "undated_fresh", "undated_stale"})
        self.assertEqual(self.ids(role_families=["ai_ml"]), {"ml"})
        self.assertIn("intern", self.ids(level="all"))  # "All levels" still shows interns

    def test_your_level_follows_the_experience_preference(self):
        self.conn.executemany(
            "INSERT INTO jobs (id, company, title, status, role_family, seniority, match_score, posted_at, last_seen, req_years) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            [_job("lead", "Lead Photographer", 0.6, posted_days_ago=3, family="design", seniority="senior_plus") + (8,)])
        self.conn.commit()
        self.assertNotIn("lead", self.ids(experience="1-3"))   # early career: as before
        self.assertIn("lead", self.ids(experience="8+"))       # senior people see senior roles
        self.assertIn("lead", self.ids())                      # no preference: every level but interns
        self.assertNotIn("intern", self.ids())
        self.assertIn("intern", self.ids(experience="0-1"))

    def test_prefs_are_validated(self):
        p = prefs_mod._normalize({"min_score": "250", "max_age_days": "-3"})
        self.assertEqual((p["min_score"], p["max_age_days"]), (100, 0))
        p = prefs_mod._normalize({"min_score": "nonsense"})
        self.assertEqual(p["min_score"], prefs_mod.DEFAULTS["min_score"])


class TestHarvestAgeLimit(unittest.TestCase):
    def _job(self, days_ago):
        posted = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        j = Job(company="Acme", ats_type="lever", ats_job_id=str(days_ago), title="Backend Engineer",
                location_raw="Paris", description="", apply_url="https://x", posted_at=posted, is_startup=False)
        j.city = "paris"; j.role_family = "swe"
        return j

    def test_old_postings_are_not_kept(self):
        prefs = {**prefs_mod.DEFAULTS, "max_age_days": 30}
        self.assertTrue(harvester.keep(self._job(5), prefs))
        self.assertFalse(harvester.keep(self._job(40), prefs))
        self.assertTrue(harvester.keep(self._job(40), {**prefs, "max_age_days": 0}))

    def test_non_engineering_roles_are_not_kept(self):
        j = self._job(1); j.role_family = None
        self.assertFalse(harvester.keep(j, prefs_mod.DEFAULTS))


class TestReclassifyMigration(unittest.TestCase):
    def test_existing_rows_are_reclassified_once(self):
        conn = db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
        conn.executescript(db._SCHEMA)
        db._migrate(conn)
        conn.execute("PRAGMA user_version = 1")  # the Arbeitnow repair already ran
        conn.executemany(
            "INSERT INTO jobs (id, company, title, description, role_family, seniority, match_score) VALUES (?,?,?,?,?,?,?)",
            [("ae", "Dust", "Account Executive", "Our agentic GenAI platform", "ai_agentic", "mid", 0.78),
             ("int", "Acme", "Software Engineer Intern", "", "swe", "junior", 0.7),
             ("eng", "Acme", "Data Engineer", "Spark and Kafka pipelines", "ai_agentic", "mid", 0.5)])
        conn.commit()
        db.init_db(conn)
        rows = {r["id"]: r for r in conn.execute("SELECT id, role_family, seniority, match_score FROM jobs")}
        self.assertEqual(rows["ae"]["role_family"], "sales")
        self.assertLess(rows["ae"]["match_score"], 0.78)
        self.assertEqual(rows["int"]["seniority"], "intern")
        self.assertEqual(rows["eng"]["role_family"], "data_eng")
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 6)
        conn.close()


if __name__ == "__main__":
    unittest.main()
