"""Command line for the funnel."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from .campaigns import CampaignSet
from .config import Settings
from .funnel import Comment, CommentFunnel
from .store import Store
from .transport import build_transport


def _funnel(settings: Settings) -> CommentFunnel:
    return CommentFunnel(
        CampaignSet.load(settings.campaigns_path),
        Store(settings.db_path),
        build_transport(settings),
        settings.public_base_url,
    )


def cmd_replay(args, settings: Settings) -> int:
    funnel = _funnel(settings)
    rows = json.loads(Path(args.file).read_text(encoding="utf-8"))
    for row in rows:
        comment = Comment(
            platform=row["platform"], comment_id=row["comment_id"], user_id=row["user_id"],
            username=row.get("username", ""), text=row["text"],
            created_at=datetime.fromisoformat(row["at"]) if row.get("at") else None,
        )
        funnel.clock = lambda at=comment.created_at: at
        outcome = funnel.on_comment(comment)
        print(f"{comment.platform:9} {comment.username:16} {outcome.status:12} {outcome.campaign:16} {comment.text[:40]}")
    return 0


def cmd_report(args, settings: Settings) -> int:
    funnel = _funnel(settings)
    report = funnel.report()
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else "")
    if not args.json:
        print(f"{'campaign':18} {'comments':>9} {'dms':>5} {'clicks':>7} {'sales':>6} {'conv%':>6} {'revenue':>10}")
        for row in report["campaigns"]:
            print(f"{row['campaign']:18} {row['comments']:>9} {row['dms_sent']:>5} {row['clicks']:>7} "
                  f"{row['conversions']:>6} {row['conversion_rate'] * 100:>5.0f}% {row['revenue']:>10,.0f}")
        print(f"statuses: {report['statuses']}")
    return 0


def cmd_convert(args, settings: Settings) -> int:
    funnel = _funnel(settings)
    ok = funnel.on_conversion(args.token, args.value, args.currency, args.note)
    print("recorded" if ok else "unknown token")
    return 0 if ok else 1


def cmd_serve(args, settings: Settings) -> int:
    from .webhook import make_server

    server = make_server(settings, args.port)
    print(f"listening on :{server.server_port}")
    server.serve_forever()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Comment-to-DM funnel")
    sub = parser.add_subparsers(dest="command", required=True)

    replay = sub.add_parser("replay", help="process a JSON file of comments")
    replay.add_argument("file")
    replay.set_defaults(func=cmd_replay)

    report = sub.add_parser("report", help="print the funnel report")
    report.add_argument("--json", action="store_true")
    report.set_defaults(func=cmd_report)

    convert = sub.add_parser("convert", help="mark a sale against a link token")
    convert.add_argument("--token", required=True)
    convert.add_argument("--value", type=float, default=None)
    convert.add_argument("--currency", default="EGP")
    convert.add_argument("--note", default="")
    convert.set_defaults(func=cmd_convert)

    serve = sub.add_parser("serve", help="run the webhook and short-link server")
    serve.add_argument("--port", type=int, default=8080)
    serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args, Settings.from_env())


if __name__ == "__main__":
    raise SystemExit(main())
