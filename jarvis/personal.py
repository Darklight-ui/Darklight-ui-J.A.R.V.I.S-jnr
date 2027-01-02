"""Persistent personal profile, reminders and tasks for Jarvis."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def _empty_profile() -> dict[str, Any]:
    return {
        "profile": {},
        "learned_facts": [],
        "reminders": [],
        "tasks": [],
    }


def load_personal_data(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_profile()
    if not isinstance(data, dict):
        return _empty_profile()
    result = _empty_profile()
    for key in result:
        value = data.get(key)
        if isinstance(value, dict) or isinstance(value, list):
            result[key] = value
    return result


def save_personal_data(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def update_profile(path: Path, updates: dict[str, Any]) -> str:
    data = load_personal_data(path)
    profile = data.setdefault("profile", {})
    if not isinstance(profile, dict):
        profile = {}
        data["profile"] = profile
    for key, value in updates.items():
        if isinstance(value, str):
            value = value.strip()
        if value:
            profile[key] = value
    save_personal_data(path, data)
    return "Updated your personal profile."


def remember_fact(path: Path, fact: str) -> str:
    fact = fact.strip()
    if not fact:
        return "No fact was provided."
    data = load_personal_data(path)
    facts = data.setdefault("learned_facts", [])
    if not isinstance(facts, list):
        facts = []
        data["learned_facts"] = facts
    if fact not in facts:
        facts.append(fact)
        save_personal_data(path, data)
    return "I'll remember that."


def add_reminder(path: Path, text: str, when: str) -> str:
    text = text.strip()
    when = when.strip()
    if not text or not when:
        return "A reminder needs both text and a time."
    data = load_personal_data(path)
    reminders = data.setdefault("reminders", [])
    reminders.append(
        {
            "id": f"r-{datetime.now().timestamp():.0f}",
            "text": text,
            "when": when,
            "done": False,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
    )
    save_personal_data(path, data)
    return f"Reminder saved for {when}: {text}"


def list_reminders(path: Path) -> str:
    data = load_personal_data(path)
    reminders = [r for r in data.get("reminders", []) if isinstance(r, dict) and not r.get("done")]
    if not reminders:
        return "You have no pending reminders."
    return "\n".join(f"- {r.get('when', 'unspecified time')}: {r.get('text', '')}" for r in reminders)


def add_task(path: Path, text: str, due: str = "") -> str:
    text = text.strip()
    if not text:
        return "No task was provided."
    data = load_personal_data(path)
    tasks = data.setdefault("tasks", [])
    tasks.append(
        {
            "id": f"t-{datetime.now().timestamp():.0f}",
            "text": text,
            "due": due.strip(),
            "done": False,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
    )
    save_personal_data(path, data)
    return f"Task saved: {text}" + (f", due {due}" if due else "")


def list_tasks(path: Path) -> str:
    data = load_personal_data(path)
    tasks = [t for t in data.get("tasks", []) if isinstance(t, dict) and not t.get("done")]
    if not tasks:
        return "You have no pending tasks."
    return "\n".join(
        f"- {t.get('text', '')}" + (f" (due {t['due']})" if t.get("due") else "")
        for t in tasks
    )


def format_personal_context(data: dict[str, Any]) -> str:
    profile = data.get("profile", {})
    facts = data.get("learned_facts", [])
    reminders = [r for r in data.get("reminders", []) if isinstance(r, dict) and not r.get("done")]
    tasks = [t for t in data.get("tasks", []) if isinstance(t, dict) and not t.get("done")]

    lines = []
    if isinstance(profile, dict) and profile:
        lines.append("Personal profile:")
        lines.extend(f"- {key.replace('_', ' ')}: {value}" for key, value in profile.items())
    if isinstance(facts, list) and facts:
        lines.append("Facts learned over time:")
        lines.extend(f"- {fact}" for fact in facts if isinstance(fact, str))
    if reminders:
        lines.append("Pending reminders:")
        lines.extend(f"- {r.get('when', 'unspecified time')}: {r.get('text', '')}" for r in reminders)
    if tasks:
        lines.append("Pending tasks:")
        lines.extend(
            f"- {t.get('text', '')}" + (f" (due {t['due']})" if t.get("due") else "")
            for t in tasks
        )
    return "\n".join(lines)
