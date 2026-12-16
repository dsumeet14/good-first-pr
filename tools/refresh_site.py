#!/usr/bin/env python3
"""Redraw the numbers, the grid and the chart on the website, in the README and in the preview images from one run (maintainer tool).

  python tools/refresh_site.py --run good-first-pr-run --date "16 December 2026" [--check]

Reads <run>/final.json (what the workbook shows) and <run>/repos.json (from `scout.py vet --all-repos`, so that the chart covers
every repo). The texts of the sample rows and the claim drafts are not touched: read and edit those by hand. Afterwards run
tools/render_previews.py. --check changes nothing and lists the files that would change.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PR, CLAIMED, THREAD, STALE, LEFT, BEST = range(6)
CLAIM = re.compile(r"Claimed by|said they're on it|to go ahead|^A maintainer (asked|told|approved)")


def group(row):
    """Why an issue that was checked in full was dropped."""
    if row["stage"] == "reviewed":
        return THREAD
    return PR if row["reason"].startswith("Open PR") else CLAIMED if CLAIM.search(row["reason"]) else STALE


def load(run):
    final, health = (json.loads((run / f).read_text(encoding="utf-8")) for f in ("final.json", "repos.json"))
    best = {r["key"] for r in sorted(final["ranked"], key=lambda r: -r["score"])[:10]}
    cells = {r["key"]: BEST if r["key"] in best else LEFT for r in final["ranked"]}
    cells.update({s["key"]: group(s) for s in final["skipped"] if s.get("stage") in ("vetted", "reviewed")})

    def order(key):
        repo, n = key.split("#")
        return repo.lower(), int(n)
    decided = [(h["merged"], h["merged"] + h["closed_unmerged"]) for h in health["repos"].values() if not h.get("error")]
    rates = sorted((x for x in decided if x[1] >= 3), key=lambda x: (x[0] / x[1], x[1]))
    return final, [(k, cells[k]) for k in sorted(cells, key=order)], rates, len([h for h in health["repos"].values() if not h.get("error")])


def draw(cells, rows):
    """One square per issue, filled column by column."""
    paths = collections.defaultdict(str)
    for i, (_, g) in enumerate(cells):
        paths[g] += "M%d %dh5v5h-5z" % (i // rows * 10, i % rows * 10)
    cols = -(-len(cells) // rows)
    body = "".join('<path class="g%d" d="%s"/>' % (g, paths[g]) for g in sorted(paths))
    return cols * 10 - 2, rows * 10 - 2, '<g transform="translate(1.5 1.5)">%s</g>' % body


def bars(rates):
    d = {"hi": "", "lo": ""}
    for i, (m, n) in enumerate(rates):
        h = max(3, round(100 * m / n) * 2)
        d["hi" if 2 * m >= n else "lo"] += "M%d %dh7v%dh-7z" % (i * 10, 200 - h, h)
    return '<path class="hi" d="%s"/><path class="lo" d="%s"/>' % (d["hi"], d["lo"])


class Page:
    def __init__(self, path):
        self.path, self.old = ROOT / path, (ROOT / path).read_text(encoding="utf-8")
        self.text = self.old

    def swap(self, pattern, new, count=1):
        """Replaces each (group) of `pattern` by the matching item of `new`. Stops when the page no longer looks as expected."""
        new = [str(x) for x in (new if isinstance(new, (list, tuple)) else [new])]

        def put(m):
            out, at = "", m.start()
            for i, value in enumerate(new, 1):
                out, at = out + self.text[at:m.start(i)] + value, m.end(i)
            return out + self.text[at:m.end()]
        text, n = re.subn(pattern, put, self.text, flags=re.S)
        if n != count:
            sys.exit("%s: expected %d match(es) for %s, found %d" % (self.path.name, count, pattern[:80], n))
        self.text = text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, type=Path)
    ap.add_argument("--date", required=True, help='as readers should see it, for example "16 December 2026"')
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    final, cells, rates, measured = load(a.run)
    n = collections.Counter(g for _, g in cells)
    left, total = n[LEFT] + n[BEST], len(cells)
    dropped, found = total - left, len(final["ranked"]) + len(final["skipped"])
    under = sum(2 * m < d for m, d in rates)
    labels = collections.Counter(x for r in final["ranked"] for x in r.get("labels") or [])
    N = r"([\d,]+)"

    site = Page("docs/index.html")
    w, h, art = draw(cells, 18)
    site.swap(r'content="%s issues as a contribution-style grid\. Most cells are dim because the issue was dropped; %s are lit' % (N, N), (total, left), 2)
    site.swap(r'<p class="left"><b>%s</b>of %s issues left' % (N, N), (left, total))
    site.swap(r'<p class="cap">Test run, ([^<]+)</p>', a.date)
    site.swap(r'<svg class="grid" viewBox="0 0 (\d+) (\d+)" width="(\d+)" height="(\d+)"', (w, h, w * 2, h * 2))
    site.swap(r'aria-label="%s cells, one for each issue checked in full\. %s had an open pull request, %s were claimed in the comments, %s were ruled out by '
              r'a reviewer who read the thread, and %s were stale, already fixed or in repos closed to outside or AI-written pull requests\. %s are left' % ((N,) * 6),
              (total, n[PR], n[CLAIMED], n[THREAD], n[STALE], left))
    site.swap(r'(<g transform="translate\(1\.5 1\.5\)">.*?</g>)<rect class="pick"', art)
    for g, value in ((PR, n[PR]), (THREAD, n[THREAD]), (CLAIMED, n[CLAIMED]), (STALE, n[STALE]), (LEFT, left)):
        site.swap(r'<button type="button" data-g="%d"[^>]*>(?:(?!</button>).)*?<b>%s</b></button>' % (g, N), value)
    site.swap(r",n=(\d+),c=\{g0:(\d+),g1:(\d+),g2:(\d+),g3:(\d+)\}", (total, n[PR], n[CLAIMED], n[THREAD], n[STALE]))
    site.swap(r'classList\.add\("done"\);b\.textContent=(\d+)', left)
    site.swap(r"<span>\d+ of %s ranked issues</span><span>Also in the workbook: %s repos with their health, and %s skipped" % (N, N, N),
              (left, measured, "{:,}".format(len(final["skipped"]))))
    site.swap(r'<p class="num">%s</p><div><h3>Found' % N, "{:,}".format(found))
    site.swap(r'<p class="num">%s</p><div><h3>Checked' % N, total)
    site.swap(r'<p class="num">%s</p><div><h3>Ranked' % N, left)
    site.swap(r'<h2 class="big">%s of the %s repos with enough data' % (N, N), (under, len(rates)))
    site.swap(r'<svg viewBox="0 0 (\d+) 200" preserveAspectRatio="none" role="img" aria-label="Outside pull request merge rate for %s repos, sorted from 0 to 100 '
              r'percent\. %s are under 50 percent\.">(.*?)</svg>' % (N, N), (len(rates) * 10, len(rates), under, bars(rates)))
    site.swap(r"<span>%s repos under half</span><span>%s repos at half or more</span>" % (N, N), (under, len(rates) - under))
    site.swap(r"\.ends\{display:grid;grid-template-columns:(\d+)fr (\d+)fr", (under, len(rates) - under))
    site.swap(r"width:calc\(100%/(\d+)\);visibility:hidden", len(rates))
    site.swap(r'<th scope="col">Of %s ranked</th>' % N, left)
    for name in ("Claim first", "Hot repo", "Bot risk", "AI banned — write it yourself", "AI disclosure required", "CLA", "Windows: use Docker/WSL"):
        site.swap(r"</i>%s</span></th><td>[^<]*</td><td>%s</td>" % (re.escape(name), N), labels[name])
    by_repo = collections.OrderedDict()
    for key, _ in cells:
        by_repo.setdefault(key.split("#")[0], []).append(key.split("#")[1])
    site.swap(r'id="cells">([^<]*)<', ";".join("%s:%s" % (r, ",".join(x)) for r, x in by_repo.items()) + "|" + "".join(str(g) for _, g in cells))
    site.swap(r'id="rates">([^<]*)<', " ".join("%d/%d" % x for x in rates))
    site.swap(r'full=\["%s already had an open pull request","%s were claimed in the comments","%s looked fine until a reviewer read the thread","%s were stale, '
              r'already fixed, or closed to outside or AI-written PRs","%s are left' % ((N,) * 5), (n[PR], n[CLAIMED], n[THREAD], n[STALE], left))
    site.swap(r"r\.width\*([\d.]+)\),w=", w / 10)
    site.swap(r"if\(c<0\|\|c>(\d+)\|\|w<0\|\|w>(\d+)\)return;", ((w + 2) // 10 - 1, 17))
    site.swap(r"Math\.min\((\d+),Math\.max\(0,Math\.floor\(\(e\.clientX-r\.left\)/r\.width\*(\d+)\)\)\)", (len(rates) - 1, len(rates)))
    site.swap(r'" of (\d+): "\+v\[0\]', len(rates))

    hero = Page("tools/previews/hero.html")
    hw, hh, hero_art = draw(cells, 10)
    hero.swap(r'<div class="head"><p><b>%s</b>of %s issues left after checking</p><span>Test run, ([^<]+)</span>' % (N, N), (left, total, a.date))
    hero.swap(r'<svg viewBox="0 0 (\d+) (\d+)" width="1080" aria-hidden="true">(.*?)</svg>', (hw, hh, hero_art))
    hero.swap(r"Open pull request <b>%s</b>.*?Claimed <b>%s</b>.*?Ruled out by a reviewer <b>%s</b>.*?Stale, fixed or closed <b>%s</b>.*?Still open to you <b>%s</b>" % (
        (N,) * 5), (n[PR], n[CLAIMED], n[THREAD], n[STALE], left))

    social = Page("tools/previews/social.html")
    social.swap(r"<p><b>%s of %s</b> issues left" % (N, N), (left, total))
    social.swap(r'<svg class="grid" viewBox="0 0 (\d+) (\d+)" width="(\d+)" height="747" aria-hidden="true">(.*?)</svg>', (w, h, round(747 * w / h), art))

    readme = Page("README.md")
    readme.swap(r'alt="A grid of %s checked issues, most of them dimmed because they were dropped and %s lit green' % (N, N), (total, left))
    readme.swap(r"<sub>From a real run on ([^,]+), for a fictional", a.date)
    readme.swap(r"In the test run, %s of the %s issues that were checked in full" % (N, N), (dropped, total))
    for text, value in (("Someone already had an open pull request", n[PR]), ("It looked fine until a reviewer read the thread", n[THREAD]), ("It was claimed in the comments", n[CLAIMED]),
                        ("It was stale, already fixed, or in a repo that turns away outside PRs or AI-written code", n[STALE])):
        readme.swap(r"\| %s \| %s \|" % (re.escape(text), N), value)
    readme.swap(r"\*\*%s of the %s repos with enough data" % (N, N), (under, len(rates)))

    llms = Page("docs/llms.txt")
    llms.swap(r"In the test run on ([^,]+), %s of the %s issues checked in full were dropped: %s had an open PR, %s were claimed, %s were ruled out by reading the thread, and %s were" % (
        (N,) * 6), (a.date, dropped, total, n[PR], n[CLAIMED], n[THREAD], n[STALE]))
    llms.swap(r"- %s of the %s repos with enough data" % (N, N), (under, len(rates)))

    for p in (site, hero, social, readme, llms):
        if p.text != p.old:
            print("would change" if a.check else "changed", p.path.relative_to(ROOT).as_posix())
            if not a.check:
                p.path.write_text(p.text, encoding="utf-8", newline="\n")
    print("%d found, %d checked, %d left; dropped: %d open PR, %d claimed, %d by reading, %d stale or closed. %d of %d repos under half (%d measured)" % (
        found, total, left, n[PR], n[CLAIMED], n[THREAD], n[STALE], under, len(rates), measured))


if __name__ == "__main__":
    main()
