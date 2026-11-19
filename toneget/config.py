"""Settings from the environment. Credentials are never stored by ToneGet."""

from __future__ import annotations

import getpass
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PORT = 8081

# Default "data start" for a new database: nothing earlier is shown anywhere.
# The owner's machine was used before calibration until 15 Aug 2026, so those
# scores and lifts are wrong. Change it on the Markers page; None = no floor.
DEFAULT_DATA_START: str | None = "2026-08-16"

# Optional, gitignored file for local development. Read only by the sync
# (never by the web app). Real environment variables always win.
ENV_FILE = REPO_ROOT / ".env"


def load_env_file(path: Path | None = None) -> set[str]:
    """Load KEY=value lines from ``path`` (default ENV_FILE) into os.environ.

    Only sets variables that aren't already set. Supports blank lines,
    ``#`` comments, an optional ``export`` prefix and quoted values. Returns
    the names it set; values are never printed.
    """
    path = Path(path) if path is not None else ENV_FILE
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (FileNotFoundError, NotADirectoryError):
        return set()
    loaded = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value
            loaded.add(key)
    return loaded


class MissingCredentialsError(Exception):
    """Raised when Tonal credentials are not available."""


def get_credentials(interactive: bool) -> tuple[str, str]:
    """Return (email, password) from TONAL_EMAIL / TONAL_PASSWORD.

    When a value is missing and ``interactive`` is true, prompt for it the way
    the original export script did. Otherwise raise MissingCredentialsError.
    """
    email = (os.environ.get("TONAL_EMAIL") or "").strip()
    password = os.environ.get("TONAL_PASSWORD") or ""
    if email and password:
        return email, password
    if not interactive:
        raise MissingCredentialsError("TONAL_EMAIL and TONAL_PASSWORD must be set")
    if not email:
        email = input("Tonal email: ").strip()
        if not email:
            raise MissingCredentialsError("Email is required")
    if not password:
        password = getpass.getpass("Tonal password: ")
        if not password:
            raise MissingCredentialsError("Password is required")
    return email, password


def db_path() -> Path:
    value = os.environ.get("TONEGET_DB")
    return Path(value) if value else REPO_ROOT / "toneget.db"


def web_port() -> int:
    value = os.environ.get("TONEGET_PORT")
    if value is None or value.strip() == "":
        return DEFAULT_PORT
    port = int(value)  # ValueError for non-integers
    if not 1 <= port <= 65535:
        raise ValueError(f"TONEGET_PORT must be 1-65535, got {port}")
    return port
