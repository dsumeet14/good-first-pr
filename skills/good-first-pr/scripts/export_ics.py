"""Export mentorship-program deadlines to an .ics calendar file. Standard library only.

Usage:
  python export_ics.py --programs <run>/programs.json --out <run>/deadlines.ics [--today YYYY-MM-DD] [--only GSoC,LFX]

Creates an all-day event on each deadline (with reminders 7 days and 1 day before) and one on each
"opens" date. Programs with no published date are skipped and listed on stdout.
Import the file into Google Calendar, Outlook or Apple Calendar.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import deadline_label, utf8_output  # noqa: E402


def esc(s):
    return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def fold(line):
    """RFC 5545: lines longer than 75 octets are folded with CRLF + space."""
    b = line.encode("utf-8")
    if len(b) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        e = ch.encode("utf-8")
        if len(cur) + len(e) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += e
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def event(uid, date, summary, desc, url, alarms):
    d = dt.date.fromisoformat(date)
    lines = [
        "BEGIN:VEVENT",
        "UID:%s@good-first-pr" % uid,
        "DTSTAMP:%s" % dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "DTSTART;VALUE=DATE:%s" % d.strftime("%Y%m%d"),
        "DTEND;VALUE=DATE:%s" % (d + dt.timedelta(days=1)).strftime("%Y%m%d"),
        "SUMMARY:%s" % esc(summary),
        "DESCRIPTION:%s" % esc(desc),
        "TRANSP:TRANSPARENT",
    ]
    if url and re.fullmatch(r"https?://[^\s\x00-\x1f\x7f]+", url):
        lines.append("URL:%s" % url)
    for days in alarms:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:%s" % esc(summary), "TRIGGER:-P%dD" % days, "END:VALARM"]
    lines.append("END:VEVENT")
    return lines


def main():
    utf8_output()
    ap = argparse.ArgumentParser()
    ap.add_argument("--programs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--today", default=dt.date.today().isoformat())
    ap.add_argument("--only", default="", help="comma-separated 'match' keys to include, e.g. GSoC,LFX")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today)
    data = json.load(open(a.programs, encoding="utf-8"))
    only = {x.strip().lower() for x in a.only.split(",") if x.strip()}
    cal = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//good-first-pr//program deadlines//EN", "CALSCALE:GREGORIAN",
           "METHOD:PUBLISH", "X-WR-CALNAME:Open-source program deadlines"]
    n, skipped = 0, []
    for p in data.get("programs", []):
        if only and p.get("match", "").lower() not in only:
            continue
        if not p.get("deadline"):
            skipped.append(p.get("name"))
            continue
        label = deadline_label(p["deadline"], today)
        if label == "Passed":
            skipped.append("%s (passed)" % p.get("name"))
            continue
        desc = "%s\nStatus on %s: %s\nConfidence: %s\nSource: %s\n(Dates change - re-check the source.)" % (
            p.get("note", ""), today.isoformat(), label, p.get("confidence", ""), p.get("source", ""))
        if p.get("deadline_time_utc"):
            desc = "Closes %s UTC.\n" % p["deadline_time_utc"] + desc
        uid = hashlib.sha1((p.get("name", "") + p["deadline"]).encode()).hexdigest()[:16]
        cal += event(uid, p["deadline"], "Deadline: " + p.get("name", ""), desc, p.get("source"), (7, 1))
        n += 1
        if p.get("opens") and dt.date.fromisoformat(p["opens"]) >= today:
            uid2 = hashlib.sha1((p.get("name", "") + p["opens"] + "open").encode()).hexdigest()[:16]
            cal += event(uid2, p["opens"], "Opens: " + p.get("name", ""), desc, p.get("source"), (3,))
            n += 1
    cal.append("END:VCALENDAR")
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(fold(l) for l in cal) + "\r\n")
    print("wrote %d events to %s" % (n, a.out))
    if skipped:
        print("not exported (no date yet or passed): " + "; ".join(skipped))


if __name__ == "__main__":
    main()
