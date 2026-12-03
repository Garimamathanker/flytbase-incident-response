"""Pytest plugin: writes report.json and report.html for every run, with one entry per test."""
import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any, Callable

import pytest

TESTS_DIR = Path(__file__).resolve().parent.parent
CASE_KEY: pytest.StashKey["Case"] = pytest.StashKey()
RUN_KEY: pytest.StashKey["Run"] = pytest.StashKey()


@dataclass
class Case:
    """One test's report entry. Tests fill it through the `case` fixture."""

    test: str
    scenario: str = ""
    requirement: str = ""  # where the expected behaviour comes from
    expected: list[str] = field(default_factory=list)
    actual: list[str] = field(default_factory=list)
    result: str = "not run"
    issue: str = ""
    reproduction_steps: list[str] = field(default_factory=list)
    screenshot: str | None = None  # relative to the report folder
    more_screenshots: list[str] = field(default_factory=list)  # the other people's pages
    trace: str | None = None  # relative to the report folder
    duration_seconds: float = 0
    check_failed: bool = False

    def step(self, text: str) -> None:
        self.reproduction_steps.append(text)

    def check(self, name: str, expected: Any, actual: Any) -> None:
        """Record expected and actual, then fail the test if they differ."""
        self.expected.append(f"{name}: {expected!r}")
        self.actual.append(f"{name}: {actual!r}")
        self.check_failed = actual != expected
        assert actual == expected, f"{name}: expected {expected!r}, got {actual!r}"

    def check_eventually(self, name: str, expected: Any, read: Callable[[], Any], timeout: float = 15) -> None:
        """Keep reading until the value matches or time runs out, then check()."""
        deadline = time.monotonic() + timeout
        actual = read()
        while actual != expected and time.monotonic() < deadline:
            time.sleep(0.2)
            actual = read()
        self.check(name, expected, actual)


class Run:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.started = datetime.now().astimezone()
        self.cases: dict[str, Case] = {}

    def write(self, exit_status: int) -> None:
        cases = list(self.cases.values())
        data = {
            "started_at": self.started.isoformat(timespec="seconds"),
            "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "exit_status": int(exit_status),
            "summary": {r: sum(c.result == r for c in cases) for r in ("pass", "fail", "skip", "not run")},
            "tests": [asdict(c) for c in cases],
        }
        (self.folder / "report.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        (self.folder / "report.html").write_text(render_html(data), encoding="utf-8")


def render_html(data: dict[str, Any]) -> str:
    def lines(items: list[str], tag: str = "ul") -> str:
        return f"<{tag}>" + "".join(f"<li>{escape(i)}</li>" for i in items) + f"</{tag}>" if items else "-"

    cards = []
    for t in data["tests"]:
        files = []
        for src in map(escape, filter(None, [t["screenshot"], *t["more_screenshots"]])):
            files.append(f'<p>{src}</p><a href="{src}"><img src="{src}" alt="screenshot"></a>')
        if t["trace"]:
            src = escape(t["trace"])
            files.append(f'<p><a href="{src}">{src}</a> (open with: playwright show-trace)</p>')
        rows = [
            ("Requirement", escape(t["requirement"]) or "-"),
            ("Expected", lines(t["expected"])),
            ("Actual", lines(t["actual"])),
            ("Issue", f"<pre>{escape(t['issue'])}</pre>" if t["issue"] else "None"),
            ("Reproduction steps", lines(t["reproduction_steps"], "ol")),
            ("Screenshot / trace", "".join(files) or "-"),
        ]
        body = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
        cards.append(
            f'<section><h2><span class="r {t["result"].replace(" ", "-")}">{t["result"].upper()}</span> '
            f'{escape(t["scenario"])}</h2><p><code>{escape(t["test"])}</code> · {t["duration_seconds"]}s</p>'
            f"<table>{body}</table></section>"
        )
    summary = " · ".join(f"{k}: {v}" for k, v in data["summary"].items())
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Test report</title><style>
body{{font:15px system-ui;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#222}}
section{{border:1px solid #ccc;border-radius:8px;padding:1rem;margin:1rem 0}}
table{{border-collapse:collapse;width:100%}}th{{text-align:left;vertical-align:top;width:150px}}
th,td{{padding:.5rem;border-top:1px solid #eee}}img{{max-width:100%}}pre{{white-space:pre-wrap}}
.r{{color:#fff;padding:2px 8px;border-radius:4px;font-size:14px;background:#777}}
.pass{{background:#18794e}}.fail{{background:#c62828}}</style></head><body>
<h1>Test report</h1><p>{escape(data["started_at"])} · exit status {data["exit_status"]} · {summary}</p>
{"".join(cards) or "<p>No tests ran.</p>"}
</body></html>
"""


def pytest_configure(config: pytest.Config) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = Path(os.getenv("REPORT_DIR", TESTS_DIR / "reports")) / f"{stamp}-{os.getpid()}"
    config.stash[RUN_KEY] = Run(folder)


def pytest_collection_finish(session: pytest.Session) -> None:
    run = session.config.stash[RUN_KEY]
    for item in session.items:
        doc = getattr(getattr(item, "function", None), "__doc__", None)
        case = Case(test=item.nodeid, scenario=" ".join(doc.split()) if doc else item.name)
        item.stash[CASE_KEY] = case
        run.cases[item.nodeid] = case


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.failed:
        _collect_failures.append(Case(test=report.nodeid, scenario="Test file could not be loaded", result="fail", issue=str(report.longrepr)))


_collect_failures: list[Case] = []


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    rep = (yield).get_result()
    case = item.stash[CASE_KEY]
    case.duration_seconds = round(case.duration_seconds + rep.duration, 2)
    if rep.failed:
        case.result = "fail"
        error = call.excinfo.exconly() if call.excinfo else str(rep.longrepr)
        case.issue = "\n".join(filter(None, [case.issue, f"[{rep.when}] {error}"]))
        # A failed check() has already recorded what it saw; any other error has not.
        if not (rep.when == "call" and case.check_failed):
            case.actual.append(f"stopped: {error}")
    elif rep.skipped and case.result != "fail":
        case.result = "skip"
        case.issue = str(rep.longrepr[2] if isinstance(rep.longrepr, tuple) else rep.longrepr)
    elif rep.when == "call" and case.result != "fail":
        case.result = "pass"


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    run = session.config.stash[RUN_KEY]
    if session.config.option.collectonly:
        return
    for case in _collect_failures:
        run.cases[case.test] = case
    for case in run.cases.values():
        case.reproduction_steps.append(f'Automated: cd tests, then run: python -m pytest "{case.test}"')
    run.folder.mkdir(parents=True, exist_ok=True)
    run.write(exitstatus)


def pytest_terminal_summary(terminalreporter: Any, config: pytest.Config) -> None:
    folder = config.stash[RUN_KEY].folder
    for name in ("report.json", "report.html"):
        if (folder / name).exists():
            terminalreporter.write_line(f"{name}: {folder / name}")


@pytest.fixture
def case(request: pytest.FixtureRequest) -> Case:
    return request.node.stash[CASE_KEY]


@pytest.fixture(scope="session")
def report_dir(pytestconfig: pytest.Config) -> Path:
    folder = pytestconfig.stash[RUN_KEY].folder
    folder.mkdir(parents=True, exist_ok=True)
    return folder
