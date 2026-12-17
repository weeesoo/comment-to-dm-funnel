"""End-to-end demo: comments in, DMs out, clicks and sales attributed. No keys."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from .campaigns import CampaignSet
from .config import REPO_ROOT, Settings
from .funnel import Comment, CommentFunnel
from .store import Store
from .transport import ConsoleTransport

SAMPLES = REPO_ROOT / "samples" / "comments.json"
DATA = REPO_ROOT / "data" / "demo"


def main() -> None:
    if DATA.exists():
        shutil.rmtree(DATA)
    DATA.mkdir(parents=True)

    settings = Settings(db_path=DATA / "funnel.db", campaigns_path=REPO_ROOT / "campaigns.json")
    store = Store(settings.db_path)
    funnel = CommentFunnel(
        CampaignSet.load(settings.campaigns_path),
        store,
        ConsoleTransport(),
        public_base_url="https://links.example.com",
    )

    print("\033[1mComment-to-DM funnel - mock mode demo\033[0m")
    print("كل تعليق بيعدي على قواعد الكلمات المفتاحية، وبعدها الـ DM، وبعدها التتبع.\n")

    rows = json.loads(SAMPLES.read_text(encoding="utf-8"))
    tokens: dict[str, str] = {}
    for row in rows:
        comment = Comment(
            platform=row["platform"],
            comment_id=row["comment_id"],
            user_id=row["user_id"],
            username=row["username"],
            text=row["text"],
            created_at=datetime.fromisoformat(row["at"]),
        )
        funnel.clock = lambda at=comment.created_at: at
        print(f"\033[94m[{comment.platform}] {comment.username}: {comment.text}\033[0m "
              f"({comment.created_at:%Y-%m-%d %H:%M})")
        outcome = funnel.on_comment(comment)
        label = {
            "sent": "\033[92mتم إرسال DM\033[0m",
            "cooldown": f"\033[93mمرفوض: {outcome.reason}\033[0m",
            "quiet_hours": "\033[93mمرفوض: خارج ساعات العمل\033[0m",
            "ignored": "\033[90mمتجاهل: مفيش كلمة مفتاحية\033[0m",
            "duplicate": "\033[90mمتكرر: نفس التعليق اتعالج قبل كده\033[0m",
            "rate_limited": "\033[93mمرفوض: وصلنا للحد في الساعة\033[0m",
        }.get(outcome.status, outcome.status)
        print(f"   {label}" + (f"  ->  {outcome.campaign}" if outcome.campaign else ""))
        if outcome.sent:
            tokens.setdefault(outcome.campaign, outcome.link.rsplit("/", 1)[-1])

    print("\n\033[1m=== تتبع النتائج (زي ما بيحصل في الواقع) ===\033[0m")
    winter = tokens.get("winter_offer")
    gulf = tokens.get("gulf_realestate")
    if winter:
        print("3 ضغطات على نفس لينك عرض الشتاء (نفس العميلة)، وآخرها شراء بـ 1,450 جنيه")
        for _ in range(3):
            funnel.on_click(winter, ip="41.33.10.7", user_agent="Instagram iOS")
        funnel.on_conversion(winter, value=1450, currency="EGP", note="order #A-1182")
    if gulf:
        print("عميل خليجي ضغط على لينك المشروع، ولسه ما اشتراش")
        funnel.on_click(gulf, ip="94.98.20.3", user_agent="Facebook Android")

    report = funnel.report()
    print("\n\033[1m=== التقرير ===\033[0m")
    header = f"{'campaign':18} {'comments':>9} {'dms':>5} {'clicks':>7} {'sales':>6} {'conv%':>6} {'revenue':>10}"
    print(header)
    print("-" * len(header))
    for row in report["campaigns"]:
        print(f"{row['campaign']:18} {row['comments']:>9} {row['dms_sent']:>5} {row['clicks']:>7} "
              f"{row['conversions']:>6} {row['conversion_rate'] * 100:>5.0f}% {row['revenue']:>10,.0f}")
    totals = report["totals"]
    print("-" * len(header))
    print(f"{'TOTAL':18} {totals['comments']:>9} {totals['dms_sent']:>5} {totals['clicks']:>7} "
          f"{totals['conversions']:>6} {totals['conversion_rate'] * 100:>5.0f}% {totals['revenue']:>10,.0f}")
    print(f"\nحالات التعليقات: {report['statuses']}")
    print(f"البيانات في {DATA}")
    store.close()


if __name__ == "__main__":
    main()
