#!/usr/bin/env python3
"""Daily new-filings feed example with a local dedupe store.

Pulls filings for the selected states from the Zyla API Hub listing, drops
state:entity_id pairs already stored in a local JSON file, and prints the new
rows as JSON. Requires a Zyla API key in ZYLA_API_KEY unless --dry-run is used.

Usage:
    ZYLA_API_KEY=your_key PYTHONPATH=python python python/examples/daily_new_filings.py \
        --states CO,TX --days 2 --limit 100 --state-file us-filings-seen.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List

from us_business_filings import (
    ENDPOINTS,
    SUPPORTED_STATES,
    ZYLA_API_BASE,
    UsBusinessFilingsClient,
    UsBusinessFilingsError,
)


def parse_states(value: str) -> List[str]:
    states = [part.strip().upper() for part in value.split(",") if part.strip()]
    if not states:
        raise ValueError("select at least one state: " + ", ".join(SUPPORTED_STATES))
    unknown = [state for state in states if state not in SUPPORTED_STATES]
    if unknown:
        raise ValueError(
            "unsupported states: "
            + ", ".join(unknown)
            + "; supported: "
            + ", ".join(SUPPORTED_STATES)
        )
    return list(dict.fromkeys(states))


def load_seen(path: Path) -> Dict[str, str]:
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    seen = payload.get("seen") if isinstance(payload, dict) else None
    if not isinstance(seen, dict):
        raise ValueError(f"{path} is not a valid filings state file")
    return {str(key): str(value) for key, value in seen.items()}


def prune_seen(seen: Dict[str, str], retention_days: int, now: datetime) -> Dict[str, str]:
    cutoff = now - timedelta(days=retention_days)
    kept: Dict[str, str] = {}
    for key, stamp in seen.items():
        try:
            when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        if when >= cutoff:
            kept[key] = stamp
    return kept


def save_seen(path: Path, seen: Dict[str, str], now: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    payload = {"updated_at": now.isoformat().replace("+00:00", "Z"), "seen": seen}
    temp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--states", default="CO,CT,NY,OR,TX")
    parser.add_argument("--days", type=int, default=2)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--state-file", default="us-filings-seen.json")
    parser.add_argument("--retention-days", type=int, default=45)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        states = parse_states(args.states)
        if not 1 <= args.days <= 365:
            raise ValueError("--days must be between 1 and 365")
        if not 1 <= args.limit <= 100:
            raise ValueError("--limit must be between 1 and 100")
        if not 1 <= args.retention_days <= 3650:
            raise ValueError("--retention-days must be between 1 and 3650")
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        base = (os.environ.get("US_FILINGS_API_BASE") or ZYLA_API_BASE).rstrip("/")
        requests = []
        for state in states:
            query = urllib.parse.urlencode(
                {"state": state, "days": args.days, "limit": args.limit}
            )
            requests.append(
                {
                    "method": "GET",
                    "url": f"{base}/{ENDPOINTS['search']}?{query}",
                    "headers": {
                        "Accept": "application/json",
                        "Authorization": "Bearer <redacted>",
                    },
                }
            )
        print(json.dumps({"dry_run": True, "requests": requests}, indent=2))
        return 0

    now = datetime.now(timezone.utc)
    state_path = Path(args.state_file)
    try:
        seen = prune_seen(load_seen(state_path), args.retention_days, now)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    client = UsBusinessFilingsClient()
    new_rows = []
    try:
        for state in states:
            page = client.search(
                state=state, days=args.days, limit=args.limit
            )
            for filing in page.filings:
                key = filing.dedupe_key
                if key in seen:
                    continue
                seen[key] = now.isoformat().replace("+00:00", "Z")
                row = filing.to_dict()
                row["dedupe_key"] = key
                new_rows.append(row)
    except UsBusinessFilingsError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    save_seen(state_path, seen, now)
    new_rows.sort(key=lambda row: (row["state"], row["formation_date"] or "", row["entity_name"]))
    print(
        json.dumps(
            {
                "captured_at": now.isoformat().replace("+00:00", "Z"),
                "states": states,
                "requests": len(states),
                "new_filings": len(new_rows),
                "rows": new_rows,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
