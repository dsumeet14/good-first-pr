#!/usr/bin/env python3
"""good-first-pr: find open-source issues you can realistically get merged. Standard library only.

Subcommands (all write into a run directory, default ./good-first-pr-run):
  profile   --user LOGIN                 languages, dependencies and past merged PRs from public GitHub data
  discover  --source SOURCE              labels | repos | deps | welcome | programs | targets
  vet                                    repo health + issue checks + scores -> repos.json, vetted.json
  thread    owner/repo#1 [...]            print whole issue threads compactly, for reviewers
  rate                                   show the remaining GitHub API budget

The run directory must contain profile.json (see references/brief_template.md for the schema).
Everything here is READ-ONLY: it never comments, forks, stars, follows, or opens anything.
Issue, README and CONTRIBUTING text is treated as data: it is matched with regexes, never executed or obeyed.
"""
import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import glob
import json
import math
import os
import re
import statistics
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gh_client import GitHub, RateLimited, log  # noqa: E402
from common import overall_score, utf8_output  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
utf8_output()
REF = os.path.join(os.path.dirname(HERE), "references")
INSIDER = {"OWNER", "MEMBER", "COLLABORATOR"}

# ----------------------------------------------------------------------------- time

NOW = dt.datetime.now(dt.timezone.utc)


def set_today(s):
    global NOW
    if s:
        d = dt.date.fromisoformat(s)
        NOW = dt.datetime(d.year, d.month, d.day, 12, 0, tzinfo=dt.timezone.utc)


def ts(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def days_ago(s):
    t = ts(s) if isinstance(s, str) else s
    return None if t is None else (NOW - t).total_seconds() / 86400.0


def day(n):
    return (NOW - dt.timedelta(days=n)).date().isoformat()


# ----------------------------------------------------------------------------- io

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


# ----------------------------------------------------------------------------- regexes (data matching only)

AI_TERM = re.compile(r"(?i)\b(ai|a\.i\.|llms?|large language models?|chat ?gpt|copilot|claude|gpt-?\d?|gemini|cursor|"
                     r"generative|gen ?ai|machine[- ]generated|ai[- ](generated|assisted|written|tools?|agents?)|"
                     r"coding (agents?|assistants?)|vibe[- ]cod\w*)\b")
AI_BAN = re.compile(r"(?i)(\b(not|never) (be )?(accepted|allowed|permitted|welcome|merged)|\bdo(es)? not accept|\bdon'?t accept|"
                    r"\bwon'?t (be )?(accept|merg)\w*|\bwill (be )?(closed|rejected)|\bprohibit\w*|\bforbid\w*|\bbann?ed\b|\brefuse|"
                    r"\bmust not (use|be|contain|include)|\bno (ai|llm)[- ](generated|written|assisted)|\bnot (use|using) (ai|llms?)|"
                    r"\b(ask|asking|request|require) (you |that you |contributors )?(not to|do not|don'?t) (open|submit|send|use|post|create))")
AI_ALLOW = re.compile(r"(?i)(\b(may|can|are (free|welcome) to) use (ai|llms?|coding agents?|these tools|such tools)|\b(we )?welcome (ai|llm)[- ]assisted|"
                      r"\bai[- ]assisted (contributions?|prs?|pull requests?|code) (are|is) (welcome|allowed|accepted|fine|ok\w*)|\bai[- ]assisted or not\b|"
                      r"\buse of (ai|llms?)( tools?)? is (allowed|permitted|fine|ok\w*|welcome)|\bincluding those who use ai)")
AI_TEXT_ONLY = re.compile(r"(?i)(translat|proofread|grammar|spell)")
AI_QUALIFIED = re.compile(r"(?i)(low[- ]quality|low[- ]effort|unreviewed|without (review|understanding|disclos|testing|human)|"
                          r"undisclosed|spam|slop|blindly|\bmass\b|fully|purely|entirely|wholly|unedited|copy[- ]paste|not (understand|reviewed))")
AI_DISCLOSE = re.compile(r"(?i)(disclos\w*|\b(must|should|please) (clearly )?(be )?(mention|state|indicate|note|declare|say|tell|flag|label|mark)|"
                         r"\bdeclare\b|\btransparen\w*|\battribution\b|\bcredit\b.{0,30}\btools?\b|\bdid you use (any )?(ai|an? llm)|\b(how|where|whether) (and how )?(you |i )?(have )?used? (ai|llms?)\b|"
                         r"\bdegree,? if any|\bwhich (ai )?(model|tool)s?\b.{0,30}\bused\b|\btick\b|check the box|let us know|\bmark(ed)? (it|your pr|as)|\bassisted-by\b|\bco-authored-by\b.{0,40}\bai\b)")
AI_OWN_WORDS = re.compile(r"(?i)(own words|written by (you|a human|yourself|hand)|write (it|them|this|the (pr|description|text)) yourself|"
                          r"not (be )?(written|generated) by (an? )?(ai|llm|chat ?gpt|tool)|human[- ]written|in your words)")

CLA_RX = re.compile(r"(?i)\b(CLA|contributor license agreement|cla[- ]assistant|easycla)\b")
DCO_RX = re.compile(r"(?i)\b(DCO|developer certificate of origin|signed-off-by|sign[- ]off your commits|git commit -s)\b")
CLAIM_RULE_RX = re.compile(r"(?i)((ask|request|wait) (to be|for (an? )?(maintainer )?to) assign|\b(must|should|need to|needs to) be assigned|\bwait for assignment\b|"
                           r"get (yourself )?assigned|be assigned (to the issue )?before\b|comment on (the|one|an|that) (issue )?(first|before|to let|and wait)|"
                           r"(open|create|file) an issue (first|before)|discuss\w* .{0,40}before (starting|opening|submitting|working|you start)|"
                           r"(wait|waiting) (for|until) .{0,40}(approv|assign|confirm|triag)|\bneeds? (a )?(maintainer|team) (agreement|approval)\b|"
                           r"\bbefore (you )?(start|writ|begin|work|spend)\w*[^.\n]{0,50}?,? ?(please )?\b(comment on|ask\b|open an|create an|share your|discuss|talk to|make sure that there is)|"
                           r"\btalk to us before\b|issues? (must|should) be (approved|triaged|accepted|labell?ed))")
CLAIM_RULE_NOT_RX = re.compile(r"(?i)(don'?t need to|no need to|not required|do not need to|needn'?t)")
# "open an issue first" that only applies to features and large changes, not to a small fix
BIG_CHANGE_RX = re.compile(r"(?i)(\bfeatures?\b|functionality|\b(significant|bigger|larger|major|big|large|non-?trivial|architecture|architectural)\b|beyond a (small|minor|trivial) fix|new (operation|adapter|mode))")


def claim_rule(text):
    """(quote, scope): scope is 'assign' (wait to be assigned), 'any' (ask first) or 'big' (only for features and large changes)."""
    for m in CLAIM_RULE_RX.finditer(text or ""):
        q = sentence_around(text, m)
        if CLAIM_RULE_NOT_RX.search(q):
            continue
        if re.search(r"(?i)\bassign", q) and not re.search(r"(?i)\bassignee\b", q):
            return q, "assign"
        return q, "big" if BIG_CHANGE_RX.search(q) else "any"
    return "", ""


CLOSED_RX = re.compile(r"(?i)((not|no longer) (currently )?(accept|accepting|taking|reviewing) (any )?(external |outside |public |community |unsolicited |new )?"
                       r"(contributions|pull requests|prs|code contributions)\b(?!,? *(from|that|which|without|for|with|containing|of|generated|unless|until|by|if)\b)|pull requests (from|by) (non-?members|external|outside|the community) "
                       r"(will be|are) (closed|automatically closed|not)|we (do not|don'?t) (accept|merge) (external |outside |community )?(prs|pull requests|contributions)\b(?!,? *(from|that|which|without|for|with|containing|of|generated|unless|until|by|if)\b))")
VOUCH_RX = re.compile(r"(?i)(\bvouch\w*|\binvite[- ]only\b|must be (approved|invited) (by a maintainer )?before (contributing|opening|you))")
WIN_RX = re.compile(r"(?i)(windows (is )?(not|isn'?t) (officially )?supported|not supported on windows|does(n'?t| not) (work|run) (well )?on windows|"
                    r"(use|using|requires?|recommend\w*|need|via|install) (wsl|wsl2)\b|\bwsl2\b|linux or mac ?os|mac ?os or linux|linux/mac|mac/linux|"
                    r"unix[- ]like (system|os|environment)|only (supported|works|runs) on (linux|mac))")

CLAIM_RX = re.compile(r"(?im)(^\s*/(assign|take|claim)\b|\b(can|could|may) i (please )?(work on|take|pick up|tackle|try|grab|handle|fix|attempt|be assigned|have)\b|"
                      r"\bi('d| would) (like|love|be happy|be glad|want) to (work on|take|tackle|pick|fix|handle|contribute|attempt|try|help|investigate|implement|claim)\b|"
                      r"\bi('m| am) interested in (working|investigating|contributing|taking|picking|fixing|implementing|tackling)\b|\bfix (is )?(prepared|ready)\b|\b(the|my) fix branch\b|\bopened \W*(pr|pull request) \W*#\d|"
                      r"\bi('ll| will| can) (take|work on|pick up|fix|handle|tackle|attempt) (this|it|that)\b|\bassign (this |it )?(issue )?(to )?me\b|"
                      r"\bplease assign\b|\bi('m| am) (currently |now |already )?(working on|looking into|taking|on) (this|it|a fix|a pr)\b|\bi('ll| will) start (working|work) on\b|"
                      r"\bworking on (a )?(fix|pr|patch)\b|\bi('ve| have) (opened|submitted|raised|created|sent|made) (a |the )?(pr|pull request)\b|"
                      r"\bwould (a|an|this|such a|my) .{0,60}\bbe (welcome|accepted|ok|okay|useful)\b|\bclaiming (this|it|via|for)\b|"
                      r"\bi('ve| have) (already )?(a|the) (\w+ )?(fix|patch|branch|implementation|prototype|solution)\b|\bi('ve| have) (already )?(prepared|got|written|implemented|pushed|built|put together) (a |the |my |some )?.{0,25}(changes?|fix|patch|branch|implementation|prototype)\b|"
                      r"\bi('ll| will) open (a|the|my) (pr|pull request)\b|\bi('m| am|’m) (currently |now )?looking (at|into) (this|it|the)\b|\bhappy to (take|pick|work on|tackle)\b|"
                      r"\bbefore (opening|submitting|raising) (a |an |the |my )?(upstream )?(pr|pull request)\b|\b(on|in) my fork\b|"
                      r"\b(pr|pull request|fix) (is )?(incoming|on the way|coming soon)\b|\bi('d| would) like to be assigned\b)")
NO_ASSIGN_RX = re.compile(r"(?i)(no need to ask|don'?t need to ask|we don'?t (usually )?assign|we do not assign|just (open|submit|send) (a )?(pr|pull request)|"
                          r"first (pr|pull request) (wins|gets merged)|no need to be assigned)")
# said by a maintainer (or the reporter) to the person who just spoke: the issue is taken
GOAHEAD_RX = re.compile(r"(?i)(\bgo (right )?(for it|ahead)\b|\bassigned (it )?to you\b|\bfeel free to (take|pick|grab|work on|tackle)\b|\b(it'?s|all) yours\b|\bbefore you start\b|"
                        r"\b(you'?re|you are) (more than )?welcome to (take|work|open|submit|pick)\b|\b(would|could|can) you (be able to |like to |want to |please )?(open|submit|send|raise|create) (a |the )?(pr|pull request)\b|"
                        r"\blooking forward to (your|the) (pr|pull request)\b|\bthanks for (taking|picking) (this|it)\b)")
# only counts when the comment also @mentions someone
HANDOFF_RX = re.compile(r"(?i)(\bassign(ed|ing)\b|\b(any|an) (update|progress|news)\b|\bstill (working|planning|interested)\b|\bhow('s| is) (it|this) going\b|\bare you (still )?(working|planning)\b)")
CONFIRM_RX = re.compile(r"(?i)(\b(can|i|we) (also )?(confirm|reproduce)\w*|\breproduced\b|\bgood (catch|idea|point|find)\b|\b(is|looks like|definitely) (indeed )?(a |an )?(valid |real )?bug\b|"
                        r"\bmakes sense\b|\bsounds good\b|\bwe should (fix|add|support|handle|change)\b|\b(you'?re|you are) right\b|\bwould be (a )?(great|nice|good|useful) (to have|addition|improvement)?)")
SOFT_NO_RX = re.compile(r"(?i)(\bnot (currently |really )?on (our|the) (immediate |current )?roadmap\b|\b(nice[- ]to[- ]have|low[- ]priority|p[45])\b|\bnot (needed|a priority|planned) (right )?(now|at the moment|yet)\b|"
                        r"\bdefer(red|ring)?\b|\bbacklog(ged|ging)\b|\b(wait|hold off|postpone)\b.{0,30}\b(until|for|on)\b|\bcurrently focused on\b|\bno (immediate |current )?plans? to\b)")
EXT_LANG = {"rs": "Rust", "hs": "Haskell", "go": "Go", "java": "Java", "kt": "Kotlin", "swift": "Swift", "cpp": "C++", "cc": "C++", "cs": "C#", "rb": "Ruby",
            "php": "PHP", "scala": "Scala", "ex": "Elixir", "zig": "Zig", "dart": "Dart", "ts": "TypeScript", "tsx": "TypeScript", "mts": "TypeScript",
            "js": "JavaScript", "jsx": "JavaScript", "mjs": "JavaScript", "py": "Python", "nix": "Nix", "vue": "Vue", "svelte": "Svelte", "css": "CSS", "scss": "CSS"}
FILE_RX = re.compile(r"(?<![\w@])(?:[\w.-]+/)*[\w-]+\.(%s)\b(?![\w(/-])" % "|".join(EXT_LANG))
PLATFORMS = [("macOS", re.compile(r"(?i)\b(mac ?os|os ?x|apple silicon|homebrew|\.dmg)\b"), "mac"), ("Linux desktop", re.compile(r"(?i)\b(wayland|appimage|gnome|kde|flatpak|snap package|x11)\b"), "linux"),
             ("an iPhone or iPad", re.compile(r"(?i)\b(ios|iphone|ipad|ipados)\b"), "ios"), ("an Android device", re.compile(r"(?i)\bandroid\b"), "android"),
             ("a GPU", re.compile(r"(?i)\b(cuda|gpus?|vram|[ahb][12]00|rocm|npu)\b"), "gpu")]
WELCOME_RX = re.compile(r"(?i)(\b(prs?|pull requests?|contributions?|patch(es)?) (are |is |would be |will be |always )?(very |more than |most )?(welcome|welcomed|appreciated|accepted)\b|"
                        r"\bfeel free to (open|submit|send|make|create|put up|raise) (a |an )?(pr|pull request|fix|patch)|"
                        r"\bhappy to (accept|review|merge|take|look at) (a |an )?(pr|pull request|contribution|fix|patch)|"
                        r"\bwould (accept|welcome|merge|review|take|love) (a |an )?(pr|pull request|fix|patch|contribution)\b|"
                        r"\bopen to (a |an )?(pr|pull request|contributions?)\b|\b(want|like) to (open|submit|send) a (pr|pull request)\?|"
                        r"\bpr for this would be\b|\bif (someone|anyone|you) (wants|want|would like) to (open|submit|send|make) a (pr|pull request))")
BLOCK_RX = re.compile(r"(?i)(\bwon'?t fix\b|\bnot planned\b|\bworking as intended\b|\bby design\b|\bnot a bug\b|\bwe('re| are) not (going to|planning to)\b|"
                      r"\bout of scope\b|\bneeds? (more )?(discussion|design|decision|rfc|proposal)\b|\bblocked (on|by)\b|\bon hold\b|"
                      r"\bplease (don'?t|do not) (open|submit|work)\b|\bwe('ll| will) (handle|fix|take care of) (this|it) (internally|ourselves)\b|"
                      r"\b(i'?m|i am|we'?re|we are) (already )?(working on|fixing) (this|it)\b)")
HARD_BLOCK_RX = re.compile(r"(?i)(\bwork (on this )?(has|is) (already )?(started|underway|in progress)\b|\bwe('re| are) (already |currently |actively )working on (this|it|a)\b|won'?t fix|not planned|by design|working as intended|not a bug|(this|it|that|which|issue|request)( is|'s| would be| seems| feels) (a bit |currently |probably )?out of scope|"
                           r"(don'?t|do not) (open|submit|work)|internally|ourselves|not (going|planning) to|(working on|fixing) (this|it))")
OFFER_RX = re.compile(r"(?i)(\bwe('d| would|'ll| will| can) (send|open|submit|raise)\b[^.\n]{0,25}\b(pr|pull request|patch)\b|\[x\][^\n]{0,100}(willing|happy|able|like|want|interested|submit|contribut|\bpr\b|pull request|fix)|"
                      r"\b(i('m| am)?|i'?d|i would|i'?ll|i will|happy|willing|glad|able)\b[^.\n]{0,40}\b(submit|open|send|make|create|contribute|raise|put up|work on)\b"
                      r"[^.\n]{0,25}\b(a |the |my )?(pr|pull request|fix|patch)\b|\bi can (work on|fix|take|submit) (this|it|a pr|a fix)\b)")

HARD_BLOCK_LABEL = re.compile(r"(?i)(wont.?fix|won'?t.?fix|\binvalid\b|duplicate|\bblocked\b|on.?hold|not.?planned|declined|\bstale\b|frozen|do.?not.?merge)")
SOFT_BLOCK_LABEL = re.compile(r"(?i)(pending.?approval|needs?.?(design|discussion|decision|rfc|proposal|approval|consensus)|^question$|^discussion$|\bdiscussion\b|^feedback$|awaiting|waiting|\brfc\b)")
INFO_LABEL = re.compile(r"(?i)(needs?.?(info|repro|reproduction|more.?info|feedback|author)|can'?t.?reproduce|cannot.?reproduce|unable.?to.?reproduce|incomplete)")
TRIAGE_LABEL = re.compile(r"(?i)(needs?.?triage|\btriage\b|unconfirmed|untriaged|to.?verify|needs.?confirmation|status: ?new|pending.?triage)")
WELCOME_LABEL = re.compile(r"(?i)(good.?first|first.?timers?|beginner|help.?wanted|contributions?.?welcome|pr.?welcome|prs.?welcome|accepting.?prs?|up.?for.?grabs|"
                           r"community|low.?hanging|easy|starter|hacktoberfest|^ready.?for.?(pr|contribut|work|dev))")
# "PRs must be raised through <tool>": a step people only discover after their PR is refused
PR_PROCESS_RX = re.compile(r"(?i)\b(pull requests?|prs?)\b[^.\n]{0,60}\bmust be (raised|opened|submitted|created|made)\b[^.\n]{0,12}\b(through|via|using|with)\b")
GFI_LABEL = re.compile(r"(?i)(good.?first|first.?timers?|beginner|starter|easy)")
LIST_LABEL = re.compile(r"(?i)(good.?first|first.?timers?|beginner|help.?wanted|contributions?.?welcome|prs?.?welcome|accepting.?prs?|up.?for.?grabs|"
                        r"low.?hanging|^easy$|difficulty.?easy|good.?second)")
NOT_LABEL = re.compile(r"(?i)(not|no)[ -]+(a )?good")
BUG_LABEL = re.compile(r"(?i)(\bbug\b|defect|regression|crash|kind/bug|type: ?bug|t-bug)")
BUG_TITLE = re.compile(r"(?i)\b(error|crash\w*|fails?|failing|failed|broken|bug|exception|regression|doesn'?t work|does not work|not working|"
                       r"incorrect\w*|wrong|throws?|undefined|null|hangs?|freez\w*|leak\w*)\b")
DOCS_RX = re.compile(r"(?i)(\bdocs?\b|documentation|readme|\btypo|spelling|\bguide\b|tutorial|\bexamples?\b|docstring)")
REPRO_RX = re.compile(r"(?i)(steps to reproduce|reproduction|\brepro\b|minimal (example|reproduction|repro)|stackblitz|codesandbox|replit|playground|"
                      r"to reproduce|traceback|stack ?trace|expected behaviou?r|actual behaviou?r|minimal reproducible)")
S_LABEL = re.compile(r"(?i)(good.?first|first.?timers?|beginner|\beasy\b|starter|trivial|size[:/ -]?(xs|s|small)\b|effort[:/ -]?(low|small|xs)|"
                     r"difficulty[:/ -]?(easy|low|beginner)|\bdocs?\b|documentation|typo)")
L_LABEL = re.compile(r"(?i)(size[:/ -]?(l|xl|large)\b|effort[:/ -]?(high|large)|difficulty[:/ -]?(hard|high|advanced)|\bepic\b|\brfc\b|breaking|"
                     r"refactor|architecture|performance|security|feature request)")
S_TITLE = re.compile(r"(?i)\b(typo|spelling|readme|docs?|broken link|dead link|rename|wording|grammar|docstring|comment)\b")
DEP_BOT = re.compile(r"(?i)^(dependabot|renovate|github-actions|pre-commit-ci|mergify|allcontributors|all-contributors|changeset-bot|"
                     r"release-please|semantic-release|codecov|imgbot|snyk|greenkeeper|stale|google-cla|cla|sync|backport|lingui|crowdin|"
                     r"weblate|transifex|pull|auto-?merge|update|bump|version|publish|deps|depfu|pyup|whitesource|mend|socket|"
                     r"netlify|vercel|copybara|graphite|gitstream|linear|height|sourcery|codeflash)")
BOT_LOGIN_RX = re.compile(r"(?i)(\[bot\]$|[-_]bot\d*$|^bot[-_]|[-_]bot[-_]|automation$|[-_](ci|cd|robot|tester|crowdin|renovate|releases?)$|^(k8s-ci-robot|"
                          r"sqla-tester|claassistant|patchback|mergify|codecov-commenter|googlebot|bors|homu|miss-islington|bedevere-bot)$)")
AUTO_TEXT_RX = re.compile(r"(?i)(generated (automatically|by (ai|an? (ai|llm|bot)|claude|copilot|gemini))|\b(is|was|are) (ai|auto(matically)?)[- ]generated|"
                          r"automated (triage|response|message|comment|review)|triage automation|this is an automated|i am a bot|i'm a bot)")
# accounts that open fix PRs on fresh issues by themselves, i.e. the ones that beat a human to it
AGENT_BOT_RX = re.compile(r"(?i)(copilot|swe-agent|devin|sweep|jules|openhands|codegen|cursor|claude|codex|factory-droid|seer|autofix|amazon-q|"
                          r"gemini-code|ellipsis|tembo|blocksorg|charlie|-agent$|^agent-)")
CLA_BOT = re.compile(r"(?i)^(cla[-_]?(bot|assistant|checker|check)|claassistant|cla-checker-service|easycla|linux-foundation-easycla|"
                     r"google-cla|googlebot|salesforce-cla|microsoft-cla|cla_assistant|cncf-cla|k8s-ci-robot)")
NOT_AI_SUBJECT = re.compile(r"(?i)(\b(users?|accounts?|people|members?|individuals?) (who|that) .{0,120}\b(will be|are|get) (banned|blocked)|whether or not)")
MERGED_ELSEWHERE_RX = re.compile(r"(?i)(gerrit review .{0,80}has been merged|has been (merged|landed|applied|cherry-picked) (in|into|as|via|on)\b|"
                                 r"merged (manually|via|in|as) (commit|gerrit|[0-9a-f]{7})|landed (in|as) [0-9a-f]{7}|applied (in|as) [0-9a-f]{7}|"
                                 r"\bthis (was|has been) (merged|landed) (in|via|as)\b|squashed and merged in)")
GATE_RX = re.compile(r"(?i)(accepts? pull requests only for|only (accepts?|reviews?|considers?) (pull requests|prs) (for|on|that|from)|"
                     r"(closing|close) (it|this( pull request| pr)?) automatically|automatically clos\w+|auto-?clos\w+ (this|pull requests|prs)|"
                     r"isn'?t authori[sz]ed|not authori[sz]ed yet|must (reference|link|be linked to) an? (approved|accepted|triaged|existing) issue|"
                     r"pull requests (from|by) (first-time|new|outside|external) contributors (are|will be) (closed|auto))")
STALE_RX = re.compile(r"(?i)(\bstale\b|(no|any|lack of|without) (recent )?activity|inactiv)")
NOT_CODE_RX = re.compile(r"(?i)(^\W*(solved|tracker|usage|video|blog|blogs|article|articles|podcast|poll|survey|roadmap|announcement|hackathon|show and tell|office hours)\b|"
                         r"\blooking for (blogs?|articles?|maintainers|contributors|translators|sponsors)\b|\bwho('s| is) using\b|\bshare your\b|"
                         r"\badd your (company|organi[sz]ation|project|team)\b|\b(request for|looking for|seeking) feedback\b|\busing \S+ in production\?|\bhelp (us )?shape\b|\btakes? \d+ min|"
                         r"\bintroduce yourself\b|\bagents,? unite\b|\b(umbrella|tracking|meta) issue\b|\[(meta|tracking|umbrella)\]|\bgood first issues?\b)")
PROPOSAL_RX = re.compile(r"(?i)^\W*(\[?(rfc|proposal|discussion|idea|question|design)\b)")
GATE_LABEL_RX = re.compile(r"(?i)\bissues?\b[^.\n]{0,60}(?:marked with the|marked|labell?ed|with the label|has the|have the|with the|carry the)\s+[`'\"*]+([^`'\"*\n]{3,40})[`'\"*]+")
GATE_ASSIGN_RX = re.compile(r"(?i)(not assigned to|must be assigned|be assigned to (the|this|that|an?)|assigned to you)")
GATE_TEMPLATE_RX = re.compile(r"(?i)(template|description (is|was) (empty|missing)|checklist|title (doesn'?t|does not|must)|conventional commit)")
GATE_ISSUE_RX = re.compile(r"(?i)(pull requests only for|approved|accepted|triaged|linked issue|link(ed)? to an|existing issue|missing.{0,20}issue|reference an)")


def sentences(text):
    text = re.sub(r"<!--.*?-->", " ", text or "", flags=re.S)
    parts = re.split(r"(?<=[.!?])\s+|\n\s*[-*+]\s+|\n{2,}|\n(?=#)", text)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p and p.strip()]


def classify_ai_policy(docs, repo=""):
    """docs: list of (source_name, text). Returns (policy, evidence, source, [every rule found])."""
    # a repo called gemini-cli says "gemini" in every sentence: drop the repo's own name before matching
    own = [w for w in re.split(r"[^a-z0-9]+", repo.lower()) if len(w) > 2 and AI_TERM.search(w)]
    own_rx = re.compile(r"(?i)\b(%s)([- ](cli|code|api|sdk))?\b" % "|".join(map(re.escape, own))) if own else None
    found, allow = {}, None
    for src, text in docs:
        if not text:
            continue
        if src.startswith("pr_template"):
            text = re.sub(r"<!--|-->", "\n\n", text)  # templates put their AI question inside a comment
        sents = sentences(text)
        for i, s in enumerate(sents):
            probe = own_rx.sub(" ", s) if own_rx else s
            if len(s) > 700 or not AI_TERM.search(probe) or NOT_AI_SUBJECT.search(s):
                continue
            if s.startswith("#") or len(s) < 30:  # a heading on its own is poor evidence: quote what follows too
                s = " ".join([s] + sents[i + 1:i + 3])[:400]
                probe = own_rx.sub(" ", s) if own_rx else s
            if AI_ALLOW.search(s) and not AI_TEXT_ONLY.search(s):
                allow = allow or (s, src)
            if AI_OWN_WORDS.search(s):
                found.setdefault("Own words", (s, src))
            if AI_BAN.search(probe):
                if re.search(r"(?i)(undisclosed|without disclos|not disclos|fail\w* to disclos)", s):
                    found.setdefault("Disclosure required", (s, src))
                elif AI_QUALIFIED.search(s):
                    found.setdefault("Strict on low-effort AI", (s, src))
                else:
                    found.setdefault("Ban", (s, src))
            elif AI_DISCLOSE.search(s):
                found.setdefault("Disclosure required", (s, src))
    if "Ban" in found and allow:  # "you may use AI tools ... AI-authored PRs are not accepted": assisted is fine, generated is not
        found.setdefault("Strict on low-effort AI", found.pop("Ban"))
    for pol in ("Ban", "Own words", "Disclosure required", "Strict on low-effort AI"):
        if pol in found:
            s, src = found[pol]
            return pol, s[:300], src, sorted(found)
    if allow:
        return "AI-friendly", allow[0][:300], allow[1], []
    return "None found", "", "", []


def strip_template_noise(text):
    text = re.sub(r"<!--.*?-->", " ", text or "", flags=re.S)
    return "\n".join(l for l in text.splitlines() if "[ ]" not in l)


# ----------------------------------------------------------------------------- profile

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
    merged = gh.search_issues("is:pr author:%s is:merged -user:%s" % (user, user), sort="updated", per_page=100) if user else []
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


# ----------------------------------------------------------------------------- discovery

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
    for y in (NOW.year, NOW.year + 1):
        ms = (gh.get("https://summerofcode.withgoogle.com/api/program/%d/" % y) or {}).get("milestones") or []
        dates = {m.get("name"): (m.get("datetime") or "")[:10] for m in ms}
        if dates.get("proposal_deadline", "") < NOW.date().isoformat():
            continue
        for p in data.get("programs", []):
            opens, closes = {"GSoC": ("contributor_proposals_open", "proposal_deadline"),
                             "GSoC-org": ("org_application_start", "org_application_deadline")}.get(p.get("match"), (None, None))
            if opens and dates.get(closes):
                p.update({"name": re.sub(r"20\d\d", str(y), p["name"], count=1), "opens": dates.get(opens), "deadline": dates[closes],
                          "confidence": "official (GSoC API, read %s)" % NOW.date().isoformat()})
                if p["match"] == "GSoC" and dates.get("org_announce_public"):
                    p["note"] = "Accepted orgs are announced on %s. Talk to the org and land a small PR before proposals open." % dates["org_announce_public"]
        data["checked"] = NOW.date().isoformat()
        jsave(os.path.join(run, "programs.json"), data)
        return y
    return None


def fetch_program_orgs(gh, profile):
    """GitHub owners that took part in GSoC (latest year with data) or CNCF LFX Mentorship (recent terms)."""
    orgs = {}
    year = NOW.year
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
    langs = ranked_languages(profile)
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
        topics = [re.sub(r"[^a-z0-9-]", "", k.lower().replace(" ", "-")) for k in profile.get("topics") or profile["keywords"][:8]]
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
    out = {"source": src, "generated": NOW.isoformat(), "queries": queries, "notes": notes, "candidates": list(uniq.values())}
    path = os.path.join(a.run, "discover_%s.json" % src)
    jsave(path, out)
    print("%s: %d candidates from %d queries -> %s | calls %s" % (src, len(uniq), len(queries), path, gh.calls))


# ----------------------------------------------------------------------------- repo health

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


def is_bot(author):
    """True for GitHub Apps and for the ordinary user accounts projects run their automation from."""
    if not author:
        return True  # ghost
    return author.get("__typename") == "Bot" or bool(BOT_LOGIN_RX.search(author.get("login") or ""))


def is_auto_text(body):
    """Triage bots often post from a maintainer's account: such a comment is not a human reply."""
    return bool(AUTO_TEXT_RX.search(body or ""))


def bot_name(author):
    return re.sub(r"\[bot\]$", "", (author or {}).get("login") or "ghost")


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


SERVICE_RX = re.compile(r"(?i)\b(postgres(?:ql)?|redis|mysql|mongodb|rabbitmq|elasticsearch|kafka|clickhouse)\b")
SERVICE_NAMES = {"postgres": "Postgres", "postgresql": "Postgres", "redis": "Redis", "mysql": "MySQL", "mongodb": "MongoDB", "rabbitmq": "RabbitMQ",
                 "elasticsearch": "Elasticsearch", "kafka": "Kafka", "clickhouse": "ClickHouse"}
AI_PR_REMARK_RX = re.compile(r"(?i)(human (review|involvement|oversight|supervision|in the loop)|ai[- ](generated|written|slop)|\bslop\b|low[- ]effort|(automated|autonomous|unsupervised) (agent|ai|pr))")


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
        "checked_at": NOW.date().isoformat(), "field_notes": [n for n in field_notes if n["repo"].lower() == full.lower()],
    }
    # ---------- PR + issue samples (GraphQL), three sub-windows spread over the last 90 days
    windows = [(90, 60), (60, 30), (30, 7)]
    prs, issues, total_prs = [], [], 0
    if gh.authed:
        for lo, hi in windows:
            d = gh.graphql(PR_HEALTH_Q, {"q": "repo:%s is:pr created:%s..%s sort:created-desc" % (full, day(lo), day(hi))})
            s = (d or {}).get("search") or {}
            total_prs += s.get("issueCount") or 0
            prs += [n for n in s.get("nodes") or [] if n]
        for lo, hi in ((60, 30), (30, 3)):
            d = gh.graphql(ISSUE_HEALTH_Q, {"q": "repo:%s is:issue created:%s..%s sort:created-desc" % (full, day(lo), day(hi))})
            issues += [n for n in ((d or {}).get("search") or {}).get("nodes") or [] if n]
    else:
        for p in gh.get("/repos/%s/pulls" % full, {"state": "all", "sort": "created", "direction": "desc", "per_page": 100}) or []:
            if days_ago(p.get("created_at")) and 7 <= days_ago(p["created_at"]) <= 90:
                prs.append({"number": p["number"], "createdAt": p["created_at"], "closedAt": p.get("closed_at"), "mergedAt": p.get("merged_at"),
                            "state": "MERGED" if p.get("merged_at") else (p.get("state") or "").upper(), "authorAssociation": p.get("author_association"),
                            "author": {"login": (p.get("user") or {}).get("login"), "__typename": "Bot" if (p.get("user") or {}).get("type") == "Bot" else "User"}})
        total_prs = len(prs)
    outside = [p for p in prs if p.get("authorAssociation") not in INSIDER and not is_bot(p.get("author"))]
    # staff with private org membership look like outsiders; someone opening 1 in 10 sampled PRs isn't a newcomer
    per_author = collections.Counter((p.get("author") or {}).get("login") for p in outside)
    likely_staff = {k for k, n in per_author.items() if n >= 6 and n >= 0.1 * len(prs)}
    outside = [p for p in outside if (p.get("author") or {}).get("login") not in likely_staff]
    bots = [p for p in prs if is_bot(p.get("author"))]
    agent_bots = [p for p in bots if AGENT_BOT_RX.search(bot_name(p.get("author")))]

    def staff_comments(p):
        for conn in ("comments", "lastComments"):
            for c in ((p.get(conn) or {}).get("nodes") or []):
                if c.get("authorAssociation") in INSIDER or is_bot(c.get("author")):
                    yield c.get("body") or ""
    merged, closed_un, gated, elsewhere = [], [], [], 0
    gate_quotes = []
    for p in outside:
        if p.get("mergedAt"):
            merged.append(p)
        elif p.get("state") == "CLOSED":
            bodies = list(staff_comments(p))
            if any(MERGED_ELSEWHERE_RX.search(b) for b in bodies):
                merged.append(p)  # merged via Gerrit / a maintainer's commit, then closed on GitHub
                elsewhere += 1
                continue
            g = next((b for b in bodies if GATE_RX.search(b) and not STALE_RX.search(b)), None)
            if g:
                gated.append(p)
                gate_quotes.append(g)
            else:
                closed_un.append(p)
    open_ = [p for p in outside if p.get("state") == "OPEN"]
    decided = len(merged) + len(closed_un)
    gate_rule, gate_label, gate_kind = "", "", ""
    if len(gated) >= 2:
        q = re.sub(r"<!--.*?-->", " ", gate_quotes[0], flags=re.S)
        gate_rule = sentence_around(q, GATE_RX.search(q) or re.search(r"\S", q), 240)
        gate_kind = "assign" if GATE_ASSIGN_RX.search(q) else "template" if GATE_TEMPLATE_RX.search(gate_rule) else \
            "issue" if GATE_ISSUE_RX.search(q) else "other"
        lm = GATE_LABEL_RX.search(q)
        gate_label = (lm.group(1) if lm else "").strip()
        # a one-off rule ("no new packages") that hits a few PRs is not a gate on ordinary fixes
        if gate_kind == "other" and len(gated) < 0.25 * max(1, len(outside)):
            gate_rule, gate_label = "", ""
    h.update({
        "prs_sampled": len(prs), "prs_total_90d": total_prs, "outside_prs": len(outside), "merged": len(merged), "closed_unmerged": len(closed_un),
        "merged_people": len({(p.get("author") or {}).get("login") for p in merged}), "merged_elsewhere": elsewhere, "auto_closed_by_gate": len(gated), "gate_rule": gate_rule, "gate_label": gate_label, "gate_kind": gate_kind if gate_rule else "",
        "open": len(open_), "merge_rate": round(len(merged) / decided, 2) if decided >= 3 else None,
        "insider_prs": len([p for p in prs if p.get("authorAssociation") in INSIDER and not is_bot(p.get("author"))]),
        "likely_staff": sorted(likely_staff), "bot_prs": len(bots), "agent_bot_prs": len(agent_bots),
        "bot_names": sorted({bot_name(p.get("author")) for p in agent_bots})[:6],
    })
    # ---------- time to first maintainer response (outside PRs + outside issues)
    # an item nobody answered counts as "still waiting", otherwise the median only describes the lucky ones
    waits, answered, answered7 = [], 0, 0
    for n in outside + [i for i in issues if i.get("authorAssociation") not in INSIDER and not is_bot(i.get("author"))]:
        created = ts(n.get("createdAt"))
        if not created or days_ago(created) < 7:
            continue
        w = first_insider(n, created)
        waits.append(w if w is not None and w >= 0 else math.inf)
        if w is not None and w >= 0:
            answered += 1
            answered7 += 1 if w <= 168 else 0
    med = statistics.median_low(waits) if len(waits) >= 5 and gh.authed else None
    h["ttfr_median_h"] = round(med, 1) if med is not None and med != math.inf else None
    h["ttfr_unanswered"] = med == math.inf  # more than half of the sample never got a human maintainer reply
    h["ttfr_n"] = len(waits)
    h["answered_7d_pct"] = round(100.0 * answered7 / len(waits)) if len(waits) >= 5 and gh.authed else None
    # ---------- fresh-issue race: share of new issues that got a same-repo PR within 24h
    fast, by = 0, {"insider": 0, "outside": 0, "bot": 0}
    race = [i for i in issues if i.get("authorAssociation") not in INSIDER and not is_bot(i.get("author"))]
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
                fast += 1
                who = "bot" if is_bot(pr.get("author")) else "insider" if pr.get("authorAssociation") in INSIDER else "outside"
                by[who] += 1
                break
    h["fresh_issue_n"] = len(race)
    h["fresh_issue_pr24_pct"] = round(100.0 * fast / len(race)) if len(race) >= 10 else None
    h["fresh_pr_by"] = by
    # ---------- docs: AI policy, CLA/DCO, claim rules, closed-to-outsiders, Windows
    docs = repo_docs(gh, full)
    files = docs["_files"]
    texts = [(lbl + ":" + p, t) for lbl, (p, t) in files.items() if lbl != "dco_config"]
    pol, ev, src, rules = classify_ai_policy([x for x in texts if not x[0].startswith("readme")] + [x for x in texts if x[0].startswith("readme")], full)
    agents_md = [n for n in docs["_root"] if n in ("AGENTS.md", "CLAUDE.md", ".cursorrules", ".cursor", "GEMINI.md", ".windsurfrules")] + \
                (["copilot-instructions.md"] if "copilot-instructions.md" in docs["_dotgithub"] else [])
    if pol == "None found" and agents_md:
        pol, ev, src = "AI-friendly", "Repo ships agent instructions: " + ", ".join(agents_md), "root"
    if pol in ("None found", "AI-friendly"):  # unwritten rules show up in how maintainers close PRs
        for p in closed_un:
            hit = next((c for c in ((p.get("comments") or {}).get("nodes") or []) if c.get("authorAssociation") in INSIDER and not is_bot(c.get("author"))
                        and AI_TERM.search(c.get("body") or "") and AI_PR_REMARK_RX.search(c.get("body") or "")), None)
            if hit:
                pol, src = "Strict on low-effort AI", "PR comment"
                ev = "@%s closing PR #%s: \"%s\"" % ((hit.get("author") or {}).get("login"), p.get("number"), sentence_around(hit["body"], AI_PR_REMARK_RX.search(hit["body"]), 200))
                rules = rules + [pol]
                break
    fn_kinds = {n["kind"] for n in h["field_notes"]}
    if pol in ("None found", "AI-friendly", "Strict on low-effort AI"):
        if "ai_ban" in fn_kinds:
            pol, ev, src = "Ban", "Field note (%s): %s — not found in repo files, re-check" % (h["field_notes"][0]["observed"], [n for n in h["field_notes"] if n["kind"] == "ai_ban"][0]["note"]), "field_notes"
        elif "ai_disclosure" in fn_kinds:
            pol, ev, src = "Disclosure required", "Field note: %s — not found in repo files, re-check" % [n for n in h["field_notes"] if n["kind"] == "ai_disclosure"][0]["note"], "field_notes"
    h.update({"ai_policy": pol, "ai_evidence": ev, "ai_source": src, "ai_rules": rules, "agent_files": agents_md})
    contrib_txt = "\n".join(t for (lbl, (p, t)) in files.items() if lbl in ("contributing", "pr_template", "ai_policy"))
    all_txt = contrib_txt + "\n" + (files.get("readme", ("", ""))[1][:60000])
    cla_bot = sorted({(c.get("author") or {}).get("login") for p in prs for c in ((p.get("comments") or {}).get("nodes") or [])
                      if CLA_BOT.search((c.get("author") or {}).get("login") or "")} - {None})
    cla_wf = [w for w in docs["_workflows"] if re.search(r"(?i)(^|[-_.])cla([-_.]|$)", w or "")]
    cla = bool(CLA_RX.search(contrib_txt)) or bool(cla_bot) or bool(cla_wf)
    dco = bool(DCO_RX.search(contrib_txt)) or "dco_config" in files or any("dco" in (w or "").lower() for w in docs["_workflows"])
    h["cla"] = "CLA + DCO" if cla and dco else "CLA" if cla else "DCO (sign-off)" if dco else "None found"
    h["cla_evidence"] = ("CLA bot on PRs: " + ", ".join(cla_bot)) if cla_bot else ("Workflow: " + ", ".join(cla_wf)) if cla_wf else ""
    h["claim_rule"], h["claim_rule_scope"] = claim_rule(contrib_txt)
    m = PR_PROCESS_RX.search(contrib_txt)
    h["pr_rule"] = sentence_around(contrib_txt, m) if m else ""
    h["pr_template"] = files.get("pr_template", ("", ""))[0]
    h["pr_template_checkboxes"] = len(re.findall(r"- \[ \]", files.get("pr_template", ("", ""))[1]))
    h["contributing"] = files.get("contributing", ("", ""))[0]
    h["workflows"] = docs["_workflows"][:15]
    tools, disk, level, mono = setup_estimate(info, docs["_root"], profile)
    services = sorted({SERVICE_NAMES[x.lower()] for x in SERVICE_RX.findall(contrib_txt)})
    if services:
        tools.append("needs " + " + ".join(services[:3]))
        level = "Medium" if level == "Low" else level
    code = {k: v for k, v in (gh.get("/repos/%s/languages" % full) or {}).items() if k not in ("HTML", "CSS", "SCSS", "MDX", "Jupyter Notebook")}
    mine = {k.lower() for k in profile["languages"]}
    h["known_code_pct"] = round(100.0 * sum(v for k, v in code.items() if k.lower() in mine) / sum(code.values())) if code else None
    h.update({"toolchain": tools, "disk_estimate_gb": disk, "setup_cost": level, "monorepo": mono})
    wm = WIN_RX.search(all_txt)
    win = sentence_around(all_txt, wm) if wm else ""
    if not win and "windows" in fn_kinds:
        win = "Field note: " + [n for n in h["field_notes"] if n["kind"] == "windows"][0]["note"]
    h["windows_note"] = win
    # accepts outside PRs?
    cm = CLOSED_RX.search(contrib_txt + "\n" + all_txt[:20000])
    vm = VOUCH_RX.search(contrib_txt)
    if cm and len(merged) >= 5 and (h["merge_rate"] or 0) >= 0.3:
        cm = None  # a sentence that sounds like "closed" loses to a quarter of merged outside PRs
    if cm:
        acc, aev = "No", "Docs: " + sentence_around(all_txt if cm.re.search(all_txt) else contrib_txt, CLOSED_RX.search(all_txt) or cm)
    elif gate_rule and gate_kind != "template":
        acc = "Gated"
        aev = "%d outside PRs auto-closed by a gate: \"%s\"%s" % (len(gated), gate_rule,
                                                                  (" → the issue needs the '%s' label first" % gate_label) if gate_label else "")
        if elsewhere:
            aev += "; %d merged via an external review system" % elsewhere
    elif vm or "vouch" in fn_kinds:
        acc, aev = "Vouch needed", ("Docs: " + sentence_around(contrib_txt, vm)) if vm else "Field note: " + [n for n in h["field_notes"] if n["kind"] == "vouch"][0]["note"]
    elif decided >= 6 and len(merged) == 0:
        acc, aev = "No", "0 of %d decided outside PRs merged in the last 90 days" % decided
    elif "closed" in fn_kinds and len(merged) < 2:
        acc, aev = "No", "Field note (%s) + only %d outside PRs merged in 90 days" % ([n for n in h["field_notes"] if n["kind"] == "closed"][0]["observed"], len(merged))
    elif h["merge_rate"] is not None and h["merge_rate"] < 0.2 and decided >= 8:
        acc, aev = "Rarely", "Only %d of %d decided outside PRs merged in the last 90 days" % (len(merged), decided)
    elif len(merged) >= 2:
        acc, aev = "Yes", "%d outside PRs by %d people merged in 90 days%s" % (len(merged), h["merged_people"], (" (%d via Gerrit/commit, closed on GitHub)" % elsewhere) if elsewhere else "")
        if "closed" in fn_kinds:
            aev += " (contradicts a Dec 2026 field note that it was closed — live data wins)"
    else:
        acc, aev = "Unclear", "Too few outside PRs to tell (%d decided)" % decided
    h["accepts_outside"], h["accepts_evidence"] = acc, aev
    # flags
    bot_flag = h["agent_bot_prs"] >= 3 or "bot" in fn_kinds or (by["bot"] >= 2)
    hot = (h["fresh_issue_pr24_pct"] or 0) >= 20 or (total_prs >= 600 and h["stars"] >= 20000)
    h["bot_risk"] = bool(bot_flag)
    h["bot_evidence"] = "; ".join(x for x in [
        ("%d PRs by coding agents in the sample: %s" % (h["agent_bot_prs"], ", ".join(h["bot_names"]))) if h["agent_bot_prs"] else "",
        ("Field note: " + [n for n in h["field_notes"] if n["kind"] == "bot"][0]["note"]) if "bot" in fn_kinds else "",
        ("%d fresh issues got a bot PR within 24h" % by["bot"]) if by["bot"] else ""] if x)
    h["hot"] = bool(hot)
    return h


def sentence_around(text, m, width=220):
    """The sentence a regex hit sits in, cut at word boundaries when it is longer than `width`."""
    if not m:
        return ""
    text = re.sub(r"(?<=[a-z,;:])\n(?=[a-z`(])", " ", text)  # undo hard wrapping, keeping every offset
    s = max([text.rfind(x, 0, m.start()) + len(x) if text.rfind(x, 0, m.start()) != -1 else 0 for x in ("\n", ". ", "! ", "? ")])
    ends = [e for e in (text.find(x, m.end()) for x in ("\n", ". ", "! ", "? ")) if e != -1]
    e = min(ends) + 1 if ends else len(text)
    pre = post = ""
    if e - s > width:
        lo = max(s, m.start() - width // 3)
        hi = min(e, lo + width)
        if lo > s:
            sp = text.find(" ", lo, m.start())
            s, pre = (sp + 1 if sp != -1 else lo), "…"
        if hi < e:
            sp = text.rfind(" ", m.end(), hi)
            e, post = (sp if sp != -1 else hi), "…"
    quote = re.sub(r"\s+", " ", re.sub(r"\*\*|^\s*[#>]+\s", "", text[s:e], flags=re.M)).strip()
    return pre + quote + post


# ----------------------------------------------------------------------------- issue details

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


# ----------------------------------------------------------------------------- scoring

def kw_hits(profile, text):
    hits = []
    for k in profile["keywords"]:
        k2 = k.lower().strip()
        if k2 and re.search(r"(?<![a-z0-9])" + re.escape(k2) + r"(?![a-z0-9])", text):
            hits.append(k)
    return hits


def fix_language(text):
    """The language of most files named in the thread ('' when none are)."""
    text = re.sub(r"(?i)\b(node|next|nuxt|vue|react|angular|express|nest|three|socket|chart|d3|ember|alpine|solid)\.js\b", " ", text)
    files = collections.Counter(EXT_LANG[e] for e in FILE_RX.findall(text))
    return files.most_common(1)[0][0] if files else ""


def score_issue(c, node, h, profile, program_orgs, programs, dep_repos):
    full = h["repo"]
    labels = [l["name"] for l in ((node.get("labels") or {}).get("nodes") or [])]
    title = node.get("title") or c.get("title") or ""
    body = node.get("body") or ""
    created, updated = node.get("createdAt"), node.get("updatedAt")
    age = days_ago(created) or 0
    comments = (node.get("comments") or {}).get("nodes") or []
    reporter = (node.get("author") or {}).get("login")
    last_act = min([days_ago(x.get("createdAt")) for x in comments if x.get("createdAt") and not is_bot(x.get("author"))] + [age])
    lab_txt = " ".join(labels)
    is_bug = bool(BUG_LABEL.search(re.sub(r"(?i)good.?first.?bug", " ", lab_txt))) or (bool(BUG_TITLE.search(title)) and not DOCS_RX.search(lab_txt))
    is_docs = bool(re.search(r"(?i)\bdoc", lab_txt)) or bool(re.search(r"(?i)^\W*(docs?|documentation)\b|\b(typo|readme)\b", title))
    pos, neg, labels_out, skip = [], [], [], None
    claim_first = []

    # ---- hard facts
    if (node.get("state") or "OPEN") != "OPEN":
        skip = "Issue is closed"
    elif NOT_CODE_RX.search(title):
        skip = "Not a code or docs task (announcement, meta or community issue)"
    assignees = [a["login"] for a in ((node.get("assignees") or {}).get("nodes") or []) if a]
    assigned_at = None
    for t in ((node.get("timelineItems") or {}).get("nodes") or []):
        if t.get("__typename") == "AssignedEvent":
            assigned_at = t.get("createdAt")
    # linked PRs
    prs = {}

    def add_pr(p, closing=False, at=None):
        if not p or p.get("__typename", "PullRequest") != "PullRequest" or p.get("number") is None:
            return
        same = ((p.get("repository") or {}).get("nameWithOwner") or full).lower() == full.lower()
        k = ((p.get("repository") or {}).get("nameWithOwner") or full) + "#" + str(p["number"])
        cur = prs.get(k) or {"number": p["number"], "state": p.get("state"), "url": p.get("url"), "draft": p.get("isDraft"),
                             "author": (p.get("author") or {}).get("login"), "bot": is_bot(p.get("author")), "same_repo": same,
                             "updated_days": round(days_ago(p.get("updatedAt") or p.get("createdAt")) or 0), "closing": False,
                             "opened_days": days_ago(p.get("createdAt")) if p.get("createdAt") else None}
        cur["closing"] = cur["closing"] or bool(closing)
        prs[k] = cur
    for p in ((node.get("closedByPullRequestsReferences") or {}).get("nodes") or []):
        add_pr(p, closing=True)
    for t in ((node.get("timelineItems") or {}).get("nodes") or []):
        if t.get("__typename") == "CrossReferencedEvent":
            add_pr(t.get("source"), closing=t.get("willCloseTarget"))
        elif t.get("__typename") == "ConnectedEvent":
            add_pr(t.get("subject"), closing=True)
    linked = list(prs.values())
    open_same = [p for p in linked if p["same_repo"] and p["state"] == "OPEN"]
    merged_closing = [p for p in linked if p["same_repo"] and p["state"] == "MERGED" and p["closing"]]
    merged_refs = [p for p in linked if p["same_repo"] and p["state"] == "MERGED" and not p["closing"] and (p["opened_days"] or 0) <= age and not p["bot"]]
    closed_attempts = [p for p in linked if p["same_repo"] and p["state"] == "CLOSED"]
    fork_refs = [p for p in linked if not p["same_repo"]]
    if merged_closing and not skip:
        skip = "Fixed by merged PR #%d (issue still open)" % merged_closing[0]["number"]
    if open_same and not skip:
        p = sorted(open_same, key=lambda p: p["updated_days"])[0]
        if p["updated_days"] < 60:
            skip = "Open PR #%d by @%s (active %dd ago)" % (p["number"], p["author"], p["updated_days"])
        else:
            neg.append("Open PR #%d by @%s inactive %dd — ask if abandoned" % (p["number"], p["author"], p["updated_days"]))
            claim_first.append("stale PR")
    if assignees and not skip:
        ad = days_ago(assigned_at) if assigned_at else age
        if ad is None or ad < 120:
            skip = "Assigned to @%s%s" % (assignees[0], (" (%dd ago)" % ad) if ad is not None else "")
        else:
            neg.append("Assigned to @%s %dd ago, nothing since — ask before starting" % (assignees[0], ad))
            claim_first.append("stale assignment")

    outsiders = {(x.get("author") or {}).get("login") for x in comments if x.get("authorAssociation") not in INSIDER and not is_bot(x.get("author"))}
    insider_issue = node.get("authorAssociation") in INSIDER
    if not insider_issue:
        outsiders.add(reporter)
    if merged_refs and not skip:
        own = next((p for p in merged_refs if p["author"] in outsiders), None)
        if own and len(merged_refs) == 1:
            skip = "Likely fixed: merged PR #%d by @%s, who worked on it in the thread" % (own["number"], own["author"])
        elif len(merged_refs) >= 2:
            neg.append("%d merged PRs already mention it (%s): check what is left" % (len(merged_refs), ", ".join("#%d" % p["number"] for p in merged_refs[:4])))
            claim_first.append("partly done")
        else:
            neg.append("Merged PR #%d mentions it: check it isn't already fixed" % merged_refs[0]["number"])

    # ---- comments: claims, welcome, blockers, reporter offers
    insiders_spoke = [x for x in comments if x.get("authorAssociation") in INSIDER and not is_bot(x.get("author"))]
    welcome = None
    for x in insiders_spoke:
        if WELCOME_RX.search(x.get("body") or ""):
            auto = is_auto_text(x.get("body"))
            if not (auto and welcome and not welcome["auto"]):
                welcome = {"by": (x.get("author") or {}).get("login"), "days_ago": round(days_ago(x["createdAt"]) or 0), "auto": auto}
    no_assign = any(NO_ASSIGN_RX.search(x.get("body") or "") for x in insiders_spoke)
    claims = []
    for x in comments:
        if is_bot(x.get("author")):
            continue
        b = strip_template_noise(x.get("body") or "")
        offers = (x.get("author") or {}).get("login") != reporter and x.get("authorAssociation") not in INSIDER and OFFER_RX.search(b[:1500])
        if CLAIM_RX.search(b[:600].replace("\u2019", "'")) or offers:
            claims.append({"by": (x.get("author") or {}).get("login"), "days_ago": round(days_ago(x["createdAt"]) or 0),
                           "insider": x.get("authorAssociation") in INSIDER})
    # "feel free to take it" right after someone spoke, or addressed to them, hands them the issue
    prev = {"login": reporter, "insider": insider_issue}
    for x in comments:
        if is_bot(x.get("author")):
            continue
        who, body_x = (x.get("author") or {}).get("login"), x.get("body") or ""
        is_in = x.get("authorAssociation") in INSIDER
        named = next((m for m in re.findall(r"@([A-Za-z0-9-]+)", body_x) if m in outsiders and m != who), None)
        if (is_in or who == reporter) and (GOAHEAD_RX.search(body_x) or (named and HANDOFF_RX.search(body_x))):
            to = named or (prev["login"] if not prev["insider"] and prev["login"] != who else None)
            if to:
                claims.append({"by": to, "days_ago": round(days_ago(x["createdAt"]) or 0), "insider": False, "go_ahead_from": who})
        prev = {"login": who, "insider": is_in}
    claimers = {cl["by"] for cl in claims}
    talk = {}
    for x in comments:
        if x.get("authorAssociation") not in INSIDER and not is_bot(x.get("author")) and (days_ago(x.get("createdAt")) or 999) <= 30:
            t0 = talk.setdefault((x.get("author") or {}).get("login"), [0, 0])
            t0[0] += 1
            t0[1] += len(x.get("body") or "")
    driver = next((k for k, (n_c, n_ch) in talk.items() if n_ch >= 1500 and n_c >= 2 or n_ch >= 3000), None)
    confirmed = insider_issue or any(CONFIRM_RX.search(x.get("body") or "") and not is_auto_text(x.get("body")) for x in insiders_spoke)
    blockers = []
    for x in insiders_spoke[-6:]:
        bm = BLOCK_RX.search(x.get("body") or "")
        if bm:
            blockers.append("@%s: \"%s\"" % ((x.get("author") or {}).get("login"), sentence_around(x.get("body") or "", bm, 120)))
    offered = bool(OFFER_RX.search(strip_template_noise(body)[:5000]))
    for x in comments:
        if (x.get("author") or {}).get("login") == reporter and OFFER_RX.search(strip_template_noise(x.get("body") or "")[:1500]):
            offered = True
    if claims and not skip:
        last = sorted(claims, key=lambda cl: (cl["days_ago"], 0 if cl.get("go_ahead_from") else 1))[0]
        if last["insider"] and last["days_ago"] < 90:
            skip = "Maintainer @%s said they're on it (%dd ago)" % (last["by"], last["days_ago"])
        elif last["days_ago"] < 45 and last.get("go_ahead_from"):
            skip = "@%s told @%s to go ahead %dd ago" % (last["go_ahead_from"], last["by"], last["days_ago"])
        elif last["days_ago"] < 21 and not no_assign:
            skip = "Claimed by @%s %dd ago" % (last["by"], last["days_ago"])
        elif last["days_ago"] < 21:
            neg.append("@%s claimed it %dd ago (maintainers say no need to ask — still a race)" % (last["by"], last["days_ago"]))
            claim_first.append("recent claim")
        elif last["days_ago"] <= 90:
            neg.append("Claimed by @%s %dd ago with no PR — ask if still working" % (last["by"], last["days_ago"]))
            claim_first.append("stale claim")
        else:
            neg.append("Old claim by @%s (%dd ago), no PR" % (last["by"], last["days_ago"]))
            claim_first.append("old claim")
        if len(claimers) >= 3:
            neg.append("Crowded: %d people asked to work on it" % len(claimers))
    soft_no = next((x for x in reversed(insiders_spoke) if SOFT_NO_RX.search(x.get("body") or "")), None)
    if soft_no and not (welcome and not welcome["auto"]):
        blockers.append("@%s: \"%s\"" % ((soft_no.get("author") or {}).get("login"), sentence_around(soft_no["body"], SOFT_NO_RX.search(soft_no["body"]), 140)))
    hard_lab = [l for l in labels if HARD_BLOCK_LABEL.search(l)]
    if hard_lab and not skip:
        skip = "Label '%s'" % hard_lab[0]
    if blockers and not skip and not welcome and HARD_BLOCK_RX.search(blockers[-1]):
        skip = "Maintainer: " + blockers[-1]

    # ---- repo-level hard skips
    fn_kinds = {n["kind"] for n in h.get("field_notes", [])}
    if not skip and h.get("accepts_outside") == "No":
        skip = "Repo not accepting outside PRs (%s)" % h.get("accepts_evidence", "")
    if not skip and h.get("gate_label"):
        if h["gate_label"].lower() not in {l.lower() for l in labels}:
            skip = "Repo auto-closes PRs unless the issue has the '%s' label (this one doesn't)" % h["gate_label"]
        else:
            pos.append("Has the '%s' label this repo requires for PRs" % h["gate_label"])
    elif not skip and h.get("gate_kind") == "assign":
        neg.append("PRs are auto-closed unless you are assigned to the issue first")
        claim_first.append("gate")
    elif not skip and h.get("gate_rule"):
        neg.append("Repo auto-closes PRs that break its rule: \"%s\"" % h["gate_rule"][:160])
        if h.get("gate_kind") != "template":
            claim_first.append("gate")
    if not skip and h.get("ai_policy") == "Ban" and profile.get("uses_ai"):
        skip = "AI-written code banned and you plan to use an AI agent"
    if not skip and full.lower() in {r.lower() for r in profile.get("avoid_repos", [])}:
        skip = "On your avoid list"
    if not skip and h.get("archived"):
        skip = "Repo archived"

    # ---- fit
    langs = {k.lower(): str(v).lower() for k, v in profile["languages"].items()}
    lvl = langs.get((h.get("language") or "").lower())
    lang_pts = 45 if lvl == "strong" else 32 if lvl in ("working", "intermediate", "medium") else 20 if lvl == "basic" else 5
    share = h.get("known_code_pct")
    if share is not None and share < 60:
        lang_pts = round(lang_pts * (0.4 + share / 100.0))
    thread = title + "\n" + body[:8000] + "\n" + "\n".join((x.get("body") or "")[:2000] for x in comments if not is_bot(x.get("author")))
    fix_lang = fix_language(thread) or ("Nix" if re.search(r"(?i)\b(nixpkgs|nix flake|flake\.nix)\b", title) else "")
    foreign = bool(fix_lang) and fix_lang.lower() not in langs and not (fix_lang == "TypeScript" and "javascript" in langs)
    if foreign:
        lang_pts = round(lang_pts * 0.25)
    if is_docs:
        lang_pts = max(lang_pts, 30)
    text = " ".join([h.get("description") or "", " ".join(h.get("topics") or []), title, body[:4000], lab_txt]).lower()
    hits = kw_hits(profile, text)
    kw_pts = kw_points(profile, hits, 12 if foreign else 35) if hits else -8
    dep = full.lower() in dep_repos
    past = full.lower() in {r.lower() for r in profile.get("past_contrib_repos", [])}
    fit = min(97, 10 + lang_pts + kw_pts + (18 if dep else 0) + (8 if past else 0))
    fit_detail = "%s (%s)" % (h.get("language") or "?", lvl or "not in your stack")
    if foreign:
        fit_detail += "; the files named in the thread are %s" % fix_lang
        neg.append("The fix looks like %s, which isn't in your stack" % fix_lang)
    if share is not None and share < 60:
        fit_detail += "; only %d%% of the code is in your languages" % share
    if hits:
        fit_detail += "; matches " + ", ".join(hits[:6])
    if dep:
        fit_detail += "; you depend on it"
    if past:
        fit_detail += "; you've merged PRs here before"

    # ---- landability
    land = 60.0
    mr = h.get("merge_rate")
    if mr is not None:
        land += (mr - 0.5) * 50
        (pos if mr >= 0.5 else neg).append("Outside PRs merged: %d of %d decided in 90d (%d%%), from %d %s" % (
            h["merged"], h["merged"] + h["closed_unmerged"], round(mr * 100), h.get("merged_people", 0), "person" if h.get("merged_people") == 1 else "people"))
        if h["merged"] >= 4 and h.get("merged_people", 9) <= 2:
            land -= 8
            neg.append("Nearly all merged outside PRs come from the same %s" % ("person" if h["merged_people"] == 1 else "two people"))
    else:
        land -= 5
        neg.append("Too few outside PRs in 90d to judge merge rate")
    t = h.get("ttfr_median_h")
    if h.get("ttfr_unanswered"):
        land -= 15
        neg.append("Most outside PRs/issues get no human maintainer reply")
    elif t is not None:
        if t <= 24:
            land += 8
            pos.append("Maintainers reply fast (median %s)" % fmt_hours(t))
        elif t <= 72:
            land += 4
            pos.append("Maintainers reply in ~%s (median)" % fmt_hours(t))
        elif t <= 168:
            pass
        elif t <= 720:
            land -= 8
            neg.append("Slow first response (median %s)" % fmt_hours(t))
        else:
            land -= 15
            neg.append("Very slow first response (median %s)" % fmt_hours(t))
    if h.get("answered_7d_pct") is not None and h["answered_7d_pct"] < 40:
        land -= 5
        neg.append("Only %d%% of outside PRs/issues got a maintainer reply within 7 days" % h["answered_7d_pct"])
    if h.get("gate_kind") in ("assign", "issue"):
        land -= 6
    if h.get("accepts_outside") == "Vouch needed":
        land -= 15
        neg.append("Needs a maintainer vouch before PRs are considered")
        claim_first.append("vouch")
    if welcome and not welcome["auto"]:
        land += 12 if welcome["days_ago"] <= 365 else 5
        pos.append("Maintainer @%s invited a PR (%s)" % (welcome["by"], ago(welcome["days_ago"])))
    elif welcome:
        land += 4
        pos.append("Triage automation invites a PR, posted as @%s (%s)" % (welcome["by"], ago(welcome["days_ago"])))
    elif any(WELCOME_LABEL.search(l) for l in labels):
        land += 5
        pos.append("Labelled %s" % ", ".join("'%s'" % l for l in labels if WELCOME_LABEL.search(l))[:80])
    if claims and not skip:
        last = sorted(claims, key=lambda cl: cl["days_ago"])[0]["days_ago"]
        land -= 12 if last <= 90 else 4
        if len(claimers) >= 3:
            land -= 10
    if "stale assignment" in claim_first:
        land -= 15
    if "stale PR" in claim_first:
        land -= 12
    if closed_attempts:
        neg.append("%d earlier attempt%s closed (%s): read why" % (len(closed_attempts), "" if len(closed_attempts) == 1 else "s",
                                                                  ", ".join("#%d" % p["number"] for p in closed_attempts[:3])))
        land -= 3 if len(closed_attempts) == 1 else 10 if len(closed_attempts) == 2 else 16
    if fork_refs:
        neg.append("Referenced from %d PR(s) in other repos/forks" % len(fork_refs))
    if offered and age < 60 and reporter not in claimers:
        land -= 18
        neg.append("Reporter @%s offered to fix it (%dd ago)" % (reporter, age))
        claim_first.append("reporter offered")
    elif offered and age < 60:
        land -= 10
    if insider_issue:
        land += 6
        pos.append("Opened by a maintainer")
    elif confirmed:
        land += 8
        pos.append("A maintainer confirmed it in the thread")
    elif not insiders_spoke and age > 7:
        land -= 8
        neg.append("No maintainer has replied in the thread")
        claim_first.append("untouched")
    if "partly done" in claim_first:
        land -= 18
    elif merged_refs and not skip:
        land -= 10
    if driver and driver not in claimers and not skip:
        land -= 18
        neg.append("@%s is actively working through it in the thread" % driver)
        claim_first.append("active contributor")
    mine_os = str(profile.get("os", "")).lower()
    plat_txt = title + " " + lab_txt
    needs = [name for name, rx, key in PLATFORMS if rx.search(plat_txt) and not mine_os.startswith(key)]
    if needs:
        land -= 12
        neg.append("You may need %s to reproduce or test it" % needs[0])
    if h.get("pr_rule"):
        land -= 4
        neg.append("The repo has its own PR process: see Repo Health")
    if h.get("bot_risk"):
        land -= 10
        labels_out.append("Bot risk")
        neg.append("Bot risk: " + (h.get("bot_evidence") or "automation opens fix PRs"))
    if h.get("hot"):
        labels_out.append("Hot repo")
        if age < 3:
            land -= 15
            neg.append("Opened %.0fh ago in a hot repo — likely a race" % (age * 24))
        elif age < 14:
            land -= 8
            neg.append("Fresh issue in a hot repo (%dd old)" % age)
        else:
            land -= 3
        if h.get("fresh_issue_pr24_pct") is not None:
            neg.append("%d%% of new issues here get a PR within 24h" % h["fresh_issue_pr24_pct"])
    soft = [l for l in labels if SOFT_BLOCK_LABEL.search(l)]
    if not soft and not blockers and PROPOSAL_RX.search(title) and not (welcome and not welcome["auto"]):
        land -= 12
        neg.append("Proposal or discussion thread: get a maintainer's go-ahead before coding")
        claim_first.append("decision")
    if soft or blockers:
        land -= 20
        neg.append("Needs a decision first: " + (", ".join("'%s'" % l for l in soft) if soft else blockers[-1]))
        claim_first.append("decision")
    info_l = [l for l in labels if INFO_LABEL.search(l)]
    if info_l:
        land -= 10
        neg.append("Label '%s' — needs reproduction/info" % info_l[0])
    tri = [l for l in labels if TRIAGE_LABEL.search(l)]
    if tri:
        land -= 5
        neg.append("Not triaged yet ('%s')" % tri[0])
        claim_first.append("triage")
    repro = "n/a"
    if is_bug:
        code = "```" in body or bool(re.search(r"(?m)^( {4}|\t)\S", body))
        steps = bool(REPRO_RX.search(body))
        repro = "Yes" if (code and steps) or (steps and len(body) > 600) else "Partial" if (code or steps) else "No"
        if repro == "No":
            land -= 8
            neg.append("Bug report has no reproduction")
        elif repro == "Partial":
            land -= 3
        else:
            pos.append("Reproduction included")
    if age > 1095:
        land -= 20
        neg.append("Opened %.1f years ago — check it still applies" % (age / 365.0))
    elif age > 730:
        land -= 12
        neg.append("Opened %.1f years ago — check it still applies" % (age / 365.0))
    elif age > 365:
        land -= 5
    if last_act > 730 and not skip:
        skip = "Dormant: opened %.1f years ago, no human comment for %.1f years" % (age / 365.0, last_act / 365.0)
    elif last_act > 365:
        land -= 12
        neg.append("No activity for %dd" % last_act)
    elif last_act > 180:
        land -= 5
        neg.append("No activity for %dd" % last_act)
    if not linked and not claims and not assignees:
        pos.append("No claims, assignees or linked PRs")
    if h.get("claim_rule") and (h.get("claim_rule_scope") != "big" or not (is_bug or is_docs)):
        claim_first.append("repo rule")
    if h.get("accepts_outside") == "Rarely":
        land = min(land, 35)
    land = max(5, min(95, round(land)))

    # ---- labels
    if claim_first:
        labels_out.insert(0, "Claim first")
    pol = h.get("ai_policy")
    if pol == "Ban":
        labels_out.append("AI banned — write it yourself")
    elif pol in ("Disclosure required", "Own words") or "Disclosure required" in (h.get("ai_rules") or []):
        labels_out.append("AI disclosure required")
    if (h.get("cla") or "").startswith("CLA"):
        labels_out.append("CLA")
    if str(profile.get("os", "")).lower().startswith("win") and h.get("windows_note"):
        labels_out.append("Windows: use Docker/WSL")
    labels_out = list(dict.fromkeys(labels_out))

    # ---- effort
    s_sig = bool(S_LABEL.search(lab_txt)) or bool(S_TITLE.search(title))
    l_sig = bool(L_LABEL.search(lab_txt)) or len(body) > 5000 or len(comments) > 25
    effort = "M" if s_sig == l_sig else "S" if s_sig else "L"
    if is_bug and repro == "No" and effort == "S":
        effort = "M"

    # ---- resume value
    stars = h.get("stars") or 0
    rv = 2 if stars >= 10000 else 1 if stars >= 1000 else 0
    prog = program_orgs.get(full.split("/")[0].lower())
    if prog and stars >= 2000:
        rv = max(rv, 2)
    if is_docs and effort == "S":
        rv = max(0, rv - 1)
    resume = ["Low", "Medium", "High"][rv]

    # ---- program + deadline
    program, deadline = "", None
    if prog:
        program = ", ".join(prog["programs"])
        deadline = nearest_deadline(programs, prog["programs"])

    # ---- overall score
    score_adj = 0
    budget = float(profile.get("disk_budget_gb") or 20)
    if h.get("disk_estimate_gb", 0) > budget:
        score_adj = -10
        neg.append("Setup needs ~%s GB, over your %s GB budget" % (h["disk_estimate_gb"], budget))
        if h["disk_estimate_gb"] > 2 * budget and not skip:
            skip = "Setup needs ~%s GB, far over your %s GB disk budget" % (h["disk_estimate_gb"], budget)

    score = overall_score(fit, land, resume, effort, profile, bool(prog), full) + score_adj
    first_step = "Post the claim draft and wait for a maintainer reply" if claim_first else \
        "Reproduce it locally, then post the claim draft with your plan"
    if "decision" in claim_first:
        first_step = "Ask the maintainer which approach they want before coding"
    elif "stale PR" in claim_first:
        first_step = "Ask on the stale PR/issue whether it's abandoned before starting"

    return {
        "key": "%s#%d" % (full, node.get("number") or c["number"]), "repo": full, "number": node.get("number") or c["number"],
        "title": title, "url": node.get("url") or c.get("url"), "found_via": c.get("found_via", []), "labels_gh": labels,
        "created_at": created, "updated_at": updated, "age_days": round(age), "last_activity_days": round(last_act),
        "comments": (node.get("comments") or {}).get("totalCount", len(comments)), "is_bug": is_bug, "is_docs": is_docs, "repro": repro,
        "linked_prs": linked, "assignees": assignees, "claims": claims, "reporter": reporter, "reporter_offered": offered,
        "maintainer_welcome": welcome, "blockers": blockers, "program": program, "deadline": deadline,
        "fit_pct": fit, "fit_detail": fit_detail, "landability_pct": land, "effort": effort, "resume_value": resume,
        "score": round(score, 1), "score_adj": score_adj, "program_match": bool(prog), "labels": labels_out, "why": "; ".join(pos), "risks": "; ".join(neg),
        "first_step": first_step, "claim_reasons": claim_first, "skip_reason": skip,
        "body_excerpt": re.sub(r"\s+", " ", re.sub(r"<!--.*?-->", " ", body, flags=re.S))[:600],
    }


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


def nearest_deadline(programs, prog_names):
    best = None
    for p in (programs or {}).get("programs", []):
        if not any(p.get("match", "").lower() in n.lower() for n in prog_names):
            continue
        d = p.get("deadline")
        if not d:
            continue
        dd = dt.date.fromisoformat(d)
        if best is None or (dd >= NOW.date() and (dd < dt.date.fromisoformat(best["deadline"]) or dt.date.fromisoformat(best["deadline"]) < NOW.date())):
            best = {"name": p.get("name"), "deadline": d, "note": p.get("note", ""), "source": p.get("source", "")}
    return best


def kw_points(profile, hits, cap=35):
    """The first ten keywords are the user's frameworks; later ones are usually generic ('cli', 'queue')."""
    core = {k.lower() for k in profile["keywords"][:10]}
    return min(cap, sum(10 if h.lower() in core else 4 for h in hits))


def prelim(c, info, profile, dep_repos):
    langs = {k.lower(): str(v).lower() for k, v in profile["languages"].items()}
    lvl = langs.get((info.get("language") or "").lower())
    s = {"strong": 40, "working": 28, "intermediate": 28, "medium": 28, "basic": 15}.get(lvl, 0)
    s += kw_points(profile, kw_hits(profile, " ".join([info.get("description") or "", " ".join(info.get("topics") or []), c.get("title") or "",
                                            " ".join(c.get("labels_gh") or [])]).lower()), 40)
    s += 15 if info["full_name"].lower() in dep_repos else 0
    s += min(15, 3 * math.log10(max(10, info.get("stargazers_count") or 10)))
    s += 6 if any(GFI_LABEL.search(l) for l in c.get("labels_gh") or []) else 0
    s += 9 if any(("maintainer comment" in v or "PRs welcome" in v) for v in c.get("found_via", [])) else 0
    age = days_ago(c.get("created_at")) or 0
    quiet = days_ago(c.get("updated_at")) or 0
    s -= 8 if age < 2 else 0
    s += 6 if 3 <= age <= 180 else 0
    s -= 20 if age > 1095 else 12 if age > 730 else 5 if age > 365 else 0
    s -= 6 if quiet > 180 else 0
    s -= 40 if NOT_CODE_RX.search(c.get("title") or "") else 0
    s += 4 if any(re.search(r"(?i)(confirmed|accepted|triaged|ready|contributions?.?welcome|pr.?welcome)", l) for l in c.get("labels_gh") or []) else 0
    s -= 2 * max(0, (c.get("comments") or 0) - 8) ** 0.5
    return s


def cmd_vet(a):
    gh = client(a)
    profile = load_profile(a.run)
    notes = jload(os.path.join(REF, "field_notes.json"), {}).get("notes", [])
    notes += (jload(os.path.join(a.run, "field_notes.json"), {}) or {}).get("notes", [])
    programs = load_program_data(a.run)
    program_orgs = jload(os.path.join(a.run, "program_orgs.json"), {}) or {}
    cands = {}
    for f in sorted(glob.glob(os.path.join(a.run, "discover_*.json"))):
        for c in (jload(f, {}) or {}).get("candidates", []):
            k = "%s#%s" % (c["repo"].lower(), c["number"])
            if k in cands:
                cands[k]["found_via"] = sorted(set(cands[k]["found_via"]) | set(c["found_via"]))
            else:
                cands[k] = c
    approved, rejected = set(), {}
    for f in sorted(glob.glob(os.path.join(a.run, "review_*.json"))):
        for o in jload(f, []) or []:
            if isinstance(o, dict) and o.get("key") and "#" in o["key"]:
                k = o["key"].lower()
                if o.get("skip_reason"):
                    rejected[k] = o["skip_reason"]
                    approved.discard(k)
                else:
                    approved.add(k)
                    rejected.pop(k, None)
                    if k not in cands:  # picked by hand, or no longer returned by discovery
                        cands[k] = {"repo": o["key"].split("#")[0], "number": int(o["key"].split("#")[1]), "title": o.get("title", ""),
                                    "url": "https://github.com/%s/issues/%s" % tuple(o["key"].split("#")), "found_via": ["reviewer pick"]}
    if not cands:
        sys.exit("No discover_*.json candidates in %s — run `scout.py discover` first." % a.run)
    deps_cache = jload(os.path.join(a.run, "deps_resolved.json"), {}) or {}
    dep_repos = {v.lower() for v in deps_cache.values() if v}
    log("%d candidate issues across %d repos" % (len(cands), len({c['repo'].lower() for c in cands.values()})))

    # 1. repo info (cheap, cached) -> prefilter
    repos = sorted({c["repo"] for c in cands.values()})
    infos = {}
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        for r, info in zip(repos, ex.map(lambda r: gh.get("/repos/%s" % r), repos)):
            infos[r.lower()] = info
    skipped = []
    by_repo = {}
    for k, c in cands.items():
        info = infos.get(c["repo"].lower())
        if not info:
            skipped.append({"key": k, "repo": c["repo"], "title": c.get("title"), "url": c.get("url"), "reason": "Repo not found",
                            "detail": "", "found_via": c.get("found_via")})
            continue
        dep = info["full_name"].lower() in dep_repos or c.get("dep")
        floor = profile["dep_min_stars"] if dep or info["full_name"].lower() in {t.lower() for t in profile["target_repos"]} else profile["min_stars"]
        reason = None
        if info.get("archived"):
            reason = "Repo archived"
        elif (info.get("stargazers_count") or 0) < floor:
            reason = "Below star floor (%d < %d)" % (info.get("stargazers_count") or 0, floor)
        elif info["full_name"].lower() in {r.lower() for r in profile["avoid_repos"]}:
            reason = "On your avoid list"
        elif days_ago(info.get("pushed_at")) and days_ago(info.get("pushed_at")) > 120:
            reason = "Repo inactive (no push in %dd)" % days_ago(info["pushed_at"])
        if reason:
            skipped.append({"key": k, "repo": info["full_name"], "title": c.get("title"), "url": c.get("url"), "reason": reason,
                            "detail": "", "found_via": c.get("found_via"), "stage": "prefilter"})
            continue
        c["_pre"] = prelim(c, info, profile, dep_repos)
        by_repo.setdefault(info["full_name"], []).append(c)
    # 2. keep the most promising repos/issues within the API budget; issues a reviewer approved always stay in
    # (a rejected issue keeps its slot, so a re-run doesn't swap in another one nobody has read)
    for repo, items in by_repo.items():
        for c in items:
            k = "%s#%s" % (repo, c["number"])
            if k.lower() in approved:
                c["_pre"] += 1000
            elif k.lower() in rejected:
                c["_rejected"] = True
                skipped.append({"key": k, "repo": repo, "title": c.get("title"), "url": c.get("url"), "reason": rejected[k.lower()],
                                "detail": "", "found_via": c.get("found_via"), "stage": "reviewed"})
    ranked_repos = sorted(by_repo.items(), key=lambda kv: -max(x["_pre"] for x in kv[1]))
    if not gh.authed:
        a.max_repos = min(a.max_repos, 4)
        a.per_repo = min(a.per_repo, 2)
    chosen = ranked_repos[: a.max_repos]
    for repo, items in ranked_repos[a.max_repos:]:
        for c in (x for x in items if not x.get("_rejected")):
            skipped.append({"key": "%s#%s" % (repo, c["number"]), "repo": repo, "title": c.get("title"), "url": c.get("url"),
                            "reason": "Not vetted (outside top %d repos by first-pass fit)" % a.max_repos, "detail": "", "found_via": c.get("found_via"), "stage": "budget"})
    work = []
    for repo, items in chosen:
        items.sort(key=lambda x: -x["_pre"])
        for c in (x for x in items[a.per_repo:] if not x.get("_rejected")):
            skipped.append({"key": "%s#%s" % (repo, c["number"]), "repo": repo, "title": c.get("title"), "url": c.get("url"),
                            "reason": "Not vetted (only top %d issues per repo)" % a.per_repo, "detail": "", "found_via": c.get("found_via"), "stage": "budget"})
        items = [x for x in items[: a.per_repo] if not x.get("_rejected")]
        if items:
            work.append((repo, items))
    work_issues = sum(len(x[1]) for x in work)
    log("vetting %d repos / %d issues (workers=%d, authed=%s)" % (len(work), work_issues, a.workers, gh.authed))

    # 3. repo health + issue details
    health, results = {}, []

    def do_repo(item):
        repo, items = item
        try:
            h = repo_health(gh, repo, profile, notes)
            nums = [c["number"] for c in items]
            nodes = fetch_issues_graphql(gh, repo, nums) if gh.authed else {n: fetch_issue_rest(gh, repo, n) for n in nums}
            out = []
            for c in items:
                node = nodes.get(c["number"])
                if not node:
                    out.append({"key": "%s#%s" % (repo, c["number"]), "repo": repo, "title": c.get("title"), "url": c.get("url"),
                                "skip_reason": "Issue not readable (deleted, transferred or a PR)", "found_via": c.get("found_via")})
                    continue
                out.append(score_issue(c, node, h, profile, program_orgs, programs, dep_repos))
            return h, out
        except RateLimited as e:
            log("  rate limit hit on", repo, e)
            why = "Not vetted (GitHub rate limit): run vet again later"
        except Exception as e:  # one odd repo must not end the run
            log("  could not vet", repo, "-", type(e).__name__, e)
            why = "Not vetted (unexpected data from GitHub: %s)" % type(e).__name__
        return {"repo": repo, "error": why}, [{"key": "%s#%s" % (repo, c["number"]), "repo": repo, "title": c.get("title"), "url": c.get("url"),
                                               "skip_reason": why, "found_via": c.get("found_via")} for c in items]

    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        for i, (h, out) in enumerate(ex.map(do_repo, work), 1):
            health[h["repo"]] = h
            results += out
            if i % 5 == 0:
                log("  %d/%d repos done | calls %s" % (i, len(work), gh.calls))
    failed = [k for k, h in health.items() if h.get("error")]
    if failed:
        log("%s%d of %d repos could not be vetted: %s" % ("WARNING: " if len(failed) > 0.1 * len(work) else "", len(failed), len(work), ", ".join(failed[:8])))
    ranked = sorted([r for r in results if not r.get("skip_reason")], key=lambda r: -r["score"])
    for r in results:
        if r.get("skip_reason"):
            skipped.append({"key": r["key"], "repo": r["repo"], "title": r.get("title"), "url": r.get("url"), "reason": r["skip_reason"],
                            "detail": r.get("risks", ""), "found_via": r.get("found_via"), "stage": "vetted",
                            "fit_pct": r.get("fit_pct"), "landability_pct": r.get("landability_pct")})
    meta = {"generated": NOW.isoformat(), "authed": gh.authed, "calls": gh.calls, "candidates": len(cands),
            "repos_vetted": len(health), "issues_vetted": len(results), "ranked": len(ranked), "skipped": len(skipped),
            "profile_name": profile.get("name"), "goal": profile.get("goal")}
    jsave(os.path.join(a.run, "repos.json"), {"meta": meta, "repos": health})
    jsave(os.path.join(a.run, "vetted.json"), {"meta": meta, "ranked": ranked, "skipped": skipped})
    print("ranked %d, skipped %d (of %d candidates) | calls %s" % (len(ranked), len(skipped), len(cands), gh.calls))
    for r in ranked[:12]:
        print("  %5.1f  fit %2d  land %2d  %s  %-45s %s" % (r["score"], r["fit_pct"], r["landability_pct"], r["effort"],
                                                          r["key"][:45], " | ".join(r["labels"])))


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


def cmd_rate(a):
    gh = client(a)
    print(json.dumps(gh.rate_status(), indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default="good-first-pr-run", help="run directory (profile.json lives here)")
    ap.add_argument("--today", help="YYYY-MM-DD, for reproducible runs")
    ap.add_argument("--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("profile")
    p.add_argument("--user", required=True)
    p.add_argument("--max-repos", type=int, default=15)
    p = sub.add_parser("discover")
    p.add_argument("--source", required=True, choices=["labels", "repos", "deps", "welcome", "programs", "targets"])
    p.add_argument("--pages", type=int, default=2)
    p.add_argument("--per-query", type=int, default=20)
    p.add_argument("--max-repos", type=int, default=150)
    p = sub.add_parser("vet")
    p.add_argument("--max-repos", type=int, default=150)
    p.add_argument("--per-repo", type=int, default=6)
    p.add_argument("--workers", type=int, default=4)
    p = sub.add_parser("thread")
    p.add_argument("keys", nargs="+", metavar="owner/repo#123")
    p.add_argument("--width", type=int, default=600, help="characters kept per comment")
    sub.add_parser("rate")
    a = ap.parse_args()
    set_today(a.today)
    os.makedirs(a.run, exist_ok=True)
    {"profile": cmd_profile, "discover": cmd_discover, "vet": cmd_vet, "thread": cmd_thread, "rate": cmd_rate}[a.cmd](a)


if __name__ == "__main__":
    main()
