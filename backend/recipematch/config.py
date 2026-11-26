"""Settings for RecipeMatch.

Values come from environment variables first, then from the `.env` file in the repository
root, then from the defaults below.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE_URL = "postgresql://recipematch:change-me@127.0.0.1:5432/recipematch"


@dataclass(frozen=True)
class Settings:
    database_url: str
    data_dir: Path

    @property
    def raw_dir(self) -> Path:
        """Folder with the downloaded Kaggle files."""
        return self.data_dir / "raw"

    @property
    def lexicon_dir(self) -> Path:
        """Folder with the hand-checked word lists (committed to the repository)."""
        return self.data_dir / "lexicon"


def read_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines from a .env file, ignoring blank lines and comments."""
    values: dict[str, str] = {}
    if path.is_file():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def load_settings(env_file: Path | None = None) -> Settings:
    """Build the settings; environment variables take precedence over the .env file."""
    file_values = read_env_file(env_file if env_file is not None else REPO_ROOT / ".env")
    database_url = (
        os.environ.get("DATABASE_URL") or file_values.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    )
    return Settings(database_url=database_url, data_dir=REPO_ROOT / "data")
