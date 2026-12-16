"""Fetching issues with their comments and linked PRs, and `scout.py thread`."""
import re

from core import client
from rules import is_bot

ISSUE_FIELDS = """
  number title url state createdAt updatedAt closedAt
  author { login __typename } authorAssociation
  body
  labels(first: 20) { nodes { name } }
  assignees(first: 5) { nodes { login } }
  comments(last: 40) { totalCount nodes { author { login __typename } authorAssociation body createdAt } }
  closedByPullRequestsReferences(first: 10, includeClosedPrs: true) { nodes { number state url isDraft createdAt updatedAt author { login __typename } repository { nameWithOwner } } }
  timelineItems(last: 60, itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT, ASSIGNED_EVENT, UNASSIGNED_EVENT, LABELED_EVENT]) {
    nodes {
      __typename
      ... on CrossReferencedEvent { createdAt willCloseTarget source { __typename ... on PullRequest { number state url isDraft createdAt updatedAt author { login __typename } repository { nameWithOwner } } } }
      ... on ConnectedEvent { createdAt subject { __typename ... on PullRequest { number state url isDraft createdAt updatedAt author { login __typename } repository { nameWithOwner } } } }
      ... on AssignedEvent { createdAt assignee { __typename ... on User { login } } }
      ... on UnassignedEvent { createdAt assignee { __typename ... on User { login } } }
      ... on LabeledEvent { createdAt label { name } actor { login } }
    }
  }
"""


def fetch_issues_graphql(gh, full, numbers):
    owner, name = full.split("/")
    out = {}
    for i in range(0, len(numbers), 8):
        chunk = numbers[i:i + 8]
        body = "\n".join("i%d: issue(number: %d) { %s }" % (n, n, ISSUE_FIELDS) for n in chunk)
        q = "query($o:String!, $n:String!) { repository(owner:$o, name:$n) { %s } }" % body
        d = gh.graphql(q, {"o": owner, "n": name}, max_age_hours=1)
        repo = (d or {}).get("repository") or {}
        for n in chunk:
            if repo.get("i%d" % n):
                out[n] = repo["i%d" % n]
    for n in numbers:  # GitHub sometimes times out on a batch: retry the missing ones one by one, then over REST
        if n not in out:
            d = gh.graphql("query($o:String!, $n:String!) { repository(owner:$o, name:$n) { issue(number: %d) { %s } } }" % (n, ISSUE_FIELDS), {"o": owner, "n": name}, max_age_hours=1)
            node = ((d or {}).get("repository") or {}).get("issue") or fetch_issue_rest(gh, full, n)
            if node:
                out[n] = node
    return out


def fetch_issue_rest(gh, full, n):
    it = gh.get("/repos/%s/issues/%d" % (full, n))
    if not it or it.get("pull_request"):
        return None
    comments = gh.get("/repos/%s/issues/%d/comments" % (full, n), {"per_page": 100}) or []
    timeline = gh.get("/repos/%s/issues/%d/timeline" % (full, n), {"per_page": 100}) or []

    def au(u):
        return {"login": (u or {}).get("login"), "__typename": "Bot" if (u or {}).get("type") == "Bot" else "User"}
    tl = []
    for t in timeline:
        ev = t.get("event")
        if ev == "cross-referenced":
            src = (t.get("source") or {}).get("issue") or {}
            if src.get("pull_request"):
                tl.append({"__typename": "CrossReferencedEvent", "createdAt": t.get("created_at"), "willCloseTarget": False,
                           "source": {"__typename": "PullRequest", "number": src.get("number"),
                                      "state": "MERGED" if (src.get("pull_request") or {}).get("merged_at") else (src.get("state") or "").upper(),
                                      "url": src.get("html_url"), "isDraft": src.get("draft"), "createdAt": src.get("created_at"),
                                      "updatedAt": src.get("updated_at"), "author": au(src.get("user")),
                                      "repository": {"nameWithOwner": "/".join((src.get("repository_url") or "").split("/")[-2:])}}})
        elif ev in ("assigned", "unassigned"):
            tl.append({"__typename": "AssignedEvent" if ev == "assigned" else "UnassignedEvent", "createdAt": t.get("created_at"),
                       "assignee": {"login": (t.get("assignee") or {}).get("login")}})
        elif ev == "labeled":
            tl.append({"__typename": "LabeledEvent", "createdAt": t.get("created_at"), "label": {"name": (t.get("label") or {}).get("name")},
                       "actor": {"login": (t.get("actor") or {}).get("login")}})
    return {
        "number": it["number"], "title": it.get("title"), "url": it.get("html_url"), "state": (it.get("state") or "").upper(),
        "createdAt": it.get("created_at"), "updatedAt": it.get("updated_at"), "author": au(it.get("user")),
        "authorAssociation": it.get("author_association"), "body": it.get("body") or "",
        "labels": {"nodes": [{"name": l.get("name")} for l in it.get("labels") or []]},
        "assignees": {"nodes": [{"login": u.get("login")} for u in it.get("assignees") or []]},
        "comments": {"totalCount": it.get("comments", 0), "nodes": [{"author": au(c.get("user")), "authorAssociation": c.get("author_association"),
                                                                    "body": c.get("body") or "", "createdAt": c.get("created_at")} for c in comments]},
        "closedByPullRequestsReferences": {"nodes": []}, "timelineItems": {"nodes": tl},
    }


def cmd_thread(a):
    """Compact view of whole issue threads, for reviewers: everything people wrote, bots left out."""
    gh = client(a)
    for key in a.keys:
        full, n = key.split("#")
        x = (fetch_issues_graphql(gh, full, [int(n)]) if gh.authed else {int(n): fetch_issue_rest(gh, full, int(n))}).get(int(n))
        if not x:
            print("===== %s: not readable" % key)
            continue

        def short(t, w):
            t = re.sub(r"\s+", " ", re.sub(r"<!--.*?-->", " ", t or "", flags=re.S)).strip()
            return t if len(t) <= w else t[:w] + "…"
        print("\n===== %s [%s] %s\n%s | by @%s (%s) %s | labels: %s | assigned: %s" % (
            key, x["state"], x["title"], x["url"], (x["author"] or {}).get("login"), x["authorAssociation"], x["createdAt"][:10],
            ", ".join(l["name"] for l in x["labels"]["nodes"]) or "-", ", ".join(u["login"] for u in x["assignees"]["nodes"]) or "-"))
        print("BODY: " + short(x["body"], a.width * 2))
        for c in x["comments"]["nodes"]:
            if not is_bot(c.get("author")):
                print("- %s @%s (%s): %s" % (c["createdAt"][:10], (c["author"] or {}).get("login"), c["authorAssociation"], short(c["body"], a.width)))
        seen = set()
        for pr in (x.get("closedByPullRequestsReferences") or {}).get("nodes", []) + [t.get("source") or {} for t in x["timelineItems"]["nodes"]]:
            if pr.get("number") and pr.get("state") and pr["number"] not in seen:
                seen.add(pr["number"])
                print("- PR %s#%s %s by @%s" % ((pr.get("repository") or {}).get("nameWithOwner", full), pr["number"], pr["state"], (pr.get("author") or {}).get("login")))
