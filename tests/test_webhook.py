import json
import tempfile
import threading
import time
import unittest
import urllib.request
from datetime import datetime
from unittest import mock
from pathlib import Path

from src.campaigns import CampaignSet
from src.config import Settings
from src.funnel import CommentFunnel
from src.store import Store
from src.transport import ConsoleTransport
from src.webhook import make_server, parse_events


class TestParseEvents(unittest.TestCase):
    def test_instagram_comment(self):
        payload = {
            "object": "instagram",
            "entry": [{"id": "178", "time": 1765971600, "changes": [{
                "field": "comments",
                "value": {"id": "c1", "text": "بكام؟",
                          "from": {"id": "u1", "username": "nour"},
                          "media": {"id": "m1"}},
            }]}],
        }
        comments = parse_events(payload)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0].platform, "instagram")
        self.assertEqual(comments[0].username, "nour")
        self.assertEqual(comments[0].media_id, "m1")

    def test_facebook_comment(self):
        payload = {
            "object": "page",
            "entry": [{"id": "page1", "time": 1765971600, "changes": [{
                "field": "feed",
                "value": {"item": "comment", "verb": "add", "comment_id": "fb1",
                          "message": "كم السعر", "post_id": "p1",
                          "from": {"id": "u9", "name": "Ali"}},
            }]}],
        }
        comments = parse_events(payload)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0].platform, "facebook")
        self.assertEqual(comments[0].comment_id, "fb1")

    def test_non_comment_feed_items_are_skipped(self):
        payload = {"object": "page", "entry": [{"changes": [{
            "field": "feed", "value": {"item": "like", "verb": "add"},
        }]}]}
        self.assertEqual(parse_events(payload), [])

    def test_empty_payload(self):
        self.assertEqual(parse_events({}), [])


class TestServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        campaigns = root / "campaigns.json"
        campaigns.write_text(json.dumps({"campaigns": [{
            "name": "winter", "platform": "instagram", "keywords": ["سعر", "بكام"],
            "dm_template": "أهلاً {name} {link}", "link": "https://shop.test/offer",
            "quiet_hours": None,
        }]}), encoding="utf-8")

        self.settings = Settings(
            mock_mode=True, meta_verify_token="verify-me",
            public_base_url="http://127.0.0.1", db_path=root / "f.db", campaigns_path=campaigns,
        )
        quiet = mock.patch("src.webhook.build_transport", lambda settings: ConsoleTransport(echo=False))
        quiet.start()
        self.addCleanup(quiet.stop)
        self.server = make_server(self.settings, port=0)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_verification_challenge(self):
        with urllib.request.urlopen(
            self.url("/webhook?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=abc123")
        ) as response:
            self.assertEqual(response.read(), b"abc123")

    def test_bad_verify_token_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.url("/webhook?hub.mode=subscribe&hub.verify_token=wrong"))
        self.assertEqual(ctx.exception.code, 403)

    def test_comment_webhook_creates_link_and_redirect_works(self):
        payload = {"object": "instagram", "entry": [{"time": 1765971600, "changes": [{
            "field": "comments",
            "value": {"id": "c1", "text": "بكام؟", "from": {"id": "u1", "username": "nour"}},
        }]}]}
        request = urllib.request.Request(
            self.url("/webhook"), data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(request) as response:
            self.assertEqual(response.status, 200)

        # The webhook answers Meta first and processes afterwards, so give the
        # handler thread a moment to finish the send.
        store = Store(self.settings.db_path)
        rows = []
        for _ in range(40):
            rows = store._conn.execute("SELECT token FROM links").fetchall()
            if rows:
                break
            time.sleep(0.05)
        store.close()
        self.assertEqual(len(rows), 1)
        token = rows[0]["token"]

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        opener = urllib.request.build_opener(NoRedirect)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            opener.open(self.url(f"/r/{token}"))
        self.assertEqual(ctx.exception.code, 302)
        self.assertIn("utm_campaign=winter", ctx.exception.headers["Location"])

    def test_unknown_link_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.url("/r/nope"))
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
