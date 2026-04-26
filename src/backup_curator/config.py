from __future__ import annotations

import json
from pathlib import Path

from .models import ProjectConfig


def load_project_config(path: str | Path) -> ProjectConfig:
    config_path = Path(path).expanduser().resolve()
    with config_path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return ProjectConfig.from_dict(payload, base_dir=str(config_path.parent))


def save_project_config(path: str | Path, config: ProjectConfig) -> Path:
    config_path = Path(path).expanduser().resolve()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with config_path.open("w", encoding="utf-8") as handle:
        json.dump(config.to_dict(), handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return config_path
