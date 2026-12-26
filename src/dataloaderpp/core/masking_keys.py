"""Masking keys and namespaces (INT-139, SPEC §8.4 steps 3 and 7).

Each masking key is 32 random bytes kept in the OS keyring, under a service of its own
(``dataloaderpp-mask/<client>``), apart from the sign-in tokens (``dataloaderpp/<client>``).
The account names the policy's key reference and the identity namespace, so one client's
projects and namespaces never share a key, and another client's keys are out of reach.

A key is never overwritten: replacing it would silently change every token made with it.
Rotation creates a key for a new namespace; the old one stays until it is deleted. Tokens
are HMAC-SHA256 over length-prefixed parts (namespace, token domain, strategy version,
value), so two different inputs can't encode to the same bytes. A bare hash of an
identifier is never used.

The key never appears in a repr, a log line or an error message.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
from typing import Annotated, ClassVar, Final, Protocol

from pydantic import Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import _Contract

MASK_SERVICE_PREFIX: Final = "dataloaderpp-mask/"
KEY_BYTES: Final = 32
_CLIENT: Final = re.compile(r"client_[0-9a-f]{32}")
_KEY_REF: Final = r"[a-z0-9][a-z0-9_.-]{0,39}/[a-z0-9][a-z0-9_.-]{0,59}"
_NAMESPACE: Final = r"[a-z0-9][a-z0-9_.-]{0,79}"


class MaskKeyMissingError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_key_missing"

    def __init__(self) -> None:
        super().__init__(
            "There is no masking key for this policy's key reference and namespace on this "
            "computer. Create one, or use the computer that holds it."
        )


class MaskKeyExistsError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_key_exists"

    def __init__(self) -> None:
        super().__init__(
            "A masking key already exists for this key reference and namespace. Keys are "
            "never replaced; rotate to a new namespace instead."
        )


class MaskKeyDamagedError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_key_damaged"

    def __init__(self) -> None:
        super().__init__(
            "The masking key in the keychain can't be read. It may have been edited by hand."
        )


class MaskKeyRef(_Contract):
    """Where one masking key lives in the OS keyring. Holds no secret."""

    service: Annotated[str, Field(pattern=r"^dataloaderpp-mask/client_[0-9a-f]{32}$")]
    account: Annotated[str, Field(pattern=rf"^{_KEY_REF}#{_NAMESPACE}$")]

    @property
    def client_id(self) -> str:
        return self.service.removeprefix(MASK_SERVICE_PREFIX)

    @property
    def namespace(self) -> str:
        return self.account.rsplit("#", 1)[1]


def mask_key_ref(client_id: str, key_ref: str, namespace: str) -> MaskKeyRef:
    if not _CLIENT.fullmatch(client_id):
        msg = "A masking key reference needs a client ID."
        raise ValueError(msg)
    return MaskKeyRef(service=f"{MASK_SERVICE_PREFIX}{client_id}", account=f"{key_ref}#{namespace}")


class MaskSecretStore(Protocol):
    """The OS keyring for masking keys. Raises ``SecureStoreUnavailableError`` with no
    secure backend."""

    def put(self, ref: MaskKeyRef, value: str) -> None: ...
    def get(self, ref: MaskKeyRef) -> str | None: ...
    def delete(self, ref: MaskKeyRef) -> bool: ...


def _part(text: str) -> bytes:
    data = text.encode("utf-8")
    return len(data).to_bytes(4, "big") + data


class MaskKey:
    """One namespace's key. ``digest`` is the only way to use it."""

    __slots__ = ("_key", "namespace")

    def __init__(self, key: bytes, namespace: str) -> None:
        if len(key) != KEY_BYTES:
            raise MaskKeyDamagedError
        self._key = key
        self.namespace = namespace

    def __repr__(self) -> str:
        return f"MaskKey(namespace={self.namespace!r}, key=<hidden>)"

    def __reduce__(self) -> str | tuple[object, ...]:
        msg = "A masking key can't be pickled."
        raise TypeError(msg)

    def digest(self, domain: str, strategy_version: str, value: str) -> bytes:
        """HMAC-SHA256 over the namespace, token domain, strategy version and value."""
        message = b"dlpp-mask/1" + b"".join(
            _part(p) for p in (self.namespace, domain, strategy_version, value)
        )
        return hmac.new(self._key, message, hashlib.sha256).digest()


def new_key_text() -> str:
    """A fresh key as keyring text (URL-safe base64 of 32 random bytes)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(KEY_BYTES)).decode("ascii")


def key_from_text(text: str, namespace: str) -> MaskKey:
    try:
        raw = base64.urlsafe_b64decode(text.encode("ascii"))
    except binascii.Error, UnicodeEncodeError, ValueError:
        raise MaskKeyDamagedError from None
    return MaskKey(raw, namespace)
