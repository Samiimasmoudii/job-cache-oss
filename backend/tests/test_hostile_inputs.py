"""Hostile input to the functions that read untrusted text: job boards, imported
exports, pasted AI replies. Each must return its normal type or reject the input,
never raise or write half a result. Synthetic inputs only, no network, temp dirs only.
"""
from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import adapters  # noqa: E402
import companion  # noqa: E402
import flagger  # noqa: E402
import normalize  # noqa: E402
import queue_io  # noqa: E402
from adapters._payload import BadPayload  # noqa: E402

# Text a job board, an export or an AI reply can carry. A lone surrogate is legal
# JSON ("\ud800" decodes to it), so it reaches Python strings.
HOSTILE_TEXT = [
    "", " ", "A" * 200_000, "a\x00b", "\x00", "\ud800", "x\udfffy", "\ufeffAcme", "e\u0301cole",
    "Z\u0351\u0352\u0353" * 500, "🚀" * 1000, "👩‍👩‍👧‍👦", "<script>alert(1)</script>", "\r\n\r\n",
    "１２３", "İstanbul", "ß", "\u202eevil", "9" * 400, "2024-13-45", "0000-00-00T99:99:99Z",
    json.dumps({"a": [1] * 10}), "]]>", "%00", "../../etc/passwd",
]


class TestTextFunctionsNeverRaise(unittest.TestCase):
    def test_normalizers(self):
        for t in HOSTILE_TEXT:
            with self.subTest(t=t[:20]):
                self.assertIsInstance(normalize.slugify(t), str)
                self.assertIsInstance(normalize.strip_html(t), str)
                self.assertIsInstance(normalize.classify_city(t), str)
                self.assertIsInstance(normalize.classify_role_family(t), str)
                self.assertIsInstance(normalize.looks_like_application_url(t), bool)
                self.assertIsInstance(flagger.classify_sponsorship(t), str)
                link = normalize.extract_apply_link(t)
                self.assertTrue(link is None or isinstance(link, str))
                key = companion.posting_key(t)
                self.assertTrue(key is None or isinstance(key, tuple))

    def test_slugify_handles_lone_surrogates(self):
        """json.loads('"\\ud800"') is a real str; slugify hashed it with strict UTF-8 and raised."""
        s = normalize.slugify(json.loads('"\\ud800\\udc00\\ud800"'))
        self.assertRegex(s, r"^company-[0-9a-f]{10}$")
        self.assertNotEqual(normalize.slugify("\ud800"), normalize.slugify("\udfff"))

    def test_posted_at_accepts_anything_and_stores_utc_or_none(self):
        values = HOSTILE_TEXT + [None, 0, -1, 10**30, 1e308, float("nan"), float("inf"), True,
                                 [], {}, b"\xff\xfe", "1700000000", "1700000000000",
                                 "2024-02-30", "2024-01-01T00:00:00+14:00", "Mon, 01 Jan 2024 00:00:00 GMT"]
        for v in values:
            with self.subTest(v=repr(v)[:30]):
                out = normalize.normalize_posted_at(v)
                self.assertTrue(out is None or (isinstance(out, str) and out.endswith("+00:00")), out)

    def test_plus14_offset_converts_to_utc(self):
        self.assertEqual(normalize.normalize_posted_at("2024-01-01T00:00:00+14:00"),
                         "2023-12-31T10:00:00+00:00")


class TestPastedAiReply(unittest.TestCase):
    def test_hostile_replies_are_rejected_with_reasons_not_exceptions(self):
        for t in HOSTILE_TEXT + [None, 5, ["x"], {"cover letter": "x"}, b"x"]:
            with self.subTest(t=repr(t)[:20]):
                sections, problems = queue_io.parse_chat_result(t)
                self.assertIsNone(sections)
                self.assertTrue(problems and all(isinstance(p, str) for p in problems))

    def test_nul_and_bom_in_an_otherwise_valid_reply(self):
        reply = "\ufeff# Cover letter\n" + "Dear team,\x00 " * 40
        sections, problems = queue_io.parse_chat_result(reply)
        self.assertTrue(sections is None or isinstance(sections, dict))


class TestImportedMaterials(unittest.TestCase):
    """write_materials gets the "materials" map of an imported export file."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        patcher = mock.patch.object(queue_io, "APPLICATIONS_DIR", self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _written(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.tmp)
                      for d, _, fs in os.walk(self.tmp) for f in fs)

    def test_only_safe_paths_and_text_are_written(self):
        n = queue_io.write_materials({
            "acme/cover-letter.md": "ok",
            "../evil.md": "x", "acme/../../evil.md": "x", "/etc/passwd.md": "x",
            "C:\\evil/x.md": "x", "acme/x.exe": "x", "acme/sub/x.md": "x",
            "con/cover-letter.md": "device folder", "acme/CON.md": "device file",
            "acme/nul.md": "x", "aux/x.md": "x",
            "acme/bad-type.md": 5, "acme/none.md": None, "acme/list.md": ["x"],
            "acme/surrogate.md": "half \ud800 written",
            "acme/nul-byte.md": "a\x00b",
            "acme/emoji.md": "🚀 e\u0301",
            5: "x", None: "x",
        })
        self.assertEqual(self._written(), sorted([
            os.path.join("acme", "cover-letter.md"), os.path.join("acme", "nul-byte.md"),
            os.path.join("acme", "emoji.md")]))
        self.assertEqual(n, 3)
        with open(os.path.join(self.tmp, "acme", "emoji.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "🚀 e\u0301")

    def test_wrong_top_level_types(self):
        for bad in (None, {}, [], "x", 5):
            with self.subTest(bad=bad):
                if not bad:  # falsy values read as "no materials"
                    self.assertEqual(queue_io.write_materials(bad), 0)
                else:
                    with self.assertRaises((AttributeError, TypeError)):
                        queue_io.write_materials(bad)  # the import endpoint checks for a dict first

    def test_deeply_nested_and_duplicate_keys_in_the_export_json(self):
        deep = "[" * 100_000 + "]" * 100_000
        with self.assertRaises(RecursionError):
            json.loads(deep)  # stdlib refuses rather than overflowing the C stack
        dup = json.loads('{"acme/a.md": "first", "acme/a.md": "second"}')
        self.assertEqual(queue_io.write_materials(dup), 1)
        with open(os.path.join(self.tmp, "acme", "a.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "second")  # last one wins, one file

    def test_invalid_utf8_and_bom_in_an_export_file(self):
        with self.assertRaises(UnicodeDecodeError):
            b'{"acme/a.md": "\xff"}'.decode("utf-8")
        # A BOM from a Windows editor: json.loads rejects it unless stripped.
        with self.assertRaises(json.JSONDecodeError):
            json.loads("\ufeff{}")
        self.assertEqual(json.loads("\ufeff{}".lstrip("\ufeff")), {})


ADAPTERS = adapters.SUPPORTED  # a new board fails here until KEYS below names its list
COMPANY = {"name": "Acme", "slug": "acme", "ats_slug": "acme", "board": "acme"}


def _parse(name, payload):
    mod = importlib.import_module(f"adapters.{name}")
    if name == "workday":
        return mod.parse(COMPANY, "acme.example", payload)
    if name == "smartrecruiters":
        return mod.parse(COMPANY, payload, with_detail=False)
    return mod.parse(COMPANY, payload)


class TestAdapterPayloads(unittest.TestCase):
    """A board that changes its JSON shape must not take the harvest down: the harvester
    catches per company (harvester._fetch), so a parse that raises is contained."""

    def test_harvester_contains_an_adapter_crash(self):
        import harvester
        with mock.patch.object(harvester, "fetch_company", side_effect=AttributeError("shape")):
            jobs, err = harvester._fetch({"name": "Acme"})
        self.assertIsNone(jobs)
        self.assertIsInstance(err, AttributeError)

    def test_empty_payloads_give_no_jobs(self):
        for name in ADAPTERS:
            with self.subTest(adapter=name):
                self.assertEqual(_parse(name, _wrap(name, [])), [])
                if KEYS[name]:
                    self.assertEqual(_parse(name, {KEYS[name]: None}), [])  # "jobs": null

    def test_a_payload_we_cannot_read_raises_bad_payload_not_an_empty_list(self):
        """An empty list would read as "the board lists nothing" and close every
        posting of a single-company board; BadPayload is reported instead."""
        for name in ADAPTERS:
            wrong = [None, "x", 5, True, {}, {"unrelated": []}, {"jobs": [5]}]
            if KEYS[name]:
                wrong = [w for w in wrong if not (isinstance(w, dict) and KEYS[name] in w)]
                wrong += [[], [_good_item(name)], {KEYS[name]: 5}, {KEYS[name]: "x"},
                          {KEYS[name]: {"0": _good_item(name)}}]
            for payload in wrong:
                with self.subTest(adapter=name, payload=repr(payload)[:40]):
                    with self.assertRaises(BadPayload):
                        _parse(name, payload)

    def test_bad_items_are_skipped_and_good_ones_kept(self):
        for name in ADAPTERS:
            good = _good_item(name)
            want = _parse(name, _wrap(name, [good]))[0].ats_job_id
            bad = [None, 5, "x", [], [good], {}, {k: None for k in good},
                   {k: ("A" * 200_000 if isinstance(v, str) else v) for k, v in good.items()}]
            for key in good:
                for value in (None, 5, 1.5, True, ["x"], {"x": 1}, "\ud800", "A" * 200_000):
                    bad.append(dict(good, **{key: value}))
            with self.subTest(adapter=name):
                jobs = _parse(name, _wrap(name, bad + [good]))
                self.assertIn(want, [j.ats_job_id for j in jobs])
                for j in jobs:
                    for field in ("company", "ats_job_id", "title", "location_raw",
                                  "description", "apply_url"):
                        self.assertIsInstance(getattr(j, field), str, (field, j))
                        getattr(j, field).encode("utf-8")  # storable: no lone surrogates
                    self.assertNotIn(j.ats_job_id, ("", "None"))
                    self.assertTrue(j.id)

    def test_paging_boards_raise_on_a_page_without_their_postings_key(self):
        from adapters import smartrecruiters, workday
        cases = [(smartrecruiters, "get_json", {"ats_slug": "acme"}),
                 (workday, "post_json", {"ats_slug": "h|t|b"})]
        for mod, fn, co in cases:
            with self.subTest(adapter=mod.__name__):
                with mock.patch.object(mod, fn, return_value={"message": "gone"}):
                    with self.assertRaises(BadPayload):
                        mod.fetch(dict(COMPANY, **co))

    def test_harvest_reports_an_unreadable_board_and_closes_none_of_its_jobs(self):
        import db
        import harvester
        from models import Job
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        conn = db.connect(os.path.join(tmp, "t.db"))
        self.addCleanup(conn.close)
        db.init_db(conn)
        job = Job(company="Acme", ats_type="greenhouse", ats_job_id="1", title="Engineer")
        db.upsert_jobs(conn, [job])
        company = {"name": "Acme", "ats_type": "greenhouse", "ats_slug": "acme"}
        with mock.patch("adapters.greenhouse.get_json", return_value={"error": "maintenance"}), \
                mock.patch.object(harvester.prefs_mod, "load_structured",
                                  return_value=harvester.prefs_mod.DEFAULTS):
            summary = harvester.harvest(conn, [company], verbose=False)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertIn("jobs", summary["errors"][0])
        self.assertNotEqual(db.get_job(conn, job.id)["status"], "closed")

        # A readable board with one hostile posting: the rest are stored, none closed.
        good = _good_item("greenhouse")
        payload = {"jobs": [None, dict(good, title="a\ud800b", id=2), good]}
        with mock.patch("adapters.greenhouse.get_json", return_value=payload), \
                mock.patch.object(harvester.prefs_mod, "load_structured",
                                  return_value=harvester.prefs_mod.DEFAULTS):
            summary = harvester.harvest(conn, [company], verbose=False)
        self.assertEqual((summary["errors"], summary["fetched"]), ([], 2))

        # A posting the board still lists, but that we can't read, is not closed:
        # one odd field ("location": "London" instead of an object) closed it.
        odd = Job(company="Acme", ats_type="greenhouse", ats_job_id="7", title="Engineer")
        db.upsert_jobs(conn, [odd])
        payload = {"jobs": [dict(good, id=7, location="London"), good]}
        with mock.patch("adapters.greenhouse.get_json", return_value=payload), \
                mock.patch.object(harvester.prefs_mod, "load_structured",
                                  return_value=harvester.prefs_mod.DEFAULTS):
            harvester.harvest(conn, [company], verbose=False)
        self.assertNotEqual(db.get_job(conn, odd.id)["status"], "closed")


# Where each board keeps its list of postings (None: the payload is the list).
KEYS = {"arbeitnow": "data", "ashby": "jobs", "greenhouse": "jobs", "himalayas": "jobs",
        "jobicy": "jobs", "lever": None, "remoteok": None, "remotive": "jobs",
        "smartrecruiters": "content", "themuse": "results", "workable": "jobs",
        "workday": "jobPostings"}
_SYNTHETIC = {  # boards without a fixture file
    "smartrecruiters": {"id": "744", "name": "Engineer", "releasedDate": "2024-01-01",
                        "location": {"city": "London", "country": "gb", "remote": False}},
    "workday": {"title": "Engineer", "externalPath": "/job/London/Engineer_R1",
                "locationsText": "London", "bulletFields": ["R1"]},
}


def _wrap(name, items):
    return items if KEYS[name] is None else {KEYS[name]: items}


def _good_item(name):
    if name in _SYNTHETIC:
        return dict(_SYNTHETIC[name])
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", name + ".json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = data if KEYS[name] is None else data[KEYS[name]]
    return items[-1]  # remoteok: the first item is its legal notice


if __name__ == "__main__":
    unittest.main()
