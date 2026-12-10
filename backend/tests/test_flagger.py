import unittest

from flagger import classify_sponsorship


class TestSponsorship(unittest.TestCase):
    NEGATIVE = [
        "We are unable to offer visa sponsorship for this role.",
        "Unfortunately we cannot offer visa sponsorship.",
        "Visa sponsorship is not available.",
        "We do not provide visa sponsorship",
        "We don’t sponsor visas.",
        "You must have the right to work in the UK.",
        "Candidates must already hold a valid work permit.",
        "Nous ne proposons pas de parrainage de visa.",
        "Great perks. We offer relocation support. We can't sponsor visas, though.",
    ]
    POSITIVE = [
        "We offer visa sponsorship and a relocation package.",
        "Visa sponsorship available for the right candidate.",
        "We provide relocation support and visa sponsorship.",
    ]

    def test_negations_are_not_offers(self):
        for text in self.NEGATIVE:
            self.assertEqual(classify_sponsorship(text), "no_sponsorship", text)

    def test_offers(self):
        for text in self.POSITIVE:
            self.assertEqual(classify_sponsorship(text), "likely_sponsors", text)

    def test_not_about_visas(self):
        for text in (
            "Position may require an export license; you must be eligible to access export-controlled technology.",
            "Benefits: relocation support, gym, lunch.",
            "We help you relocate to Berlin.",
        ):
            self.assertEqual(classify_sponsorship(text), "silent", text)

    def test_silent(self):
        self.assertEqual(classify_sponsorship(""), "silent")
        self.assertEqual(classify_sponsorship("Python, remote, great team."), "silent")


if __name__ == "__main__":
    unittest.main()
