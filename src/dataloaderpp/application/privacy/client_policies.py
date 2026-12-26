"""One masking policy per client, kept in the data folder (INT-144, SPEC §8.5).

The privacy screens edit the active client's rules file; every workspace of that client
uses it. A client starts from one of the starter policies (INT-146), which stays a draft
until someone reviews it. Each saved change that alters the rules raises
``policy_version`` by one, so a coverage report or a gate approval made under the old
version no longer matches. The file is TOML, the same format ``dlpp privacy`` reads, and
holds field names, classifications and strategies, never a record value.
"""

from __future__ import annotations

import logging
from typing import Final, Protocol

from dataloaderpp.application.privacy.policies import parse_policy, policy_text
from dataloaderpp.application.privacy.starters import find_starter, starter_text
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.privacy_policy import (
    FieldRule,
    FreeTextDefault,
    MaskingPolicy,
    ObjectRules,
    PolicyMode,
    UnknownFieldAction,
)
from dataloaderpp.core.redaction import log_event

_LOGGER: Final = logging.getLogger("dataloaderpp.privacy")


class ClientPolicyMissingError(DataLoaderError):
    code = "privacy_client_policy_missing"

    def __init__(self) -> None:
        super().__init__("This client has no masking policy yet. Start one from a starter policy.")


class ClientPolicyExistsError(DataLoaderError):
    code = "privacy_client_policy_exists"

    def __init__(self) -> None:
        super().__init__("This client already has a masking policy; nothing was replaced.")


class PolicyFiles(Protocol):
    """Where each client's rules file is kept: owner-only, outside every workspace."""

    def read(self, client_id: str) -> str | None: ...
    def write(self, client_id: str, text: str) -> None: ...


def _same_rules(left: MaskingPolicy, right: MaskingPolicy) -> bool:
    keep = {"policy_version"}
    return left.model_dump(mode="json", exclude=keep) == right.model_dump(mode="json", exclude=keep)


class ClientPolicyService:
    def __init__(self, files: PolicyFiles, *, logger: logging.Logger | None = None) -> None:
        self._files = files
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, client_id: str, policy: MaskingPolicy) -> None:
        log_event(
            self._logger,
            logging.INFO,
            f"privacy.client_policy.{event}",
            client_id=client_id,
            policy_version=policy.policy_version,
        )

    def text(self, client_id: str) -> str | None:
        """The rules file as kept, notes included, or None when there is none yet."""
        return self._files.read(client_id)

    def policy(self, client_id: str) -> MaskingPolicy | None:
        text = self._files.read(client_id)
        return None if text is None else parse_policy(text)

    def require(self, client_id: str) -> MaskingPolicy:
        found = self.policy(client_id)
        if found is None:
            raise ClientPolicyMissingError
        return found

    def start(self, client_id: str, starter: str) -> MaskingPolicy:
        """Copy a starter, notes and all, as this client's policy. It stays a draft."""
        if self._files.read(client_id) is not None:
            raise ClientPolicyExistsError
        text = starter_text(find_starter(starter).name)
        policy = parse_policy(text)
        self._files.write(client_id, text)
        self._log("started", client_id, policy)
        return policy

    def save(self, client_id: str, policy: MaskingPolicy) -> MaskingPolicy:
        """Keep ``policy``. A change to the rules gets the next version number; saving the
        same rules again changes nothing."""
        current = self.policy(client_id)
        if current is not None and _same_rules(current, policy):
            return current
        version = 1 if current is None else current.policy_version + 1
        kept = MaskingPolicy.model_validate(
            policy.model_dump() | {"policy_version": max(version, policy.policy_version)}
        )
        self._files.write(client_id, policy_text(kept))
        self._log("saved", client_id, kept)
        return kept

    def set_rule(
        self, client_id: str, object_name: str, field: str, rule: FieldRule
    ) -> MaskingPolicy:
        """Set one field's classification and strategy, keeping the name's case as the
        policy already has it."""
        policy = self.require(client_id)
        objects = dict(policy.objects)
        key = next((k for k in objects if k.lower() == object_name.lower()), object_name)
        rules = objects.get(key, ObjectRules())
        found = rules.rule_for(field)
        fields = dict(rules.fields)
        fields[found[0] if found else field] = rule
        objects[key] = ObjectRules(identity_key=rules.identity_key, fields=fields)
        return self.save(
            client_id, MaskingPolicy.model_validate(policy.model_dump() | {"objects": objects})
        )

    def set_settings(
        self,
        client_id: str,
        *,
        mode: PolicyMode | None = None,
        unknown_field_action: UnknownFieldAction | None = None,
        free_text_default: FreeTextDefault | None = None,
    ) -> MaskingPolicy:
        policy = self.require(client_id)
        changes: dict[str, object] = {}
        if mode is not None:
            changes["mode"] = mode
        if unknown_field_action is not None:
            changes["unknown_field_action"] = unknown_field_action
        if free_text_default is not None:
            changes["free_text_default"] = free_text_default
        return self.save(client_id, MaskingPolicy.model_validate(policy.model_dump() | changes))

    def replace(self, client_id: str, text: str) -> MaskingPolicy:
        """Take a whole rules file, such as one edited outside the app. It is checked
        first; a bad file changes nothing."""
        incoming = parse_policy(text)
        return self.save(client_id, incoming)
