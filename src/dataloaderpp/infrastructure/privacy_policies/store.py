"""Client masking policy files (INT-144).

Layout under ``<data folder>/privacy-policies``::

    <client id>.toml

The folder is owner-only (0700, files 0600 on POSIX), like the masking state. A write goes
to a partial file first and then replaces the old one, so a crash leaves either the old
policy or the new one, never half of one.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Final

FOLDER: Final = "privacy-policies"
_CLIENT: Final = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_POSIX: Final = sys.platform != "win32"


class PolicyFolder:
    """``PolicyFiles``: one TOML file per client under the data folder."""

    def __init__(self, root: Path) -> None:
        self._root = root / FOLDER

    def path(self, client_id: str) -> Path:
        if not _CLIENT.fullmatch(client_id):
            raise ValueError("A client id names the policy file.")
        return self._root / f"{client_id}.toml"

    def _folder(self) -> None:
        if self._root.is_symlink():
            raise OSError("Policy files will not follow a link in their folder.")
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if _POSIX:
            self._root.chmod(0o700)

    def read(self, client_id: str) -> str | None:
        path = self.path(client_id)
        if self._root.is_symlink() or path.is_symlink():
            raise OSError("Policy files will not follow a link.")
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    def write(self, client_id: str, text: str) -> None:
        path = self.path(client_id)
        self._folder()
        partial = path.with_suffix(".partial")
        handle = os.open(partial, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        try:
            data = memoryview(text.encode("utf-8"))
            while data:
                data = data[os.write(handle, data) :]
            os.fsync(handle)
        finally:
            os.close(handle)
        if _POSIX:
            partial.chmod(0o600)
        partial.replace(path)
