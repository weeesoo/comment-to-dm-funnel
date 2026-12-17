import tempfile
import unittest
from datetime import datetime, time
from pathlib import Path

from src.campaigns import Campaign, CampaignSet


class TestCampaignSet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "campaigns.json"
        self.path.write_text("""{
          "campaigns": [
            {"name": "a", "platform": "instagram", "keywords": ["سعر"],
             "dm_template": "hi {name} {link}", "link": "https://x.test/a"},
            {"name": "b", "platform": "facebook", "keywords": ["تفاصيل"],
             "dm_template": "hi {name} {link}", "link": "https://x.test/b"}
          ]
        }""", encoding="utf-8")
        self.set = CampaignSet.load(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_matches_instagram_only_campaign(self):
        match = self.set.match("السعر كام؟", "instagram")
        self.assertEqual(match[0].name, "a")
        self.assertEqual(match[1], "سعر")

    def test_platform_filter_blocks_instagram_campaign_on_facebook(self):
        match = self.set.match("السعر كام؟", "facebook")
        self.assertIsNone(match)

    def test_facebook_campaign(self):
        match = self.set.match("عايز تفاصيل", "facebook")
        self.assertEqual(match[0].name, "b")

    def test_no_keyword(self):
        self.assertIsNone(self.set.match("جميل جداً", "instagram"))


class TestCampaignBehaviour(unittest.TestCase):
    def test_render_fills_name_and_link(self):
        campaign = Campaign(name="x", keywords=("سعر",), dm_template="أهلاً {name} {link}",
                            link="https://x.test")
        self.assertEqual(campaign.render("نور", "https://l.test/r/1"), "أهلاً نور https://l.test/r/1")

    def test_render_falls_back_for_empty_name(self):
        campaign = Campaign(name="x", keywords=("سعر",), dm_template="أهلاً {name}",
                            link="https://x.test")
        self.assertEqual(campaign.render("", "l"), "أهلاً صديقنا")

    def test_quiet_hours_inside_window(self):
        campaign = Campaign(name="x", keywords=(), dm_template="{link}", link="l",
                            quiet_hours=(time(23, 0), time(8, 0)))
        self.assertTrue(campaign.in_quiet_hours(datetime(2026, 12, 17, 2, 0)))
        self.assertTrue(campaign.in_quiet_hours(datetime(2026, 12, 17, 23, 30)))
        self.assertFalse(campaign.in_quiet_hours(datetime(2026, 12, 17, 12, 0)))

    def test_quiet_hours_daytime_window(self):
        campaign = Campaign(name="x", keywords=(), dm_template="{link}", link="l",
                            quiet_hours=(time(13, 0), time(15, 0)))
        self.assertTrue(campaign.in_quiet_hours(datetime(2026, 12, 17, 14, 0)))
        self.assertFalse(campaign.in_quiet_hours(datetime(2026, 12, 17, 16, 0)))


if __name__ == "__main__":
    unittest.main()
