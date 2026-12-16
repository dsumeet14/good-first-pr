"""`scout.py profile`: languages, dependencies and past merged PRs from public GitHub data."""
import json
import os
import re

from core import client, jsave

MANIFESTS = ("package.json", "requirements.txt", "pyproject.toml", "go.mod", "Cargo.toml", "requirements-dev.txt")


def parse_manifest(name, text):
    deps = []
    eco = None
    try:
        if name == "package.json":
            eco = "npm"
            j = json.loads(text)
            deps = list((j.get("dependencies") or {}).keys()) + list((j.get("peerDependencies") or {}).keys())
            dev = list((j.get("devDependencies") or {}).keys())
            deps = [d for d in deps if not d.startswith("@types/")] + [d for d in dev if not d.startswith("@types/")][:10]
        elif name.startswith("requirements"):
            eco = "pypi"
            for line in text.splitlines():
                line = line.split("#")[0].strip()
                if not line or line.startswith(("-", "git+", "http")):
                    continue
                m = re.match(r"([A-Za-z0-9_.\-]+)", line)
                if m:
                    deps.append(m.group(1).lower())
        elif name == "pyproject.toml":
            eco = "pypi"
            try:
                import tomllib
                j = tomllib.loads(text)
                for d in (j.get("project") or {}).get("dependencies") or []:
                    m = re.match(r"([A-Za-z0-9_.\-]+)", d)
                    if m:
                        deps.append(m.group(1).lower())
                poetry = ((j.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
                deps += [k.lower() for k in poetry if k.lower() != "python"]
            except Exception:
                deps += [m.lower() for m in re.findall(r'^\s*"([A-Za-z0-9_.\-]+)[^"]*",?\s*$', text, flags=re.M)]
        elif name == "go.mod":
            eco = "go"
            deps = re.findall(r"^\s*(?:require\s+)?(github\.com/[^\s]+)\s+v", text, flags=re.M)
        elif name == "Cargo.toml":
            eco = "crates"
            sec = re.search(r"\[dependencies\](.*?)(\n\[|\Z)", text, flags=re.S)
            if sec:
                deps = re.findall(r"^\s*([A-Za-z0-9_\-]+)\s*=", sec.group(1), flags=re.M)
    except Exception:
        pass
    return eco, deps


def cmd_profile(a):
    gh = client(a)
    user = a.user
    repos = gh.pages("/users/%s/repos" % user, {"type": "owner", "sort": "pushed"}, max_pages=2)
    repos = [r for r in repos if not r.get("fork") and not r.get("archived")]
    repos.sort(key=lambda r: r.get("pushed_at") or "", reverse=True)
    repos = repos[: a.max_repos]
    lang_bytes, deps = {}, {"npm": {}, "pypi": {}, "go": {}, "crates": {}}
    for r in repos:
        full = r["full_name"]
        for k, v in (gh.get("/repos/%s/languages" % full) or {}).items():
            lang_bytes[k] = lang_bytes.get(k, 0) + v
        root = gh.get("/repos/%s/contents/" % full) or []
        names = {x.get("name") for x in root if isinstance(x, dict)}
        for m in MANIFESTS:
            if m in names:
                txt = gh.get_raw_file(*full.split("/"), m)
                eco, ds = parse_manifest(m, txt or "")
                for d in ds:
                    if eco:
                        deps[eco][d] = deps[eco].get(d, 0) + 1
    total = sum(lang_bytes.values()) or 1
    langs = sorted(lang_bytes.items(), key=lambda kv: -kv[1])
    merged = gh.search_issues("is:pr is:public author:%s is:merged -user:%s" % (user, user), sort="updated", per_page=100) if user else []
    contrib = {}
    for it in merged:
        slug = "/".join(it["repository_url"].split("/")[-2:])
        contrib[slug] = contrib.get(slug, 0) + 1
    out = {
        "github": user,
        "repos_scanned": [r["full_name"] for r in repos],
        "language_share_pct": {k: round(100.0 * v / total, 1) for k, v in langs[:12]},
        "suggested_languages": {k: ("strong" if v / total >= 0.2 else "working" if v / total >= 0.07 else "basic") for k, v in langs[:6]},
        "dependencies": {eco: [d for d, _ in sorted(v.items(), key=lambda kv: -kv[1])][:40] for eco, v in deps.items() if v},
        "past_contrib_repos": sorted(contrib, key=lambda k: -contrib[k]),
        "topics": sorted({t for r in repos for t in (r.get("topics") or [])}),
    }
    path = os.path.join(a.run, "github_profile.json")
    jsave(path, out)
    print(json.dumps(out, indent=1)[:4000])
    print("\nwrote", path, "| calls:", gh.calls)
