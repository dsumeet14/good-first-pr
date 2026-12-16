"""Shared vocabulary and scoring for good-first-pr (standard library only)."""
import re
import datetime as dt

# Issue labels shown in the workbook, highest priority first (the cell fill follows the first one present).
LABELS = [
    ("AI banned — write it yourself", "FFC7CE", "9C0006"),
    ("Bot risk", "F8CBAD", "843C0C"),
    ("Hot repo", "FCE4D6", "843C0C"),
    ("Your PRs waiting", "FCE4D6", "843C0C"),
    ("Claim first", "FFEB9C", "9C5700"),
    ("AI disclosure required", "E4DFEC", "3F3151"),
    ("Windows: use Docker/WSL", "EDEDED", "404040"),
    ("CLA", "DDEBF7", "1F4E78"),
]

# Deadline vocabulary shared with the sibling career skills (job-hunt-agent family).
DEADLINE_LABELS = [
    ("Passed", "D9D9D9", "595959"),
    ("Due ≤7 days", "FFC7CE", "9C0006"),
    ("Due ≤14 days", "F8CBAD", "843C0C"),
    ("Due ≤30 days", "FFEB9C", "9C5700"),
    ("Open", "C6EFCE", "006100"),
    ("Rolling / no deadline", "DDEBF7", "1F4E78"),
]


def deadline_label(deadline, today):
    """deadline: ISO date string or None; today: datetime.date."""
    if not deadline:
        return "Rolling / no deadline"
    d = dt.date.fromisoformat(str(deadline)[:10])
    n = (d - today).days
    if n < 0:
        return "Passed"
    if n <= 7:
        return "Due ≤7 days"
    if n <= 14:
        return "Due ≤14 days"
    if n <= 30:
        return "Due ≤30 days"
    return "Open"


RESUME_BONUS = {"Low": 0, "Medium": 5, "High": 10}  # x1.5 when the goal is a resume


def overall_score(fit, land, resume_value, effort, profile, program_match=False, repo=""):
    """Rank score. 40% fit, 45% landability, plus resume value and time-budget adjustments."""
    goal = str(profile.get("goal") or "resume").lower()
    bonus = RESUME_BONUS.get(resume_value, 0) * (1.5 if goal.startswith("resume") else 1)
    score = 0.40 * (fit or 0) + 0.45 * (land or 0) + bonus
    hpw = float(profile.get("hours_per_week") or 6)
    if hpw <= 4:
        score += {"S": 5, "M": 0, "L": -10}.get(effort, 0)
    elif hpw <= 10:
        score += {"S": 2, "M": 0, "L": -5}.get(effort, 0)
    if goal.startswith("program") and program_match:
        score += 10
    if goal.startswith("learning") and effort == "S":
        score += 4
    if goal.startswith("project:") and goal.split(":", 1)[1].strip() == (repo or "").lower():
        score += 15
    return round(score, 1)


def utf8_output():
    """Windows consoles default to a legacy code page, where printing an issue title with an emoji would crash."""
    import sys
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def mask_people(text):
    """Hide GitHub handles and email addresses, but keep scoped packages (@scope/name) and things like mAP@0.5."""
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)*\.[A-Za-z]{2,}\b", "<email>", text)
    return re.sub(r"(?<![\w@.])@(?!someone(?![\w-]))[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?![\w-]*/[\w-])(?![\w-])", "@someone", text)
