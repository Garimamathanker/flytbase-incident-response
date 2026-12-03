"""Recreate the incident and frontend services with one bug on, or none.

    python bugs/use_flag.py BUG_HISTORY_WRONG   that bug on, the others off
    python bugs/use_flag.py off                 bug files loaded, every flag off
    python bugs/use_flag.py clean               normal stack, no bug files loaded

Recreating the incident service erases all incidents (they are only in memory).
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLAGS = {
    "BUG_DUPLICATE_JOIN": "frontend",
    "BUG_MARKER_NOT_BROADCAST": "incident",
    "BUG_HISTORY_WRONG": "incident",
    "BUG_DUPLICATE_ON_RECOVERY": "incident",
    "BUG_TELEMETRY_WRONG_DRONE": "incident",
    "BUG_STALE_SHOWS_LIVE": "incident",
}
FILES = ["-f", "docker-compose.yml", "-f", "docker-compose.override.yml"]
BUG_FILES = [*FILES, "-f", "bugs/docker-compose.bugs.yml"]


def compose(files: list[str], *args: str, env: dict[str, str]) -> str:
    done = subprocess.run(
        ["docker", "compose", *files, *args], cwd=ROOT, env=env, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    if done.returncode:
        raise SystemExit(f"docker compose {' '.join(args)} failed:\n{done.stdout}")
    return done.stdout


def get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=5) as res:
        return res.read()


def ready() -> bool:
    health = json.loads(get("http://localhost:4020/health"))
    # Loading these also makes Vite compile the files that the bugs change.
    for path in ("/incident", "/src/main.tsx", "/src/incident/JoinForm.tsx", "/src/incident/IncidentLive.tsx"):
        get(f"http://localhost:4010{path}")
    return health["telemetry"] == "connected" and health["messages_received"] > 100


def use(choice: str) -> None:
    files = FILES if choice == "clean" else BUG_FILES
    env = {k: v for k, v in os.environ.items() if not k.startswith("BUG_")}
    env |= {flag: str(flag == choice).lower() for flag in FLAGS}
    compose(files, "up", "-d", "--build", "--force-recreate", "--no-deps", "incident", "frontend", env=env)
    deadline = time.monotonic() + 120
    error: object = "telemetry not flowing"
    while time.monotonic() < deadline:
        try:
            if ready():
                break
        except (OSError, ValueError) as e:
            error = e
        time.sleep(1)
    else:
        raise SystemExit(f"services not ready after 120 s: {error}")

    if choice != "clean":
        seen = {}
        for flag, service in FLAGS.items():
            seen[flag] = compose(files, "exec", "-T", service, "printenv", flag, env=env).strip()
        expected = {flag: str(flag == choice).lower() for flag in FLAGS}
        if seen != expected:
            raise SystemExit(f"containers have the wrong flags: {seen}")
        print(seen)
    print(f"ready: {choice}")


if __name__ == "__main__":
    choices = [*FLAGS, "off", "clean"]
    if len(sys.argv) != 2 or sys.argv[1] not in choices:
        raise SystemExit(f"{__doc__}\nChoose one of: {', '.join(choices)}")
    use(sys.argv[1])
