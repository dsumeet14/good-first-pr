"""Clock, files, GitHub client and profile loading, shared by every scout.py command."""
import datetime as dt
import json
import os
import sys

from gh_client import GitHub, log

REF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "references")
INSIDER = {"OWNER", "MEMBER", "COLLABORATOR"}

_now = dt.datetime.now(dt.timezone.utc)


def now():
    """The run's clock. Always call it: --today changes it after the modules are imported."""
    return _now


def set_today(s):
    global _now
    if s:
        d = dt.date.fromisoformat(s)
        _now = dt.datetime(d.year, d.month, d.day, 12, 0, tzinfo=dt.timezone.utc)


def ts(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def days_ago(s):
    t = ts(s) if isinstance(s, str) else s
    return None if t is None else (_now - t).total_seconds() / 86400.0


def day(n):
    return (_now - dt.timedelta(days=n)).date().isoformat()


def jload(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsave(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def client(a):
    gh = GitHub(cache_dir=os.path.join(a.run, ".cache"), verbose=a.verbose)
    if not gh.authed:
        log("No GitHub token found (gh not logged in, no GITHUB_TOKEN). Running unauthenticated: "
            "60 requests/hour, no GraphQL. Results will be smaller and some repo-health numbers will be blank.")
    return gh


def load_profile(run):
    p = jload(os.path.join(run, "profile.json"))
    if not p:
        sys.exit("Missing %s/profile.json — write it first (schema in references/brief_template.md)." % run)
    p.setdefault("languages", {})
    p.setdefault("keywords", [])
    p.setdefault("dependencies", {})
    p.setdefault("min_stars", 300)
    p.setdefault("dep_min_stars", 100)
    p.setdefault("uses_ai", True)
    p.setdefault("os", "linux")
    p.setdefault("hours_per_week", 6)
    p.setdefault("disk_budget_gb", 20)
    p.setdefault("goal", "resume")
    p.setdefault("avoid_repos", [])
    p.setdefault("target_repos", [])
    p.setdefault("past_contrib_repos", [])
    return p


def ago(d):
    return "%dd ago" % d if d < 90 else "%d months ago" % round(d / 30.4) if d < 730 else "%.1f years ago" % (d / 365.0)


def fmt_hours(h):
    if h is None:
        return ""
    if h < 1:
        return "%d min" % max(1, round(h * 60))
    if h < 48:
        return "%.0fh" % h
    return "%.0fd" % (h / 24)
