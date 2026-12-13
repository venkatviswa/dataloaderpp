"""Write BUILD_STATUS.md from BUILD_PLAN.md, the intent ledger and git (Dec 13, 2026).

BUILD_PLAN.md gives the order and the release of each intent; the ledger gives its status,
commit and notes; git gives the date of each done commit; the build order gives what a
not-started intent needs first. A ledger note that starts "Waiting on Venkat:" shows the
intent as waiting on him. Run it after every intent closes or changes state:

    uv run python scripts/build_status.py

With --html PATH it also writes the same status as one phone-friendly HTML page.
"""

import html
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAN = REPO / "BUILD_PLAN.md"
LEDGER = REPO / "docs" / "delivery" / "intent-ledger.md"
ORDER = REPO / "docs" / "planning" / "build-order-v0.6.md"
OUT = REPO / "BUILD_STATUS.md"
PLATFORM_RUNS = REPO / "docs" / "delivery" / "platform-runs.md"
CI_OWED = REPO / "docs" / "delivery" / "ci-owed.md"
WAITING = "Waiting on Venkat:"
INTENT = re.compile(r"\bINT-\d{3}\b")
RELEASE = re.compile(r"^### (\d+\.\d+\.\d+) (.+)$")


@dataclass(frozen=True)
class Row:
    intent: str
    title: str
    status: str
    commit: str
    notes: str


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _plan() -> list[tuple[str, str, list[str]]]:
    releases: list[tuple[str, str, list[str]]] = []
    for line in PLAN.read_text(encoding="utf-8").splitlines():
        if line.startswith("## ") and releases and line != "## MVP":
            break
        match = RELEASE.match(line)
        if match:
            releases.append((match.group(1), match.group(2), []))
        elif releases and line.startswith("| INT-"):
            releases[-1][2].append(_cells(line)[0])
    return releases


def _ledger() -> dict[str, Row]:
    rows: dict[str, Row] = {}
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if line.startswith("| INT-"):
            cells = _cells(line)
            rows[cells[0]] = Row(cells[0], cells[1], cells[5], cells[3], cells[6])
    return rows


def _needs() -> dict[str, str]:
    needs: dict[str, str] = {}
    if not ORDER.exists():
        return needs
    for line in ORDER.read_text(encoding="utf-8").splitlines():
        cells = _cells(line) if line.startswith("|") else []
        found = INTENT.search(cells[1]) if len(cells) >= 5 else None
        if found and cells[-1] not in ("", "—", "-"):
            needs[found.group(0)] = cells[-1]
    return needs


def _date(commit: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        return ""
    git = shutil.which("git")
    if git is None:
        return ""
    result = subprocess.run(  # noqa: S603 - fixed git command, commit checked above
        [git, "-C", str(REPO), "log", "-1", "--format=%cs", commit],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip()


def _platform_covered() -> set[str]:
    """Done intents a green Windows and macOS run has covered."""
    if not PLATFORM_RUNS.is_file():
        return set()
    text = PLATFORM_RUNS.read_text(encoding="utf-8")
    return {
        intent
        for line in text.splitlines()
        if line.startswith("|")
        for intent in INTENT.findall(line)
    }


def _ci_owed() -> list[str]:
    """Intents closed on local checks whose row names no clearing CI run yet."""
    if not CI_OWED.is_file():
        return []
    owed: list[str] = []
    for line in CI_OWED.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 4 and INTENT.fullmatch(cells[0]) and not cells[3]:
            owed.append(cells[0])
    return owed


def _state(row: Row) -> str:
    if row.status == "done":
        return "Done"
    if row.notes.startswith(WAITING):
        return "Waiting on Venkat"
    if row.status == "in progress":
        return "In progress"
    if row.status == "dropped":
        return "Dropped"
    return "Not started"


@dataclass(frozen=True)
class Item:
    position: int
    intent: str
    title: str
    state: str
    date: str
    commit: str
    note: str


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    items: list[Item]

    @property
    def done(self) -> int:
        return sum(1 for item in self.items if item.state == "Done")


@dataclass(frozen=True)
class Status:
    version: str
    current: str
    releases: list[Release]
    platforms_owed: list[str]
    ci_owed: list[str]

    @property
    def total(self) -> int:
        return sum(len(release.items) for release in self.releases)

    @property
    def done(self) -> int:
        return sum(release.done for release in self.releases)


def collect() -> Status:
    version = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    ledger = _ledger()
    needs = _needs()
    releases: list[Release] = []
    for version_id, name, ids in _plan():
        items: list[Item] = []
        for position, intent in enumerate(ids, start=1):
            row = ledger[intent]
            state = _state(row)
            is_done = state == "Done"
            note = row.notes.removeprefix(WAITING).strip() if state == "Waiting on Venkat" else ""
            if state == "Not started":
                note = needs.get(intent, "")
            items.append(
                Item(
                    position=position,
                    intent=intent,
                    title=row.title,
                    state=state,
                    date=_date(row.commit) if is_done else "",
                    commit=row.commit if is_done else "",
                    note=note,
                )
            )
        releases.append(Release(version_id, name, items))
    current = next(
        (f"{r.version} {r.name}" for r in releases if r.done < len(r.items)), "MVP complete"
    )
    covered = _platform_covered()
    owed = [
        i.intent for r in releases for i in r.items if i.state == "Done" and i.intent not in covered
    ]
    return Status(version, current, releases, owed, _ci_owed())


def render(status: Status) -> str:
    lines = [
        "# Build status",
        "",
        "Generated by `scripts/build_status.py` from BUILD_PLAN.md, the intent ledger and git.",
        "Do not edit by hand; run the script after every intent closes or changes state.",
        "",
        f"- **Version:** {status.version}",
        f"- **Working on release:** {status.current}",
        f"- **MVP intents done:** {status.done} of {status.total}",
        f"- **Done on Linux, Windows and macOS run owed:** {_owed(status)}",
        f"- **Closed on local checks, CI run owed:** {_ci(status)}",
        "",
    ]
    for release in status.releases:
        lines += [
            f"## {release.version} {release.name} ({release.done} of {len(release.items)} done)",
            "",
            "| # | Intent | Status | Done on | Commit | Waiting on or needs |",
            "|---|---|---|---|---|---|",
        ]
        lines += [
            f"| {i.position} | {i.intent} {i.title} | {i.state} | {i.date} | {i.commit} | "
            f"{i.note} |"
            for i in release.items
        ]
        lines.append("")
    return "\n".join(lines)


def _owed(status: Status) -> str:
    return ", ".join(status.platforms_owed) if status.platforms_owed else "none"


def _ci(status: Status) -> str:
    return ", ".join(status.ci_owed) if status.ci_owed else "none"


_CLASS = {
    "Done": "done",
    "In progress": "doing",
    "Waiting on Venkat": "wait",
    "Not started": "todo",
    "Dropped": "todo",
}

_CSS = """:root{color-scheme:light dark;--bg:light-dark(#e7e4df,#171513);--ink:light-dark(#141210,#ece8e2);
--panel:light-dark(#fff,#211e1b);--rule:light-dark(#cfcac2,#3a3530);--soft:light-dark(#5d5750,#a8a198);
--brick:#c8371e;--done:light-dark(#141210,#ece8e2);--todo:light-dark(#d6d1c9,#38332e)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 'Schibsted Grotesk',system-ui,sans-serif;overflow-x:clip}
main{max-width:1240px;margin:0 auto;padding:28px 16px 48px}
h1{font-size:clamp(32px,6vw,52px);line-height:1.05;margin:0 0 8px;font-weight:700}
h2{font-size:22px;line-height:1.2;margin:40px 0 12px}
p{margin:0 0 6px;max-width:70ch}.soft{color:var(--soft);font-size:14px}
.facts{display:flex;flex-wrap:wrap;gap:12px 36px;margin:20px 0}
.facts div{font-size:14px;color:var(--soft)}.facts b{display:block;font-size:28px;color:var(--ink);line-height:1.1}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(30px,1fr));gap:4px;margin:20px 0 10px}
.cell{aspect-ratio:1;border-radius:3px;background:var(--todo);display:grid;place-items:center;font-size:10px;color:transparent}
.cell.done{background:var(--done)}.cell.doing{background:var(--brick)}
.cell.wait{background:transparent;outline:2px solid var(--brick);outline-offset:-2px}
.key{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px;color:var(--soft)}
.key span::before{content:"";display:inline-block;width:11px;height:11px;border-radius:2px;margin-inline-end:6px;vertical-align:-1px;background:var(--todo)}
.key .done::before{background:var(--done)}.key .doing::before{background:var(--brick)}
.key .wait::before{background:transparent;outline:2px solid var(--brick);outline-offset:-2px}
table{width:100%;border-collapse:collapse;background:var(--panel);font-size:15px}
th,td{text-align:start;padding:9px 10px;border-bottom:1px solid var(--rule);vertical-align:top}
th{font-size:13px;color:var(--soft);font-weight:600}
td.st{white-space:nowrap}.st.doing,.st.wait{color:var(--brick);font-weight:600}.st.todo{color:var(--soft)}
code{overflow-wrap:anywhere;font-size:14px}
@media(max-width:600px){table{font-size:14px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px}
.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:7em;text-align:start}
.stack td::before{content:attr(data-l);float:inline-start;width:6.5em;margin-inline-start:-7em;color:var(--soft);font-size:13px}
.stack td:empty{display:none}}"""


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def render_html(status: Status) -> str:
    cells = "".join(
        f'<div class="cell {_CLASS[i.state]}" title="{_e(i.intent)} {_e(i.state)}"></div>'
        for r in status.releases
        for i in r.items
    )
    sections = []
    labels = ("#", "Intent", "Status", "Done on", "Commit", "Waiting on or needs")
    for r in status.releases:
        rows = "".join(
            "<tr>"
            + "".join(
                f'<td data-l="{label}"{extra}>{value}</td>'
                for label, extra, value in (
                    (labels[0], "", str(i.position)),
                    (labels[1], "", f"<b>{_e(i.intent)}</b> {_e(i.title)}"),
                    (labels[2], f' class="st {_CLASS[i.state]}"', _e(i.state)),
                    (labels[3], "", _e(i.date)),
                    (labels[4], "", f"<code>{_e(i.commit)}</code>" if i.commit else ""),
                    (labels[5], "", _e(i.note)),
                )
            )
            + "</tr>"
            for i in r.items
        )
        head = "".join(f"<th>{label}</th>" for label in labels)
        sections.append(
            f"<h2>{_e(r.version)} {_e(r.name)}: {r.done} of {len(r.items)} done</h2>"
            f'<table class="stack"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>'
        )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DataLoader++ build status</title>
<meta name="claude:search" content="A build status page for the DataLoader++ desktop app. It shows the current version, the release being built and every planned step of the first version, grouped by release, each marked done, in progress, waiting or not started. A grid of squares shows progress at a glance above ruled tables. Also a progress tracker or release checklist.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400;600;700&display=swap" rel="stylesheet">
<style>{_CSS}</style></head><body><main>
<h1>{status.done} of {status.total} steps done</h1>
<p>DataLoader++ is working on release {_e(status.current)}.</p>
<div class="facts"><div><b>{_e(status.version)}</b>Version</div>
<div><b>{_e(status.current.split(" ")[0])}</b>Release in progress</div>
<div><b>{status.done} / {status.total}</b>First-version steps done</div></div>
<div class="grid" aria-hidden="true">{cells}</div>
<p class="soft">Done on Linux, Windows and macOS run owed at the milestone: {_e(_owed(status))}.</p>
<p class="soft">Closed on local checks while GitHub Actions is stopped, CI run owed: {_e(_ci(status))}.</p>
<div class="key"><span class="done">Done</span><span class="doing">In progress</span>
<span class="wait">Waiting on Venkat</span><span class="todo">Not started</span></div>
{"".join(sections)}
<p class="soft" style="margin-top:28px">Made from BUILD_STATUS.md in the dataloaderpp repository, branch build/0.1.0-foundation. Updated after each step closes or changes state.</p>
</main></body></html>
"""


def main() -> int:
    status = collect()
    OUT.write_text(render(status), encoding="utf-8")
    if len(sys.argv) == 3 and sys.argv[1] == "--html":
        Path(sys.argv[2]).write_text(render_html(status), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
