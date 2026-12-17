#!/usr/bin/env python3
"""
Refresh _data/session.yml with the next session's start dates.

A stored date is kept until ROLLOVER_DAYS after it, so the current session stays
on the page for its first few weeks. After that the Parks & Rec site is scraped
for the next date, and null is written if none is listed yet.

If a scrape fails (timeout, site down, blocked), nothing is written and the
script exits non-zero, so a flaky run never blanks out good dates.

Usage:
    python3 scripts/update_session.py
    python3 scripts/update_session.py --dry-run
    python3 scripts/update_session.py --dry-run --today 2026-10-15
"""

import argparse
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import yaml

from find_next_class import DATE_PATTERN, KEYWORDS, fetch_page, parse_date

ROLLOVER_DAYS = 21

# Each result card's visible text looks like:
#   AIKIDO: INTERMEDIATE                      <- title
#   #40725/13 yrs +/Openings 12
#   Deer Crossing Rec Ctr
#   January 27, 2027 to March 17, 2027        <- start [to end]
DATE_LINE = re.compile(rf"^({DATE_PATTERN.pattern})(?:\s+to\s+{DATE_PATTERN.pattern})?$",
                       re.IGNORECASE)
TITLE_OFFSET = 3  # title sits three lines above the date line

# Which card titles count for each class type (the beginner search also returns the demo).
TITLE_FILTERS = {
    "beginner":     lambda t: "BEGINNER" in t and "DEMO" not in t,
    "intermediate": lambda t: "INTERMEDIATE" in t,
    "demo":         lambda t: "DEMO" in t,
}


def card_start_dates(label: str) -> tuple[list[date], bool]:
    """Start dates of every matching activity card, plus whether the site said 'No results'."""
    text, _ = fetch_page(KEYWORDS[label])
    lines = [ln.strip() for ln in text.splitlines()]
    starts = []
    for i, line in enumerate(lines):
        m = DATE_LINE.match(line)
        if not m or i < TITLE_OFFSET:
            continue
        title = lines[i - TITLE_OFFSET].upper()
        if TITLE_FILTERS[label](title) and (d := parse_date(m.group(1))):
            starts.append(d)
    return starts, "no results found" in text.lower()
DATA_FILE = Path(__file__).resolve().parent.parent / "_data" / "session.yml"

HEADER = (
    "# Next-session start dates shown in the Home section announcement.\n"
    "# Updated weekly by .github/workflows/update-session.yml (scripts/update_session.py).\n"
    "# null = next session not yet listed on Parks & Rec. Safe to edit by hand.\n"
)


def as_date(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def next_date(label: str, stored: date | None, today: date) -> date | None:
    if stored is not None and today < stored + timedelta(days=ROLLOVER_DAYS):
        print(f"  {label}: keeping {stored} (rolls over after {stored + timedelta(days=ROLLOVER_DAYS)})")
        return stored

    starts, not_listed = card_start_dates(label)
    candidates = sorted(
        d for d in starts if d >= today and (stored is None or d > stored)
    )
    if candidates:
        print(f"  {label}: next session {candidates[0]}")
        return candidates[0]
    reason = "not listed yet" if not_listed else "no future dates found"
    print(f"  {label}: {reason} -> null")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(),
                        help="Pretend today is this date (YYYY-MM-DD), for testing")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the result without writing the file")
    args = parser.parse_args()

    current = yaml.safe_load(DATA_FILE.read_text()) if DATA_FILE.exists() else {}
    current = current or {}
    print(f"Today: {args.today}")

    updated = {}
    try:
        for label in KEYWORDS:
            updated[label] = next_date(label, as_date(current.get(label)), args.today)
    except Exception as exc:  # network / browser failure: leave the file alone
        print(f"Scrape failed, not writing {DATA_FILE.name}: {exc}", file=sys.stderr)
        return 1
    updated["checked"] = args.today

    body = yaml.safe_dump(updated, sort_keys=False, default_flow_style=False)
    if args.dry_run:
        print("\n" + body)
    else:
        DATA_FILE.write_text(HEADER + body)
        print(f"Wrote {DATA_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
