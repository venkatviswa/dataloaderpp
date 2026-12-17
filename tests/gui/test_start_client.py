"""INT-115: the shell starts on the client picked last, if it is still active."""

from __future__ import annotations

import pytest

from dataloaderpp.ui.presenter import ShellPresenter
from tests.gui.harness.services import FakeServices


@pytest.fixture
def services(fake_services: FakeServices) -> FakeServices:
    return fake_services


def _presenter(s: FakeServices) -> ShellPresenter:
    return ShellPresenter(
        s.registry, s.workspaces, s.preferences, loaded=s.preferences.load().preferences, environ={}
    )


def test_with_nothing_remembered_it_starts_on_the_first_client(services: FakeServices) -> None:
    a = services.registry.create_client("Acme Synthetic")
    services.registry.create_client("Zenith Synthetic")
    assert _presenter(services).start_client() == a.id


def test_it_starts_on_the_client_picked_last(services: FakeServices) -> None:
    services.registry.create_client("Acme Synthetic")
    z = services.registry.create_client("Zenith Synthetic")
    first = _presenter(services)
    first.select_client(z.id)
    assert _presenter(services).start_client() == z.id


def test_unassigned_picked_last_starts_on_unassigned(services: FakeServices) -> None:
    services.registry.create_client("Acme Synthetic")
    first = _presenter(services)
    first.select_client(None)
    assert _presenter(services).start_client() is None


def test_an_archived_client_falls_back_to_the_first(services: FakeServices) -> None:
    a = services.registry.create_client("Acme Synthetic")
    z = services.registry.create_client("Zenith Synthetic")
    _presenter(services).select_client(z.id)
    services.registry.archive_client(z.id)
    assert _presenter(services).start_client() == a.id
