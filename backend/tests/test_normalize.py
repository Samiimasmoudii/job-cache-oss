import unittest

from normalize import classify_city, classify_role_family, extract_apply_link, strip_html


class TestCity(unittest.TestCase):
    def test_cities(self):
        self.assertEqual(classify_city("Paris, France"), "paris")
        self.assertEqual(classify_city("Île-de-France"), "paris")
        self.assertEqual(classify_city("London, United Kingdom"), "london")
        self.assertEqual(classify_city("Brussels, Belgium"), "brussels")
        self.assertEqual(classify_city("Geneva, Switzerland"), "geneva")
        self.assertEqual(classify_city("Zurich"), "geneva")
        self.assertEqual(classify_city("Remote - Europe"), "remote-eu")
        self.assertEqual(classify_city("Remote"), "remote-eu")
        self.assertEqual(classify_city("New York, USA"), "north-america")
        self.assertEqual(classify_city("Bangalore, India"), "asia-pacific")
        self.assertEqual(classify_city("Atlantis"), "other")
        self.assertEqual(classify_city(""), "other")

    def test_broadened_eu_hubs(self):
        self.assertEqual(classify_city("Amsterdam, Netherlands"), "amsterdam")
        self.assertEqual(classify_city("Berlin, Germany"), "berlin")
        self.assertEqual(classify_city("Dublin, Ireland"), "dublin")
        self.assertEqual(classify_city("Barcelona, Spain"), "barcelona")
        self.assertEqual(classify_city("Lisbon, Portugal"), "lisbon")
        self.assertEqual(classify_city("Munich"), "munich")
        # country-level catch-alls for non-hub cities
        self.assertEqual(classify_city("Lyon, France"), "france")
        self.assertEqual(classify_city("Hamburg, Germany"), "germany")
        self.assertEqual(classify_city("Vienna, Austria"), "eu-other")

    def test_remote_variants(self):
        self.assertEqual(classify_city("Anywhere"), "remote-global")
        self.assertEqual(classify_city("Remote, Worldwide"), "remote-global")
        self.assertEqual(classify_city("Remote (EU)"), "remote-eu")
        self.assertEqual(classify_city("Remote - US only"), "north-america")
        self.assertEqual(classify_city("Remote (USA)"), "north-america")


class TestRoleFamily(unittest.TestCase):
    def test_families(self):
        self.assertEqual(classify_role_family("Software Engineer, Backend"), "swe")
        self.assertEqual(classify_role_family("Data Engineer"), "data_eng")
        self.assertEqual(classify_role_family("Machine Learning Engineer"), "ai_ml")
        self.assertEqual(classify_role_family("LLM / Agentic Systems Engineer"), "ai_agentic")
        self.assertEqual(classify_role_family("Office Manager"), "operations")
        self.assertEqual(classify_role_family("Account Executive"), "sales")
        self.assertEqual(classify_role_family("Senior Translator (FR-EN)"), "writing")
        self.assertEqual(classify_role_family("Wedding Photographer"), "design")
        self.assertEqual(classify_role_family("Content Marketing Manager"), "marketing")
        self.assertEqual(classify_role_family("Registered Nurse"), "healthcare")
        self.assertEqual(classify_role_family("Barista"), "other")
        self.assertEqual(classify_role_family("GTM Recruiter, EMEA"), "people_hr")
        self.assertEqual(classify_role_family("Senior Data & AI Consultant"), "consulting")
        self.assertEqual(classify_role_family("Technicien Infrastructures Réseaux (H/F)"), "it_security")
        self.assertEqual(classify_role_family("Facharzt Innere Medizin (Zürich)"), "healthcare")
        self.assertEqual(classify_role_family("Projektleitung Gebäudeschadstoffe (m/w/d)"), "product_project")
        self.assertEqual(classify_role_family("Director of Strategic Accounts"), "sales")


class TestStripHtml(unittest.TestCase):
    def test_strip(self):
        self.assertEqual(strip_html("<p>Hello&amp;<br/>world</p>"), "Hello& world")
        self.assertEqual(strip_html(""), "")
        self.assertEqual(strip_html(None), "")


class TestExtractApplyLink(unittest.TestCase):
    def test_prefers_a_link_that_mentions_apply(self):
        html_ = (
            '<p>Great role. <a href="https://company.com/about">About us</a></p>'
            '<p>Apply here: <a href="https://boards.greenhouse.io/co/jobs/123">link</a></p>'
        )
        self.assertEqual(extract_apply_link(html_), "https://boards.greenhouse.io/co/jobs/123")

    def test_falls_back_to_last_external_link(self):
        html_ = (
            '<a href="https://arbeitnow.com/jobs/x">this posting</a>'
            '<a href="https://company.com/careers/123">Careers page</a>'
        )
        self.assertEqual(extract_apply_link(html_, exclude_domain="arbeitnow.com"), "https://company.com/careers/123")

    def test_excludes_own_domain_and_social_links(self):
        html_ = (
            '<a href="https://arbeitnow.com/jobs/x">this posting</a>'
            '<a href="https://linkedin.com/company/co">LinkedIn</a>'
        )
        self.assertIsNone(extract_apply_link(html_, exclude_domain="arbeitnow.com"))

    def test_no_links_returns_none(self):
        self.assertIsNone(extract_apply_link("<p>No links here.</p>"))
        self.assertIsNone(extract_apply_link(""))
        self.assertIsNone(extract_apply_link(None))


if __name__ == "__main__":
    unittest.main()


class TestRoleFamilyMemo(unittest.TestCase):
    """classify_role_family is memoised; scores and fields must be exactly what
    the uncached function gives, across many fields and descriptions."""

    def test_cached_results_identical(self):
        import random
        from ranker import score_job
        rnd = random.Random(7)
        titles = ["Software Engineer", "ML Engineer", "Data Engineer", "AI Agent Developer", "Pflegefachkraft",
                  "Marketing Manager", "Accountant", "UX Designer", "Lehrer", "Recruiter", "Legal Counsel",
                  "Operations Coordinator", "Sales Executive", "Barista", "Data Analyst", "Übersetzer"]
        words = "python llm agents rag pytorch spark airflow kafka storage sql dbt figma seo visa team".split()
        jobs = [(rnd.choice(titles) + rnd.choice(["", " II", " (m/w/d)"]),
                 " ".join(rnd.choice(words) for _ in range(60))) for _ in range(300)]
        raw = classify_role_family.__wrapped__
        classify_role_family.cache_clear()
        for title, desc in jobs:
            self.assertEqual(classify_role_family(title, desc), raw(title, desc))
            first = score_job(title, desc, families=["ai_ml", "healthcare", "finance"])
            self.assertEqual(score_job(title, desc, families=["ai_ml", "healthcare", "finance"]), first)
        self.assertGreater(len({raw(t, d) for t, d in jobs}), 8)
