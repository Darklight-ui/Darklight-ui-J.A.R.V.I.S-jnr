"""Tools Jarvis can use to interact with the PC.

Each tool returns a plain-text result that is fed back to the language model.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
from datetime import datetime

from .personal import add_reminder, add_task, list_reminders, list_tasks, remember_fact
from .config import ROOT

try:
    import psutil
except ImportError:  # psutil is optional
    psutil = None


# Friendly name -> executable / URI to launch via the Windows shell
APP_ALIASES: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "files": "explorer.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "browser": "msedge.exe",
    "firefox": "firefox.exe",
    "vs code": "code",
    "vscode": "code",
    "code": "code",
    "spotify": "spotify.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "outlook": "outlook.exe",
    "settings": "ms-settings:",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
    "camera": "microsoft.windows.camera:",
    "clock": "ms-clock:",
    "store": "ms-windows-store:",
    "whatsapp": "whatsapp.exe",
    "telegram": "telegram.exe",
    "discord": "discord.exe",
    "slack": "slack.exe",
    "zoom": "zoom.exe",
    "teams": "ms-teams:",
    "microsoft teams": "ms-teams:",
}

# Protocol URIs to try when the executable can't be found (covers Store/MSIX apps
# and apps whose .exe isn't on PATH or in the usual install locations).
APP_URI_FALLBACK: dict[str, str] = {
    "whatsapp": "whatsapp:",
    "spotify": "spotify:",
    "settings": "ms-settings:",
    "camera": "microsoft.windows.camera:",
    "clock": "ms-clock:",
    "store": "ms-windows-store:",
    "teams": "ms-teams:",
    "microsoft teams": "ms-teams:",
    "outlook": "ms-outlook:",
    "mail": "ms-mail:",
    "calculator": "calculator:",
    "notepad": "notepad:",
}

# Common per-user / per-machine install locations (in addition to PATH).
_APP_INSTALL_ROOTS = [
    os.path.expandvars(r"%LOCALAPPDATA%\Programs"),
    os.path.expandvars(r"%LOCALAPPDATA%"),
    os.path.expandvars(r"%PROGRAMFILES%"),
    os.path.expandvars(r"%PROGRAMFILES(X86)%"),
]


def _find_installed_executable(target: str) -> str | None:
    """Look for an .exe on PATH or in common install folders."""
    if not target or target.endswith(":"):
        return None
    exe = target if target.lower().endswith(".exe") else f"{target}.exe"
    found = shutil.which(exe)
    if found:
        return found
    if sys.platform != "win32":
        return None
    name = os.path.basename(exe)
    for root in _APP_INSTALL_ROOTS:
        if not root or not os.path.isdir(root):
            continue
        try:
            for dirpath, dirnames, filenames in os.walk(root):
                # Keep the walk shallow: only look a couple of levels deep.
                depth = dirpath[len(root):].count(os.sep)
                if depth >= 3:
                    dirnames[:] = []
                for filename in filenames:
                    if filename.lower() == name.lower():
                        return os.path.join(dirpath, filename)
        except OSError:
            continue
    return None


def open_application(name: str) -> str:
    """Launch a local app on the PC (Windows: several strategies + protocol fallback)."""
    raw = (name or "").strip()
    if not raw:
        return "No application name was provided."
    key = raw.lower().removesuffix(".exe")
    target = APP_ALIASES.get(key, raw)

    errors: list[str] = []

    # 1. Direct launch (shell resolves PATH entries, URIs, and registered apps).
    try:
        if sys.platform == "win32":
            os.startfile(target)
        else:
            subprocess.Popen([target])
        return f"Opened {raw}."
    except OSError as exc:
        errors.append(str(exc))

    # 2. Search PATH / common install folders for the executable.
    exe_path = _find_installed_executable(target)
    if exe_path:
        try:
            subprocess.Popen([exe_path])
            return f"Opened {raw}."
        except OSError as exc:
            errors.append(str(exc))

    if sys.platform == "win32":
        # 3. Shell `start` (handles Start-menu shortcuts and some aliases).
        try:
            result = subprocess.run(
                ["cmd", "/c", "start", "", target],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return f"Opened {raw}."
            errors.append((result.stderr or result.stdout or "").strip())
        except Exception as exc:
            errors.append(str(exc))

        # 4. App protocol URI (Store/MSIX apps like WhatsApp register a protocol handler).
        uri = APP_URI_FALLBACK.get(key)
        if uri:
            try:
                os.startfile(uri)
                return f"Opened {raw}."
            except OSError as exc:
                errors.append(str(exc))

        # 5. Store/MSIX app via its AppsFolder shell ID.
        try:
            result = subprocess.run(
                ["cmd", "/c", "start", "", f"shell:AppsFolder\\{raw}"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return f"Opened {raw}."
            errors.append((result.stderr or result.stdout or "").strip())
        except Exception as exc:
            errors.append(str(exc))
    else:
        return f"Could not open {raw}: not found."

    detail = "; ".join(e for e in errors if e)
    return (
        f"Could not open {raw}. Make sure it is installed, or try the full path to the "
        f"program. Details: {detail[:300]}"
    )


def open_url(url: str) -> str:
    """Open a URL in the default browser, or Google-search a phrase."""
    raw = (url or "").strip()
    if not raw:
        return "No URL or search query was provided."

    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        target = raw
    elif " " not in raw and (
        re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", raw) or raw.lower().startswith("localhost")
    ):
        target = "https://" + raw
    else:
        target = "https://www.google.com/search?q=" + urllib.parse.quote_plus(raw)

    webbrowser.open(target)
    if "google.com/search" in target:
        return f"Searched the web for '{raw}' in the browser."
    return f"Opened {target} in the browser."


def get_datetime() -> str:
    """Current local date and time."""
    now = datetime.now()
    return f"{now:%A}, {now:%B} {now.day}, {now:%Y} at {now:%I:%M %p}"


def get_system_info() -> str:
    """OS, CPU, memory, disk and battery summary."""
    parts = [
        f"OS: {platform.system()} {platform.release()}",
        f"Computer name: {platform.node()}",
    ]
    if psutil is not None:
        try:
            parts.append(f"CPU usage: {psutil.cpu_percent(interval=0.2):.0f}% ({os.cpu_count()} logical cores)")
            mem = psutil.virtual_memory()
            parts.append(
                f"RAM: {mem.used / 1e9:.1f} GB used of {mem.total / 1e9:.1f} GB ({mem.percent:.0f}%)"
            )
            battery = psutil.sensors_battery()
            if battery is not None:
                state = "charging" if battery.power_plugged else "on battery"
                parts.append(f"Battery: {battery.percent:.0f}% ({state})")
        except Exception:
            pass
    try:
        disk = shutil.disk_usage(os.path.abspath(os.sep))
        parts.append(f"System drive: {disk.free / 1e9:.1f} GB free of {disk.total / 1e9:.1f} GB")
    except OSError:
        pass
    return "\n".join(parts)


def remember_user_fact(fact: str) -> str:
    """Persist a stable user-approved fact or preference."""
    return remember_fact(ROOT / "data" / "personal.json", fact)


def save_reminder(text: str, when: str) -> str:
    """Persist a reminder for later."""
    return add_reminder(ROOT / "data" / "personal.json", text, when)


def show_reminders() -> str:
    """List pending reminders."""
    return list_reminders(ROOT / "data" / "personal.json")


def save_task(text: str, due: str = "") -> str:
    """Persist a task."""
    return add_task(ROOT / "data" / "personal.json", text, due)


def show_tasks() -> str:
    """List pending tasks."""
    return list_tasks(ROOT / "data" / "personal.json")


TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": (
                "Launch a local application on the user's Windows PC "
                "(e.g. notepad, calculator, paint, chrome, edge, spotify, whatsapp, "
                "telegram, discord, vs code, terminal, explorer, settings, task manager)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the application to open."}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_url",
            "description": (
                "Open a website in the default browser. If given a search phrase instead of a URL, "
                "performs a Google search for it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "A URL like youtube.com, or a search query like 'weather in London'.",
                    }
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_datetime",
            "description": "Get the current local date and time.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_system_info",
            "description": "Get basic system status: OS version, CPU usage, RAM, disk space and battery.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_user_fact",
            "description": "Remember a stable, user-approved personal fact or preference.",
            "parameters": {
                "type": "object",
                "properties": {"fact": {"type": "string", "description": "The fact to remember."}},
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_reminder",
            "description": "Save a reminder for a specific date or time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "What to remind the user about."},
                    "when": {"type": "string", "description": "The date or time for the reminder."},
                },
                "required": ["text", "when"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_reminders",
            "description": "List pending reminders.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_task",
            "description": "Save a task, optionally with a due date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "The task to save."},
                    "due": {"type": "string", "description": "Optional due date or time."},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_tasks",
            "description": "List pending tasks.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

_TOOL_FUNCTIONS = {
    "open_application": open_application,
    "open_url": open_url,
    "get_datetime": get_datetime,
    "get_system_info": get_system_info,
    "remember_user_fact": remember_user_fact,
    "save_reminder": save_reminder,
    "show_reminders": show_reminders,
    "save_task": save_task,
    "show_tasks": show_tasks,
}


def execute_tool(name: str, arguments: str | dict | None) -> str:
    """Dispatch a tool call from the model and return the result as text."""
    if isinstance(arguments, str):
        try:
            args = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            return f"Invalid arguments for {name}: not valid JSON."
    elif isinstance(arguments, dict):
        args = arguments
    else:
        args = {}

    func = _TOOL_FUNCTIONS.get(name)
    if func is None:
        return f"Unknown tool: {name}"
    try:
        return func(**args)
    except TypeError as exc:
        return f"Bad arguments for {name}: {exc}"
    except Exception as exc:
        return f"Tool {name} failed: {exc}"
