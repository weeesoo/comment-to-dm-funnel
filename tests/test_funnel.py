import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from src.campaigns import CampaignSet
from src.funnel import COOLDOWN, DUPLICATE, IGNORED, QUIET_HOURS, RATE_LIMITED, SENT, Comment, CommentFunnel
from src.store import Store
from src.transport import SendError


class FakeTransport:
    def __init__(self, fail: bool = False):
        self.sent = []
        self.fail = fail

    def send_private_reply(self, platform, comment_id, body):
        if self.fail:
            raise SendError("rate limited by Meta")
        self.sent.append((platform, comment_id, body))
        return "mid-1"


class FunnelTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.campaigns_path = self.root / "campaigns.json"
        self.campaigns_path.write_text("""{
          "campaigns": [
            {"name": "winter", "platform": "instagram", "keywords": ["سعر", "بكام"],
             "dm_template": "أهلاً {name} {link}", "link": "https://shop.test/offer",
             "cooldown_hours": 72, "max_dms_per_hour": 2, "quiet_hours": ["23:00", "08:00"]},
            {"name": "clinic", "platform": "both", "keywords": ["حجز"],
             "dm_template": "احجز {link}", "link": "https://clinic.test/book",
             "cooldown_hours": 1, "max_dms_per_hour": 100, "quiet_hours": null}
          ]
        }""", encoding="utf-8")
        self.store = Store(self.root / "funnel.db")
        self.transport = FakeTransport()
        self.now = datetime(2026, 12, 17, 12, 0)
        self.funnel = CommentFunnel(
            CampaignSet.load(self.campaigns_path), self.store, self.transport,
            public_base_url="https://links.test", clock=lambda: self.now,
        )

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def comment(self, cid="c1", uid="u1", text="بكام؟", platform="instagram", name="نور"):
        return Comment(platform=platform, comment_id=cid, user_id=uid, username=name, text=text)


class TestSending(FunnelTestCase):
    def test_matching_comment_gets_a_dm(self):
        outcome = self.funnel.on_comment(self.comment())
        self.assertEqual(outcome.status, SENT)
        self.assertEqual(outcome.campaign, "winter")
        self.assertEqual(len(self.transport.sent), 1)
        self.assertIn("https://links.test/r/", self.transport.sent[0][2])

    def test_link_is_tagged_and_stored(self):
        outcome = self.funnel.on_comment(self.comment())
        token = outcome.link.rsplit("/", 1)[-1]
        row = self.store.link(token)
        self.assertIsNotNone(row)
        self.assertIn("utm_campaign=winter", row["destination"])
        self.assertIn("utm_content=" + token, row["destination"])

    def test_non_matching_comment_is_ignored(self):
        outcome = self.funnel.on_comment(self.comment(text="تسلم ايديكم"))
        self.assertEqual(outcome.status, IGNORED)
        self.assertEqual(self.transport.sent, [])

    def test_platform_filter(self):
        outcome = self.funnel.on_comment(self.comment(platform="facebook"))
        self.assertEqual(outcome.status, IGNORED)

    def test_second_dm_within_cooldown_is_blocked(self):
        self.funnel.on_comment(self.comment(cid="c1", uid="u1"))
        outcome = self.funnel.on_comment(self.comment(cid="c2", uid="u1"))
        self.assertEqual(outcome.status, COOLDOWN)
        self.assertEqual(len(self.transport.sent), 1)

    def test_different_user_is_not_blocked(self):
        self.funnel.on_comment(self.comment(cid="c1", uid="u1"))
        outcome = self.funnel.on_comment(self.comment(cid="c2", uid="u2"))
        self.assertEqual(outcome.status, SENT)

    def test_after_cooldown_dm_is_allowed(self):
        self.funnel.on_comment(self.comment(cid="c1", uid="u1"))
        self.now = self.now + timedelta(hours=73)
        outcome = self.funnel.on_comment(self.comment(cid="c2", uid="u1"))
        self.assertEqual(outcome.status, SENT)

    def test_duplicate_webhook_is_ignored(self):
        self.funnel.on_comment(self.comment(cid="c1", uid="u1"))
        outcome = self.funnel.on_comment(self.comment(cid="c1", uid="u1"))
        self.assertEqual(outcome.status, DUPLICATE)
        self.assertEqual(len(self.transport.sent), 1)

    def test_quiet_hours_hold_the_dm(self):
        self.now = datetime(2026, 12, 17, 2, 0)
        outcome = self.funnel.on_comment(self.comment())
        self.assertEqual(outcome.status, QUIET_HOURS)
        self.assertEqual(self.transport.sent, [])

    def test_hourly_cap(self):
        self.funnel.on_comment(self.comment(cid="c1", uid="u1"))
        self.funnel.on_comment(self.comment(cid="c2", uid="u2"))
        outcome = self.funnel.on_comment(self.comment(cid="c3", uid="u3"))
        self.assertEqual(outcome.status, RATE_LIMITED)

    def test_cap_resets_after_an_hour(self):
        self.funnel.on_comment(self.comment(cid="c1", uid="u1"))
        self.funnel.on_comment(self.comment(cid="c2", uid="u2"))
        self.now = self.now + timedelta(hours=1, minutes=1)
        outcome = self.funnel.on_comment(self.comment(cid="c3", uid="u3"))
        self.assertEqual(outcome.status, SENT)

    def test_send_failure_is_recorded(self):
        self.transport.fail = True
        outcome = self.funnel.on_comment(self.comment())
        self.assertEqual(outcome.status, "failed")
        self.assertIn("rate limited", outcome.reason)
        self.assertEqual(self.store.report()[0]["dms_failed"], 1)


class TestTracking(FunnelTestCase):
    def test_click_returns_tagged_destination(self):
        outcome = self.funnel.on_comment(self.comment())
        token = outcome.link.rsplit("/", 1)[-1]
        destination = self.funnel.on_click(token, ip="1.2.3.4", user_agent="test")
        self.assertIsNotNone(destination)
        self.assertTrue(destination.startswith("https://shop.test/offer?"))
        self.assertEqual(self.store.report()[0]["clicks"], 1)

    def test_unknown_token(self):
        self.assertIsNone(self.funnel.on_click("nope"))
        self.assertFalse(self.funnel.on_conversion("nope"))

    def test_conversion_is_attributed(self):
        outcome = self.funnel.on_comment(self.comment())
        token = outcome.link.rsplit("/", 1)[-1]
        self.funnel.on_click(token)
        self.assertTrue(self.funnel.on_conversion(token, value=1450, note="order 1182"))
        report = self.funnel.report()
        self.assertEqual(report["totals"]["conversions"], 1)
        self.assertEqual(report["totals"]["revenue"], 1450)
        self.assertEqual(report["totals"]["conversion_rate"], 1.0)

    def test_report_counts_statuses(self):
        self.funnel.on_comment(self.comment(cid="c1"))
        self.funnel.on_comment(self.comment(cid="c2", text="جميل"))
        statuses = self.funnel.report()["statuses"]
        self.assertEqual(statuses.get("sent"), 1)
        self.assertEqual(statuses.get("ignored"), 1)


if __name__ == "__main__":
    unittest.main()
