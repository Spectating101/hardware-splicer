"""Load the repo's .env.local and the owner's private keys file into os.environ (never log values)."""

from __future__ import annotations

import os
import pwd
from pathlib import Path

from .runtime import ROOT


def user_home() -> Path:
    """The account's real home folder, even when HOME points elsewhere (agent sessions set their own)."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def keys_file() -> Path:
    """Private model keys, kept out of every checkout: HARDWARE_SPLICER_KEYS_FILE or ~/.config/hardware-splicer/keys.env."""
    given = os.environ.get("HARDWARE_SPLICER_KEYS_FILE")
    return Path(given).expanduser() if given else user_home() / ".config/hardware-splicer/keys.env"


def load_env_local() -> bool:
    """Merge the private keys file, then repo-root .env.local; existing process env wins."""
    loaded = _merge(keys_file())
    return _merge(ROOT / ".env.local") or loaded


def _merge(path: Path) -> bool:
    try:
        if not path.is_file():
            return False
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            key = key.strip()
            value = value.strip().strip("'\"")
            if key and key not in os.environ and value:
                os.environ[key] = value
    except OSError:
        return False
    return True
