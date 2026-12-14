#!/usr/bin/env python3
"""openvps-cron-digest: read the cron log and say what actually ran.

Pure Python 3, no dependencies. It parses the CMD lines cron writes to syslog,
groups them by command, and can check a list of expected jobs so you notice the
one that stopped running. Nothing has to be added to the jobs themselves.

Usage:
  python3 cron_digest.py --log /var/log/syslog
  python3 cron_digest.py --log /var/log/syslog --hours 24 --expect jobs.json
  python3 cron_digest.py --log /var/log/syslog --json

Expected jobs file (optional):

{
  "jobs": [
    {"name": "nightly-backup", "match": "backup.sh", "max_gap_hours": 26},
    {"name": "log-rotate", "match": "logrotate", "max_gap_hours": 25}
  ]
}

Exit code 0 means everything expected ran in time, 1 means something is missing
or late, 2 means the log or the config could not be read.
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime

# Dec 14 03:00:01 host CRON[1234]: (root) CMD (/opt/backup.sh)
CMD_RE = re.compile(
    r"^(?P<stamp>[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+\S+\s+CRON\[(?P<pid>\d+)\]:\s+"
    r"\((?P<user>[^)]+)\)\s+CMD\s+\((?P<cmd>.*)\)\s*$"
)
# iso style: 2026-12-14T03:00:01.123456+02:00 host CRON[1234]: (root) CMD (cmd)
ISO_RE = re.compile(
    r"^(?P<stamp>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)\s+\S+\s+"
    r"CRON\[(?P<pid>\d+)\]:\s+\((?P<user>[^)]+)\)\s+CMD\s+\((?P<cmd>.*)\)\s*$"
)


def parse_stamp(text):
    """Return epoch seconds for a syslog or ISO timestamp, or None.

    syslog writes local time with no year, so it is read as local time and the
    current year is assumed (with a fallback to last year around New Year).
    """
    text = text.strip()
    if text[:4].isdigit():
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    try:
        parsed = time.strptime(text, "%b %d %H:%M:%S")
    except ValueError:
        return None
    year = time.localtime().tm_year
    stamp = time.mktime((year, parsed.tm_mon, parsed.tm_mday,
                         parsed.tm_hour, parsed.tm_min, parsed.tm_sec, 0, 0, -1))
    if stamp > time.time() + 86400:
        stamp = time.mktime((year - 1, parsed.tm_mon, parsed.tm_mday,
                             parsed.tm_hour, parsed.tm_min, parsed.tm_sec, 0, 0, -1))
    return stamp


def parse_log(path, hours):
    """Return list of runs: {stamp, user, cmd, pid}."""
    cutoff = time.time() - hours * 3600
    runs = []
    try:
        handle = open(path, "r", encoding="utf-8", errors="replace")
    except OSError as e:
        raise RuntimeError("cannot read %s: %s" % (path, e.strerror or e))
    with handle:
        for line in handle:
            match = CMD_RE.match(line) or ISO_RE.match(line)
            if not match:
                continue
            stamp = parse_stamp(match.group("stamp"))
            if stamp is None or stamp < cutoff:
                continue
            runs.append({"stamp": stamp, "user": match.group("user"),
                         "cmd": match.group("cmd").strip(), "pid": int(match.group("pid"))})
    runs.sort(key=lambda r: r["stamp"])
    return runs


def summarise(runs):
    """Group runs by command, newest last."""
    groups = {}
    for run in runs:
        entry = groups.setdefault(run["cmd"], {"cmd": run["cmd"], "count": 0,
                                               "first": run["stamp"], "last": run["stamp"],
                                               "users": set()})
        entry["count"] += 1
        entry["first"] = min(entry["first"], run["stamp"])
        entry["last"] = max(entry["last"], run["stamp"])
        entry["users"].add(run["user"])
    out = []
    for entry in groups.values():
        entry["users"] = sorted(entry["users"])
        out.append(entry)
    out.sort(key=lambda e: e["last"], reverse=True)
    return out


def check_expected(summary, expected, now):
    rows = []
    for job in expected:
        name = job.get("name") or job.get("match") or "?"
        needle = job.get("match", "")
        max_gap = float(job.get("max_gap_hours", 26))
        matching = [e for e in summary if needle and needle in e["cmd"]]
        row = {"name": name, "match": needle, "max_gap_hours": max_gap,
               "runs": sum(e["count"] for e in matching),
               "last": max((e["last"] for e in matching), default=None),
               "ok": False, "problem": ""}
        if not matching:
            row["problem"] = "no run found in the log window"
        else:
            age = (now - row["last"]) / 3600.0
            row["age_hours"] = round(age, 1)
            if age > max_gap:
                row["problem"] = "last run %.1fh ago (limit %.1fh)" % (age, max_gap)
            else:
                row["ok"] = True
        rows.append(row)
    return rows


def fmt(stamp):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp))


def main():
    ap = argparse.ArgumentParser(description="Summarise what cron actually ran")
    ap.add_argument("--log", default="/var/log/syslog", help="cron log to read, default /var/log/syslog")
    ap.add_argument("--hours", type=float, default=24, help="how far back to look, default 24")
    ap.add_argument("--expect", help="JSON file with the jobs you expect to run")
    ap.add_argument("--top", type=int, default=0, help="only show the N commands run most recently")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    a = ap.parse_args()

    try:
        runs = parse_log(a.log, a.hours)
    except RuntimeError as e:
        print(e)
        return 2

    now = time.time()
    summary = summarise(runs)
    expected = []
    if a.expect:
        try:
            with open(a.expect, "r", encoding="utf-8") as f:
                config = json.load(f)
        except OSError as e:
            print("cannot read %s: %s" % (a.expect, e))
            return 2
        except ValueError as e:
            print("config %s is not valid JSON: %s" % (a.expect, e))
            return 2
        expected = config.get("jobs")
        if not isinstance(expected, list) or not expected:
            print("config %s needs a non-empty \"jobs\" list" % a.expect)
            return 2

    checks = check_expected(summary, expected, now) if expected else []
    failed = [c for c in checks if not c["ok"]]
    report = {
        "log": a.log,
        "hours": a.hours,
        "runs": len(runs),
        "commands": [{"cmd": e["cmd"], "count": e["count"], "users": e["users"],
                      "first": fmt(e["first"]), "last": fmt(e["last"])}
                     for e in (summary[:a.top] if a.top else summary)],
        "expected": checks,
        "ok": not failed,
    }

    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print("cron-digest: %s, last %.0f hours, %d run(s)" % (a.log, a.hours, len(runs)))
        shown = summary[:a.top] if a.top else summary
        for e in shown:
            print("  %3dx  %-28s last %s  %s" % (
                e["count"], ",".join(e["users"]), fmt(e["last"]), e["cmd"][:70]))
        if not summary:
            print("  no CMD lines found in that window")
        if checks:
            print("expected jobs")
            for c in checks:
                if c["ok"]:
                    print("  OK    %-22s %dx, last %s" % (c["name"], c["runs"], fmt(c["last"])))
                else:
                    print("  FAIL  %-22s %s" % (c["name"], c["problem"]))
        print("RESULT  %s" % ("OK" if report["ok"] else "PROBLEM"))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
