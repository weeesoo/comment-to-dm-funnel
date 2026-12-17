import unittest

from src.arabic import matches_keyword, normalize


class TestNormalize(unittest.TestCase):
    def test_strips_emoji(self):
        self.assertEqual(normalize("بكام 🔥؟"), "بكام")

    def test_keeps_arabic_letters(self):
        self.assertEqual(normalize("السِّعْر"), "السعر")


class TestKeywordMatch(unittest.TestCase):
    def test_plain(self):
        self.assertTrue(matches_keyword(normalize("بكام العرض"), "بكام"))

    def test_definite_article(self):
        self.assertTrue(matches_keyword(normalize("السعر كام"), "سعر"))

    def test_possessive_suffix(self):
        self.assertTrue(matches_keyword(normalize("سعرها ايه"), "سعر"))

    def test_preposition_prefix(self):
        self.assertTrue(matches_keyword(normalize("بسعر كام"), "سعر"))

    def test_does_not_match_inside_a_word(self):
        self.assertFalse(matches_keyword(normalize("كامل الشكر"), "كام"))

    def test_english(self):
        self.assertTrue(matches_keyword(normalize("what is the price?"), "price"))

    def test_no_match(self):
        self.assertFalse(matches_keyword(normalize("تسلم ايديكم"), "سعر"))


if __name__ == "__main__":
    unittest.main()
