"""`scout.py discover`: candidate issues from labels, repos, dependencies, invitations, programs and named targets."""
import concurrent.futures as cf
import os
import re
import sys
import urllib.parse

from core import REF, client, day, jload, jsave, load_profile, now
from gh_client import log
from rules import GFI_LABEL, LIST_LABEL, NOT_LABEL


def ranked_languages(profile, n=4):
    order = {"strong": 0, "working": 1, "intermediate": 1, "medium": 1, "basic": 2}
    langs = sorted(profile["languages"].items(), key=lambda kv: order.get(str(kv[1]).lower(), 3))
    return [k for k, _ in langs][:n]


def qlang(lang):
    return 'language:"%s"' % lang if re.search(r"[^A-Za-z0-9+-]", lang) else "language:%s" % lang


def gh_slug(url):
    m = re.search(r"github\.com[/:]([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[/#?].*)?$", url or "")
    if not m:
        return None
    owner, repo = m.group(1), m.group(2)
    if owner.lower() in ("sponsors", "orgs", "users", "features", "topics", "marketplace"):
        return None
    return "%s/%s" % (owner, repo)


def cand_from_search_item(it, via):
    repo = "/".join(it["repository_url"].split("/")[-2:])
    return {
        "repo": repo, "number": it["number"], "title": it.get("title"), "url": it.get("html_url"),
        "found_via": [via], "labels_gh": [l.get("name") for l in it.get("labels") or []],
        "created_at": it.get("created_at"), "updated_at": it.get("updated_at"), "comments": it.get("comments", 0),
    }


def list_labeled_issues(gh, repo, per_label=25, extra_bug=False):
    labels = gh.pages("/repos/%s/labels" % repo, max_pages=3)
    picked = [l["name"] for l in labels if LIST_LABEL.search(l.get("name", "")) and not NOT_LABEL.search(l.get("name", ""))]
    picked = sorted(picked, key=lambda n: (0 if GFI_LABEL.search(n) else 1, len(n)))[:3]
    if extra_bug:
        picked = picked[:2] + [l["name"] for l in labels if re.fullmatch(r"(?i)(type: ?|type/|kind/|kind: ?|t-|c-|🐛 ?)?(confirmed )?bug( report)?( 🐛)?", l.get("name", ""))][:1]
    out = []
    for name in picked:
        items = gh.get("/repos/%s/issues" % repo, {"state": "open", "labels": name, "sort": "updated", "direction": "desc", "per_page": per_label}) or []
        for it in items:
            if it.get("pull_request") or it.get("assignee") or it.get("assignees"):
                continue
            c = {
                "repo": repo, "number": it["number"], "title": it.get("title"), "url": it.get("html_url"),
                "found_via": ["label '%s' in %s" % (name, repo)], "labels_gh": [l.get("name") for l in it.get("labels") or []],
                "created_at": it.get("created_at"), "updated_at": it.get("updated_at"), "comments": it.get("comments", 0),
            }
            out.append(c)
    return out, picked


def resolve_dep(gh, eco, name, cache):
    key = "%s:%s" % (eco, name)
    if key in cache:
        return cache[key]
    slug = None
    try:
        if eco == "npm":
            j = gh.get("https://registry.npmjs.org/%s/latest" % urllib.parse.quote(name, safe="@/"), use_cache=False) or {}
            r = j.get("repository")
            slug = gh_slug(r.get("url") if isinstance(r, dict) else r) or gh_slug(j.get("homepage") or "")
        elif eco == "pypi":
            j = gh.get("https://pypi.org/pypi/%s/json" % urllib.parse.quote(name), use_cache=False) or {}
            info = j.get("info") or {}
            urls = list((info.get("project_urls") or {}).values()) + [info.get("home_page") or ""]
            for u in urls:
                slug = gh_slug(u or "")
                if slug:
                    break
        elif eco == "go":
            slug = gh_slug("https://" + name)
        elif eco == "crates":
            j = gh.get("https://crates.io/api/v1/crates/%s" % urllib.parse.quote(name), use_cache=False) or {}
            slug = gh_slug(((j.get("crate") or {}).get("repository")) or "")
    except Exception as e:
        log("  could not resolve", key, e)
    cache[key] = slug
    return slug


def load_program_data(run):
    return jload(os.path.join(run, "programs.json")) or jload(os.path.join(REF, "programs.json"), {"programs": []})


def refresh_gsoc_dates(gh, run):
    """GSoC publishes its milestones as JSON: use the next program whose proposal deadline hasn't passed."""
    data = load_program_data(run)
    for y in (now().year, now().year + 1):
        ms = (gh.get("https://summerofcode.withgoogle.com/api/program/%d/" % y) or {}).get("milestones") or []
        dates = {m.get("name"): (m.get("datetime") or "")[:10] for m in ms}
        if dates.get("proposal_deadline", "") < now().date().isoformat():
            continue
        for p in data.get("programs", []):
            opens, closes = {"GSoC": ("contributor_proposals_open", "proposal_deadline"),
                             "GSoC-org": ("org_application_start", "org_application_deadline")}.get(p.get("match"), (None, None))
            if opens and dates.get(closes):
                p.update({"name": re.sub(r"20\d\d", str(y), p["name"], count=1), "opens": dates.get(opens), "deadline": dates[closes],
                          "confidence": "official (GSoC API, read %s)" % now().date().isoformat()})
                if p["match"] == "GSoC" and dates.get("org_announce_public"):
                    p["note"] = "Accepted orgs are announced on %s. Talk to the org and land a small PR before proposals open." % dates["org_announce_public"]
        data["checked"] = now().date().isoformat()
        jsave(os.path.join(run, "programs.json"), data)
        return y
    return None


def fetch_program_orgs(gh, profile):
    """GitHub owners that took part in GSoC (latest year with data) or CNCF LFX Mentorship (recent terms)."""
    orgs = {}
    year = now().year
    gsoc = None
    for y in (year + 1, year, year - 1):
        gsoc = gh.get("https://summerofcode.withgoogle.com/api/program/%d/organizations/" % y)
        if gsoc:
            break
    wanted = {k.lower() for k in profile["languages"]} | {k.lower() for k in profile["keywords"]}
    wanted |= {"javascript" if w == "typescript" else w for w in wanted}
    for o in gsoc or []:
        slug = gh_slug(o.get("source_code") or "")
        owner = (slug or "").split("/")[0] or (re.search(r"github\.com/([A-Za-z0-9_.-]+)/?$", o.get("source_code") or "") or [None, None])[1]
        if not owner:
            continue
        tags = {t.lower() for t in (o.get("tech_tags") or [])}
        orgs.setdefault(owner.lower(), {"owner": owner, "programs": set(), "tags": set(), "name": o.get("name"), "match": 0})
        orgs[owner.lower()]["programs"].add("GSoC (%s org)" % y)
        orgs[owner.lower()]["tags"] |= tags
        # rank by how many of the user's languages/frameworks the org lists; languages alone are weak evidence
        langs_l = {k.lower() for k in profile["languages"]}
        hits = tags & wanted
        orgs[owner.lower()]["match"] = len(hits) + 2 * len(hits - langs_l - {"javascript"})
    # CNCF LFX Mentorship: GitHub links in recent term READMEs
    for path in sorted(gh.get("/repos/cncf/mentoring/contents/programs/lfx-mentorship") or [], key=lambda x: x.get("name", ""), reverse=True)[:2]:
        if not re.fullmatch(r"\d{4}", path.get("name", "")):
            continue
        for term in gh.get("/repos/cncf/mentoring/contents/programs/lfx-mentorship/%s" % path["name"]) or []:
            txt = gh.get_raw_file("cncf", "mentoring", "programs/lfx-mentorship/%s/%s/README.md" % (path["name"], term.get("name"))) or ""
            for owner in set(re.findall(r"github\.com/([A-Za-z0-9_.-]+)/[A-Za-z0-9_.-]+/(?:issues|pull|discussions)", txt)):
                if owner.lower() == "cncf":
                    continue
                orgs.setdefault(owner.lower(), {"owner": owner, "programs": set(), "tags": set(), "name": owner, "match": 0})
                orgs[owner.lower()]["programs"].add("LFX Mentorship (CNCF)")
                # CNCF projects are mostly Go; count them as a match only if the user lists Go
                if "go" in {k.lower() for k in profile["languages"]}:
                    orgs[owner.lower()]["match"] = max(orgs[owner.lower()]["match"], 2)
    for v in orgs.values():
        v["programs"] = sorted(v["programs"])
        v["tags"] = sorted(v["tags"])
    return orgs


def cmd_discover(a):
    gh = client(a)
    profile = load_profile(a.run)
    langs = ranked_languages(profile, getattr(a, "languages", None) or 4)
    src = a.source
    cands, queries, notes = [], [], []
    pages = 1 if not gh.authed else a.pages
    upd = day(60)
    if src == "labels":
        # one query per language: comma-separated labels are OR-ed by GitHub search
        for lang in langs:
            q = 'is:issue is:open no:assignee -linked:pr archived:false %s label:"good first issue","help wanted" updated:>=%s' % (qlang(lang), upd)
            queries.append(q)
            for it in gh.search_issues(q, sort="updated", per_page=100, max_pages=pages):
                names = [l.get("name", "") for l in it.get("labels") or []]
                lab = "good first issue" if any(GFI_LABEL.search(n) for n in names) else "help wanted"
                cands.append(cand_from_search_item(it, "label %s · %s" % (lab, lang)))
    elif src == "welcome":
        # GitHub allows up to 5 OR operators per query; in:comments searches are expensive, so keep them few
        groups = ['"PRs welcome" OR "PR welcome" OR "pull requests welcome" OR "PR would be welcome"',
                  '"happy to accept a PR" OR "would accept a PR" OR "happy to review a PR" OR "contributions welcome"']
        for lang in langs[:3]:
            for ph in groups[: (2 if gh.authed else 1)]:
                q = "%s in:comments is:issue is:open no:assignee -linked:pr archived:false %s updated:>=%s" % (ph, qlang(lang), day(120))
                queries.append(q)
                for it in gh.search_issues(q, sort="updated", per_page=50, max_pages=1):
                    cands.append(cand_from_search_item(it, "'PRs welcome'-style comment · %s" % lang))
    elif src == "repos":
        seen, floor = [], max(profile["min_stars"], 300)
        qs = []
        for lang in langs[:3]:
            qs += [("%s stars:>=%d good-first-issues:>=3" % (qlang(lang), floor), "stars"),
                   ("%s stars:%d..15000 good-first-issues:>=2" % (qlang(lang), floor), "stars"),
                   ("%s stars:>=%d help-wanted-issues:>=3" % (qlang(lang), floor), "help-wanted-issues")]
        # the user's frameworks as GitHub topics: far better fit than language alone
        topics = [re.sub(r"[^a-z0-9-]", "", k.lower().replace(" ", "-")) for k in (profile.get("topics") or profile["keywords"][:8])[:getattr(a, "topics", None)]]
        qs = [("topic:%s stars:>=%d" % (t, floor), "stars") for t in dict.fromkeys(topics) if t] + qs
        mine = {k.lower() for k in profile["languages"]}
        batches = []
        for q, sort in qs:
            q += " pushed:>=%s archived:false" % day(30)
            queries.append(q + " sort:" + sort)
            batches.append([r["full_name"] for r in gh.search_repos(q, sort=sort, per_page=a.per_query, max_pages=1)
                            if (r.get("language") or "").lower() in mine])
        # take one repo from each query in turn, so no single query fills the list
        for i in range(max([len(b) for b in batches] or [0])):
            for b in batches:
                if i < len(b) and b[i] not in seen:
                    seen.append(b[i])
        notes.append("%d repos found in your languages, issues listed for %d" % (len(seen), min(len(seen), a.max_repos)))
        with cf.ThreadPoolExecutor(max_workers=4 if gh.authed else 1) as ex:
            for got, _ in ex.map(lambda r: list_labeled_issues(gh, r, per_label=20, extra_bug=True), seen[: a.max_repos]):
                cands += got
    elif src == "deps":
        cache = jload(os.path.join(a.run, "deps_resolved.json"), {})
        slugs = {}
        for eco, names in (profile.get("dependencies") or {}).items():
            for n in names[: a.max_repos]:
                s = resolve_dep(gh, eco, n, cache)
                if s:
                    slugs.setdefault(s, []).append("%s:%s" % (eco, n))
        jsave(os.path.join(a.run, "deps_resolved.json"), cache)
        notes.append("resolved %d dependencies to %d GitHub repos" % (sum(len(v) for v in slugs.values()), len(slugs)))
        for slug, via in list(slugs.items())[: a.max_repos]:
            info = gh.get("/repos/%s" % slug)
            if not info or info.get("archived") or not info.get("has_issues"):
                continue
            full = info["full_name"]
            got, picked = list_labeled_issues(gh, full, per_label=15, extra_bug=True)
            for c in got:
                c["found_via"] = ["you depend on %s (%s)" % (", ".join(via[:2]), c["found_via"][0])]
                c["dep"] = True
            cands += got
    elif src == "programs":
        y = refresh_gsoc_dates(gh, a.run)
        notes.append("GSoC %d dates refreshed from the official API" % y if y else "GSoC dates not refreshed: check references/programs.md")
        orgs = fetch_program_orgs(gh, profile)
        jsave(os.path.join(a.run, "program_orgs.json"), orgs)
        matched = sorted([v for v in orgs.values() if v["match"] >= 2], key=lambda v: -v["match"])
        notes.append("%d program orgs found, %d match your stack; searching the top %d" % (len(orgs), len(matched), min(len(matched), a.max_repos, 25)))
        for o in matched[: min(a.max_repos, 25)]:
            q = 'org:%s is:issue is:open no:assignee -linked:pr archived:false label:"good first issue" updated:>=%s' % (o["owner"], day(120))
            queries.append(q)
            for it in gh.search_issues(q, sort="updated", per_page=20, max_pages=1):
                c = cand_from_search_item(it, "program org: %s" % ", ".join(o["programs"]))
                cands.append(c)
    elif src == "targets":
        for repo in profile.get("target_repos") or []:
            got, picked = list_labeled_issues(gh, repo, per_label=30, extra_bug=True)
            if not got:
                for it in gh.get("/repos/%s/issues" % repo, {"state": "open", "sort": "created", "direction": "desc", "per_page": 40}) or []:
                    if it.get("pull_request") or it.get("assignee"):
                        continue
                    got.append({"repo": repo, "number": it["number"], "title": it.get("title"), "url": it.get("html_url"),
                                "found_via": ["target repo %s (recent issue)" % repo], "labels_gh": [l.get("name") for l in it.get("labels") or []],
                                "created_at": it.get("created_at"), "updated_at": it.get("updated_at"), "comments": it.get("comments", 0)})
            cands += got
    else:
        sys.exit("unknown source " + src)
    uniq = {}
    for c in cands:
        k = "%s#%s" % (c["repo"].lower(), c["number"])
        if k in uniq:
            uniq[k]["found_via"] = sorted(set(uniq[k]["found_via"]) | set(c["found_via"]))
        else:
            uniq[k] = c
    out = {"source": src, "generated": now().isoformat(), "queries": queries, "notes": notes, "candidates": list(uniq.values())}
    path = os.path.join(a.run, "discover_%s.json" % src)
    jsave(path, out)
    print("%s: %d candidates from %d queries -> %s | calls %s" % (src, len(uniq), len(queries), path, gh.calls))
