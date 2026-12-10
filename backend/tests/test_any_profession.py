"""job cache must work for any job seeker, not only software engineers."""
import unittest

import harvester
import prefs as prefs_mod
from models import Job
from ranker import score_job, skills_from_cv_text

TRANSLATOR_CV = """# Camille Martin
**Freelance translator FR/EN/ES**

## Skills
- **Languages:** French (native), English (C2), Spanish (C1)
- **CAT tools:** SDL Trados, memoQ, Smartcat
- **Specialisms:** legal translation, subtitling, localization

## Experience
### Translator — Lingo Agency — 2021-2026
- Translated contracts and marketing copy.
"""

PHOTOGRAPHER_CV = """# Sam Lee

Skills: Lightroom, Photoshop, Capture One, studio lighting, retouching, product photography

## Experience
- Shot catalogues for fashion brands.
"""


def _job(title, desc, location="Paris, France"):
    return Job(company="Acme", ats_type="greenhouse", ats_job_id=title, title=title,
               location_raw=location, description=desc, apply_url="https://example.com",
               posted_at=None, is_startup=False)


class TestCvSkills(unittest.TestCase):
    def test_translator_cv(self):
        skills = skills_from_cv_text(TRANSLATOR_CV)
        for s in ("french", "english", "sdl trados", "memoq", "subtitling", "localization"):
            self.assertIn(s, skills)

    def test_inline_skills_line(self):
        skills = skills_from_cv_text(PHOTOGRAPHER_CV)
        for s in ("lightroom", "capture one", "retouching"):
            self.assertIn(s, skills)


class TestRanking(unittest.TestCase):
    def test_translator_ranks_translation_jobs_first(self):
        skills = skills_from_cv_text(TRANSLATOR_CV)
        args = {"skills": skills, "families": ["writing"]}
        good, reasons = score_job("French to English Translator",
                                  "Legal translation in SDL Trados or memoQ, native French.", **args)
        bad, _ = score_job("Senior Backend Engineer", "Python, Kafka, Kubernetes.", **args)
        self.assertGreater(good, bad + 0.3)
        self.assertTrue(any("skills" in r for r in reasons))

    def test_targeted_title_counts(self):
        good, reasons = score_job("Wedding Photographer", "", skills=[], titles=["photographer"])
        plain, _ = score_job("Wedding Photographer", "", skills=[], families=["sales"])
        self.assertGreater(good, plain)
        self.assertTrue(any("title" in r.lower() for r in reasons))


class TestHarvestKeeps(unittest.TestCase):
    def test_non_tech_jobs_are_kept_for_people_who_want_them(self):
        prefs = dict(prefs_mod.DEFAULTS, role_families=["design"], locations=["north-america"])
        j = harvester.enrich(_job("Product Photographer", "Studio shoots.", "New York, NY"))
        self.assertEqual((j.role_family, j.city), ("design", "north-america"))
        self.assertTrue(harvester.keep(j, prefs))
        eng = harvester.enrich(_job("Software Engineer", "Python.", "New York, NY"))
        self.assertFalse(harvester.keep(eng, prefs))

    def test_default_keeps_everything(self):
        j = harvester.enrich(_job("Barista", "Coffee.", "Somewhere Unknown"))
        self.assertEqual((j.role_family, j.city), ("other", "other"))
        self.assertTrue(harvester.keep(j))


if __name__ == "__main__":
    unittest.main()
