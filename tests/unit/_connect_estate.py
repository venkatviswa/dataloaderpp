"""A connections port over a real registry file and fake openers (INT-023).

``FilePort`` opens the registry for each call, as the app's ``SavedConnections`` does, so
the window's worker thread uses its own SQLite connection. Synthetic IDs only.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dataloaderpp.application.environments import (
    ConnectionProfileService,
    ConnectionTest,
    RegistryService,
    SignInOutcome,
    SignInService,
)
from dataloaderpp.application.plans import TargetPlan
from dataloaderpp.core.bindings import BrowserPrompt, Confirm, EnvironmentBinding
from dataloaderpp.core.connections import ConnectionProfile
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import Environment, ExpectedType
from dataloaderpp.infrastructure.registry import SqliteRegistry
from tests.unit._pkce_fakes import FakePkceOpener, MemorySecrets
from tests.unit._signin_fakes import OTHER_ORG_ID, OTHER_USER_ID, FakeOpener, identity


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 15, 2, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class FilePort:
    """The window's connections port over ``path``, with fake openers and keyring."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.clock = Clock()
        self.secrets = MemorySecrets()
        self.sf = FakeOpener()
        self.pkce = FakePkceOpener()
        self.plans: list[TargetPlan] = []
        self.log = io.StringIO()
        self.logger = logging.getLogger("tests.connect.estate")
        self.logger.handlers.clear()
        self.logger.propagate = False
        self.logger.setLevel(logging.INFO)
        configure_logging(self.log, Redactor(), level=logging.INFO, logger=self.logger)
        self.calls: list[str] = []
        with SqliteRegistry.open(path) as store:
            registry = RegistryService(store, now=self.clock)
            self.client = registry.create_client("Acme Synthetic")
            self.family = registry.create_family(self.client.id, "Acme Core")

    def leaf(
        self, alias: str = "UAT", expected: ExpectedType = ExpectedType.SANDBOX
    ) -> Environment:
        with SqliteRegistry.open(self.path) as store:
            return RegistryService(store, now=self.clock).create_environment(
                self.family.id, alias, expected
            )

    def client_of(self, _environment_id: str) -> str | None:
        return self.client.id

    def refreshed(self) -> None:
        """The sandbox was refreshed: a new org ID and new user IDs."""
        found = identity(org_id=OTHER_ORG_ID, user_id=OTHER_USER_ID)
        self.sf.found = found
        self.pkce.found = found

    @contextmanager
    def _signin(self) -> Iterator[SignInService]:
        with SqliteRegistry.open(self.path) as store:
            connections = ConnectionProfileService(
                store, store, self.secrets, now=self.clock, logger=self.logger
            )
            yield SignInService(
                store,
                store,
                store,
                connections,
                self.sf,
                pkce=self.pkce,
                now=self.clock,
                logger=self.logger,
            )

    # The port

    def profiles(self, environment_id: str) -> list[ConnectionProfile]:
        with self._signin() as signin:
            return signin.profiles(environment_id)

    def binding(self, environment_id: str) -> EnvironmentBinding | None:
        with self._signin() as signin:
            return signin.binding(environment_id)

    def login_browser(
        self,
        environment_id: str,
        consumer_key: str,
        my_domain: str | None,
        prompt: BrowserPrompt,
        confirm: Confirm,
    ) -> SignInOutcome:
        self.calls.append("login_browser")
        with self._signin() as signin:
            return signin.login_pkce(
                environment_id, consumer_key, prompt, confirm=confirm, my_domain=my_domain
            )

    def login_sf_cli(self, environment_id: str, alias: str, confirm: Confirm) -> SignInOutcome:
        self.calls.append("login_sf_cli")
        with self._signin() as signin:
            return signin.login_sf_cli(environment_id, alias, confirm=confirm)

    def test(self, profile_id: str) -> ConnectionTest:
        self.calls.append("test")
        with self._signin() as signin:
            return signin.inspect(profile_id)

    def rebind(self, profile_id: str, confirm: Confirm) -> SignInOutcome:
        self.calls.append("rebind")
        with self._signin() as signin:
            return signin.rebind(profile_id, confirm=confirm)

    def disconnect(self, profile_id: str) -> None:
        self.calls.append("disconnect")
        with self._signin() as signin:
            signin.disconnect(profile_id)

    def archive_profile(self, profile_id: str) -> None:
        self.calls.append("archive_profile")
        with self._signin() as signin:
            signin.archive_profile(profile_id)

    def plans_for_target(self, client_id: str, environment_id: str) -> list[TargetPlan]:
        del client_id, environment_id
        return list(self.plans)


__all__ = ["Clock", "FilePort"]
