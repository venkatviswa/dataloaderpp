"""Masking keys and namespaces (INT-139, SPEC §8.4 steps 3 and 7). A memory keyring only;
the OS keyring is never touched."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import logging
import pickle

import pytest
from pydantic import ValidationError

from dataloaderpp.application.privacy import MaskKeyService, parse_policy
from dataloaderpp.core.connections import keyring_ref
from dataloaderpp.core.masking_keys import (
    KEY_BYTES,
    MaskKey,
    MaskKeyDamagedError,
    MaskKeyExistsError,
    MaskKeyMissingError,
    MaskKeyRef,
    key_from_text,
    mask_key_ref,
    new_key_text,
)
from dataloaderpp.core.privacy_policy import PolicyInvalidError
from dataloaderpp.core.redaction import Redactor, configure_logging

CLIENT = "client_" + "a" * 32
OTHER = "client_" + "b" * 32
POLICY = parse_policy(
    """
policy_id = "crm-sandbox"
policy_version = 1
identity_namespace = "acme-q4-qa-v1"
key_ref = "workspace-keyring/qa-mask-v1"
"""
)


class MemoryKeyring:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}

    def put(self, ref: MaskKeyRef, value: str) -> None:
        self.items[(ref.service, ref.account)] = value

    def get(self, ref: MaskKeyRef) -> str | None:
        return self.items.get((ref.service, ref.account))

    def delete(self, ref: MaskKeyRef) -> bool:
        return self.items.pop((ref.service, ref.account), None) is not None


def test_a_key_lives_apart_from_sign_in_tokens() -> None:
    ref = mask_key_ref(CLIENT, POLICY.key_ref, POLICY.identity_namespace)
    sign_in = keyring_ref(CLIENT, "profile_" + "c" * 32)
    assert ref.service == f"dataloaderpp-mask/{CLIENT}"
    assert ref.service != sign_in.service
    assert ref.account == "workspace-keyring/qa-mask-v1#acme-q4-qa-v1"
    assert ref.client_id == CLIENT
    assert ref.namespace == "acme-q4-qa-v1"


@pytest.mark.parametrize(
    ("client", "key_ref", "namespace"),
    [
        ("client_x", "a/b", "n"),
        (CLIENT, "nope", "n"),
        (CLIENT, "a/b", "Bad Space"),
        (CLIENT, "a/b#c", "n"),
    ],
)
def test_a_reference_must_be_well_formed(client: str, key_ref: str, namespace: str) -> None:
    with pytest.raises((ValueError, ValidationError)):
        mask_key_ref(client, key_ref, namespace)


def test_a_new_key_is_32_random_bytes() -> None:
    one, two = new_key_text(), new_key_text()
    assert one != two
    assert len(base64.urlsafe_b64decode(one)) == KEY_BYTES


def test_the_digest_is_hmac_over_length_prefixed_parts() -> None:
    raw = bytes(range(32))
    key = MaskKey(raw, "ns")
    expected = hmac.new(
        raw,
        b"dlpp-mask/1"
        + b"".join(len(p).to_bytes(4, "big") + p for p in (b"ns", b"member", b"v1", b"LM-1")),
        hashlib.sha256,
    ).digest()
    assert key.digest("member", "v1", "LM-1") == expected


def test_parts_can_not_run_into_each_other() -> None:
    key = MaskKey(bytes(32), "ns")
    assert key.digest("ab", "v1", "c") != key.digest("a", "v1", "bc")
    assert key.digest("member", "v1", "1") != key.digest("member", "v2", "1")
    assert key.digest("member", "v1", "1") != MaskKey(bytes(32), "other").digest(
        "member", "v1", "1"
    )


def test_a_key_never_shows_or_pickles() -> None:
    key = MaskKey(bytes(range(32)), "ns")
    assert "hidden" in repr(key)
    assert bytes(range(32)).hex() not in repr(key)
    with pytest.raises(TypeError):
        pickle.dumps(key)


@pytest.mark.parametrize("text", ["not base64!!", base64.urlsafe_b64encode(b"short").decode(), "é"])
def test_a_damaged_key_is_refused(text: str) -> None:
    with pytest.raises(MaskKeyDamagedError):
        key_from_text(text, "ns")


def test_create_then_load_gives_the_same_tokens() -> None:
    store = MemoryKeyring()
    service = MaskKeyService(store)
    assert not service.exists(CLIENT, POLICY)
    service.create(CLIENT, POLICY)
    assert service.exists(CLIENT, POLICY)
    first = service.key(CLIENT, POLICY).digest("member", "v1", "LM-1")
    assert service.key(CLIENT, POLICY).digest("member", "v1", "LM-1") == first


def test_a_key_is_never_replaced() -> None:
    store = MemoryKeyring()
    service = MaskKeyService(store)
    service.create(CLIENT, POLICY)
    before = dict(store.items)
    with pytest.raises(MaskKeyExistsError):
        service.create(CLIENT, POLICY)
    assert store.items == before


def test_another_client_never_reaches_the_key() -> None:
    service = MaskKeyService(MemoryKeyring())
    service.create(CLIENT, POLICY)
    with pytest.raises(MaskKeyMissingError):
        service.key(OTHER, POLICY)


def test_rotation_makes_a_new_namespace_and_keeps_the_old_key() -> None:
    store = MemoryKeyring()
    service = MaskKeyService(store)
    service.create(CLIENT, POLICY)
    old = service.key(CLIENT, POLICY).digest("member", "v1", "LM-1")
    rotated = service.rotate(CLIENT, POLICY, "acme-q4-qa-v2")
    assert rotated.identity_namespace == "acme-q4-qa-v2"
    assert rotated.policy_version == 2
    assert service.key(CLIENT, rotated).digest("member", "v1", "LM-1") != old
    assert service.key(CLIENT, POLICY).digest("member", "v1", "LM-1") == old
    with pytest.raises(PolicyInvalidError):
        service.rotate(CLIENT, POLICY, POLICY.identity_namespace)


def test_delete_removes_only_that_key() -> None:
    store = MemoryKeyring()
    service = MaskKeyService(store)
    service.create(CLIENT, POLICY)
    rotated = service.rotate(CLIENT, POLICY, "acme-q4-qa-v2")
    assert service.delete(CLIENT, POLICY)
    assert not service.delete(CLIENT, POLICY)
    assert service.exists(CLIENT, rotated)


def test_log_lines_never_hold_the_key_or_its_names() -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.privacy.keys")
    configure_logging(stream, Redactor(), logger=logger)
    store = MemoryKeyring()
    service = MaskKeyService(store, logger=logger)
    service.create(CLIENT, POLICY)
    service.rotate(CLIENT, POLICY, "acme-q4-qa-v2")
    text = stream.getvalue()
    for secret in store.items.values():
        assert secret not in text
    for name in ("workspace-keyring", "qa-mask-v1", "acme-q4"):
        assert name not in text
    assert "privacy.mask_key.created" in text
