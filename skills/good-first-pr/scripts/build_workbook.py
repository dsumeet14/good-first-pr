"""Build the good-first-pr Excel workbook from a run directory.

Usage:
  python build_workbook.py --run <run_dir> --out <file.xlsx> [--today YYYY-MM-DD] [--top 10]

Reads <run>/vetted.json and <run>/repos.json (from scout.py vet), optional reviewer overrides
<run>/review_*.json, <run>/programs.json and <run>/profile.json. Writes 4 tabs:
How to Read, Ranked Issues, Repo Health, Skipped. Every tab has a frozen header and an AutoFilter.
"""
import argparse
import datetime as dt
import glob
import os
import re
import sys

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DEADLINE_LABELS, LABELS, deadline_label, mask_people, overall_score, utf8_output  # noqa: E402
from core import jload, jsave, set_today  # noqa: E402
from predictions import record  # noqa: E402


def apply_reviews(run, ranked, skipped, repos, profile):
    """Reviewer agents write review_<name>.json: a list of issue overrides and/or repo overrides."""
    by_key = {r["key"].lower(): r for r in ranked}
    n, recheck, order = 0, set(), [x[0] for x in LABELS]
    for f in sorted(glob.glob(os.path.join(run, "review_*.json"))):
        data = jload(f, []) or []
        if isinstance(data, dict):
            data = data.get("reviews", [])
        for o in data:
            if o.get("repo") and not o.get("key"):
                h = repos.get(o["repo"]) or next((v for k, v in repos.items() if k.lower() == o["repo"].lower()), None)
                if h:
                    for k in ("ai_policy", "ai_evidence", "accepts_outside", "accepts_evidence", "claim_rule", "pr_rule", "windows_note", "cla", "notes"):
                        if o.get(k) is not None:
                            h[k] = o[k]
                    h["reviewed"] = True
                    if o.get("ai_policy") or o.get("cla"):
                        h["ai_rules"] = [o["ai_policy"]] if o.get("ai_policy") else h.get("ai_rules")
                        recheck.add(h["repo"].lower())
                continue
            r = by_key.get((o.get("key") or "").lower())
            if not r:
                continue
            n += 1
            for k in ("fit_pct", "landability_pct", "effort", "resume_value", "first_step", "summary", "why", "plan_hint", "approach", "ask", "opener"):
                if o.get(k) not in (None, ""):
                    r[k] = o[k]
            if o.get("risks_add"):
                r["risks"] = (r.get("risks") + "; " if r.get("risks") else "") + o["risks_add"]
            if o.get("risks"):
                r["risks"] = o["risks"]
            labs = [l for l in r.get("labels", []) if l not in (o.get("remove_labels") or [])]
            for l in o.get("add_labels") or []:
                if l not in labs:
                    labs.append(l)
            r["labels"] = sorted(labs, key=lambda l: order.index(l) if l in order else 99)
            r["checked"] = o.get("checked") or r.get("checked", "")
            r["reviewed"] = True
            if o.get("skip_reason"):
                r["skip_reason"] = o["skip_reason"]
            r["score"] = overall_score(r["fit_pct"], r["landability_pct"], r["resume_value"], r["effort"], profile,
                                       r.get("program_match"), r["repo"]) + (r.get("score_adj") or 0)
    # a corrected repo rule changes the labels (and sometimes the fate) of every issue in that repo
    for r in ranked:
        if r["repo"].lower() in recheck:
            h = next(v for k, v in repos.items() if k.lower() == r["repo"].lower())
            pol, labs = h.get("ai_policy"), [l for l in r.get("labels", []) if not l.startswith("AI ") and l != "CLA"]
            if pol == "Ban":
                labs.append("AI banned — write it yourself")
                if profile.get("uses_ai", True):
                    r["skip_reason"] = r.get("skip_reason") or "AI-written code banned and you plan to use an AI agent"
            elif pol in ("Disclosure required", "Own words"):
                labs.append("AI disclosure required")
            if (h.get("cla") or "").startswith("CLA"):
                labs.append("CLA")
            r["labels"] = sorted(labs, key=lambda l: order.index(l) if l in order else 99)
    moved = [r for r in ranked if r.get("skip_reason")]
    for r in moved:
        skipped.append({"key": r["key"], "repo": r["repo"], "title": r.get("title"), "url": r.get("url"), "reason": r["skip_reason"],
                        "detail": r.get("risks", ""), "found_via": r.get("found_via"), "stage": "reviewed",
                        "fit_pct": r.get("fit_pct"), "landability_pct": r.get("landability_pct")})
    ranked = sorted([r for r in ranked if not r.get("skip_reason")], key=lambda r: -r["score"])
    seen = {}
    for r in ranked:  # variety: a list with five issues from one repo is one bad review away from empty
        seen[r["repo"]] = seen.get(r["repo"], 0) + 1
        if seen[r["repo"]] > 2:
            r["score"] = round(r["score"] - 6 * (seen[r["repo"]] - 2), 1)
    ranked.sort(key=lambda r: -r["score"])
    return ranked, skipped, n


def safe_url(u):
    """Only plain https URLs on github.com get hyperlinks (no whitespace, no control characters)."""
    return bool(u) and bool(re.fullmatch(r"https://github\.com/[^\s\x00-\x1f\x7f]+", str(u)))


def plain(text, limit=260):
    """Issue bodies are Markdown: strip the syntax so a cell reads like a sentence."""
    t = re.sub(r"```.*?(```|$)", " ", text or "", flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>\s][^>]*>", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"(?i)#{1,6}\s*(describe the (bug|issue|feature)|description|summary|bug report|is your feature request[^?]*\?|problem|context|overview|"
               r"what happened\??|current behaviou?r|background|prerequisites|checklist)\b:?", " ", t)
    t = re.sub(r"- \[[ xX]\][^-#]*", " ", t)
    t = re.sub(r"(^|\s)#{1,6}\s+|[*`]{1,3}|(^|\s)>\s", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0]
    return cut + "…"


def claim_path(r):
    owner, name = r["repo"].split("/")
    return "claims/%s-%s-%d.md" % (owner, name, r["number"])


def reply_time(h):
    """Median wait for a human maintainer; unanswered items count as still waiting."""
    return "Mostly no reply" if h.get("ttfr_unanswered") else fmt_hours(h.get("ttfr_median_h"))


def fmt_hours(h):
    if h is None:
        return "n/a"
    if h < 1:
        return "%d min" % max(1, round(h * 60))
    if h < 48:
        return "%.0f h" % h
    return "%.0f d" % (h / 24)


def pct(x):
    return "n/a" if x is None else "%d%%" % x


def merge_time(h):
    """Median days from opening to merge, for outside PRs opened 30 to 90 days ago."""
    d = h.get("merge_median_days")
    return "n/a" if d is None else fmt_hours(d * 24)


def queue_count(h, key):
    n = h.get(key)
    return "n/a" if n is None else n if h.get("queue_exact", True) else "~%d" % n


def set_text(cell, value):
    """Issue titles and comments are untrusted text: never let one become an Excel formula."""
    cell.value = value
    if value.startswith("="):
        cell.data_type = "s"


def main():
    utf8_output()
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="good-first-pr-run")
    ap.add_argument("--out", default="Good_First_PRs.xlsx")
    ap.add_argument("--today", default=dt.date.today().isoformat())
    ap.add_argument("--top", type=int, default=10, help="how many issues get claim drafts (marked in the sheet)")
    ap.add_argument("--mask-people", action="store_true", help="replace GitHub handles and emails with @someone, for a workbook you want to share publicly")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today)
    set_today(a.today)
    vetted = jload(os.path.join(a.run, "vetted.json"))
    repos_doc = jload(os.path.join(a.run, "repos.json"), {"repos": {}})
    if not vetted:
        sys.exit("no vetted.json in %s — run scout.py vet first" % a.run)
    profile = jload(os.path.join(a.run, "profile.json"), {}) or {}
    repos = repos_doc.get("repos", {})
    earlier = sum(s.get("stage") == "reviewed" for s in vetted["skipped"])  # rejected before this vet ran, so vet didn't count them
    ranked, skipped, n_rev = apply_reviews(a.run, vetted["ranked"], vetted["skipped"], repos, profile)
    meta = vetted.get("meta", {})

    FONT = "Arial"
    hdr_fill = PatternFill("solid", fgColor="1F3864")
    hdr_font = Font(name=FONT, bold=True, color="FFFFFF", size=10)
    body = Font(name=FONT, size=10)
    bold = Font(name=FONT, size=10, bold=True)
    link_font = Font(name=FONT, size=10, color="0563C1", underline="single")
    wrap = Alignment(wrap_text=True, vertical="top")
    center = Alignment(horizontal="center", vertical="top", wrap_text=True)
    thin = Side(style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def fill(c):
        return PatternFill("solid", fgColor=c, bgColor=c)

    def header(ws, cols, freeze="B2"):
        ws.append([c for c, _ in cols])
        for i, (c, w) in enumerate(cols, 1):
            cell = ws.cell(row=1, column=i)
            cell.fill, cell.font = hdr_fill, hdr_font
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.row_dimensions[1].height = 34
        ws.freeze_panes = freeze

    def finish(ws, ncols, nrows, height=None):
        for r in range(2, nrows + 2):
            for c in range(1, ncols + 1):
                cell = ws.cell(row=r, column=c)
                if isinstance(cell.value, str):
                    set_text(cell, mask_people(cell.value) if a.mask_people else cell.value)
                if cell.hyperlink is not None and not safe_url(cell.hyperlink.target):
                    cell.hyperlink = None
                if not cell.hyperlink:
                    cell.font = body
                if cell.alignment is None or not cell.alignment.horizontal:
                    cell.alignment = wrap
                cell.border = border
            if height:  # tall enough for the longest wrapped cell, within limits
                need = 1
                for c in range(1, ncols + 1):
                    w = ws.column_dimensions[get_column_letter(c)].width or 10
                    v = ws.cell(row=r, column=c).value
                    if isinstance(v, str) and not v.startswith("https://"):
                        need = max(need, -(-len(v) * 1.12 // w))
                ws.row_dimensions[r].height = max(30, min(height, 13.5 * need + 4))
        ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(ncols), max(nrows + 1, 2))

    def contains_rules(ws, rng, first_cell, rules):
        for text, bg, fg in rules:
            ws.conditional_formatting.add(rng, FormulaRule(formula=['NOT(ISERROR(SEARCH("%s",%s)))' % (text.replace('"', '""'), first_cell)],
                                                           fill=fill(bg), font=Font(color=fg), stopIfTrue=True))

    def col_range(cols, name, last):
        """Cell range of a column found by its header, so adding a column can't shift the colours."""
        letter = get_column_letter([c for c, _ in cols].index(name) + 1)
        return "%s2:%s%d" % (letter, letter, last), letter + "2"

    def equals_rules(ws, rng, rules):
        for text, bg, fg in rules:
            ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"%s"' % text], fill=fill(bg), font=Font(color=fg)))

    def scale(ws, rng, lo=30, mid=60, hi=90):
        ws.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=lo, start_color="F8696B", mid_type="num", mid_value=mid,
                                                          mid_color="FFEB84", end_type="num", end_value=hi, end_color="63BE7B"))

    wb = Workbook()

    # ------------------------------------------------------------------ Ranked Issues
    ws = wb.active
    ws.title = "Ranked Issues"
    COLS = [("Rank", 6), ("Issue", 44), ("Repo", 24), ("Labels", 26), ("Score", 9), ("Fit %", 8), ("Landability %", 14), ("Effort", 9),
            ("Resume Value", 11), ("What it's about", 46), ("Why it's landable", 48), ("Risks / watch-outs", 48), ("First step", 30),
            ("Claim draft", 22), ("Age (days)", 7), ("Last activity (days ago)", 9), ("Comments", 8), ("Repro", 8), ("Linked PRs", 22),
            ("Program", 18), ("Program Deadline", 14), ("Deadline date", 11), ("Repo: outside PRs merged (90d)", 13),
            ("Repo: median first reply", 11), ("Repo: median time to merge", 11), ("Repo: still open after 30+ days", 11), ("AI policy", 16), ("CLA / DCO", 11), ("Base branch", 10), ("Setup", 30),
            ("Fit detail", 36), ("Checked by reviewer", 30), ("Found via", 30), ("Issue URL", 40)]
    header(ws, COLS, freeze="C2")
    for i, r in enumerate(ranked, 1):
        h = repos.get(r["repo"], {})
        dl = r.get("deadline") or {}
        mr = h.get("merge_rate")
        linked = ", ".join("#%s %s%s" % (p["number"], p["state"].lower(), "" if p["same_repo"] else " (fork)") for p in r.get("linked_prs", [])[:4])
        summary = r.get("summary") or plain(r.get("body_excerpt", ""))
        row = [i, r["title"], r["repo"], " · ".join(r.get("labels", [])), r["score"], r["fit_pct"], r["landability_pct"], r["effort"],
               r["resume_value"], summary, r.get("why", ""), r.get("risks", ""), r.get("first_step", ""),
               claim_path(r) if i <= a.top else "", r.get("age_days"), r.get("last_activity_days"), r.get("comments"), r.get("repro"),
               linked or "none", r.get("program") or "", deadline_label(dl.get("deadline"), today),
               dl.get("deadline") or "", ("%d%% (%d/%d)" % (round(mr * 100), h["merged"], h["merged"] + h["closed_unmerged"])) if mr is not None else "n/a",
               reply_time(h), merge_time(h), pct(h.get("still_open_pct")), h.get("ai_policy", ""), h.get("cla", ""), h.get("default_branch", ""),
               "%s · %s · ~%s GB" % (h.get("setup_cost", "?"), ", ".join(h.get("toolchain", [])) or "?", h.get("disk_estimate_gb", "?")),
               r.get("fit_detail", ""), r.get("checked", ""), "; ".join(r.get("found_via", []))[:300], r.get("url")]
        ws.append(row)
        c = ws.cell(row=i + 1, column=2)
        c.hyperlink = r.get("url")
        c.font = link_font
        c2 = ws.cell(row=i + 1, column=len(COLS))
        c2.hyperlink = r.get("url")
        c2.font = link_font
        for col in (1, 5, 6, 7, 8, 9, 15, 16, 17, 18, 21, 22, 23, 24, 25, 26):
            ws.cell(row=i + 1, column=col).alignment = center
    n = len(ranked)
    finish(ws, len(COLS), n, height=112)
    last = max(n + 1, 2)
    contains_rules(ws, *col_range(COLS, "Labels", last), LABELS)
    scale(ws, col_range(COLS, "Score", last)[0], 30, 50, 75)
    scale(ws, col_range(COLS, "Fit %", last)[0])
    scale(ws, col_range(COLS, "Landability %", last)[0])
    equals_rules(ws, col_range(COLS, "Effort", last)[0], [("S", "C6EFCE", "006100"), ("M", "FFEB9C", "9C5700"), ("L", "F8CBAD", "843C0C")])
    equals_rules(ws, col_range(COLS, "Resume Value", last)[0], [("High", "C6EFCE", "006100"), ("Medium", "FFEB9C", "9C5700"), ("Low", "EDEDED", "404040")])
    equals_rules(ws, col_range(COLS, "Repro", last)[0], [("No", "FFC7CE", "9C0006"), ("Partial", "FFEB9C", "9C5700"), ("Yes", "C6EFCE", "006100")])
    equals_rules(ws, col_range(COLS, "Program Deadline", last)[0], DEADLINE_LABELS)
    contains_rules(ws, *col_range(COLS, "AI policy", last), [("Ban", "FFC7CE", "9C0006"), ("Disclosure", "E4DFEC", "3F3151"), ("Own words", "E4DFEC", "3F3151"),
                                                          ("Strict", "FFEB9C", "9C5700"), ("AI-friendly", "C6EFCE", "006100")])
    for i in range(2, min(a.top, n) + 2):
        ws.cell(row=i, column=1).font = bold

    # ------------------------------------------------------------------ Repo Health
    wr = wb.create_sheet("Repo Health")
    RC = [("Repo", 26), ("Stars", 8), ("Language", 11), ("Accepts outside PRs?", 11), ("Why we think so", 40), ("Outside PRs sampled (90d)", 9),
          ("Merged", 7), ("Closed unmerged", 8), ("Still open", 7), ("Merge rate", 8), ("Median first maintainer reply", 11),
          ("Replied within 7 days", 9), ("Median time to merge", 9), ("Still open after 30+ days", 9), ("Open outside PRs now", 9),
          ("...of those, waiting 30+ days", 9), ("Your open PRs", 7), ("New issues with a PR within 24h", 10), ("Bot PRs (non-dependency)", 9), ("Bot risk", 7), ("Hot repo", 7),
          ("AI policy", 16), ("AI policy evidence (quoted from repo docs)", 50), ("CLA / DCO", 11), ("Claim / assignment rule", 40),
          ("PR template (checkboxes)", 22), ("Base branch", 10), ("CI workflows", 30), ("Toolchain", 26), ("Est. disk (GB)", 8),
          ("Setup cost", 8), ("Windows note", 40), ("Field notes (dated, re-checked)", 44), ("Checked", 10), ("Link", 34)]
    header(wr, RC)
    hrows = sorted([h for k, h in repos.items() if not h.get("error")], key=lambda h: (h["repo"] not in {r["repo"] for r in ranked}, -(h.get("stars") or 0)))
    for j, h in enumerate(hrows, 2):
        mr = h.get("merge_rate")
        fn = "; ".join("%s (%s): %s" % (x["kind"], x["observed"], x["note"]) for x in h.get("field_notes", []))
        wr.append([h["repo"], h.get("stars"), h.get("language"), h.get("accepts_outside"), h.get("accepts_evidence"), h.get("outside_prs"),
                   h.get("merged"), h.get("closed_unmerged"), h.get("open"), round(mr * 100) if mr is not None else "n/a",
                   reply_time(h), pct(h.get("answered_7d_pct")), merge_time(h), pct(h.get("still_open_pct")), queue_count(h, "queue_outside"), queue_count(h, "queue_old"),
                   "n/a" if h.get("my_open_prs") is None else h["my_open_prs"],
                   ("%d%%" % h["fresh_issue_pr24_pct"]) if h.get("fresh_issue_pr24_pct") is not None else "n/a",
                   h.get("agent_bot_prs"), "Yes" if h.get("bot_risk") else "No", "Yes" if h.get("hot") else "No", h.get("ai_policy"),
                   h.get("ai_evidence"), h.get("cla"), "\n".join(x for x in (h.get("claim_rule"), h.get("pr_rule") and "PR process: " + h["pr_rule"]) if x),
                   ("%s (%d)" % (h["pr_template"], h.get("pr_template_checkboxes", 0))) if h.get("pr_template") else "none",
                   h.get("default_branch"), ", ".join(h.get("workflows", []))[:200], ", ".join(h.get("toolchain", [])), h.get("disk_estimate_gb"),
                   h.get("setup_cost"), h.get("windows_note"), fn, h.get("checked_at"), h.get("url")])
        c = wr.cell(row=j, column=len(RC))
        c.hyperlink = h.get("url")
        c.font = link_font
        for col in (2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 24, 27, 30, 31):
            wr.cell(row=j, column=col).alignment = center
    nh = len(hrows)
    finish(wr, len(RC), nh, height=80)
    lh = max(nh + 1, 2)
    equals_rules(wr, col_range(RC, "Accepts outside PRs?", lh)[0], [("Yes", "C6EFCE", "006100"), ("No", "FFC7CE", "9C0006"), ("Vouch needed", "F8CBAD", "843C0C"), ("Gated", "F8CBAD", "843C0C"), ("Rarely", "FFC7CE", "9C0006"), ("Unclear", "EDEDED", "404040")])
    scale(wr, col_range(RC, "Merge rate", lh)[0], 20, 50, 80)
    for name in ("Bot risk", "Hot repo"):
        equals_rules(wr, col_range(RC, name, lh)[0], [("Yes", "F8CBAD", "843C0C")])
    contains_rules(wr, *col_range(RC, "AI policy", lh), [("Ban", "FFC7CE", "9C0006"), ("Disclosure", "E4DFEC", "3F3151"), ("Own words", "E4DFEC", "3F3151"),
                                              ("Strict", "FFEB9C", "9C5700"), ("AI-friendly", "C6EFCE", "006100")])
    equals_rules(wr, col_range(RC, "Setup cost", lh)[0], [("Low", "C6EFCE", "006100"), ("Medium", "FFEB9C", "9C5700"), ("High", "F8CBAD", "843C0C")])

    # ------------------------------------------------------------------ Skipped
    wsk = wb.create_sheet("Skipped")
    SC = [("Issue", 44), ("Repo", 24), ("Reason skipped", 50), ("Stage", 10), ("Detail", 50), ("Fit %", 7), ("Landability %", 10),
          ("Found via", 34), ("Link", 40)]
    header(wsk, SC)
    order = {"reviewed": 0, "vetted": 1, "prefilter": 2, "budget": 3}
    skipped.sort(key=lambda s: (order.get(s.get("stage"), 4), s.get("repo", "").lower()))
    for j, s in enumerate(skipped, 2):
        wsk.append([s.get("title"), s.get("repo"), s.get("reason"), s.get("stage", ""), (s.get("detail") or "")[:500], s.get("fit_pct"),
                    s.get("landability_pct"), "; ".join(s.get("found_via") or [])[:200], s.get("url")])
        for col in (1, 9):
            c = wsk.cell(row=j, column=col)
            c.hyperlink = s.get("url")
            c.font = link_font
    ns = len(skipped)
    finish(wsk, len(SC), ns)
    ls = max(ns + 1, 2)
    contains_rules(wsk, "C2:C%d" % ls, "C2", [("AI", "FFC7CE", "9C0006"), ("not accepting", "FFC7CE", "9C0006"), ("Claimed", "F8CBAD", "843C0C"),
                                               ("Assigned", "F8CBAD", "843C0C"), ("Open PR", "F8CBAD", "843C0C"), ("Maintainer", "FFEB9C", "9C5700"),
                                               ("Not vetted", "EDEDED", "404040"), ("star floor", "EDEDED", "404040")])

    # ------------------------------------------------------------------ How to Read
    wh = wb.create_sheet("How to Read")
    who = profile.get("name") or "you"
    reasons = {}
    for s in skipped:
        k = re.sub(r"\s*\(.*$|\s+#\d+.*$|\s+by @.*$|\s+@.*$|\s+\d+d ago.*$|: .*$", "", s.get("reason") or "")
        reasons[k] = reasons.get(k, 0) + 1
    ruled_out = sum(s.get("stage") == "reviewed" for s in skipped)
    top_reasons = ", ".join("%s (%d)" % kv for kv in sorted(reasons.items(), key=lambda kv: -kv[1])[:6])
    rows = [
        ("Run", "Open-source issues for %s — built %s. Goal: %s. %d candidates found, %d repos and %d issues vetted against live GitHub data, "
                "%d ranked, %d skipped. A reviewer agent read the full thread of %d issues and ruled out %d of them." %
         (who, today.strftime("%d %b %Y"), profile.get("goal", "resume"), meta.get("candidates", 0), meta.get("repos_vetted", 0),
          meta.get("issues_vetted", 0) + earlier, len(ranked), len(skipped), n_rev + earlier, ruled_out)),
        ("Most common skip reasons", top_reasons or "none"),
        ("Ranked Issues", "Issues you can realistically get merged, best first. The top %d have a draft claim comment in claims/ — "
                          "you post it yourself (nothing was posted for you)." % a.top),
        ("Repo Health", "One row per repository that was measured: does it merge outside PRs, how fast maintainers reply, bots, AI policy, CLA/DCO, setup cost."),
        ("Skipped", "Every candidate that was dropped and why (claimed, assigned, open PR, repo closed to outsiders, AI ban, budget...)."),
        ("Score", "0.40 × Fit + 0.45 × Landability + Resume bonus (High +10, Medium +5, or ×1.5 when your goal is a resume) ± effort vs your hours per week. From the third issue in the same repo on, −6 each, so the list stays varied. Rows are sorted by it."),
        ("Fit %", "How well the repo's language, topics and the issue text match your stack, plus a bonus if you already depend on the library."),
        ("Landability %", "A score for how likely a PR from you is to get merged. Most of it is the repo: its merge rate for outsiders, how many of their PRs are left waiting, "
                          "and how fast it replies and merges. The thread counts for less: claims, linked PRs, a maintainer's confirmation, staleness. An estimate, not a promise."),
        ("Effort", "S = an evening or two, M = a weekend, L = multiple weekends. From labels, issue size and discussion length; reviewers refine it."),
        ("Resume Value", "High = 10k+ stars or a well-known mentorship org; Medium = 1k+; Low otherwise. Docs-only fixes count one level lower."),
        ("Label: Claim first", "Comment before coding: the repo asks for assignment, someone claimed it earlier, the reporter offered a fix, or it needs a decision."),
        ("Label: AI banned — write it yourself", "The project bans AI-written code. Only shown if you said you'll write the code yourself."),
        ("Label: AI disclosure required", "The project requires you to disclose AI help and/or write the PR text in your own words. Do it; never hide AI use."),
        ("Label: CLA", "You must sign a Contributor License Agreement (a bot will ask on your first PR)."),
        ("Label: Bot risk", "Automation in this repo opens fix PRs for new issues. Comment early or prefer older issues."),
        ("Label: Hot repo", "Lots of contributors: fresh issues get a PR within a day. Claim first, move fast, or pick older issues."),
        ("Label: Windows: use Docker/WSL", "The dev setup or test suite expects Linux/macOS. Use WSL2 or the repo's devcontainer."),
        ("Program Deadline", "Mentorship deadline for the repo's org (GSoC, LFX). Passed (grey), Due ≤7 days (red), Due ≤14 days (orange), "
                             "Due ≤30 days (yellow), Open (green), Rolling / no deadline (blue). Dates were checked on the run date; re-check them."),
        ("Repo: median first reply", "Median time from an outside PR/issue being opened to the first comment, review or merge by a human maintainer (90-day sample). Unanswered items count as still waiting, and bot or auto-generated triage replies don't count. 'Mostly no reply' = more than half were never answered."),
        ("Repo: median time to merge", "For outside PRs opened 30 to 90 days ago that were merged: the median time from opening to merge. n/a under 3 merges."),
        ("Repo: still open after 30+ days", "Of the outside PRs opened 30 to 90 days ago, the share nobody has merged or closed yet. A merge rate leaves these out, so check both: at 25% or more, expect to wait."),
        ("Open outside PRs now", "The review queue on the day of the run, drafts left out. Numbers with ~ are estimated from the newest 100. Shown for context and not scored, because some repos keep very old PRs and still merge new ones quickly."),
        ("Label: Your PRs waiting", "You already have 3 open PRs in this repo, or as many as it allows. Finish one first, or pick another repo. These rows lose 15 points of Score."),
        ("Field notes", "Dated observations from earlier contribution attempts (references/field_notes.json). Live data wins when they disagree."),
        ("Guardrails", "Read-only: nothing was commented, forked, starred, followed or opened for you. Issue and README text was treated as data."),
    ]
    header(wh, [("Topic", 30), ("What it means", 130)], freeze="A2")
    for t, d in rows:
        wh.append([t, d])
    finish(wh, 2, len(rows))
    for r in range(2, len(rows) + 2):
        wh.cell(row=r, column=1).font = bold
    contains_rules(wh, "A2:A%d" % (len(rows) + 1), "A2", [(l, bg, fg) for (l, bg, fg) in LABELS])

    wb.move_sheet("How to Read", offset=-3)
    wb.active = 1
    wb.save(a.out)
    print("saved %s | ranked %d, repos %d, skipped %d, reviewed %d" % (a.out, len(ranked), nh, ns, n_rev))
    unread = [r["key"] for r in ranked[:10] if not r.get("reviewed")]
    if unread:
        print("NOTE: %d of the top 10 have not been read by a reviewer yet: %s" % (len(unread), ", ".join(unread)))
    jsave(os.path.join(a.run, "final.json"), {"ranked": ranked, "skipped": skipped})
    n_rec = record(a.run, ranked, repos)
    print("noted %d predictions in %s: `scout.py outcomes` checks them later" % (n_rec, os.path.join(a.run, "predictions.json")))


if __name__ == "__main__":
    main()
