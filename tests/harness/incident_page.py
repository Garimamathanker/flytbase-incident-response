"""What a person can do and see on the /incident page, and what the incident API says."""
import re
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import requests
from playwright.sync_api import Page, expect

from . import settings
from .report import Case

URL = f"{settings.COCKPIT_URL}/incident"


# --- do ---
def wait_connected(page: Page) -> None:
    expect(page.get_by_role("status", name="Connection")).to_have_text("Connected", timeout=15_000)


def start(page: Page, case: Case, starter: str = "Starter") -> str:
    """Start an incident through the page and return its title."""
    title = f"Scenario {uuid4().hex[:8]}"
    case.step(f"Open {URL} and start incident '{title}' as {starter}")
    page.goto(URL, wait_until="domcontentloaded")
    page.get_by_label("Your name").fill(starter)
    page.get_by_label("Incident title").fill(title)
    page.get_by_role("button", name="Start incident").click()
    wait_connected(page)
    return title


def join(page: Page, case: Case, name: str) -> None:
    case.step(f"Join as {name}")
    wait_connected(page)
    page.get_by_label("Your name").fill(name)
    page.get_by_role("button", name="Join", exact=True).click()
    expect(page.get_by_role("button", name="Leave")).to_be_visible()


def say(page: Page, case: Case, text: str, to: str = "Everyone") -> None:
    case.step(f"Send chat '{text}' to {to}")
    page.get_by_label("Send to").select_option(label=to)
    page.get_by_role("textbox", name="Message", exact=True).fill(text)
    page.get_by_role("button", name="Send", exact=True).click()


def add_marker(page: Page, case: Case, label: str, lat: str = "18.52", lon: str = "73.85") -> None:
    case.step(f"Add marker '{label}' at {lat}, {lon}")
    page.get_by_label("Latitude").fill(lat)
    page.get_by_label("Longitude").fill(lon)
    page.get_by_label("Marker label").fill(label)
    page.get_by_role("button", name="Add marker").click()


# --- see ---
def names(page: Page) -> list[str]:
    return page.get_by_role("list", name=re.compile("^Participants")).locator("li > span:first-child").all_inner_texts()


def chat_rows(page: Page) -> list[str]:
    """Every row of the chat, with its status text."""
    rows = page.get_by_role("log", name="Chat messages").locator("li").all_inner_texts()
    return [" ".join(r.split()) for r in rows]


def messages(page: Page) -> list[str]:
    return page.get_by_role("log", name="Chat messages").locator("li p.incident-text").all_inner_texts()


def marker_labels(page: Page) -> list[str]:
    """Confirmed markers only, not the ones still being sent."""
    return page.get_by_role("list", name=re.compile(r"^Markers \(")).locator("li p.incident-text").all_inner_texts()


def history(page: Page) -> list[str]:
    return page.get_by_role("list", name="History").locator("li p").all_inner_texts()


def seqs(page: Page) -> list[int]:
    return page.get_by_role("list", name="History").locator("li").evaluate_all("els => els.map(e => Number(e.dataset.seq))")


def failed_count(page: Page) -> int:
    return page.get_by_role("button", name="Retry").count()


def telemetry_values(page: Page) -> dict[str, dict[str, dict[str, str]]]:
    """drone -> attribute -> field -> text on screen. Read in one go, so one screen is compared."""
    raw = page.evaluate(
        """() => [...document.querySelectorAll('article')].map(a => [
            a.querySelector('h3').textContent,
            [...a.querySelectorAll('section')].map(s => [
                s.querySelector('h4').textContent,
                [...s.querySelectorAll('dl > div')].map(d => [
                    d.querySelector('dt').textContent, d.querySelector('dd').textContent])])])"""
    )
    return {drone: {attr: dict(rows) for attr, rows in attrs} for drone, attrs in raw}


def freshness(page: Page) -> dict[str, str]:
    """drone -> its freshness label."""
    return dict(page.evaluate(
        """() => [...document.querySelectorAll('[data-testid^="freshness-"]')].map(
            e => [e.dataset.testid.replace('freshness-', ''), e.textContent])"""
    ))


# --- API ---
def incident_id(page: Page) -> str:
    return parse_qs(urlparse(page.url).query)["id"][0]


def api(path: str, **params: str) -> Any:
    res = requests.get(f"{settings.INCIDENT_URL}{path}", params=params, timeout=10)
    res.raise_for_status()
    return res.json()


def snapshot(page: Page) -> dict[str, Any]:
    return api(f"/incidents/{incident_id(page)}")


def events(page: Page) -> list[dict[str, Any]]:
    """The log as the API gives it to someone who has no session: public events only."""
    return api(f"/incidents/{incident_id(page)}/events")


def stored(page: Page, kind: str) -> list[str]:
    """Chat texts or marker labels the server really stored, oldest first."""
    log = sorted((e for e in events(page) if e["type"] == kind), key=lambda e: e["seq"])
    return [e["data"]["text" if kind == "chat" else "label"] for e in log]
