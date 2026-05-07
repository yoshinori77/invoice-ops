from __future__ import annotations

import subprocess


def macos_notify(title: str, message: str) -> None:
    script = f'display notification "{_escape_applescript(message)}" with title "{_escape_applescript(title)}"'
    subprocess.run(["/usr/bin/osascript", "-e", script], check=False)


def _escape_applescript(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')
