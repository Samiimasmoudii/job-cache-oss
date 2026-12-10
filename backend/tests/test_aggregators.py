import json
import os
import unittest

from adapters import arbeitnow, himalayas, jobicy, remoteok, remotive, themuse
import harvester

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


class TestRemotive(unittest.TestCase):
    def test_parse(self):
        jobs = remotive.parse({"name": "Remotive"}, load("remotive.json"))
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j.company, "Acme Remote")          # employer, not source
        self.assertEqual(j.ats_type, "remotive")
        self.assertEqual(j.title, "Backend Engineer")
        self.assertNotIn("<p>", j.description)
        harvester.enrich(j)
        self.assertEqual(j.city, "remote-eu")               # "Europe" -> remote-eu
        self.assertEqual(j.role_family, "swe")
        self.assertTrue(harvester.keep(j))


class TestArbeitnow(unittest.TestCase):
    def test_parse(self):
        jobs = arbeitnow.parse({"name": "Arbeitnow"}, load("arbeitnow.json"))
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j.company, "Berlin Co")
        self.assertIn("Berlin", j.location_raw)
        self.assertIn("Remote", j.location_raw)             # remote flag appended
        self.assertEqual(j.apply_url, "https://arbeitnow.com/jobs/x")  # no link in body -> listing page
        harvester.enrich(j)
        self.assertEqual(j.city, "berlin")                  # specific city wins over remote
        self.assertEqual(j.role_family, "data_eng")
        self.assertTrue(harvester.keep(j))

    def test_prefers_the_real_apply_link_from_the_posting(self):
        payload = {"data": [{
            "slug": "data-engineer-berlin-co", "company_name": "Berlin Co", "title": "Data Engineer",
            "description": "<p>Build ETL pipelines.</p><p>Apply here: "
                            '<a href="https://boards.greenhouse.io/berlinco/jobs/1">link</a></p>',
            "remote": True, "url": "https://arbeitnow.com/jobs/x", "location": "Berlin",
            "created_at": 1756000000,
        }]}
        jobs = arbeitnow.parse({"name": "Arbeitnow"}, payload)
        self.assertEqual(jobs[0].apply_url, "https://boards.greenhouse.io/berlinco/jobs/1")
        self.assertNotIn("<a", jobs[0].description)  # still stripped for display


class TestJobicy(unittest.TestCase):
    def test_parse(self):
        jobs = jobicy.parse({"name": "Jobicy"}, load("jobicy.json"))
        j = jobs[0]
        self.assertEqual(j.company, "Jobicy Co")
        harvester.enrich(j)
        self.assertEqual(j.city, "remote-eu")
        self.assertIn(j.role_family, ("ai_ml", "ai_agentic"))
        self.assertTrue(harvester.keep(j))


class TestHimalayas(unittest.TestCase):
    def test_parse(self):
        jobs = himalayas.parse({"name": "Himalayas"}, load("himalayas.json"))
        j = jobs[0]
        self.assertEqual(j.company, "Hima Co")
        self.assertEqual(j.apply_url, "https://himalayas.app/jobs/x")
        harvester.enrich(j)
        self.assertEqual(j.city, "remote-eu")
        self.assertEqual(j.role_family, "swe")


class TestRemoteOK(unittest.TestCase):
    def test_parse_skips_legal_notice(self):
        jobs = remoteok.parse({"name": "RemoteOK"}, load("remoteok.json"))
        self.assertEqual(len(jobs), 1)                      # legal notice row skipped
        j = jobs[0]
        self.assertEqual(j.company, "RO Co")
        self.assertEqual(j.title, "Backend Developer")
        harvester.enrich(j)
        self.assertEqual(j.city, "remote-global")           # "Worldwide" -> remote-global
        self.assertTrue(harvester.keep(j))


class TestTheMuse(unittest.TestCase):
    def test_parse(self):
        jobs = themuse.parse({"name": "The Muse"}, load("themuse.json"))
        j = jobs[0]
        self.assertEqual(j.company, "Muse Co")
        self.assertEqual(j.apply_url, "https://themuse.com/jobs/x")
        harvester.enrich(j)
        self.assertEqual(j.city, "london")
        self.assertEqual(j.role_family, "swe")
        self.assertTrue(harvester.keep(j))


if __name__ == "__main__":
    unittest.main()


class TestPartialPages(unittest.TestCase):
    def test_arbeitnow_keeps_pages_it_already_has(self):
        from unittest.mock import patch
        from adapters import arbeitnow
        page1 = {"data": [{"slug": "a-1", "title": "Translator", "company_name": "Acme",
                           "location": "Berlin", "description": "x", "url": "https://www.arbeitnow.com/jobs/a-1"}]}
        with patch.object(arbeitnow, "get_json", side_effect=[page1, ConnectionResetError("drop")]):
            jobs = arbeitnow.fetch({"name": "Arbeitnow", "pages": 3})
        self.assertEqual(len(jobs), 1)

    def test_first_page_failure_is_still_an_error(self):
        from unittest.mock import patch
        from adapters import arbeitnow
        with patch.object(arbeitnow, "get_json", side_effect=ConnectionResetError("drop")):
            with self.assertRaises(ConnectionResetError):
                arbeitnow.fetch({"name": "Arbeitnow", "pages": 3})
