"""Campaign definitions: which keywords trigger which DM with which link."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path

from .arabic import matches_keyword, normalize


def _parse_time(value: str) -> time:
    hour, _, minute = value.partition(":")
    return time(int(hour), int(minute or 0))


@dataclass(frozen=True)
class Campaign:
    name: str
    keywords: tuple[str, ...]
    dm_template: str
    link: str
    platform: str = "both"
    label: str = ""
    cooldown_hours: float = 72
    max_dms_per_hour: int = 40
    quiet_hours: tuple[time, time] | None = None
    active: bool = True

    def serves(self, platform: str) -> bool:
        return self.platform in ("both", platform)

    def matches(self, normalized_comment: str) -> str | None:
        """Return the keyword that matched, or None."""
        for keyword in self.keywords:
            if matches_keyword(normalized_comment, keyword):
                return keyword
        return None

    def in_quiet_hours(self, now) -> bool:
        if not self.quiet_hours:
            return False
        start, end = self.quiet_hours
        current = now.time()
        if start <= end:
            return start <= current < end
        return current >= start or current < end  # window crosses midnight

    def render(self, name: str, link: str) -> str:
        safe_name = (name or "").strip() or "صديقنا"
        return self.dm_template.format(name=safe_name, link=link, campaign=self.name)


@dataclass
class CampaignSet:
    campaigns: list[Campaign] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path | str) -> "CampaignSet":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        campaigns = []
        for row in raw.get("campaigns", []):
            quiet = row.get("quiet_hours")
            campaigns.append(Campaign(
                name=row["name"],
                keywords=tuple(row.get("keywords", [])),
                dm_template=row["dm_template"],
                link=row["link"],
                platform=row.get("platform", "both"),
                label=row.get("label", ""),
                cooldown_hours=float(row.get("cooldown_hours", 72)),
                max_dms_per_hour=int(row.get("max_dms_per_hour", 40)),
                quiet_hours=(_parse_time(quiet[0]), _parse_time(quiet[1])) if quiet else None,
                active=bool(row.get("active", True)),
            ))
        return cls(campaigns)

    def match(self, text: str, platform: str = "instagram") -> tuple[Campaign, str] | None:
        normalized = normalize(text)
        for campaign in self.campaigns:
            if not campaign.serves(platform):
                continue
            keyword = campaign.matches(normalized)
            if keyword:
                return campaign, keyword
        return None

    def get(self, name: str) -> Campaign | None:
        return next((c for c in self.campaigns if c.name == name), None)
