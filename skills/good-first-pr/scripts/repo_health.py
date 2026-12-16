"""How a repo treats outside contributors: merge rate, reply time, bots, AI policy, CLA, claim rules, setup cost."""
import collections
import math
import re
import statistics

from core import INSIDER, day, days_ago, now, ts
from rules import (
    AGENT_BOT_RX, AI_PR_REMARK_RX, AI_TERM, CLA_BOT, CLA_RX, CLOSED_RX, DCO_RX, GATE_ASSIGN_RX, GATE_ISSUE_RX, GATE_LABEL_RX, GATE_RX,
    GATE_TEMPLATE_RX, MERGED_ELSEWHERE_RX, PR_PROCESS_RX, SERVICE_NAMES, SERVICE_RX, STALE_RX, VOUCH_RX, WIN_RX, bot_name, claim_rule,
    classify_ai_policy, is_auto_text, is_bot, pr_limit, sentence_around)

PR_HEALTH_Q = """
query($q:String!) {
  search(query:$q, type:ISSUE, first:50) {
    issueCount
    nodes {
      ... on PullRequest {
        number createdAt closedAt mergedAt state isDraft authorAssociation
        author { login __typename }
        comments(first: 10) { nodes { author { login __typename } authorAssociation createdAt body } }
        lastComments: comments(last: 3) { nodes { author { login __typename } authorAssociation body } }
        reviews(first: 8) { nodes { author { login __typename } authorAssociation createdAt } }
      }
    }
  }
}"""

ISSUE_HEALTH_Q = """
query($q:String!) {
  search(query:$q, type:ISSUE, first:50) {
    issueCount
    nodes {
      ... on Issue {
        number createdAt closedAt state authorAssociation
        author { login __typename }
        comments(first: 8) { nodes { author { login __typename } authorAssociation createdAt body } }
        timelineItems(first: 6, itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT]) {
          nodes {
            __typename
            ... on CrossReferencedEvent { createdAt source { __typename ... on PullRequest { createdAt authorAssociation author { login __typename } repository { nameWithOwner } } } }
            ... on ConnectedEvent { createdAt subject { __typename ... on PullRequest { createdAt authorAssociation author { login __typename } repository { nameWithOwner } } } }
          }
        }
      }
    }
  }
}"""

# two counts in one call: every open PR, and the ones opened more than a month ago
QUEUE_Q = """
query($all:String!, $old:String!) {
  all: search(query:$all, type:ISSUE, first:100) { issueCount nodes { ... on PullRequest { createdAt authorAssociation author { login __typename } } } }
  old: search(query:$old, type:ISSUE, first:100) { issueCount nodes { ... on PullRequest { createdAt authorAssociation author { login __typename } } } }
}"""


def first_insider(node, created):
    ts_list = []
    for conn in ("comments", "reviews"):
        for c in ((node.get(conn) or {}).get("nodes") or []):
            if c.get("authorAssociation") in INSIDER and not is_bot(c.get("author")) and not is_auto_text(c.get("body")) and \
                    (c.get("author") or {}).get("login") != (node.get("author") or {}).get("login"):
                t = ts(c.get("createdAt"))
                if t:
                    ts_list.append(t)
    if node.get("mergedAt"):
        ts_list.append(ts(node["mergedAt"]))
    if not ts_list:
        return None
    return (min(ts_list) - created).total_seconds() / 3600.0


def repo_docs(gh, full):
    """Fetch the contributor-facing docs once. Returns dict of name -> text plus file listings."""
    owner, name = full.split("/")
    root = gh.get("/repos/%s/contents/" % full) or []
    dotgh = gh.get("/repos/%s/contents/.github" % full) or []
    docs_dir = gh.get("/repos/%s/contents/docs" % full) or []
    names = {x.get("name"): x.get("path") for x in root if isinstance(x, dict)}
    gh_names = {x.get("name"): x.get("path") for x in dotgh if isinstance(x, dict)}
    doc_names = {x.get("name"): x.get("path") for x in docs_dir if isinstance(x, dict)}
    out = {"_root": sorted(names), "_dotgithub": sorted(gh_names), "_files": {}}

    def grab(label, path):
        if path and label not in out["_files"]:
            txt = gh.get_raw_file(owner, name, path)
            if txt:
                out["_files"][label] = (path, txt[:200000])

    for cands, label in ((["CONTRIBUTING.md", "CONTRIBUTING.rst", "CONTRIBUTING", "contributing.md", "CONTRIBUTING.txt"], "contributing"),
                         (["pull_request_template.md", "PULL_REQUEST_TEMPLATE.md", "PULL_REQUEST_TEMPLATE"], "pr_template")):
        for c in cands:
            p = gh_names.get(c) or names.get(c) or doc_names.get(c)
            if p:
                grab(label, p)
                break
    for listing in (names, gh_names, doc_names):
        for n, p in listing.items():
            if re.search(r"(?i)^(ai[-_ ]?(policy|usage|contributions?|guidelines?)|llm[-_ ]?policy|ai\.md|generative[-_]ai)", n or ""):
                grab("ai_policy", p)
    if "PULL_REQUEST_TEMPLATE" in gh_names and "pr_template" not in out["_files"]:
        sub = gh.get("/repos/%s/contents/.github/PULL_REQUEST_TEMPLATE" % full) or []
        for x in sub[:1]:
            grab("pr_template", x.get("path"))
    for n in ("README.md", "README.rst", "README"):
        if n in names:
            grab("readme", names[n])
            break
    for n in ("dco.yml", "dco.yaml"):
        if n in gh_names:
            out["_files"]["dco_config"] = (gh_names[n], "dco")
    wf = gh.get("/repos/%s/contents/.github/workflows" % full) or []
    out["_workflows"] = [x.get("name") for x in wf if isinstance(x, dict)]
    return out


def setup_estimate(info, root, profile):
    r = set(root)
    tools, disk = [], 0.0
    size_gb = (info.get("size") or 0) / 1024.0 / 1024.0
    disk += size_gb * 1.6
    mono = bool(r & {"turbo.json", "nx.json", "pnpm-workspace.yaml", "lerna.json", "rush.json"})
    if "package.json" in r:
        pm = "pnpm" if "pnpm-lock.yaml" in r else "yarn" if "yarn.lock" in r else "bun" if ({"bun.lockb", "bun.lock"} & r) else "npm"
        tools.append("Node/%s%s" % (pm, " monorepo" if mono else ""))
        disk += 2.5 if mono else 0.8
    if r & {"pyproject.toml", "setup.py", "requirements.txt", "setup.cfg", "uv.lock", "poetry.lock"}:
        tools.append("Python" + (" (uv)" if "uv.lock" in r else " (poetry)" if "poetry.lock" in r else ""))
        disk += 0.8
    if "Cargo.toml" in r:
        tools.append("Rust")
        disk += 3.0
    if "go.mod" in r:
        tools.append("Go")
        disk += 1.0
    if r & {"pom.xml", "build.gradle", "build.gradle.kts", "gradlew"}:
        tools.append("JVM")
        disk += 1.5
    if r & {"CMakeLists.txt", "meson.build", "configure.ac"}:
        tools.append("C/C++ build")
        disk += 2.0
    if r & {"Gemfile"}:
        tools.append("Ruby")
        disk += 0.5
    if r & {"composer.json"}:
        tools.append("PHP")
        disk += 0.5
    docker = bool(r & {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"})
    if docker:
        tools.append("Docker Compose")
        disk += 2.0
    if ".devcontainer" in r:
        tools.append("devcontainer")
    if "flake.nix" in r:
        tools.append("Nix")
    disk = round(max(disk, 0.3), 1)
    level = "High" if disk > 6 or (mono and docker) or len([t for t in tools if t not in ("devcontainer", "Nix")]) >= 4 else \
        "Medium" if disk > 2 or mono or docker else "Low"
    return tools, disk, level, mono


def is_outside(x):
    return x.get("authorAssociation") not in INSIDER and not is_bot(x.get("author"))


def sample_window(gh, query, full, kind, lo, hi, split=True):
    """What was opened between `lo` and `hi` days ago. If GitHub times out on it, tries again in two halves.
    Returns (items, how many there were, days that could not be read)."""
    d = gh.graphql(query, {"q": "repo:%s is:%s created:%s..%s sort:created-desc" % (full, kind, day(lo), day(hi))})
    if d and d.get("search"):
        return [n for n in d["search"].get("nodes") or [] if n], d["search"].get("issueCount") or 0, 0
    if not split:
        return [], 0, lo - hi + 1
    mid = (lo + hi) // 2
    older, n1, gap1 = sample_window(gh, query, full, kind, lo, mid, split=False)
    newer, n2, gap2 = sample_window(gh, query, full, kind, mid - 1, hi, split=False)
    return newer + older, n1 + n2, gap1 + gap2


def sample_items(gh, full):
    """PRs and issues from windows spread over the last 90 days.
    Returns (prs, issues, how many PRs were opened in that time, days of PRs that could not be read)."""
    prs, issues, total, gap = [], [], 0, 0
    if gh.authed:
        for lo, hi in ((90, 60), (60, 30), (30, 7)):
            found, n, missing = sample_window(gh, PR_HEALTH_Q, full, "pr", lo, hi)
            prs, total, gap = prs + found, total + n, gap + missing
        for lo, hi in ((60, 30), (30, 3)):
            issues += sample_window(gh, ISSUE_HEALTH_Q, full, "issue", lo, hi)[0]
        # the windows share their border days: count each PR and issue once
        return list({p["number"]: p for p in prs}.values()), list({i["number"]: i for i in issues}.values()), total, gap
    for p in gh.get("/repos/%s/pulls" % full, {"state": "all", "sort": "created", "direction": "desc", "per_page": 100}) or []:
        if days_ago(p.get("created_at")) and 7 <= days_ago(p["created_at"]) <= 90:
            prs.append({"number": p["number"], "createdAt": p["created_at"], "closedAt": p.get("closed_at"), "mergedAt": p.get("merged_at"),
                        "state": "MERGED" if p.get("merged_at") else (p.get("state") or "").upper(), "authorAssociation": p.get("author_association"),
                        "author": {"login": (p.get("user") or {}).get("login"), "__typename": "Bot" if (p.get("user") or {}).get("type") == "Bot" else "User"}})
    return prs, issues, len(prs), 0


def outside_only(prs):
    """PRs from real outsiders. Staff with private org membership look like outsiders, but someone opening 1 in 10 sampled PRs isn't a newcomer."""
    outside = [p for p in prs if is_outside(p)]
    per_author = collections.Counter((p.get("author") or {}).get("login") for p in outside)
    staff = {k for k, n in per_author.items() if n >= 6 and n >= 0.1 * len(prs)}
    return [p for p in outside if (p.get("author") or {}).get("login") not in staff], staff


def staff_comments(p):
    for conn in ("comments", "lastComments"):
        for c in ((p.get(conn) or {}).get("nodes") or []):
            if c.get("authorAssociation") in INSIDER or is_bot(c.get("author")):
                yield c.get("body") or ""


def sort_outcomes(outside):
    """Splits outside PRs into merged, closed, gated (closed by a rule, not on merit) and open."""
    r = {"merged": [], "closed": [], "gated": [], "open": [], "elsewhere": 0, "gate_quotes": []}
    for p in outside:
        if p.get("mergedAt"):
            r["merged"].append(p)
        elif p.get("state") == "CLOSED":
            bodies = list(staff_comments(p))
            if any(MERGED_ELSEWHERE_RX.search(b) for b in bodies):
                r["merged"].append(p)  # merged via Gerrit / a maintainer's commit, then closed on GitHub
                r["elsewhere"] += 1
                continue
            g = next((b for b in bodies if GATE_RX.search(b) and not STALE_RX.search(b)), None)
            if g:
                r["gated"].append(p)
                r["gate_quotes"].append(g)
            else:
                r["closed"].append(p)
        elif p.get("state") == "OPEN":
            r["open"].append(p)
    return r


def pr_gate(out, n_outside):
    """The rule automation closes PRs for. Returns (rule, label the issue needs, kind)."""
    if len(out["gated"]) < 2:
        return "", "", ""
    q = re.sub(r"<!--.*?-->", " ", out["gate_quotes"][0], flags=re.S)
    rule = sentence_around(q, GATE_RX.search(q) or re.search(r"\S", q), 240)
    kind = "assign" if GATE_ASSIGN_RX.search(q) else "template" if GATE_TEMPLATE_RX.search(rule) else "issue" if GATE_ISSUE_RX.search(q) else "other"
    lm = GATE_LABEL_RX.search(q)
    # a one-off rule ("no new packages") that hits a few PRs is not a gate on ordinary fixes
    if kind == "other" and len(out["gated"]) < 0.25 * max(1, n_outside):
        return "", "", ""
    return rule, (lm.group(1) if lm else "").strip(), kind


def merge_speed(out):
    """How long outside PRs wait, from the ones opened 30 to 90 days ago: newer ones haven't had their chance yet.

    A quick "thanks" can be followed by weeks of silence, and a merge rate only counts PRs somebody decided. So this also
    reports how many were still open. Nothing is shown for small samples.
    """
    def old(key):
        return [p for p in out[key] if (days_ago(p.get("createdAt")) or 0) >= 30]
    merged, n = old("merged"), len(old("merged")) + len(old("closed")) + len(old("open"))
    waits = [(ts(p.get("mergedAt") or p.get("closedAt")) - ts(p["createdAt"])).total_seconds() / 86400 for p in merged if p.get("mergedAt") or p.get("closedAt")]
    return {"merge_median_days": round(statistics.median(waits), 1) if len(waits) >= 3 else None, "merge_days_n": len(waits),
            "still_open_pct": round(100.0 * len(old("open")) / n) if n >= 5 else None, "still_open_n": n}


def review_queue(gh, full):
    """Open PRs right now. Shown in the workbook, not scored: an old queue doesn't always mean new PRs wait (see the rubric)."""
    q = "repo:%s is:pr is:open draft:false" % full
    d = gh.graphql(QUEUE_Q, {"all": q + " sort:created-desc", "old": q + " created:<%s sort:created-desc" % day(30)}, max_age_hours=6) if gh.authed else None
    if not d:
        return {"queue_outside": None, "queue_old": None, "queue_exact": None}

    def outside(s):  # every open PR when there are at most 100, otherwise the share among the newest 100
        s = s or {}
        seen, total = s.get("nodes") or [], s.get("issueCount") or 0
        return round(total * len([p for p in seen if is_outside(p)]) / float(len(seen))) if seen else 0
    return {"queue_outside": outside(d.get("all")), "queue_old": outside(d.get("old")), "queue_exact": ((d.get("all") or {}).get("issueCount") or 0) <= 100}


def reply_times(gh, outside, issues):
    """Time to the first maintainer response on outside PRs and issues. Unanswered ones count as still waiting, otherwise
    the median only describes the lucky ones."""
    waits, answered7 = [], 0
    for n in outside + [i for i in issues if is_outside(i)]:
        created = ts(n.get("createdAt"))
        if not created or days_ago(created) < 7:
            continue
        w = first_insider(n, created)
        w = w if w is not None and w >= 0 else math.inf
        waits.append(w)
        answered7 += 1 if w <= 168 else 0
    enough = len(waits) >= 5 and gh.authed
    med = statistics.median_low(waits) if enough else None
    return {"ttfr_median_h": round(med, 1) if med is not None and med != math.inf else None,
            "ttfr_unanswered": med == math.inf,  # more than half of the sample never got a human maintainer reply
            "ttfr_n": len(waits), "answered_7d_pct": round(100.0 * answered7 / len(waits)) if enough else None}


def issue_race(full, issues):
    """Share of new outside issues that got a same-repo PR from someone else within 24h."""
    by = {"insider": 0, "outside": 0, "bot": 0}
    race = [i for i in issues if is_outside(i)]
    for i in race:
        created, reporter = ts(i.get("createdAt")), (i.get("author") or {}).get("login")
        for t in ((i.get("timelineItems") or {}).get("nodes") or []):
            pr = t.get("source") or t.get("subject") or {}
            if pr.get("__typename") != "PullRequest" or ((pr.get("repository") or {}).get("nameWithOwner") or "").lower() != full.lower():
                continue
            if (pr.get("author") or {}).get("login") == reporter:
                continue  # people often file an issue just to attach their own PR
            pt = ts(pr.get("createdAt"))
            if pt and created and 0 <= (pt - created).total_seconds() <= 86400:
                by["bot" if is_bot(pr.get("author")) else "insider" if pr.get("authorAssociation") in INSIDER else "outside"] += 1
                break
    return {"fresh_issue_n": len(race), "fresh_issue_pr24_pct": round(100.0 * sum(by.values()) / len(race)) if len(race) >= 10 else None, "fresh_pr_by": by}


def field_note(h, kind):
    return next((n for n in h["field_notes"] if n["kind"] == kind), None)


def ai_policy(h, docs, closed):
    """The AI policy, quoted: from the docs, else from how maintainers close PRs, else from a dated field note."""
    texts = [(lbl + ":" + p, t) for lbl, (p, t) in docs["_files"].items() if lbl != "dco_config"]
    pol, ev, src, rules = classify_ai_policy([x for x in texts if not x[0].startswith("readme")] + [x for x in texts if x[0].startswith("readme")], h["repo"])
    agents_md = [n for n in docs["_root"] if n in ("AGENTS.md", "CLAUDE.md", ".cursorrules", ".cursor", "GEMINI.md", ".windsurfrules")] + \
                (["copilot-instructions.md"] if "copilot-instructions.md" in docs["_dotgithub"] else [])
    if pol == "None found" and agents_md:
        pol, ev, src = "AI-friendly", "Repo ships agent instructions: " + ", ".join(agents_md), "root"
    if pol in ("None found", "AI-friendly"):  # unwritten rules show up in how maintainers close PRs
        for p in closed:
            hit = next((c for c in ((p.get("comments") or {}).get("nodes") or []) if c.get("authorAssociation") in INSIDER and not is_bot(c.get("author"))
                        and AI_TERM.search(c.get("body") or "") and AI_PR_REMARK_RX.search(c.get("body") or "")), None)
            if hit:
                pol, src = "Strict on low-effort AI", "PR comment"
                ev = "@%s closing PR #%s: \"%s\"" % ((hit.get("author") or {}).get("login"), p.get("number"), sentence_around(hit["body"], AI_PR_REMARK_RX.search(hit["body"]), 200))
                rules = rules + [pol]
                break
    if pol in ("None found", "AI-friendly", "Strict on low-effort AI"):
        if field_note(h, "ai_ban"):
            pol, ev, src = "Ban", "Field note (%s): %s — not found in repo files, re-check" % (h["field_notes"][0]["observed"], field_note(h, "ai_ban")["note"]), "field_notes"
        elif field_note(h, "ai_disclosure"):
            pol, ev, src = "Disclosure required", "Field note: %s — not found in repo files, re-check" % field_note(h, "ai_disclosure")["note"], "field_notes"
    return {"ai_policy": pol, "ai_evidence": ev, "ai_source": src, "ai_rules": rules, "agent_files": agents_md}


def contributor_rules(h, docs, prs, contrib_txt):
    """CLA/DCO, claim rules, the PR template and how many PRs one person may have open."""
    files = docs["_files"]
    cla_bot = sorted({(c.get("author") or {}).get("login") for p in prs for c in ((p.get("comments") or {}).get("nodes") or [])
                      if CLA_BOT.search((c.get("author") or {}).get("login") or "")} - {None})
    cla_wf = [w for w in docs["_workflows"] if re.search(r"(?i)(^|[-_.])cla([-_.]|$)", w or "")]
    cla = bool(CLA_RX.search(contrib_txt)) or bool(cla_bot) or bool(cla_wf)
    dco = bool(DCO_RX.search(contrib_txt)) or "dco_config" in files or any("dco" in (w or "").lower() for w in docs["_workflows"])
    h["cla"] = "CLA + DCO" if cla and dco else "CLA" if cla else "DCO (sign-off)" if dco else "None found"
    h["cla_evidence"] = ("CLA bot on PRs: " + ", ".join(cla_bot)) if cla_bot else ("Workflow: " + ", ".join(cla_wf)) if cla_wf else ""
    h["claim_rule"], h["claim_rule_scope"] = claim_rule(contrib_txt)
    h["pr_limit"], h["pr_limit_rule"] = pr_limit(contrib_txt)
    m = PR_PROCESS_RX.search(contrib_txt)
    h["pr_rule"] = sentence_around(contrib_txt, m) if m else ""
    h["pr_template"] = files.get("pr_template", ("", ""))[0]
    h["pr_template_checkboxes"] = len(re.findall(r"- \[ \]", files.get("pr_template", ("", ""))[1]))
    h["contributing"] = files.get("contributing", ("", ""))[0]
    h["workflows"] = docs["_workflows"][:15]


def setup_cost(gh, h, info, docs, profile, contrib_txt, all_txt):
    tools, disk, level, mono = setup_estimate(info, docs["_root"], profile)
    services = sorted({SERVICE_NAMES[x.lower()] for x in SERVICE_RX.findall(contrib_txt)})
    if services:
        tools.append("needs " + " + ".join(services[:3]))
        level = "Medium" if level == "Low" else level
    code = {k: v for k, v in (gh.get("/repos/%s/languages" % h["repo"]) or {}).items() if k not in ("HTML", "CSS", "SCSS", "MDX", "Jupyter Notebook")}
    mine = {k.lower() for k in profile["languages"]}
    h["known_code_pct"] = round(100.0 * sum(v for k, v in code.items() if k.lower() in mine) / sum(code.values())) if code else None
    h.update({"toolchain": tools, "disk_estimate_gb": disk, "setup_cost": level, "monorepo": mono})
    wm = WIN_RX.search(all_txt)
    h["windows_note"] = sentence_around(all_txt, wm) if wm else ""
    if not h["windows_note"] and field_note(h, "windows"):
        h["windows_note"] = "Field note: " + field_note(h, "windows")["note"]


def accepts_outside(h, out, contrib_txt, all_txt):
    """Does the repo take outside PRs at all? Returns (answer, why we think so). Live merges beat what the docs or an old note say."""
    n_merged, decided = len(out["merged"]), len(out["merged"]) + len(out["closed"])
    cm = CLOSED_RX.search(contrib_txt + "\n" + all_txt[:20000])
    vm = VOUCH_RX.search(contrib_txt)
    if cm and n_merged >= 5 and (h["merge_rate"] or 0) >= 0.3:
        cm = None  # a sentence that sounds like "closed" loses to a quarter of merged outside PRs
    if cm:
        return "No", "Docs: " + sentence_around(all_txt if cm.re.search(all_txt) else contrib_txt, CLOSED_RX.search(all_txt) or cm)
    if h["gate_rule"] and h["gate_kind"] != "template":
        ev = "%d outside PRs auto-closed by a gate: \"%s\"%s" % (len(out["gated"]), h["gate_rule"],
                                                                 (" → the issue needs the '%s' label first" % h["gate_label"]) if h["gate_label"] else "")
        return "Gated", ev + ("; %d merged via an external review system" % out["elsewhere"] if out["elsewhere"] else "")
    if vm or field_note(h, "vouch"):
        return "Vouch needed", ("Docs: " + sentence_around(contrib_txt, vm)) if vm else "Field note: " + field_note(h, "vouch")["note"]
    if decided >= 6 and n_merged == 0:
        return "No", "0 of %d decided outside PRs merged in the last 90 days" % decided
    closed_note = field_note(h, "closed")
    if closed_note and n_merged < 2:
        return "No", "Field note (%s) + only %d outside PRs merged in 90 days" % (closed_note["observed"], n_merged)
    if h["merge_rate"] is not None and h["merge_rate"] < 0.2 and decided >= 8:
        return "Rarely", "Only %d of %d decided outside PRs merged in the last 90 days" % (n_merged, decided)
    if n_merged >= 2:
        ev = "%d outside PRs by %d people merged in 90 days%s" % (
            n_merged, h["merged_people"], (" (%d via Gerrit/commit, closed on GitHub)" % out["elsewhere"]) if out["elsewhere"] else "")
        return "Yes", ev + (" (contradicts a Dec 2026 field note that it was closed — live data wins)" if closed_note else "")
    return "Unclear", "Too few outside PRs to tell (%d decided)" % decided


def competition(h, total_prs):
    """Coding agents and crowds that get to fresh issues first."""
    bots, agents, note = h["fresh_pr_by"]["bot"], h["agent_bot_prs"], field_note(h, "bot")
    h["bot_risk"] = bool(agents >= 3 or note or bots >= 2)
    h["bot_evidence"] = "; ".join(x for x in [
        ("%d PRs by coding agents in the sample: %s" % (agents, ", ".join(h["bot_names"]))) if agents else "",
        ("Field note: " + note["note"]) if note else "",
        ("%d fresh issues got a bot PR within 24h" % bots) if bots else ""] if x)
    h["hot"] = bool((h["fresh_issue_pr24_pct"] or 0) >= 20 or (total_prs >= 600 and h["stars"] >= 20000))


def repo_health(gh, full, profile, field_notes):
    info = gh.get("/repos/%s" % full)
    if not info:
        return {"repo": full, "error": "not found"}
    full = info["full_name"]
    h = {
        "repo": full, "url": info.get("html_url"), "stars": info.get("stargazers_count", 0), "forks": info.get("forks_count", 0),
        "language": info.get("language"), "description": (info.get("description") or "")[:300], "topics": info.get("topics") or [],
        "default_branch": info.get("default_branch"), "archived": info.get("archived"), "size_mb": round((info.get("size") or 0) / 1024.0, 1),
        "license": ((info.get("license") or {}).get("spdx_id")) or "", "pushed_at": info.get("pushed_at"), "owner_type": (info.get("owner") or {}).get("type"),
        "checked_at": now().date().isoformat(), "field_notes": [n for n in field_notes if n["repo"].lower() == full.lower()],
    }
    prs, issues, total_prs, gap = sample_items(gh, full)
    outside, staff = outside_only(prs)
    out = sort_outcomes(outside)
    decided = len(out["merged"]) + len(out["closed"])
    rule, label, kind = pr_gate(out, len(outside))
    bots = [p for p in prs if is_bot(p.get("author"))]
    agents = [p for p in bots if AGENT_BOT_RX.search(bot_name(p.get("author")))]
    h.update({
        "prs_sampled": len(prs), "prs_total_90d": total_prs, "outside_prs": len(outside), "merged": len(out["merged"]), "closed_unmerged": len(out["closed"]),
        "merged_people": len({(p.get("author") or {}).get("login") for p in out["merged"]}), "merged_elsewhere": out["elsewhere"],
        "auto_closed_by_gate": len(out["gated"]), "gate_rule": rule, "gate_label": label, "gate_kind": kind,
        "open": len(out["open"]), "merge_rate": round(len(out["merged"]) / decided, 2) if decided >= 3 else None,
        "insider_prs": len([p for p in prs if p.get("authorAssociation") in INSIDER and not is_bot(p.get("author"))]),
        "likely_staff": sorted(staff), "bot_prs": len(bots), "agent_bot_prs": len(agents), "bot_names": sorted({bot_name(p.get("author")) for p in agents})[:6],
    })
    h.update(merge_speed(out))
    h.update(review_queue(gh, full))
    h.update(reply_times(gh, outside, issues))
    h.update(issue_race(full, issues))
    docs = repo_docs(gh, full)
    h.update(ai_policy(h, docs, out["closed"]))
    contrib_txt = "\n".join(t for (lbl, (p, t)) in docs["_files"].items() if lbl in ("contributing", "pr_template", "ai_policy"))
    all_txt = contrib_txt + "\n" + (docs["_files"].get("readme", ("", ""))[1][:60000])
    contributor_rules(h, docs, prs, contrib_txt)
    setup_cost(gh, h, info, docs, profile, contrib_txt, all_txt)
    h["accepts_outside"], h["accepts_evidence"] = accepts_outside(h, out, contrib_txt, all_txt)
    if gap:
        h["sample_gap_days"] = gap
        h["accepts_evidence"] += ". Incomplete: GitHub timed out on %d of the last 90 days" % gap
    competition(h, total_prs)
    return h
