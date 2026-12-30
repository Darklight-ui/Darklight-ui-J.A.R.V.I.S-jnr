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
}


def open_application(name: str) -> str:
    """Launch a local app on the PC."""
    raw = (name or "").strip()
    if not raw:
        return "No application name was provided."
    key = raw.lower().removesuffix(".exe")
    target = APP_ALIASES.get(key, raw)

    try:
        if sys.platform == "win32":
            os.startfile(target)  # ShellExecute: resolves PATH entries and URIs
        else:
            subprocess.Popen([target])
        return f"Opened {raw}."
    except OSError:
        # Fallback: let the shell try to resolve the name (covers e.g. 'code', Start-menu apps)
        try:
            if sys.platform == "win32":
                subprocess.Popen(f'start "" "{target}"', shell=True)
            else:
                return f"Could not open {raw}: not found."
            return f"Opened {raw}."
        except Exception as exc:
            return f"Could not open {raw}: {exc}"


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


TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": (
                "Launch a local application on the user's Windows PC "
                "(e.g. notepad, calculator, paint, chrome, edge, spotify, vs code, "
                "terminal, explorer, settings, task manager)."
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
]

_TOOL_FUNCTIONS = {
    "open_application": open_application,
    "open_url": open_url,
    "get_datetime": get_datetime,
    "get_system_info": get_system_info,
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
