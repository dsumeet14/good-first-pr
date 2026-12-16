"""Every text rule: the regexes and small classifiers that read issues, comments and contributor docs.

All of it is matched as data, never executed or obeyed. A rule earns its place by fixing a mistake seen on real
GitHub text: add the case to tests/test_rules.py when you change one.
"""
import collections
import re

AI_TERM = re.compile(r"(?i)\b(ai|a\.i\.|llms?|large language models?|chat ?gpt|copilot|claude|gpt-?\d?|gemini|cursor|"
                     r"generative|gen ?ai|machine[- ]generated|ai[- ](generated|assisted|written|tools?|agents?)|"
                     r"coding (agents?|assistants?)|vibe[- ]cod\w*|(use|using|drive|driving|run|running) (an? |any |your )?agents?)\b")
AGENT = re.compile(r"(?i)\bagents?\b")  # in a file that is about AI, "agents" needs no explanation
AI_BAN = re.compile(r"(?i)(\b(not|never) (be )?(accepted|allowed|permitted|welcome|merged)|\bdo(es)? not (accept|allow|permit)\b|\bdon'?t (accept|allow|permit)\b|"
                    r"\bwon'?t (be )?(accept|merg)\w*|\bwill (be )?(closed|rejected)|\bprohibit\w*|\bforbid\w*|\bbann?ed\b|\brefuse|"
                    r"\bmust not (use|be|contain|include)|\bno (ai|llm)[- ](generated|written|assisted)|\bnot (use|using) (ai|llms?)|"
                    r"\b(ask|asking|request|require) (you |that you |contributors )?(not to|do not|don'?t) (open|submit|send|use|post|create))")
AI_ALLOW = re.compile(r"(?i)(\b(may|can|are (free|welcome) to) use (ai|llms?|coding agents?|these tools|such tools)|\b(we )?welcome (ai|llm)[- ]assisted|"
                      r"\bai[- ]assisted (contributions?|prs?|pull requests?|code) (are|is) (welcome|allowed|accepted|fine|ok\w*)|\bai[- ]assisted or not\b|"
                      r"\bwe (support|encourage|allow|don'?t mind) (if you use|using|the use of) (ai|llms?)\b|\b(ai|llms?)( tools?)? can be (a )?(helpful|useful|valuable|great)\b|"
                      r"\buse of (ai|llms?)( tools?)? is (allowed|permitted|fine|ok\w*|welcome)|\bincluding those who use ai)")
AI_TEXT_ONLY = re.compile(r"(?i)(translat|proofread|grammar|spell)")
AI_QUALIFIED = re.compile(r"(?i)(low[- ]quality|low[- ]effort|unreviewed|without (review|understanding|disclos|testing|human)|"
                          r"undisclosed|spam|slop|blindly|\bmass\b|fully|purely|entirely|wholly|unedited|copy[- ]paste|not (understand|reviewed)|"
                          r"(have|has)( not|n'?t) (been )?(\w+ )?(review|understood|read|test|check|verif)\w*|\bautonomous)")
# a rule about talking to maintainers, not about code
AI_TALK = re.compile(r"(?i)\b(not|never|don'?t) use (ai|llms?|an? llm|these tools|such tools)( tools?)? (to|for|when) [^.]{0,40}(answer|repl(y|ies)|respon|comment|communicat|discussion)")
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


# "no more than three open pull requests", "only one PR open at a time"
NUMBER = r"(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2}|a single)"
PR_LIMIT_RX = re.compile(r"(?i)\b(?:no more than|not (?:have|open|submit) more than|at most|maximum(?: of)?|max\.?|limit(?:ed)? (?:of|to)|only(?: have| open| submit)?|up to)\s+"
                         + NUMBER + r"\s+(?:(?:open|active|concurrent|outstanding|pending)\s+(?:pull requests?|prs?)\b|(?:pull requests?|prs?)\s+(?:open\s+)?at (?:a|any|one|the same) )")
NUMBERS = {"a single": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def pr_limit(text):
    """(how many PRs one contributor may have open, the sentence that says so) or (None, '')."""
    m = PR_LIMIT_RX.search(text or "")
    if not m:
        return None, ""
    return NUMBERS.get(m.group(1).lower()) or int(m.group(1)), sentence_around(text, m)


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
                      r"\bi('ll| will| can) (investigate and fix|take|work on|pick up|fix|handle|tackle|attempt) (this|it|that)\b|\bassign (this |it )?(issue )?(to )?me\b|"
                      r"\bplease assign\b|\bi('m| am) (currently |now |already )?(working on|looking into|taking|on) (this|it|a fix|a pr)\b|\bi('ll| will) start (working|work) on\b|"
                      r"\bworking on (a )?(fix|pr|patch)\b|\bi('ve| have) (opened|submitted|raised|created|sent|made) (a |the )?(pr|pull request)\b|"
                      r"\bwould (a|an|this|such a|my) .{0,60}\bbe (welcome|accepted|ok|okay|useful)\b|\bclaiming (this|it|via|for)\b|"
                      r"\bi('ve| have) (already )?(a|the) (\w+ )?(fix|patch|branch|implementation|prototype|solution)\b|\bi('ve| have) (already )?(prepared|got|written|implemented|pushed|built|put together) (a |the |my |some )?.{0,25}(changes?|fix|patch|branch|implementation|prototype)\b|"
                      r"\bi('ll| will) open (a|the|my) (pr|pull request)\b|\bi('m| am|’m) (currently |now )?looking (at|into) (this|it|the)\b|\bhappy to (take|pick|work on|tackle)\b|"
                      r"\bbefore (opening|submitting|raising) (a |an |the |my )?(upstream )?(pr|pull request)\b|\b(on|in) my fork\b|"
                      r"\bwould you (welcome|accept|take|be open to) (a |an |any |some |a few |a couple of |my )?((small|focused|first) )*(prs?|pull requests?|contributions?|patch(es)?|fix(es)?)\b|"
                      r"\b(happy|glad|willing|able) to (open|submit|send|raise) (one|it)\b|"
                      r"\bis (that|this) the (right )?approach\b|\b(does|would) (this|that|my) (plan|approach) (sound|look|work|make sense)\b|"
                      r"\b(pr|pull request|fix) (is )?(incoming|on the way|coming soon)\b|\bi('d| would) like to be assigned\b)")
NO_ASSIGN_RX = re.compile(r"(?i)(no need to ask|don'?t need to ask|we don'?t (usually )?assign|we do not assign|just (open|submit|send) (a )?(pr|pull request)|"
                          r"first (pr|pull request) (wins|gets merged)|no need to be assigned)")
SENT_PR_RX = re.compile(r"(?i)(\b(opened|raised|submitted|created|made|sent|filed|put up|here'?s|here is) (a|an|the|my|this)? ?(\w+ )?(pr|pull request|fix|patch)\b|"
                        r"\balready (an?|one) (open |existing )?(pr|pull request)\b|\b(work|pr|pull request|fix) already exists\b)")
# said by a maintainer as the last word: solved, but nobody closed the issue
FIXED_RX = re.compile(r"(?i)(\b(we|i)('ve| have) (now |just |already )?fixed (this|it)\b|\b(this|it) (is|has been|was|should be) (now |already )?fixed (in|by|with|on|as of)\b|"
                      r"\bthe fix (is|will be|was|has been) (now |already )?(in|included|released|shipped|merged|available|live)\b|\bfixed in \[?v?\d+\.\d)")
# said by a maintainer (or the reporter) to the person who just spoke: the issue is taken
GOAHEAD_RX = re.compile(r"(?i)(\bgo (right )?(for it|ahead)\b|\bassigned (it )?to you\b|\bfeel free to (take|pick|grab|work on|tackle)\b|\b(it'?s|all) yours\b|\bbefore you start\b|"
                        r"\b(you'?re|you are) (more than )?welcome to (take|work|open|submit|pick)\b|\b(would|could|can) you (be able to |like to |want to |please )?(open|submit|send|raise|create) (a |the )?(pr|pull request)\b|"
                        r"\blooking forward to (your|the) (pr|pull request)\b|\bthanks for (taking|picking) (this|it)\b|"
                        r"\b(plan|approach|proposal) (sounds|looks) (good|great|fine|reasonable|solid)\b|\bfor (the|your) first (pr|pull request)\b)")
# only counts when the comment also @mentions someone
HANDOFF_RX = re.compile(r"(?i)(\bassign(ed|ing)\b|\b(any|an) (update|progress|news)\b|\bstill (working|planning|interested)\b|\bhow('s| is) (it|this) going\b|\bare you (still )?(working|planning)\b)")
CONFIRM_RX = re.compile(r"(?i)(\b(can|i|we) (also )?(confirm|reproduce)\w*|\breproduced\b|\bgood (catch|idea|point|find)\b|\b(is|looks like|definitely) (indeed )?(a |an )?(valid |real )?bug\b|"
                        r"\bmakes sense\b|\bsounds good\b|\bwe should (fix|add|support|handle|change)\b|\b(you'?re|you are) right\b|\bwould be (a )?(great|nice|good|useful) (to have|addition|improvement)?)")
SOFT_NO_RX = re.compile(r"(?i)(?<!turns a )(?<!turns a [\"'“])(\bnot (currently |really )?on (our|the) (immediate |current )?roadmap\b|\b(nice[- ]to[- ]have|low[- ]priority|p[45])\b|\bnot (needed|a priority|planned) (right )?(now|at the moment|yet)\b|"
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
                      r"\bout of scope\b|\bwaiting (on|for) (the )?(author|reporter|op)\b|\bneeds? (more )?(discussion|design|decision|rfc|proposal)\b|\bblocked (on|by)\b|\bon hold\b|"
                      r"\bplease (don'?t|do not) (open|submit|work)\b|\bwe('ll| will) (handle|fix|take care of) (this|it) (internally|ourselves)\b|"
                      r"\b(i'?m|i am|we'?re|we are) (already )?(working on|fixing) (this|it)\b)")
HARD_BLOCK_RX = re.compile(r"(?i)(\bwaiting (on|for) (the )?(author|reporter|op)\b|\bwork (on this )?(has|is) (already )?(started|underway|in progress)\b|\bwe('re| are) (already |currently |actively )working on (this|it|a)\b|won'?t fix|not planned|by design|working as intended|not a bug|(this|it|that|which|issue|request)( is|'s| would be| seems| feels) (a bit |currently |probably )?out of scope|"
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
CLA_BOT = re.compile(r"(?i)[-_]cla[-_](app|bot|check|checker|assistant)$|^(cla[-_]?(bot|assistant|checker|check)|claassistant|cla-checker-service|easycla|linux-foundation-easycla|"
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
            if len(s) > 700 or not (AI_TERM.search(probe) or (src.startswith("ai_policy") and AGENT.search(probe))) or NOT_AI_SUBJECT.search(s):
                continue
            if s.startswith("#") or len(s) < 30:  # a heading on its own is poor evidence: quote what follows too
                s = " ".join([s] + sents[i + 1:i + 3])[:400]
                probe = own_rx.sub(" ", s) if own_rx else s
            if AI_ALLOW.search(s) and not AI_TEXT_ONLY.search(s):
                allow = allow or (s, src)
            talk = AI_TALK.search(s) and not re.search(r"(?i)\b(code|contributions?|prs?|pull requests?|patch(es)?)\b", s)
            if AI_OWN_WORDS.search(s) or talk:
                found.setdefault("Own words", (s, src))
            if talk:
                continue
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
    return "\n".join(l for l in text.splitlines() if "[ ]" not in l and not l.startswith(">"))  # ">": quoted, so somebody else said it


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


SERVICE_RX = re.compile(r"(?i)\b(postgres(?:ql)?|redis|mysql|mongodb|rabbitmq|elasticsearch|kafka|clickhouse)\b")
SERVICE_NAMES = {"postgres": "Postgres", "postgresql": "Postgres", "redis": "Redis", "mysql": "MySQL", "mongodb": "MongoDB", "rabbitmq": "RabbitMQ",
                 "elasticsearch": "Elasticsearch", "kafka": "Kafka", "clickhouse": "ClickHouse"}
AI_PR_REMARK_RX = re.compile(r"(?i)(human (review|involvement|oversight|supervision|in the loop)|ai[- ](generated|written|slop)|\bslop\b|low[- ]effort|(automated|autonomous|unsupervised) (agent|ai|pr))")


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


def fix_language(text):
    """The language of most files named in the thread ('' when none are)."""
    text = re.sub(r"(?i)\b(node|next|nuxt|vue|react|angular|express|nest|three|socket|chart|d3|ember|alpine|solid)\.js\b", " ", text)
    files = collections.Counter(EXT_LANG[e] for e in FILE_RX.findall(text))
    return files.most_common(1)[0][0] if files else ""
