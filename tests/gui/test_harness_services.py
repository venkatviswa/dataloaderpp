"""INT-048, GUI-01, GUI-02: fake services are the real services over a throwaway folder."""

from __future__ import annotations

import os
from pathlib import Path

from tests.gui.harness.services import FakeServices
from tests.gui.harness.transport import FakeTransport


def test_data_folder_is_the_tests_own(fake_services: FakeServices, tmp_path: Path) -> None:
    assert fake_services.data_dir == tmp_path / "data"
    assert fake_services.data_dir.is_dir()
    assert not fake_services.data_dir.is_relative_to(Path(os.environ["DLPP_DATA_DIR"]))


def test_registry_starts_empty_and_writes_into_the_throwaway_folder(
    fake_services: FakeServices,
) -> None:
    assert fake_services.registry.list_clients() == []
    client = fake_services.registry.create_client("Synthetic Client")
    assert [c.id for c in fake_services.registry.list_clients()] == [client.id]
    assert (fake_services.data_dir / "registry.sqlite").is_file()


def test_preferences_load_defaults_from_the_throwaway_folder(
    fake_services: FakeServices,
) -> None:
    loaded = fake_services.preferences.load()
    assert loaded.preferences == type(loaded.preferences)()


def test_the_transport_is_the_fixtures(
    fake_services: FakeServices, fake_transport: FakeTransport
) -> None:
    assert fake_services.transport is fake_transport
