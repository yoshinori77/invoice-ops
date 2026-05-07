from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class AppConfig:
    path: Path
    raw: dict[str, Any]

    @property
    def defaults(self) -> dict[str, Any]:
        return self.raw.get("defaults", {})

    def project(self, key: str) -> dict[str, Any]:
        projects = self.raw.get("projects", {})
        if key not in projects:
            raise KeyError(f"project not found in config: {key}")
        return projects[key]

    def slack_workspace(self, key: str) -> dict[str, Any]:
        workspaces = self.raw.get("slack_workspaces", {})
        if key not in workspaces:
            raise KeyError(f"slack workspace not found in config: {key}")
        return workspaces[key]


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    with config_path.open(encoding="utf-8") as f:
        raw = json.load(f)
    return AppConfig(path=config_path, raw=raw)
