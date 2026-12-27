"""Check the document skeleton: root entries, sizes, links, domain cards, and the plan against its task cards."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "PLAN.md"
FILES = {"AGENTS.md", "CLAUDE.md", "Harness.md", "README.md", "LICENSE", "THIRD-PARTY.md", "PLAN.md", "PLANS.md",
         "HANDOFF.md", "HANDOFF2.md", "DELTA.tsv", "requirements.txt", "upstream.json", "local.properties"}
FOLDERS = {"android", "docs", "features", "local", "modkit", "native", "pjd", "private", "profiles", "tests", "tools"}
SECTIONS = ("## 写入范围", "## 要求", "## 判据", "## 自验", "## 退路", "## 执行记录")
# Bytes, because a page of few long lines costs as much to read as one of many short lines.
LIMITS = {"AGENTS.md": 6_000, "Harness.md": 7_000, "PLAN.md": 18_000, "HANDOFF2.md": 9_000,
          "local/memory/port/RULES.md": 16_000}
CARD_LIMIT = 9_000
RECORD_LINES = 40
LOCAL = re.compile(r"(^|/)(PLANS?|HANDOFF2?)\.md$|^(\.\./)+(local|private)/")
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\n]+)\)")
ROW = re.compile(r"^- \[[ x]\] \*\*([A-Z]\d+)\*\* \[[^\]]*\]\(([^)]+)\)。启动：([^。]*)。", re.M)
TASK = re.compile(r"\b([A-Z]\d+)\b")


def main():
    pages = [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md"), *ROOT.glob("docs/cards/*.md"),
             *ROOT.glob("docs/formats/*.md"), *ROOT.glob("*/README.md"),
             *(page for page in ROOT.glob("local/memory/**/*.md") if "prompts" not in page.parts)]
    routes = set(LINK.findall((ROOT / "Harness.md").read_text("utf-8")))
    guides = [*ROOT.glob("docs/*.md"), *ROOT.glob("docs/cards/*.md"), *ROOT.glob("docs/formats/README.md")]
    errors = [
        *(f"unexpected root entry {entry.name}" for entry in ROOT.iterdir()
          if not entry.name.startswith(".") and entry.name not in FILES | FOLDERS),
        *(error for page in pages for error in broken_links(page)),
        *(f"{name(page)}: links to {target}, which Git ignores" for page in pages if "docs" in page.parts
          for target in LINK.findall(page.read_text("utf-8")) if LOCAL.search(target)),
        *(f"{path} is over {limit} bytes" for path, limit in LIMITS.items()
          if (ROOT / path).is_file() and (ROOT / path).stat().st_size > limit),
        *(f"Harness.md does not route to {name(page)}" for page in guides if name(page) not in routes),
    ]
    if PLAN.is_file():
        errors += plan_errors(PLAN.read_text("utf-8"))
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"PASS {len(pages)} pages")


def broken_links(page):
    for target in LINK.findall(page.read_text("utf-8")):
        parts = urlsplit(target)
        if parts.scheme or not parts.path:
            continue
        if not (page.parent / unquote(parts.path)).exists():
            yield f"{name(page)}: broken link {target}"


def plan_errors(plan):
    """Every row has a card and starts after rows above it; every card has a row and the agreed sections."""
    rows = ROW.findall(plan)
    marked = len(re.findall(r"^- \[[ x]\] ", plan, re.M))
    if marked != len(rows):
        yield f"PLAN.md: {marked - len(rows)} rows are not written as '- [ ] **A1** [title](card)。启动：…。'"
    seen, order = set(), {task: place for place, (task, _, _) in enumerate(rows)}
    for task, path, start in rows:
        yield from (f"PLAN.md: {task} starts after {needed}, which has no row"
                    for needed in TASK.findall(start) if needed not in order)
        if task in seen:
            yield f"PLAN.md: {task} appears twice"
        seen.add(task)
        card = ROOT / path
        if card.stem != task:
            yield f"PLAN.md: row {task} points to {card.name}"
        elif card.is_file():
            yield from card_errors(card, start)
    yield from cycles({task: [need for need in TASK.findall(start) if need in order] for task, _, start in rows})
    known = {(ROOT / path).resolve() for _, path, _ in rows}
    for folder in {card.parent for card in known}:
        yield from (f"{name(card)} has no row in PLAN.md" for card in folder.glob("*.md")
                    if card.resolve() not in known and card.name != "REVIEW.md")


def card_errors(card, start):
    text = card.read_text("utf-8")
    missing = [section for section in SECTIONS if f"\n{section}\n" not in text]
    if missing:
        yield f"{name(card)} lacks {', '.join(missing)}"
        return
    task, record = text.split("\n## 执行记录\n")
    if len(task.encode()) > CARD_LIMIT:
        yield f"{name(card)} is over {CARD_LIMIT} bytes before its record"
    if len(record.splitlines()) > RECORD_LINES:
        yield f"{name(card)}: the record is over {RECORD_LINES} lines, move the data to a report"
    said = re.search(r"\*\*启动条件\*\*：([^。]*)。", text)
    if not said or set(TASK.findall(said[1])) != set(TASK.findall(start)):
        yield f"{name(card)}: the start condition differs from PLAN.md"


def cycles(needs):
    done = set()

    def visit(task, path):
        if task in path:
            yield "PLAN.md: start conditions form a cycle: " + " ".join([*path[path.index(task):], task])
        elif task not in done:
            for need in needs[task]:
                yield from visit(need, [*path, task])
            done.add(task)

    for task in needs:
        yield from visit(task, [])


def name(page):
    return page.relative_to(ROOT).as_posix()


if __name__ == "__main__":
    main()
