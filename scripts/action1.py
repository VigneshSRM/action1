#!/usr/bin/env python3
"""Command line entry point every Action1 skill can call.

    python scripts/action1.py whoami
    python scripts/action1.py orgs
    python scripts/action1.py get /endpoints/managed/{orgId} --all --select id,name,status
    python scripts/action1.py post /automations/instances/{orgId} --body payload.json --yes

Every call reads config.json at the repo root, so credentials, region, default
org, and guardrails live in exactly one place.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.action1_client import (  # noqa: E402
    Action1Client,
    Action1Error,
    load_config,
    pick,
    rows,
    total,
)


def _print(payload, as_json: bool, select: str | None, limit: int | None) -> None:
    if isinstance(payload, str):
        print(payload)
        return
    data = rows(payload)
    if select:
        keys = [k.strip() for k in select.split(",") if k.strip()]
        data = [{k: pick(row, k) for k in keys} for row in data]
    if limit:
        data = data[:limit]
    if as_json:
        print(json.dumps(data if data else payload, indent=2, ensure_ascii=False))
        return
    if not data:
        print(json.dumps(payload, indent=2, ensure_ascii=False)[:4000])
        return
    count = total(payload)
    header = f"{len(data)} row(s)" + (f" of {count}" if count is not None else "")
    print(f"# {header}")
    for row in data:
        if isinstance(row, dict):
            print(json.dumps(row, ensure_ascii=False))
        else:
            print(row)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Action1 API CLI (config.json driven)")
    parser.add_argument("--config", help="path to an alternative config.json")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("get", "post", "patch", "delete"):
        cmd = sub.add_parser(name, help=f"raw {name.upper()} against an API path")
        cmd.add_argument("path", help="API path, e.g. /endpoints/managed/{orgId}")
        cmd.add_argument("--body", help="JSON string or @file.json")
        cmd.add_argument("--query", "-q", action="append", default=[], help="key=value, repeatable")
        cmd.add_argument("--all", action="store_true", help="page through every record (GET)")
        cmd.add_argument("--page-size", type=int)
        cmd.add_argument("--max-items", type=int)
        cmd.add_argument("--select", help="comma separated fields to keep")
        cmd.add_argument("--limit", type=int, help="print only N rows")
        cmd.add_argument("--json", action="store_true", help="pretty JSON output")
        cmd.add_argument("--yes", action="store_true", help="confirm a write operation")

    token_cmd = sub.add_parser("token", help="print a bearer token (for piping into curl)")
    token_cmd.add_argument("--json", action="store_true")
    whoami_cmd = sub.add_parser("whoami", help="current user + enterprise")
    whoami_cmd.add_argument("--json", action="store_true")
    orgs_cmd = sub.add_parser("orgs", help="list organizations")
    orgs_cmd.add_argument("--json", action="store_true")
    search = sub.add_parser("search", help="global search")
    search.add_argument("query")
    search.add_argument("--org")
    search.add_argument("--json", action="store_true")
    config_cmd = sub.add_parser("config", help="show effective configuration (secrets masked)")
    config_cmd.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    config = load_config(args.config)
    client = Action1Client(config)

    try:
        if args.command == "config":
            safe = json.loads(json.dumps(config))
            secret = safe.get("auth", {}).get("clientSecret", "")
            if secret:
                placeholder = secret.startswith(("PASTE_", "YOUR_", "CHANGEME"))
                safe["auth"]["clientSecret"] = (
                    secret if placeholder else (f"{secret[:4]}…{secret[-2:]}" if len(secret) > 6 else "***")
                )
            print(json.dumps(safe, indent=2))
            return 0

        if args.command == "token":
            print(client.token())
            return 0

        if args.command == "whoami":
            me = client.get("/me")
            enterprise = client.get("/enterprise")
            print(json.dumps({"me": me, "enterprise": enterprise}, indent=2, ensure_ascii=False)[:6000])
            return 0

        if args.command == "orgs":
            _print(client.organizations(), args.json, None, None)
            return 0

        if args.command == "search":
            payload = client.search(args.query, org=args.org)
            _print(payload, args.json, None, None)
            return 0

        method = args.command.upper()
        params = {}
        for item in args.query:
            if "=" not in item:
                parser.error(f"--query expects key=value, got {item!r}")
            key, value = item.split("=", 1)
            params[key.strip()] = value.strip()

        if method != "GET" and config.get("guardrails", {}).get("requireConfirmationFor"):
            if method in config["guardrails"]["requireConfirmationFor"] and not args.yes:
                print(
                    f"Refusing {method} {args.path}: this method needs --yes "
                    f"(guardrails.requireConfirmationFor).",
                    file=sys.stderr,
                )
                return 2

        body = None
        if args.body:
            if args.body.startswith("@"):
                with open(args.body[1:], "r", encoding="utf-8") as handle:
                    body = json.load(handle)
            else:
                body = json.loads(args.body)

        if method == "GET" and (args.all or args.max_items):
            collected = list(
                client.paginate(
                    args.path,
                    page_size=args.page_size,
                    max_items=args.max_items,
                    **params,
                )
            )
            _print(collected, args.json, args.select, args.limit)
            return 0

        payload = client.request(method, args.path, params=params, body=body)
        _print(payload, args.json, args.select, args.limit)
        return 0

    except Action1Error as error:
        print(f"ERROR: {error}", file=sys.stderr)
        if getattr(error, "body", None):
            print(json.dumps(error.body, indent=2)[:2000], file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
