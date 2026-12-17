"""Sending the DM: console in mock mode, Meta Graph private reply in production."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol, TextIO


class SendError(RuntimeError):
    """Meta refused the private reply."""


class Transport(Protocol):
    def send_private_reply(self, platform: str, comment_id: str, body: str) -> str: ...


@dataclass
class ConsoleTransport:
    """Prints the DM. This is what a client sees in the demo."""

    stream: TextIO | None = None
    echo: bool = True

    def send_private_reply(self, platform: str, comment_id: str, body: str) -> str:
        if self.echo:
            stream = self.stream or sys.stdout
            print(f"\n\033[95m[DM {platform} -> comment {comment_id}]\033[0m", file=stream)
            for line in body.splitlines():
                print(f"   {line}", file=stream)
            print(file=stream)
        return f"mock-{comment_id}"


class MetaTransport:
    """Instagram / Facebook private reply via POST /{id}/messages."""

    def __init__(self, access_token: str, ig_user_id: str = "", fb_page_id: str = "",
                 version: str = "v21.0") -> None:
        if not access_token:
            raise SendError("META_ACCESS_TOKEN is required when MOCK_MODE=false")
        self.access_token = access_token
        self.ig_user_id = ig_user_id
        self.fb_page_id = fb_page_id
        self.version = version

    def _endpoint(self, platform: str) -> str:
        account_id = self.ig_user_id if platform == "instagram" else self.fb_page_id
        if not account_id:
            raise SendError(f"missing account id for platform '{platform}'")
        return f"https://graph.facebook.com/{self.version}/{account_id}/messages"

    def send_private_reply(self, platform: str, comment_id: str, body: str) -> str:
        payload = {
            "recipient": {"comment_id": comment_id},
            "message": {"text": body},
        }
        request = urllib.request.Request(
            self._endpoint(platform),
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = json.loads(response.read().decode())
                return data.get("message_id", "")
        except urllib.error.HTTPError as exc:  # pragma: no cover - needs network
            detail = exc.read().decode("utf-8", "replace")
            raise SendError(f"Graph API {exc.code}: {detail[:300]}") from exc
        except urllib.error.URLError as exc:  # pragma: no cover - needs network
            raise SendError(f"Graph API unreachable: {exc.reason}") from exc


def build_transport(settings) -> Transport:
    if settings.mock_mode:
        return ConsoleTransport()
    return MetaTransport(settings.meta_access_token, settings.ig_user_id,
                         settings.fb_page_id, settings.graph_version)
