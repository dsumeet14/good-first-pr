"""What an issue says: labels, linked PRs, claims, invitations and pushback. Facts only; scoring.py judges them."""
import re
from types import SimpleNamespace

from core import INSIDER, days_ago
from rules import (
    BLOCK_RX, BUG_LABEL, BUG_TITLE, CLAIM_RX, CONFIRM_RX, DOCS_RX, FIXED_RX, GOAHEAD_RX, HANDOFF_RX, NO_ASSIGN_RX, OFFER_RX, REPRO_RX, SENT_PR_RX, SOFT_NO_RX,
    WELCOME_RX, is_auto_text, is_bot, sentence_around, strip_template_noise)


def login(x):
    return (x.get("author") or {}).get("login")


def is_insider(x):
    return x.get("authorAssociation") in INSIDER


def nodes(x, key):
    return (x.get(key) or {}).get("nodes") or []


def linked_prs(node, full):
    """Every PR the issue page knows about, once each, with whether it would close the issue."""
    prs = {}

    def add(p, closing=False):
        if not p or p.get("__typename", "PullRequest") != "PullRequest" or p.get("number") is None:
            return
        repo = (p.get("repository") or {}).get("nameWithOwner") or full
        k = repo + "#" + str(p["number"])
        cur = prs.get(k) or {"number": p["number"], "state": p.get("state"), "url": p.get("url"), "draft": p.get("isDraft"),
                             "author": login(p), "bot": is_bot(p.get("author")), "same_repo": repo.lower() == full.lower(),
                             "updated_days": round(days_ago(p.get("updatedAt") or p.get("createdAt")) or 0), "closing": False,
                             "opened_days": days_ago(p.get("createdAt")) if p.get("createdAt") else None}
        cur["closing"] = cur["closing"] or bool(closing)
        prs[k] = cur
    for p in nodes(node, "closedByPullRequestsReferences"):
        add(p, closing=True)
    for t in nodes(node, "timelineItems"):
        if t.get("__typename") == "CrossReferencedEvent":
            add(t.get("source"), closing=t.get("willCloseTarget"))
        elif t.get("__typename") == "ConnectedEvent":
            add(t.get("subject"), closing=True)
    return list(prs.values())


def has_branch(who, body):
    """A link to a branch, commit or comparison in the commenter's own fork: the fix is already being written."""
    return bool(who) and bool(re.search(r"(?i)github\.com/(%s/[\w.-]+/(tree|commit|compare)/\S|[\w.-]+/[\w.-]+/compare/\S*\b%s:)" % (re.escape(who), re.escape(who)), body))


def mentioned_prs(comments, full, linked):
    """PRs that only a comment points to, {"acme/cli#388": who said it}. GitHub shows a PR on the issue only when the PR names the issue."""
    known, out = {p["number"] for p in linked if p["same_repo"]}, {}
    for x in comments:
        body = strip_template_noise(x.get("body"))
        if is_bot(x.get("author")) or not SENT_PR_RX.search(body):
            continue
        refs = re.findall(r"(?i)github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", body)
        refs += [(full, n) for n in re.findall(r"(?i)\b(?:pr|pull request)\b[^.\n]{0,40}(?<![\w/])#(\d+)", body)]
        for repo, n in refs:
            if repo.lower() != full.lower() or int(n) not in known:
                out.setdefault("%s#%s" % (repo, n), login(x))
    return out


def find_claims(comments, reporter, insider_issue, outsiders):
    """People who said they'd do it, plus people a maintainer or the reporter handed it to."""
    claims = []
    for x in comments:
        if is_bot(x.get("author")):
            continue
        b = strip_template_noise(x.get("body") or "")
        offers = login(x) != reporter and not is_insider(x) and OFFER_RX.search(b[:1500])
        if CLAIM_RX.search(b[:600].replace("’", "'")) or offers or has_branch(login(x), x.get("body") or ""):
            claims.append({"by": login(x), "days_ago": round(days_ago(x["createdAt"]) or 0), "insider": is_insider(x)})
    # "feel free to take it" right after someone spoke, or addressed to them, hands them the issue
    prev = {"login": reporter, "insider": insider_issue}
    for x in comments:
        if is_bot(x.get("author")):
            continue
        who, body = login(x), x.get("body") or ""
        named = next((m for m in re.findall(r"@([A-Za-z0-9-]+)", body) if m in outsiders and m != who), None)
        if (is_insider(x) or who == reporter) and (GOAHEAD_RX.search(body) or (named and HANDOFF_RX.search(body))):
            to = named or (prev["login"] if not prev["insider"] and prev["login"] != who else None)
            if to:
                claims.append({"by": to, "days_ago": round(days_ago(x["createdAt"]) or 0), "insider": False, "go_ahead_from": who})
        prev = {"login": who, "insider": is_insider(x)}
    return claims


def find_welcome(insiders_spoke):
    """The latest maintainer invitation; one written by a person beats one posted by triage automation."""
    welcome = None
    for x in insiders_spoke:
        if WELCOME_RX.search(x.get("body") or ""):
            auto = is_auto_text(x.get("body"))
            if not (auto and welcome and not welcome["auto"]):
                welcome = {"by": login(x), "days_ago": round(days_ago(x["createdAt"]) or 0), "auto": auto}
    return welcome


def find_pushback(insiders_spoke, welcome):
    out = []
    for x in insiders_spoke[-6:]:
        m = BLOCK_RX.search(x.get("body") or "")
        if m:
            out.append("@%s: \"%s\"" % (login(x), sentence_around(x.get("body") or "", m, 120)))
    soft_no = next((x for x in reversed(insiders_spoke) if SOFT_NO_RX.search(x.get("body") or "")), None)
    if soft_no and not (welcome and not welcome["auto"]):
        out.append("@%s: \"%s\"" % (login(soft_no), sentence_around(soft_no["body"], SOFT_NO_RX.search(soft_no["body"]), 140)))
    return out


def find_fixed(comments):
    """A maintainer's "this is fixed in 1.2", unless somebody answered it (often "still happens here")."""
    people = [x for x in comments if not is_bot(x.get("author"))]
    if not people or not is_insider(people[-1]):
        return None
    m = FIXED_RX.search(people[-1].get("body") or "")
    return "@%s: \"%s\"" % (login(people[-1]), sentence_around(people[-1]["body"], m, 120)) if m else None


def find_driver(comments):
    """An outsider writing long comments this month is already working through it, claim or no claim."""
    talk = {}
    for x in comments:
        if not is_insider(x) and not is_bot(x.get("author")) and (days_ago(x.get("createdAt")) or 999) <= 30:
            t = talk.setdefault(login(x), [0, 0])
            t[0] += 1
            t[1] += len(x.get("body") or "")
    return next((k for k, (n, chars) in talk.items() if chars >= 1500 and n >= 2 or chars >= 3000), None)


def reproduction(is_bug, body):
    if not is_bug:
        return "n/a"
    code = "```" in body or bool(re.search(r"(?m)^( {4}|\t)\S", body))
    steps = bool(REPRO_RX.search(body))
    return "Yes" if (code and steps) or (steps and len(body) > 600) else "Partial" if (code or steps) else "No"


def read_issue(c, node, full):
    """c: the candidate as discovered. node: the issue from GitHub. full: the repo's current owner/name."""
    comments = nodes(node, "comments")
    labels = [x["name"] for x in nodes(node, "labels")]
    label_text = " ".join(labels)
    title, body = node.get("title") or c.get("title") or "", node.get("body") or ""
    created, reporter = node.get("createdAt"), login(node)
    age = days_ago(created) or 0
    insider_issue = is_insider(node)
    insiders_spoke = [x for x in comments if is_insider(x) and not is_bot(x.get("author"))]
    outsiders = {login(x) for x in comments if not is_insider(x) and not is_bot(x.get("author"))}
    if not insider_issue:
        outsiders.add(reporter)
    assigned_at = None
    for t in nodes(node, "timelineItems"):
        if t.get("__typename") == "AssignedEvent":
            assigned_at = t.get("createdAt")
    is_bug = bool(BUG_LABEL.search(re.sub(r"(?i)good.?first.?bug", " ", label_text))) or (bool(BUG_TITLE.search(title)) and not DOCS_RX.search(label_text))
    welcome = find_welcome(insiders_spoke)
    claims = find_claims(comments, reporter, insider_issue, outsiders)
    offered = bool(OFFER_RX.search(strip_template_noise(body)[:5000])) or any(
        login(x) == reporter and OFFER_RX.search(strip_template_noise(x.get("body") or "")[:1500]) for x in comments)
    return SimpleNamespace(
        repo=full, number=node.get("number") or c["number"], url=node.get("url") or c.get("url"), found_via=c.get("found_via", []),
        state=node.get("state") or "OPEN", title=title, body=body, labels=labels, label_text=label_text,
        created=created, updated=node.get("updatedAt"), age=age,
        last_activity=min([days_ago(x.get("createdAt")) for x in comments if x.get("createdAt") and not is_bot(x.get("author"))] + [age]),
        comments=comments, comment_count=(node.get("comments") or {}).get("totalCount", len(comments)),
        reporter=reporter, insider_issue=insider_issue, insiders_spoke=insiders_spoke, outsiders=outsiders,
        assignees=[a["login"] for a in nodes(node, "assignees") if a], assigned_at=assigned_at, linked=linked_prs(node, full),
        is_bug=is_bug, is_docs=bool(re.search(r"(?i)\bdoc", label_text)) or bool(re.search(r"(?i)^\W*(docs?|documentation)\b|\b(typo|readme)\b", title)),
        repro=reproduction(is_bug, body),
        welcome=welcome, no_assign=any(NO_ASSIGN_RX.search(x.get("body") or "") for x in insiders_spoke),
        claims=claims, claimers={cl["by"] for cl in claims}, driver=find_driver(comments), offered=offered,
        confirmed=insider_issue or any(CONFIRM_RX.search(x.get("body") or "") and not is_auto_text(x.get("body")) for x in insiders_spoke),
        pushback=find_pushback(insiders_spoke, welcome), fixed=find_fixed(comments),
        mentioned=mentioned_prs(comments, full, linked_prs(node, full)))
