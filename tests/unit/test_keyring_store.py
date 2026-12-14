"""INT-020: OsKeyringStore refuses insecure backends and never falls back (CON-03)."""

from typing import Any

import keyring.backend
import keyring.backends.chainer
import keyring.backends.fail
import keyring.backends.null
import keyring.errors
import pytest

from dataloaderpp.core.connections import SecureStoreUnavailableError, keyring_ref
from dataloaderpp.infrastructure.secrets import OsKeyringStore

REF = keyring_ref(f"client_{1:032x}", f"profile_{2:032x}")
TOKEN = "5Aep861synthetic.refresh.token.value.0123456789abcdef"  # nosecret: synthetic


class SecureFake(keyring.backend.KeyringBackend):
    priority = 5  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.items:
            raise keyring.errors.PasswordDeleteError("missing")
        del self.items[(service, username)]


class Broken(SecureFake):
    def set_password(self, service: str, username: str, password: str) -> None:
        raise keyring.errors.KeyringLocked(f"locked while saving {password}")

    def get_password(self, service: str, username: str) -> str | None:
        raise keyring.errors.KeyringError(f"cannot read {service}")


class PlaintextLike(SecureFake):
    pass


PlaintextLike.__module__ = "keyrings.alt.file"


def test_secure_backend_stores_reads_and_deletes() -> None:
    backend = SecureFake()
    store = OsKeyringStore(backend)
    assert store.get(REF) is None
    store.put(REF, TOKEN)
    assert backend.items == {(REF.service, REF.account): TOKEN}
    assert store.get(REF) == TOKEN
    assert store.delete(REF) is True
    assert store.delete(REF) is False
    assert backend.items == {}


@pytest.mark.parametrize(
    "backend",
    [
        keyring.backends.fail.Keyring(),
        keyring.backends.null.Keyring(),
        keyring.backends.chainer.ChainerBackend(),
        PlaintextLike(),
    ],
    ids=["fail", "null", "empty-chainer", "keyrings-alt"],
)
def test_insecure_backends_are_refused(backend: Any) -> None:
    store = OsKeyringStore(backend)
    with pytest.raises(SecureStoreUnavailableError):
        store.put(REF, TOKEN)
    with pytest.raises(SecureStoreUnavailableError):
        store.get(REF)
    with pytest.raises(SecureStoreUnavailableError):
        store.delete(REF)
    assert not store.available()


def test_keyring_errors_become_one_error_without_their_text() -> None:
    store = OsKeyringStore(Broken())
    with pytest.raises(SecureStoreUnavailableError) as saving:
        store.put(REF, TOKEN)
    assert TOKEN not in str(saving.value)
    assert saving.value.__cause__ is None
    with pytest.raises(SecureStoreUnavailableError) as reading:
        store.get(REF)
    assert REF.service not in str(reading.value)


def test_default_backend_comes_from_keyring(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = SecureFake()
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    store = OsKeyringStore()
    store.put(REF, TOKEN)
    assert backend.items
    assert store.available()


def test_this_machines_fail_backend_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keyring, "get_keyring", keyring.backends.fail.Keyring)
    with pytest.raises(SecureStoreUnavailableError) as caught:
        OsKeyringStore().put(REF, TOKEN)
    assert "never" in str(caught.value).lower()
