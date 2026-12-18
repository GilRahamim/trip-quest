"""Check stage .md files still follow the Place-IL templates (headings, no template notes).

Usage: python -m trip_team.docs_check [--final]
Template = the file at the repo's first commit. Known limit: only `^#` headings are
compared (table column headers in roles.md are not checked).
"""
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from trip_team.paths import REPO_ROOT, SOLUTION_DIR

FINAL_EXTRA = "## מה למדתי מהבדיקה הבודדת"
LEARNED = "## מה למדתם"
_FAILURE = re.compile(r"^(## כשל \d+)(?::.*)?$")
_FAILURE_PLACEHOLDER = re.compile(r"^## כשל \d+:\s*\(.*\)\s*$")
_PAREN = re.compile(r"\([^()]*\)")
_FENCE = re.compile(r"^\s*(`{3,})(.*)$")
_FLOG = "stage1-single-agent/failure-log.md"
_FIXED = [
    "stage1-single-agent/prompt.md",
    _FLOG,
    "stage2-team-design/roles.md",
    "stage2-team-design/team-diagram.md",
    "stage4-travel-agent/travel-agent.md",
    "stage4-travel-agent/flow.md",
    "stage4-travel-agent/rules.md",
]
_AGENT_TEMPLATE = "stage3-agents/_example-agent/agent.md"
_AGENT_FILES = ("agent.md", "test_input.json", "test_output.json")


@dataclass(frozen=True)
class Extras:
    """Headings a file may add to its template: in this order, each at most once.
    `before` = they must sit right before that template heading; else they come last."""
    headings: tuple = ()
    before: str | None = None


NO_EXTRAS = Extras()
FAILURE_EXTRAS = Extras(("## כשל 4", "## כשל 5"), before=LEARNED)
AGENT_EXTRAS = Extras((FINAL_EXTRA,))


class TemplateError(Exception):
    """A template could not be read from the repo's first commit."""


def extras_for(rel: str) -> Extras:
    if rel == _FLOG:
        return FAILURE_EXTRAS
    if rel.startswith("stage3-agents/") and rel.endswith("/agent.md"):
        return AGENT_EXTRAS
    return NO_EXTRAS


def _outside_fences(text: str):
    """Yield lines outside fenced code blocks. A fence closes only on a line of at least
    as many backticks with no info string, so ```` can wrap a block that contains ```."""
    fence = None
    for line in text.replace("\r\n", "\n").split("\n"):
        m = _FENCE.match(line)
        if fence is None:
            if m:
                fence = m.group(1)
                continue
            yield line
        elif m and len(m.group(1)) >= len(fence) and not m.group(2).strip():
            fence = None


def _raw_headings(text: str) -> list:
    return [ln.strip() for ln in _outside_fences(text) if ln.startswith("#")]


def _headings(text: str, skip_title: bool) -> list:
    hs = [(m.group(1) if (m := _FAILURE.match(h)) else h) for h in _raw_headings(text)]
    return hs[1:] if skip_title else hs


def _infer_extras(t: list) -> Extras:
    if LEARNED in t:
        return FAILURE_EXTRAS
    if "## הוראות לסוכן (הפרומפט)" in t:
        return AGENT_EXTRAS
    return NO_EXTRAS


def check_headings(template: str, current: str, skip_title: bool = False,
                   extras: Extras | None = None) -> list:
    """Return problems (missing / out-of-order / unexpected headings); [] when OK.
    `extras` = what this file may add; None infers it from the template's headings."""
    t = _headings(template, skip_title)
    c = _headings(current, skip_title)
    spec = _infer_extras(t) if extras is None else extras
    problems = [f"חסרה כותרת: {h}" for h in t if h not in c]
    added = [h for h in c if h not in t]
    problems += [f"כותרת לא מורשית: {h}" for h in added if h not in spec.headings]
    added = [h for h in added if h in spec.headings]
    if added != list(spec.headings[:len(added)]):
        problems.append(f"כותרות נוספות חוזרות או לא בסדר: {', '.join(added)}")
    if problems:
        return problems
    core = [h for h in c if h in t]
    if core != t:
        return ["סדר הכותרות שונה מהתבנית"]
    if spec.before and spec.before in t:
        i = t.index(spec.before)
        expected, where = t[:i] + added + t[i:], f"לפני '{spec.before}'"
    else:
        expected, where = t + added, "בסוף"
    if c != expected:
        problems += [f"הכותרת צריכה להיות {where}: {h}" for h in added]
    return problems


def heading_placeholders(template: str, current: str, skip_title: bool = False) -> list:
    """Headings that still hold a template placeholder, e.g. `## כשל 1: (שם קצר)` or
    `# (דוגמה) ...`. Fixed template headings like `## הוראות (הפרומפט המלא)` are fine."""
    t_raw = _raw_headings(template)
    segments = set()
    for i, h in enumerate(t_raw):
        m = _FAILURE.match(h)
        if (m and m.group(1) != h) or (skip_title and i == 0):
            segments.update(_PAREN.findall(h[len(m.group(1)):] if m else h))
    out = []
    for h in _raw_headings(current):
        if _FAILURE_PLACEHOLDER.match(h) or any(s in h for s in segments):
            out.append(h)
    return out


def agent_dir_failures(solution: Path) -> list:
    """--final: stage3-agents must hold at least one real agent folder (not `_...`),
    each with agent.md, test_input.json and test_output.json."""
    agents = solution / "stage3-agents"
    dirs = [d for d in sorted(agents.iterdir()) if d.is_dir() and not d.name.startswith("_")] \
        if agents.is_dir() else []
    if not dirs:
        return ["stage3-agents: אין תיקיית סוכן (צריך למשל logistics, itinerary)"]
    return [f"stage3-agents/{d.name}/{f}: הקובץ חסר"
            for d in dirs for f in _AGENT_FILES if not (d / f).is_file()]


def _git(args, text=True):
    try:
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True,
                              text=text, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise TemplateError(f"git {' '.join(args)} נכשל") from e


def _template_files(solution: Path, templates_given: dict | None):
    if templates_given is not None:
        return templates_given
    out_rev = _git(["rev-list", "--max-parents=0", "HEAD"]).split()
    if not out_rev:
        raise TemplateError("לא נמצא הקומיט הראשון של הריפו")
    first = out_rev[0]

    def show(rel):
        try:
            raw = _git(["show", f"{first}:your_solution/{rel}"], text=False)
        except TemplateError:
            raise TemplateError(
                f"התבנית חסרה בקומיט הראשון ({first[:7]}): your_solution/{rel}") from None
        return raw.decode("utf-8").replace("\r\n", "\n")

    out = {rel: show(rel) for rel in _FIXED}
    agents = solution / "stage3-agents"
    if agents.is_dir():
        dirs = [d for d in sorted(agents.iterdir()) if d.is_dir() and not d.name.startswith("_")]
        if dirs:
            tmpl = show(_AGENT_TEMPLATE)
            for d in dirs:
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
        failures += [f"{rel}: {m}" for m in
                     check_headings(tmpl, text, skip_title=skip, extras=extras_for(rel))]
        for line in _outside_fences(text):
            s = line.strip()
            if s.startswith("> תבנית"):
                failures.append(f"{rel}: נשארה הערת '> תבנית'")
                break
        if final:
            failures += [f"{rel}: נשאר טקסט מקום ריק בכותרת: {h}"
                         for h in heading_placeholders(tmpl, text, skip_title=skip)]
            for line in _outside_fences(text):
                s = line.strip()
                if len(s) > 1 and s.startswith("(") and s.endswith(")"):
                    failures.append(f"{rel}: נשאר טקסט מקום ריק: {s}")
    return failures, pending


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    final = "--final" in argv
    try:
        templates = _template_files(SOLUTION_DIR, None)
    except TemplateError as e:
        print(f"docs_check: {e}", file=sys.stderr)
        return 2
    failures, pending = run_checks(SOLUTION_DIR, templates, final)
    if final:
        failures += agent_dir_failures(SOLUTION_DIR)
    for p in pending:
        print(f"pending: {p}")
    for f in failures:
        print(f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
