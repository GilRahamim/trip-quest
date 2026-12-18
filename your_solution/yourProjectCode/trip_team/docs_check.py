"""Check stage .md files still follow the Place-IL templates (headings, no template notes).

Usage: python -m trip_team.docs_check [--final]
Template = the file at the repo's first commit. Known limit: only `^#` headings are
compared (table column headers in roles.md are not checked).
"""
import re
import subprocess
import sys
from pathlib import Path

from trip_team.paths import REPO_ROOT, SOLUTION_DIR

ALLOWED_EXTRA = {"## כשל 4", "## כשל 5", "## מה למדתי מהבדיקה הבודדת"}
FINAL_EXTRA = "## מה למדתי מהבדיקה הבודדת"
_FAILURE = re.compile(r"^(## כשל \d+)(?::.*)?$")
_FIXED = [
    "stage1-single-agent/prompt.md",
    "stage1-single-agent/failure-log.md",
    "stage2-team-design/roles.md",
    "stage2-team-design/team-diagram.md",
    "stage4-travel-agent/travel-agent.md",
    "stage4-travel-agent/flow.md",
    "stage4-travel-agent/rules.md",
]
_AGENT_TEMPLATE = "stage3-agents/_example-agent/agent.md"


def _outside_fences(text: str):
    fenced = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced:
            yield line


def _headings(text: str, skip_title: bool) -> list:
    hs = [ln.strip() for ln in _outside_fences(text) if ln.startswith("#")]
    hs = [(m.group(1) if (m := _FAILURE.match(h)) else h) for h in hs]
    return hs[1:] if skip_title else hs


def check_headings(template: str, current: str, skip_title: bool = False) -> list:
    """Return problems (missing / out-of-order / unexpected headings); [] when OK."""
    t = _headings(template, skip_title)
    c = _headings(current, skip_title)
    problems = []
    for h in t:
        if h not in c:
            problems.append(f"חסרה כותרת: {h}")
    extras = [h for h in c if h not in t]
    for h in extras:
        if h not in ALLOWED_EXTRA:
            problems.append(f"כותרת לא מורשית: {h}")
        elif h == FINAL_EXTRA and c[-1] != h:
            problems.append(f"הכותרת צריכה להיות אחרונה: {h}")
        elif h != FINAL_EXTRA and "## מה למדתם" in c and c.index(h) > c.index("## מה למדתם"):
            problems.append(f"הכותרת צריכה להיות לפני '## מה למדתם': {h}")
    if not problems:
        core = [h for h in c if h in t]
        if core != t:
            problems.append("סדר הכותרות שונה מהתבנית")
    return problems


def _template_files(solution: Path, templates_given: dict | None):
    if templates_given is not None:
        return templates_given
    first = subprocess.run(
        ["git", "rev-list", "--max-parents=0", "HEAD"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout.split()[0]

    def show(rel):
        raw = subprocess.run(
            ["git", "show", f"{first}:your_solution/{rel}"],
            cwd=REPO_ROOT, capture_output=True, check=True,
        ).stdout
        return raw.decode("utf-8").replace("\r\n", "\n")

    out = {rel: show(rel) for rel in _FIXED}
    agents = solution / "stage3-agents"
    if agents.is_dir():
        tmpl = show(_AGENT_TEMPLATE)
        for d in sorted(agents.iterdir()):
            if d.is_dir() and not d.name.startswith("_"):
                out[f"stage3-agents/{d.name}/agent.md"] = tmpl
    return out


def run_checks(solution: Path, templates: dict, final: bool):
    """Return (failures, pending). Each failure is 'path: message'."""
    failures, pending = [], []
    for rel, tmpl in templates.items():
        path = solution / rel
        if not path.is_file():
            (failures if final else pending).append(
                f"{rel}: הקובץ חסר" if final else rel)
            continue
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if text.strip() == tmpl.strip():
            (failures if final else pending).append(
                f"{rel}: תבנית שלא מולאה" if final else rel)
            continue
        skip = rel.startswith("stage3-agents/")
        failures += [f"{rel}: {m}" for m in check_headings(tmpl, text, skip_title=skip)]
        for line in _outside_fences(text):
            s = line.strip()
            if s.startswith("> תבנית"):
                failures.append(f"{rel}: נשארה הערת '> תבנית'")
                break
        if final:
            for line in _outside_fences(text):
                s = line.strip()
                if len(s) > 1 and s.startswith("(") and s.endswith(")"):
                    failures.append(f"{rel}: נשאר טקסט מקום ריק: {s}")
    return failures, pending


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    final = "--final" in argv
    templates = _template_files(SOLUTION_DIR, None)
    failures, pending = run_checks(SOLUTION_DIR, templates, final)
    for p in pending:
        print(f"pending: {p}")
    for f in failures:
        print(f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
