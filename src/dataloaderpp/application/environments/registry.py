"""The registry service (INT-006): the rules over the ``RegistryRepository`` port.

The store keeps rows and enforces uniqueness; this service adds what a row cannot know:
an archived parent takes no new children, an archived entry is not renamed, production
defaults to read-only, archive never cascades, and recents follow the remember setting.
Log events carry IDs, kinds and counts only, never a name or a path (§5.4, SEC-03).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import (
    AccessPolicy,
    Client,
    Environment,
    ExpectedType,
    OrgFamily,
    RecentEntry,
    RecentKind,
    RegistryArchivedError,
    RegistryRepository,
    RegistryStatus,
    TreeState,
    name_key,
    new_client_id,
    new_environment_id,
    new_family_id,
    new_recent_id,
)

RECENTS_KEEP: Final = 20

_LOGGER = logging.getLogger("dataloaderpp.registry")


def _utc_now() -> datetime:
    return datetime.now(UTC)


class RegistryService:
    """Create, rename, archive and list registry entries, and keep recents."""

    def __init__(
        self,
        repository: RegistryRepository,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._repo = repository
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, **fields: object) -> None:
        log_event(self._logger, logging.INFO, f"registry.{event}", **fields)

    # Clients

    def create_client(self, display_name: str) -> Client:
        client = parse_contract(
            Client, {"id": new_client_id(), "display_name": display_name, "created_at": self._now()}
        )
        self._repo.add_client(client)
        self._log("client_created", client_id=client.id)
        return client

    def get_client(self, client_id: str) -> Client:
        return self._repo.get_client(client_id)

    def _active_client(self, client_id: str) -> Client:
        client = self._repo.get_client(client_id)
        if not client.active:
            raise RegistryArchivedError("client")
        return client

    def rename_client(self, client_id: str, display_name: str) -> Client:
        client = self._active_client(client_id)
        renamed = parse_contract(Client, client.model_dump() | {"display_name": display_name})
        self._repo.update_client(renamed)
        self._log("client_renamed", client_id=client.id)
        return renamed

    def set_client_strict_privacy(self, client_id: str, *, on: bool) -> Client:
        """Turn the client's strict privacy mode on or off (REL-03, INT-143); every one of
        its workspaces is strict while it is on."""
        client = self._active_client(client_id)
        changed = parse_contract(Client, client.model_dump() | {"strict_privacy": on})
        self._repo.update_client(changed)
        self._log("client_strict_privacy_set", client_id=client.id, on=on)
        return changed

    def archive_client(self, client_id: str) -> Client:
        client = self._active_client(client_id)
        archived = parse_contract(
            Client,
            client.model_dump() | {"status": RegistryStatus.ARCHIVED, "archived_at": self._now()},
        )
        self._repo.update_client(archived)
        self._log("client_archived", client_id=client.id)
        return archived

    def list_clients(self, *, include_archived: bool = False) -> list[Client]:
        return self._repo.list_clients(include_archived=include_archived)

    def search_clients(self, text: str, *, include_archived: bool = False) -> list[Client]:
        """Clients whose name holds ``text``, compared the way names are (casefold)."""
        wanted = name_key(text) if text.strip() else ""
        return [
            client
            for client in self.list_clients(include_archived=include_archived)
            if wanted in name_key(client.display_name)
        ]

    # Org families

    def create_family(self, client_id: str, display_name: str) -> OrgFamily:
        self._active_client(client_id)
        family = parse_contract(
            OrgFamily,
            {
                "id": new_family_id(),
                "client_id": client_id,
                "display_name": display_name,
                "created_at": self._now(),
            },
        )
        self._repo.add_family(family)
        self._log("family_created", family_id=family.id, client_id=client_id)
        return family

    def get_family(self, family_id: str) -> OrgFamily:
        return self._repo.get_family(family_id)

    def _active_family(self, family_id: str) -> OrgFamily:
        family = self._repo.get_family(family_id)
        if not family.active:
            raise RegistryArchivedError("org family")
        return family

    def rename_family(self, family_id: str, display_name: str) -> OrgFamily:
        family = self._active_family(family_id)
        renamed = parse_contract(OrgFamily, family.model_dump() | {"display_name": display_name})
        self._repo.update_family(renamed)
        self._log("family_renamed", family_id=family.id)
        return renamed

    def archive_family(self, family_id: str) -> OrgFamily:
        family = self._active_family(family_id)
        archived = parse_contract(
            OrgFamily,
            family.model_dump() | {"status": RegistryStatus.ARCHIVED, "archived_at": self._now()},
        )
        self._repo.update_family(archived)
        self._log("family_archived", family_id=family.id)
        return archived

    def list_families(self, client_id: str, *, include_archived: bool = False) -> list[OrgFamily]:
        self._repo.get_client(client_id)
        return self._repo.list_families(client_id, include_archived=include_archived)

    # Environments

    def create_environment(
        self,
        family_id: str,
        alias: str,
        expected_type: ExpectedType,
        *,
        access_policy: AccessPolicy | None = None,
    ) -> Environment:
        family = self._active_family(family_id)
        self._active_client(family.client_id)
        chosen = access_policy is not None
        if access_policy is None:
            # INT-148: production loads like any other verified org, with an acknowledgement
            # at approval. Read-only is still a choice anyone can make in Edit.
            access_policy = AccessPolicy.READ_WRITE
        environment = parse_contract(
            Environment,
            {
                "id": new_environment_id(),
                "org_family_id": family_id,
                "alias": alias,
                "expected_type": expected_type,
                "access_policy": access_policy,
                "access_chosen": chosen,
                "created_at": self._now(),
            },
        )
        self._repo.add_environment(environment)
        self._log(
            "environment_created",
            environment_id=environment.id,
            family_id=family_id,
            expected_type=expected_type.value,
            access_policy=access_policy.value,
        )
        return environment

    def get_environment(self, environment_id: str) -> Environment:
        return self._repo.get_environment(environment_id)

    def _active_environment(self, environment_id: str) -> Environment:
        environment = self._repo.get_environment(environment_id)
        if not environment.active:
            raise RegistryArchivedError("environment")
        return environment

    def rename_environment(self, environment_id: str, alias: str) -> Environment:
        environment = self._active_environment(environment_id)
        renamed = parse_contract(Environment, environment.model_dump() | {"alias": alias})
        self._repo.update_environment(renamed)
        self._log("environment_renamed", environment_id=environment.id)
        return renamed

    def edit_environment(
        self,
        environment_id: str,
        *,
        alias: str,
        expected_type: ExpectedType,
        access_policy: AccessPolicy,
    ) -> Environment:
        """Change name, declared type and writes in one change (INT-013, Edit…). The store
        still refuses a second production in the family (ENV-02)."""
        environment = self._active_environment(environment_id)
        self._active_family(environment.org_family_id)
        edited = parse_contract(
            Environment,
            environment.model_dump()
            | {
                "alias": alias,
                "expected_type": expected_type,
                "access_policy": access_policy,
                "access_chosen": environment.access_chosen
                or access_policy is not environment.access_policy,
            },
        )
        self._repo.update_environment(edited)
        self._log(
            "environment_edited",
            environment_id=environment.id,
            expected_type=expected_type.value,
            access_policy=access_policy.value,
        )
        return edited

    def keep_access_policy(self, environment_id: str) -> Environment:
        """Record that the environment's access policy is kept on purpose (INT-148, Keep
        read-only), so the Allow writes line no longer shows."""
        environment = self._active_environment(environment_id)
        kept = parse_contract(Environment, environment.model_dump() | {"access_chosen": True})
        self._repo.update_environment(kept)
        self._log(
            "environment_access_kept",
            environment_id=environment.id,
            access_policy=environment.access_policy.value,
        )
        return kept

    def archive_environment(self, environment_id: str) -> Environment:
        environment = self._active_environment(environment_id)
        archived = parse_contract(
            Environment,
            environment.model_dump()
            | {"status": RegistryStatus.ARCHIVED, "archived_at": self._now()},
        )
        self._repo.update_environment(archived)
        self._log("environment_archived", environment_id=environment.id)
        return archived

    def list_environments(
        self, family_id: str, *, include_archived: bool = False
    ) -> list[Environment]:
        self._repo.get_family(family_id)
        return self._repo.list_environments(family_id, include_archived=include_archived)

    # Environment Manager tree state (INT-013, ENV-03, ENV-05)

    def expanded_nodes(self) -> frozenset[str]:
        return self._repo.expanded_nodes()

    def set_expanded_nodes(self, node_ids: Iterable[str]) -> None:
        state = parse_contract(TreeState, {"expanded": list(node_ids)})
        self._repo.set_expanded_nodes(state.expanded)

    # The client picked last (INT-115)

    def last_client_key(self) -> str | None:
        """The client picked last: its ID, '' for Unassigned, None when none was picked."""
        return self._repo.last_client()

    def remember_client(self, client_id: str | None) -> None:
        """Keep the pick so the app starts on it; an unknown client is refused."""
        if client_id is not None:
            self._repo.get_client(client_id)
        self._repo.set_last_client(client_id or "")

    # Recents (STO-08)

    def remember_recents(self) -> bool:
        return self._repo.remember_recents()

    def set_remember_recents(self, *, enabled: bool) -> None:
        """Turn recents on or off. Off also clears every entry, as the setting promises."""
        cleared = 0 if enabled else self._repo.clear_all_recents()
        self._repo.set_remember_recents(enabled=enabled)
        self._log("remember_recents_set", enabled=enabled, cleared=cleared)

    def record_recent(
        self,
        client_id: str | None,
        kind: RecentKind,
        *,
        ref_id: str | None = None,
        source_path: str | None = None,
    ) -> RecentEntry | None:
        """Note that something was opened. Returns ``None`` when recents are off."""
        if client_id is not None:
            self._active_client(client_id)
        entry = parse_contract(
            RecentEntry,
            {
                "id": new_recent_id(),
                "client_id": client_id,
                "kind": kind,
                "ref_id": ref_id,
                "source_path": source_path,
                "opened_at": self._now(),
            },
        )
        if not self._repo.remember_recents():
            return None
        self._repo.put_recent(entry, keep=RECENTS_KEEP)
        self._log("recent_recorded", client_id=client_id, kind=kind.value)
        return entry

    def list_recents(self, client_id: str | None) -> list[RecentEntry]:
        return self._repo.list_recents(client_id)

    def clear_recents(self, client_id: str | None) -> int:
        cleared = self._repo.clear_recents(client_id)
        self._log("recents_cleared", client_id=client_id, cleared=cleared)
        return cleared

    def clear_all_recents(self) -> int:
        cleared = self._repo.clear_all_recents()
        self._log("recents_cleared", client_id="all", cleared=cleared)
        return cleared
