"""Webhook for Meta comment events plus the short-link redirect.

Endpoints
---------
GET  /webhook          Meta verification (hub.challenge)
POST /webhook          comment events from Instagram and Facebook
GET  /r/<token>        records the click, then 302 to the tagged destination
GET  /health           liveness for a load balancer
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .campaigns import CampaignSet
from .config import Settings
from .funnel import Comment, CommentFunnel
from .store import Store
from .transport import build_transport

log = logging.getLogger("comment-to-dm")


def parse_events(payload: dict) -> list[Comment]:
    """Flatten an Instagram or Facebook webhook payload into Comments."""
    comments: list[Comment] = []
    obj = payload.get("object", "")
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            field = change.get("field", "")
            value = change.get("value", {})

            if field == "comments":  # Instagram
                author = value.get("from", {}) or {}
                comments.append(Comment(
                    platform="instagram",
                    comment_id=str(value.get("id", "")),
                    user_id=str(author.get("id", "")),
                    username=author.get("username", ""),
                    text=value.get("text", ""),
                    media_id=str((value.get("media") or {}).get("id", "")),
                    created_at=datetime.fromtimestamp(int(entry.get("time", 0)) or 0),
                ))

            elif field == "feed":  # Facebook Page
                if value.get("item") != "comment" or value.get("verb") not in (None, "add"):
                    continue
                author = value.get("from", {}) or {}
                comments.append(Comment(
                    platform="facebook",
                    comment_id=str(value.get("comment_id", value.get("id", ""))),
                    user_id=str(author.get("id", "")),
                    username=author.get("name", ""),
                    text=value.get("message", ""),
                    media_id=str(value.get("post_id", "")),
                    created_at=datetime.fromtimestamp(int(entry.get("time", 0)) or 0),
                ))
    return [c for c in comments if c.comment_id and c.text]


class FunnelHandler(BaseHTTPRequestHandler):
    settings: Settings
    funnel: CommentFunnel

    def log_message(self, fmt: str, *args) -> None:
        log.debug("%s - %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------------ routes
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)

        if parsed.path == "/health":
            self._respond(200, b"ok", "text/plain")
            return

        if parsed.path == "/webhook":
            query = parse_qs(parsed.query)
            mode = query.get("hub.mode", [""])[0]
            token = query.get("hub.verify_token", [""])[0]
            challenge = query.get("hub.challenge", [""])[0]
            if mode == "subscribe" and token == self.settings.meta_verify_token:
                self._respond(200, challenge.encode(), "text/plain")
            else:
                self._respond(403, b"verification failed", "text/plain")
            return

        if parsed.path.startswith("/r/"):
            token = parsed.path[3:].strip("/")
            destination = self.funnel.on_click(
                token, self.headers.get("X-Forwarded-For", self.client_address[0]),
                self.headers.get("User-Agent", ""),
            )
            if destination is None:
                self._respond(404, "link not found".encode(), "text/plain")
                return
            self.send_response(302)
            self.send_header("Location", destination)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        self._respond(404, b"not found", "text/plain")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/webhook":
            self._respond(404, b"not found", "text/plain")
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if not self._signature_ok(raw):
            self._respond(401, b"bad signature", "text/plain")
            return
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._respond(400, b"bad json", "text/plain")
            return

        self._respond(200, b"ok", "text/plain")  # answer fast; Meta retries slowly

        for comment in parse_events(payload):
            try:
                outcome = self.funnel.on_comment(comment)
                log.info("comment %s -> %s (%s)", comment.comment_id, outcome.status, outcome.campaign)
            except Exception:
                log.exception("failed to process comment %s", comment.comment_id)

    # ----------------------------------------------------------------- helpers
    def _respond(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _signature_ok(self, raw: bytes) -> bool:
        secret = self.settings.meta_app_secret
        if not secret:
            return True
        header = self.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return hmac.compare_digest(header, expected)


def build_funnel(settings: Settings) -> CommentFunnel:
    store = Store(settings.db_path)
    campaigns = CampaignSet.load(settings.campaigns_path)
    return CommentFunnel(campaigns, store, build_transport(settings), settings.public_base_url)


def make_server(settings: Settings, port: int = 8080) -> ThreadingHTTPServer:
    funnel = build_funnel(settings)
    handler = type("Handler", (FunnelHandler,), {"settings": settings, "funnel": funnel})
    return ThreadingHTTPServer(("0.0.0.0", port), handler)


def main() -> None:
    settings = Settings.from_env()
    logging.basicConfig(level=settings.log_level)
    server = make_server(settings)
    log.info("listening on :%s (mock_mode=%s)", server.server_port, settings.mock_mode)
    server.serve_forever()


if __name__ == "__main__":
    main()
