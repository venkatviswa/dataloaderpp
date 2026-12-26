"""``OsKeyringStore``: the only code that touches the OS keyring (INT-020, CON-03).

It uses the keyring the ``keyring`` package picks for this computer: the macOS Keychain,
the Windows Credential Manager, or the Secret Service on Linux. A backend that is not a
secure system store is refused: the fail and null backends, a chain with nothing in it,
and the plain or encrypted file stores of ``keyrings.alt``. There is never a fallback to
a file. Errors from the keyring become one ``SecureStoreUnavailableError`` without their
text, because that text can name the service or echo what was being saved.
"""

from __future__ import annotations

from typing import Final

import keyring
import keyring.backend
import keyring.backends.chainer
import keyring.backends.fail
import keyring.backends.null
import keyring.errors

from dataloaderpp.core.connections import KeyringRef, SecureStoreUnavailableError
from dataloaderpp.core.masking_keys import MaskKeyRef
from dataloaderpp.core.workspace import DataKeyRef

_REFUSED_MODULES: Final = ("keyrings.alt",)


def _secure(backend: keyring.backend.KeyringBackend) -> bool:
    if isinstance(backend, keyring.backends.fail.Keyring | keyring.backends.null.Keyring):
        return False
    if isinstance(backend, keyring.backends.chainer.ChainerBackend):
        return bool(backend.backends) and all(_secure(b) for b in backend.backends)
    return not type(backend).__module__.startswith(_REFUSED_MODULES)


class OsKeyringStore:
    """The ``SecretStore`` and ``MaskSecretStore`` ports over the OS keyring, and the
    strict workspaces' data keys (INT-147)."""

    def __init__(self, backend: keyring.backend.KeyringBackend | None = None) -> None:
        self._backend = backend

    def _keyring(self) -> keyring.backend.KeyringBackend:
        backend = self._backend if self._backend is not None else keyring.get_keyring()
        if not _secure(backend):
            raise SecureStoreUnavailableError
        return backend

    def available(self) -> bool:
        try:
            self._keyring()
        except SecureStoreUnavailableError:
            return False
        return True

    def put(self, ref: KeyringRef | MaskKeyRef | DataKeyRef, value: str) -> None:
        backend = self._keyring()
        try:
            backend.set_password(ref.service, ref.account, value)
        except keyring.errors.KeyringError:
            raise SecureStoreUnavailableError from None

    def get(self, ref: KeyringRef | MaskKeyRef | DataKeyRef) -> str | None:
        backend = self._keyring()
        try:
            return backend.get_password(ref.service, ref.account)
        except keyring.errors.KeyringError:
            raise SecureStoreUnavailableError from None

    def delete(self, ref: KeyringRef | MaskKeyRef | DataKeyRef) -> bool:
        backend = self._keyring()
        try:
            backend.delete_password(ref.service, ref.account)
        except keyring.errors.PasswordDeleteError:
            return False
        except keyring.errors.KeyringError:
            raise SecureStoreUnavailableError from None
        return True


__all__ = ["OsKeyringStore"]
