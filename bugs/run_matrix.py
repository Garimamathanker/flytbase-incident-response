"""Run the whole test suite healthy three times, then with each bug on, then healthy again.

    tests/.venv/Scripts/python bugs/run_matrix.py              everything (about 30 minutes)
    tests/.venv/Scripts/python bugs/run_matrix.py off BUG_...  only these stages, in this order

The suite is started the same way every time. It is not told which bug is on: BUG_ variables are
removed from its environment, and its report goes to tests/reports/ under a neutral name.
Afterwards this script copies the report to bugs/evidence/<stage>/ and writes evidence/summary.json.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from use_flag import FLAGS, ROOT, use

TESTS = ROOT / "tests"
EVIDENCE = ROOT / "bugs" / "evidence"
STAGES = [("baseline-1", "clean"), ("baseline-2", "clean"), ("baseline-3", "clean"),
          *((flag, flag) for flag in FLAGS), ("final-off", "off")]


def run_suite(stage: str) -> dict:
    reports = TESTS / "reports"
    before = set(reports.iterdir()) if reports.exists() else set()
    env = {k: v for k, v in os.environ.items() if not k.startswith("BUG_")}
    code = subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=line"], cwd=TESTS, env=env).returncode
    new = [p for p in set(reports.iterdir()) - before if (p / "report.json").exists()]
    if len(new) != 1:
        raise SystemExit(f"{stage}: expected one new report, found {new} (pytest exit code {code})")

    target = EVIDENCE / stage
    if target.exists():
        shutil.rmtree(target)
    # Traces are large: keep the report and screenshots here, the traces stay in tests/reports/.
    shutil.copytree(new[0], target, ignore=shutil.ignore_patterns("*.zip"))
    data = json.loads((target / "report.json").read_text(encoding="utf-8"))
    return {
        "exit_code": code,
        "report_with_traces": new[0].relative_to(ROOT).as_posix(),
        "results": {t["test"]: t["result"] for t in data["tests"]},
    }


def main(wanted: list[str]) -> None:
    stages = [s for s in STAGES if not wanted or s[0] in wanted]
    EVIDENCE.mkdir(exist_ok=True)
    summary_file = EVIDENCE / "summary.json"
    summary = json.loads(summary_file.read_text(encoding="utf-8")) if wanted and summary_file.exists() else {}
    for stage, choice in stages:
        print(f"\n===== {stage} =====", flush=True)
        # The three baselines follow each other on the same running services.
        if stage not in ("baseline-2", "baseline-3") or wanted:
            use(choice)
        summary[stage] = run_suite(stage)
        summary_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    for stage, data in summary.items():
        failed = [t for t, r in data["results"].items() if r != "pass"]
        print(f"{stage}: {len(data['results']) - len(failed)} passed, {len(failed)} not passed {failed}")


if __name__ == "__main__":
    main(sys.argv[1:])
