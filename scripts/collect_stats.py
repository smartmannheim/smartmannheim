"""Collect usage statistics into CSV files.

Usage::

    STATS_TOKEN=... GITHUB_REPOSITORY=owner/repo python scripts/collect_stats.py OUTDIR

Run weekly by .github/workflows/stats.yml, which keeps OUTDIR on the
``stats`` branch. Every source is optional: a source that fails is
reported and skipped, and the files of the others are still written.

Files in OUTDIR:
  * ``ha_installs.csv`` (date, version, installs) — Home Assistant
    Analytics, ``version`` ``total`` is the sum. Only installs that opted
    into analytics are counted, so it is a lower bound.
  * ``repo.csv`` (date, stars, forks, watchers).
  * ``views.csv`` / ``clones.csv`` (date, count, uniques) — GitHub
    traffic per day. GitHub keeps only 14 days, so rows are merged: the
    newest numbers for a day replace older ones, days no longer served
    are kept.
  * ``referrers.csv`` (date, referrer, count, uniques) — top referrers of
    the 14 days before ``date``.

The traffic endpoints need a token with *Administration: read* (or a
classic token with ``repo``), which the workflow's GITHUB_TOKEN cannot
have; without STATS_TOKEN only the public sources are collected.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path

DOMAIN = "smartmannheim_klima"
HA_ANALYTICS_URL = "https://analytics.home-assistant.io/custom_integrations.json"
GITHUB_API = "https://api.github.com"


def fetch_json(url: str, token: str | None = None):
    headers = {"Accept": "application/json", "User-Agent": "smartmannheim-stats"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as resp:
        return json.load(resp)


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def write_rows(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def replace_snapshot(path: Path, fields: list[str], today: str, new: list[dict]) -> None:
    """Replace the rows of ``today`` (re-runs on one day) and append ``new``."""
    rows = [r for r in read_rows(path) if r["date"] != today]
    write_rows(path, fields, rows + new)


def merge_daily(path: Path, new: list[dict]) -> None:
    """Merge per-day traffic rows keyed by date; newer numbers win."""
    by_date = {r["date"]: r for r in read_rows(path)}
    by_date.update({r["date"]: r for r in new})
    write_rows(path, ["date", "count", "uniques"], [by_date[d] for d in sorted(by_date)])


def collect_ha(outdir: Path, today: str) -> None:
    data = fetch_json(HA_ANALYTICS_URL).get(DOMAIN)
    if not data:
        print(f"HA analytics: {DOMAIN} not listed", file=sys.stderr)
        return
    versions = data.get("versions", {})
    rows = [{"date": today, "version": "total", "installs": data.get("total", 0)}]
    rows += [{"date": today, "version": v, "installs": n} for v, n in sorted(versions.items())]
    replace_snapshot(outdir / "ha_installs.csv", ["date", "version", "installs"], today, rows)
    print(f"HA analytics: {data.get('total', 0)} installs")


def collect_repo(outdir: Path, today: str, repo: str, token: str | None) -> None:
    info = fetch_json(f"{GITHUB_API}/repos/{repo}", token)
    row = {
        "date": today,
        "stars": info["stargazers_count"],
        "forks": info["forks_count"],
        "watchers": info["subscribers_count"],
    }
    replace_snapshot(outdir / "repo.csv", list(row), today, [row])
    print(f"Repo: {row['stars']} stars")


def collect_traffic(outdir: Path, today: str, repo: str, token: str) -> None:
    base = f"{GITHUB_API}/repos/{repo}/traffic"
    for kind in ("views", "clones"):
        days = fetch_json(f"{base}/{kind}", token)[kind]
        merge_daily(
            outdir / f"{kind}.csv",
            [
                {"date": d["timestamp"][:10], "count": d["count"], "uniques": d["uniques"]}
                for d in days
            ],
        )
        print(f"Traffic {kind}: {len(days)} days")
    referrers = fetch_json(f"{base}/popular/referrers", token)
    replace_snapshot(
        outdir / "referrers.csv",
        ["date", "referrer", "count", "uniques"],
        today,
        [
            {"date": today, "referrer": r["referrer"], "count": r["count"], "uniques": r["uniques"]}
            for r in referrers
        ],
    )


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    outdir = Path(sys.argv[1])
    outdir.mkdir(parents=True, exist_ok=True)
    repo = os.environ.get("GITHUB_REPOSITORY", "smartmannheim/smartmannheim")
    token = os.environ.get("STATS_TOKEN") or None
    today = dt.datetime.now(dt.UTC).date().isoformat()

    jobs = [
        ("HA analytics", lambda: collect_ha(outdir, today)),
        ("repo", lambda: collect_repo(outdir, today, repo, token)),
    ]
    if token:
        jobs.append(("traffic", lambda: collect_traffic(outdir, today, repo, token)))
    else:
        print("::warning::STATS_TOKEN not set, skipping GitHub traffic", file=sys.stderr)

    failed = 0
    for name, job in jobs:
        try:
            job()
        except Exception as err:  # noqa: BLE001 - one source must not stop the others
            failed += 1
            print(f"::error::{name} failed: {err}", file=sys.stderr)
    return 1 if failed == len(jobs) else 0


if __name__ == "__main__":
    sys.exit(main())
