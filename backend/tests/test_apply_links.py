import os
import tempfile
import unittest
from unittest.mock import patch

import app as app_module
import db
from adapters import arbeitnow
from normalize import extract_apply_link, is_arbeitnow_url, looks_like_application_url

FOOTER = '<p>Find more English Speaking Jobs on <a href="https://www.arbeitnow.co.uk/english-speaking-jobs">Arbeitnow</a></p>'


class TestExtractApplyLink(unittest.TestCase):
    def test_arbeitnow_country_site_footer_never_wins(self):
        # The bug: only arbeitnow.com was excluded, so .co.uk/.ch/.nl/.fr
        # footer links became the "apply" link.
        for host in ("www.arbeitnow.co.uk", "www.arbeitnow.ch", "www.arbeitnow.nl", "www.arbeitnow.fr"):
            raw = f'<p>Great job.</p><a href="https://{host}/english-speaking-jobs">More jobs</a>'
            self.assertIsNone(extract_apply_link(raw), host)

    def test_apply_link_beats_footer(self):
        raw = ('<p>Apply <a href="https://jobs.lever.co/acme/123">here</a></p>' + FOOTER)
        self.assertEqual(extract_apply_link(raw), "https://jobs.lever.co/acme/123")

    def test_documents_and_legal_pages_are_never_chosen(self):
        raw = ('<a href="https://assets.ctfassets.net/x/Candidate_Data_Privacy_Notice.pdf">Privacy notice</a>'
               '<a href="https://doctolib.legal/B2C-Privacy-Policy-Career-DE">Privacy</a>'
               '<a href="https://www.e-verify.gov/about-e-verify">E-Verify</a>')
        self.assertIsNone(extract_apply_link(raw))

    def test_apply_text_on_a_pdf_still_does_not_win(self):
        raw = '<a href="https://example.com/how-to-apply.pdf">How to apply</a>'
        self.assertIsNone(extract_apply_link(raw))

    def test_unrelated_last_link_is_no_longer_a_fallback(self):
        raw = '<p>Listed via <a href="https://jobgether.com/how-jobgether-works">Jobgether</a></p>'
        self.assertIsNone(extract_apply_link(raw))

    def test_ats_or_careers_link_without_apply_text_is_accepted(self):
        raw = ('<a href="https://acme.com/">Acme</a>'
               '<a href="https://careers.acme.com/positions/42">See the role</a>')
        self.assertEqual(extract_apply_link(raw), "https://careers.acme.com/positions/42")
        raw = '<a href="https://join.com/companies/acme/16932052-engineer">Details</a>'
        self.assertEqual(extract_apply_link(raw), "https://join.com/companies/acme/16932052-engineer")

    def test_social_links_skipped(self):
        raw = '<a href="https://www.linkedin.com/jobs/view/1">LinkedIn job</a>'
        self.assertIsNone(extract_apply_link(raw))


class TestUrlChecks(unittest.TestCase):
    def test_is_arbeitnow_url_covers_two_part_tlds(self):
        for u in ("https://www.arbeitnow.com/x", "https://arbeitnow.fr/x", "https://www.arbeitnow.co.uk/x"):
            self.assertTrue(is_arbeitnow_url(u), u)
        for u in ("https://arbeitnowfake.com/x", "https://notarbeitnow.com/x", "https://jobs.lever.co/x", "", None):
            self.assertFalse(is_arbeitnow_url(u), u)

    def test_looks_like_application_url(self):
        yes = ["https://boards.greenhouse.io/acme/jobs/1", "https://acme.recruitee.com/o/engineer",
               "https://careers.vinted.com/jobs/123", "https://acme.com/karriere/stellenangebote/dev",
               "https://acme.com/apply?id=4"]
        no = ["https://acme.com/", "https://jobgether.com/how-jobgether-works",
              "https://acme.com/careers/privacy", "https://acme.com/jobs/handbook.pdf",
              "https://www.arbeitnow.co.uk/english-speaking-jobs", "mailto:jobs@acme.com"]
        for u in yes:
            self.assertTrue(looks_like_application_url(u), u)
        for u in no:
            self.assertFalse(looks_like_application_url(u), u)


class TestArbeitnowListingUrl(unittest.TestCase):
    def test_company_slug_matches_arbeitnow(self):
        cases = {
            "Deutsche Gesellschaft für Nachhaltiges Bauen - DGNB e.V.": "deutsche-gesellschaft-fur-nachhaltiges-bauen-dgnb-ev",
            "Better Collective A/S": "better-collective-as",
            "incident.io": "incidentio",
            "Deutscher Fußball-Bund": "deutscher-fussball-bund",
            "Social Heaven Studios UG (haftungsbeschränkt)": "social-heaven-studios-ug-haftungsbeschrankt",
            "11+": "11",
        }
        for name, slug in cases.items():
            self.assertEqual(arbeitnow.company_slug(name), slug, name)

    def test_listing_url(self):
        self.assertEqual(arbeitnow.listing_url("Agent F GmbH", "forward-deployed-engineer-berlin-1"),
                         "https://www.arbeitnow.com/jobs/companies/agent-f-gmbh/forward-deployed-engineer-berlin-1")
        self.assertEqual(arbeitnow.listing_url("Lendable", "python-engineer-london-2", "www.arbeitnow.co.uk"),
                         "https://www.arbeitnow.co.uk/jobs/companies/lendable/python-engineer-london-2")
        full = "https://www.arbeitnow.com/jobs/companies/acme/x-1"
        self.assertEqual(arbeitnow.listing_url("Acme", full), full)

    def test_parse_keeps_listing_page_when_only_footer_links(self):
        payload = {"data": [{"company_name": "Acme", "slug": "dev-1", "title": "Dev",
                             "url": "https://www.arbeitnow.com/jobs/companies/acme/dev-1",
                             "description": "<p>Join us.</p>" + FOOTER}]}
        job = arbeitnow.parse({"name": "arbeitnow"}, payload)[0]
        self.assertEqual(job.apply_url, "https://www.arbeitnow.com/jobs/companies/acme/dev-1")


class TestRepairMigration(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
        self.conn.executescript(db._SCHEMA)
        db._migrate(self.conn)
        rows = [
            ("a", "Lendable", "python-engineer-london-2", "https://www.arbeitnow.co.uk/english-speaking-jobs"),
            ("b", "Stratos", "fde-london-3", "https://www.arbeitnow.co.uk"),
            ("c", "Jobgether", "applied-ai-4", "https://jobgether.com/how-jobgether-works"),
            ("d", "Rivianvw.tech", "swe-berlin-5", "https://assets.ctfassets.net/x/Privacy_Notice.pdf"),
            ("e", "Agent F GmbH", "fde-6", "https://join.com/companies/agent-fcom/16932052-forward-deployed-engineer"),
            ("f", "Acme", "dev-7", "https://www.arbeitnow.com/jobs/companies/acme/dev-7"),
            ("g", "Acme", "dev-8", "https://www.arbeitnow.fr/jobs/companies/acme/dev-8/apply"),
        ]
        self.conn.executemany(
            "INSERT INTO jobs (id, company, ats_type, ats_job_id, title, apply_url) VALUES (?,?,'arbeitnow',?,'t',?)", rows)
        self.conn.execute("INSERT INTO jobs (id, company, ats_type, ats_job_id, title, apply_url) "
                          "VALUES ('h','Other','greenhouse','9','t','https://acme.com/')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def _urls(self):
        return dict(self.conn.execute("SELECT id, apply_url FROM jobs").fetchall())

    def test_bad_links_point_back_at_the_job_page_and_good_ones_stay(self):
        db.init_db(self.conn)
        u = self._urls()
        self.assertEqual(u["a"], "https://www.arbeitnow.co.uk/jobs/companies/lendable/python-engineer-london-2")
        self.assertEqual(u["b"], "https://www.arbeitnow.co.uk/jobs/companies/stratos/fde-london-3")
        self.assertEqual(u["c"], "https://www.arbeitnow.com/jobs/companies/jobgether/applied-ai-4")
        self.assertEqual(u["d"], "https://www.arbeitnow.com/jobs/companies/rivianvwtech/swe-berlin-5")
        self.assertEqual(u["e"], "https://join.com/companies/agent-fcom/16932052-forward-deployed-engineer")
        self.assertEqual(u["f"], "https://www.arbeitnow.com/jobs/companies/acme/dev-7")
        self.assertEqual(u["g"], "https://www.arbeitnow.fr/jobs/companies/acme/dev-8/apply")
        self.assertEqual(u["h"], "https://acme.com/")  # other sources untouched

    def test_runs_once(self):
        db.init_db(self.conn)
        self.assertEqual(self.conn.execute("PRAGMA user_version").fetchone()[0], 6)  # all migrations ran
        # A later change (e.g. a resolved redirect) must not be reverted on the next start.
        self.conn.execute("UPDATE jobs SET apply_url='https://acme.com/some-page' WHERE id='a'")
        self.conn.commit()
        db.init_db(self.conn)
        self.assertEqual(self._urls()["a"], "https://acme.com/some-page")


class TestResolverOnTwoPartTld(unittest.TestCase):
    def test_co_uk_job_page_is_resolved(self):
        conn = db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
        db.init_db(conn)
        conn.execute("INSERT INTO jobs (id, company, ats_type, ats_job_id, title, apply_url) VALUES "
                     "('x','Stratos','arbeitnow','fde-1','FDE','https://www.arbeitnow.co.uk/jobs/companies/stratos/fde-1')")
        conn.commit()
        row = db.get_job(conn, "x")
        with patch("http_util.resolve_redirect",
                   return_value=(302, "https://jobs.ashbyhq.com/stratos/abc/application")) as m:
            app_module._resolve_arbeitnow_apply_url(conn, row)
        m.assert_called_once_with("https://www.arbeitnow.co.uk/jobs/companies/stratos/fde-1/apply")
        self.assertEqual(db.get_job(conn, "x")["apply_url"], "https://jobs.ashbyhq.com/stratos/abc/application")
        conn.close()


if __name__ == "__main__":
    unittest.main()
