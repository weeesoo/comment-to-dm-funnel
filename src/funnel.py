"""The funnel engine: comment in, tracked DM out, click and sale attributed.

Design rules that matter to the client:

* one DM per person per campaign inside the cooldown window (no spam, no ban);
* a hard hourly cap per campaign, because Meta throttles aggressive accounts;
* nothing sent during quiet hours, but the comment is recorded so it can be
  replayed in the morning;
* every DM carries a unique short link, so a click and a sale are attributed to
  the comment that started it.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlparse, urlunparse

from .arabic import normalize
from .campaigns import CampaignSet
from .store import Store
from .transport import SendError, Transport

SENT = "sent"
IGNORED = "ignored"
COOLDOWN = "cooldown"
RATE_LIMITED = "rate_limited"
QUIET_HOURS = "quiet_hours"
FAILED = "failed"
DUPLICATE = "duplicate"


@dataclass
class Comment:
    platform: str
    comment_id: str
    user_id: str
    text: str
    username: str = ""
    media_id: str = ""
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        self.created_at = self.created_at or datetime.now()


@dataclass
class Outcome:
    status: str
    campaign: str = ""
    keyword: str = ""
    body: str = ""
    link: str = ""
    reason: str = ""

    @property
    def sent(self) -> bool:
        return self.status == SENT


class CommentFunnel:
    def __init__(self, campaigns: CampaignSet, store: Store, transport: Transport,
                 public_base_url: str = "http://localhost:8080",
                 clock=None) -> None:
        self.campaigns = campaigns
        self.store = store
        self.transport = transport
        self.public_base_url = public_base_url.rstrip("/")
        self.clock = clock or datetime.now

    # ------------------------------------------------------------------ intake
    def on_comment(self, comment: Comment) -> Outcome:
        if self.store.comment_seen(comment.platform, comment.comment_id):
            # Meta retries webhooks; never answer the same comment twice.
            return Outcome(DUPLICATE, reason="comment already processed")

        match = self.campaigns.match(comment.text, comment.platform)
        if match is None:
            self.store.record_comment(comment, None, IGNORED, "no keyword")
            return Outcome(IGNORED, reason="no keyword")

        campaign, keyword = match
        if not campaign.active:
            self.store.record_comment(comment, campaign.name, IGNORED, "campaign inactive")
            return Outcome(IGNORED, campaign.name, keyword, reason="campaign inactive")

        now = self.clock()

        last = self.store.last_dm_at(campaign.name, comment.platform, comment.user_id)
        if last and (now - last).total_seconds() < campaign.cooldown_hours * 3600:
            self.store.record_comment(comment, campaign.name, COOLDOWN, f"last dm {last.isoformat()}")
            return Outcome(COOLDOWN, campaign.name, keyword, reason=f"cooldown until {last.isoformat()}")

        if campaign.in_quiet_hours(now):
            self.store.record_comment(comment, campaign.name, QUIET_HOURS, "quiet hours")
            return Outcome(QUIET_HOURS, campaign.name, keyword, reason="quiet hours")

        sent_last_hour = self.store.count_dms_since(campaign.name, now - timedelta(hours=1))
        if sent_last_hour >= campaign.max_dms_per_hour:
            self.store.record_comment(comment, campaign.name, RATE_LIMITED, "hourly cap")
            return Outcome(RATE_LIMITED, campaign.name, keyword, reason="hourly cap")

        token = self._new_token()
        destination = self._tagged_destination(campaign.link, campaign.name, comment.platform, token)
        self.store.create_link(token, campaign.name, comment.platform, comment.user_id, destination, now)
        short_link = f"{self.public_base_url}/r/{token}"
        body = campaign.render(comment.username, short_link)

        try:
            self.transport.send_private_reply(comment.platform, comment.comment_id, body)
        except SendError as exc:
            self.store.record_dm(campaign.name, comment.platform, comment.user_id, comment.username,
                                 comment.comment_id, body, token, FAILED, str(exc), now)
            self.store.record_comment(comment, campaign.name, FAILED, str(exc))
            return Outcome(FAILED, campaign.name, keyword, body, short_link, reason=str(exc))

        self.store.record_dm(campaign.name, comment.platform, comment.user_id, comment.username,
                             comment.comment_id, body, token, SENT, "", now)
        self.store.record_comment(comment, campaign.name, SENT, "")
        return Outcome(SENT, campaign.name, keyword, body, short_link)

    # ------------------------------------------------------ clicks and sales
    def on_click(self, token: str, ip: str = "", user_agent: str = "") -> str | None:
        row = self.store.link(token)
        if row is None:
            return None
        self.store.record_click(token, ip, user_agent, self.clock())
        return row["destination"]

    def on_conversion(self, token: str, value: float | None = None,
                      currency: str = "EGP", note: str = "") -> bool:
        return self.store.record_conversion(token, value, currency, note, self.clock())

    # ---------------------------------------------------------------- helpers
    def _new_token(self) -> str:
        return secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]

    @staticmethod
    def _tagged_destination(link: str, campaign: str, platform: str, token: str) -> str:
        parsed = urlparse(link)
        params = dict(
            utm_source=platform,
            utm_medium="comment_dm",
            utm_campaign=campaign,
            utm_content=token,
        )
        query = parsed.query
        extra = urlencode(params)
        query = f"{query}&{extra}" if query else extra
        return urlunparse(parsed._replace(query=query))

    def report(self) -> dict:
        rows = self.store.report()
        totals = {
            "comments": sum(row["comments"] for row in rows),
            "dms_sent": sum(row["dms_sent"] for row in rows),
            "dms_failed": sum(row["dms_failed"] for row in rows),
            "clicks": sum(row["clicks"] for row in rows),
            "conversions": sum(row["conversions"] for row in rows),
            "revenue": round(sum(row["revenue"] for row in rows), 2),
        }
        totals["click_rate"] = round(totals["clicks"] / totals["dms_sent"], 3) if totals["dms_sent"] else 0.0
        totals["conversion_rate"] = (
            round(totals["conversions"] / totals["dms_sent"], 3) if totals["dms_sent"] else 0.0
        )
        return {"campaigns": rows, "totals": totals, "statuses": self.store.counts_by_status()}
