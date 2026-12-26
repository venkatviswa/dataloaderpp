"""``KeyringWorkspaceKeys``: one data key per strict workspace, in the OS keyring (INT-147,
ENC-05, DEC-04).

The key is 32 random bytes, kept as base64 under the service ``dataloaderpp-data/<workspace
ID>``. It is made once, when the workspace is first sealed, and never written anywhere else:
no file, no log, no backup. If it is lost, the workspace's sealed files can't be opened, and
``key`` says so with ``WorkspaceKeyMissingError``.
"""

from __future__ import annotations

import base64
import binascii
import secrets
from typing import Final, Protocol

from dataloaderpp.core.workspace import DataKeyRef, WorkspaceKeyMissingError, data_key_ref

_KEY_BYTES: Final = 32


class _DataKeyStore(Protocol):
    def put(self, ref: DataKeyRef, value: str) -> None: ...
    def get(self, ref: DataKeyRef) -> str | None: ...


class KeyringWorkspaceKeys:
    """The ``WorkspaceKeys`` port over a keyring store (``OsKeyringStore`` in the app)."""

    def __init__(self, store: _DataKeyStore) -> None:
        self._store = store

    def create(self, workspace_id: str) -> None:
        """Make the workspace's key if it has none; an existing key is kept."""
        ref = data_key_ref(workspace_id)
        if self._store.get(ref) is None:
            text = base64.b64encode(secrets.token_bytes(_KEY_BYTES)).decode("ascii")
            self._store.put(ref, text)

    def key(self, workspace_id: str) -> bytes:
        text = self._store.get(data_key_ref(workspace_id))
        if text is None:
            raise WorkspaceKeyMissingError
        try:
            key = base64.b64decode(text.encode("ascii"), validate=True)
        except binascii.Error, UnicodeEncodeError:
            raise WorkspaceKeyMissingError from None
        if len(key) != _KEY_BYTES:
            raise WorkspaceKeyMissingError
        return key


__all__ = ["KeyringWorkspaceKeys"]
