"""Masking keys for a policy (INT-139, SPEC §8.4 steps 3 and 7).

A policy's ``key_ref`` and ``identity_namespace`` name its key, inside the active client's
keyring service. ``create`` refuses to replace a key, ``key`` loads one, ``rotate`` makes a
key for a new namespace and returns the policy that uses it (one version up), and
``delete`` removes a key on request. Log lines carry the client ID and the event only.
"""

from __future__ import annotations

import logging
from typing import Final

from dataloaderpp.core.masking_keys import (
    MaskKey,
    MaskKeyExistsError,
    MaskKeyMissingError,
    MaskSecretStore,
    key_from_text,
    mask_key_ref,
    new_key_text,
)
from dataloaderpp.core.privacy_policy import MaskingPolicy, PolicyInvalidError
from dataloaderpp.core.redaction import log_event

_LOGGER: Final = logging.getLogger("dataloaderpp.privacy")


class MaskKeyService:
    def __init__(self, store: MaskSecretStore, *, logger: logging.Logger | None = None) -> None:
        self._store = store
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, client_id: str) -> None:
        log_event(self._logger, logging.INFO, f"privacy.mask_key.{event}", client_id=client_id)

    def exists(self, client_id: str, policy: MaskingPolicy) -> bool:
        ref = mask_key_ref(client_id, policy.key_ref, policy.identity_namespace)
        return self._store.get(ref) is not None

    def create(self, client_id: str, policy: MaskingPolicy) -> None:
        ref = mask_key_ref(client_id, policy.key_ref, policy.identity_namespace)
        if self._store.get(ref) is not None:
            raise MaskKeyExistsError
        self._store.put(ref, new_key_text())
        self._log("created", client_id)

    def key(self, client_id: str, policy: MaskingPolicy) -> MaskKey:
        ref = mask_key_ref(client_id, policy.key_ref, policy.identity_namespace)
        text = self._store.get(ref)
        if text is None:
            raise MaskKeyMissingError
        return key_from_text(text, policy.identity_namespace)

    def rotate(self, client_id: str, policy: MaskingPolicy, namespace: str) -> MaskingPolicy:
        """A key for ``namespace`` and the policy that uses it. The old key stays."""
        if namespace == policy.identity_namespace:
            raise PolicyInvalidError("A rotated key needs a new identity namespace.")
        rotated = MaskingPolicy.model_validate(
            policy.model_dump()
            | {"identity_namespace": namespace, "policy_version": policy.policy_version + 1}
        )
        self.create(client_id, rotated)
        self._log("rotated", client_id)
        return rotated

    def delete(self, client_id: str, policy: MaskingPolicy) -> bool:
        ref = mask_key_ref(client_id, policy.key_ref, policy.identity_namespace)
        removed = self._store.delete(ref)
        if removed:
            self._log("deleted", client_id)
        return removed
