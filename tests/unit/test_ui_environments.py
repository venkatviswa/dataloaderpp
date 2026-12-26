"""INT-013: the Environment Manager presenter (ENV-01 to ENV-08, ENV-10, GUI-01, GUI-05).

Every rule the dock shows lives here, tested without Qt, over the real registry service and
a throwaway registry.sqlite. All names are synthetic.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.core.registry import AccessPolicy, ExpectedType, RegistryArchivedError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.ui.environments import (
    SIGN_IN_LATER,
    ConnectionState,
    EnvironmentPresenter,
    EnvNode,
    NodeKind,
    filter_nodes,
    state_text,
)


@pytest.fixture
def registry(tmp_path: Path) -> Iterator[RegistryService]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        yield RegistryService(store)
    finally:
        store.close()


@pytest.fixture
def estate(registry: RegistryService) -> dict[str, str]:
    northwind = registry.create_client("Northwind")
    contoso = registry.create_client("Contoso Bank")
    sales = registry.create_family(northwind.id, "Sales")
    service = registry.create_family(northwind.id, "Service")
    savings = registry.create_family(contoso.id, "Savings")
    prod = registry.create_environment(sales.id, "PROD", ExpectedType.PRODUCTION)
    uat = registry.create_environment(sales.id, "UAT", ExpectedType.SANDBOX)
    dev = registry.create_environment(sales.id, "DEV", ExpectedType.SANDBOX)
    svc = registry.create_environment(service.id, "QA", ExpectedType.SANDBOX)
    return {
        "northwind": northwind.id,
        "contoso": contoso.id,
        "sales": sales.id,
        "service": service.id,
        "savings": savings.id,
        "prod": prod.id,
        "uat": uat.id,
        "dev": dev.id,
        "svc": svc.id,
    }


@pytest.fixture
def presenter(registry: RegistryService, estate: dict[str, str]) -> EnvironmentPresenter:
    return EnvironmentPresenter(registry)


def _labels(nodes: list[EnvNode] | tuple[EnvNode, ...]) -> list[str]:
    return [n.label for n in nodes]


def _find(nodes: list[EnvNode] | tuple[EnvNode, ...], node_id: str) -> EnvNode:
    for node in nodes:
        if node.node_id == node_id:
            return node
        try:
            return _find(node.children, node_id)
        except LookupError:
            continue
    raise LookupError(node_id)


# The tree (ENV-01, ENV-03, ENV-06)


def test_tree_lists_clients_families_and_environments_then_unassigned(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    tree = presenter.tree()
    assert _labels(tree) == ["Contoso Bank", "Northwind", "Unassigned"]
    assert [n.kind for n in tree] == [NodeKind.CLIENT, NodeKind.CLIENT, NodeKind.UNASSIGNED]
    northwind = tree[1]
    assert northwind.detail == "client"
    assert _labels(northwind.children) == ["Sales", "Service"]
    sales = northwind.children[0]
    assert sales.kind is NodeKind.FAMILY
    assert sales.detail == "org · 3 environments"
    assert northwind.children[1].detail == "org · 1 environment"
    assert _labels(sales.children) == ["DEV", "PROD", "UAT"]
    assert tree[0].children[0].detail == "org · 0 environments"
    assert tree[2].node_id is None
    assert tree[2].children == ()


def test_environments_show_type_state_and_production_as_words(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    tree = presenter.tree()
    prod = _find(tree, estate["prod"])
    uat = _find(tree, estate["uat"])
    assert prod.kind is NodeKind.ENVIRONMENT
    assert prod.detail == "Production"
    assert prod.marker == "■ Production · writes allowed"  # INT-148: loadable by default
    assert prod.state == "— Not configured"
    assert uat.detail == "Sandbox"
    assert uat.marker == ""
    assert uat.state == "— Not configured"
    assert prod.text == "PROD, Production, Production · writes allowed, Not configured"
    assert uat.text == "UAT, Sandbox, Not configured"


def test_production_with_writes_allowed_says_so(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    registry.edit_environment(
        estate["prod"],
        alias="PROD",
        expected_type=ExpectedType.PRODUCTION,
        access_policy=AccessPolicy.READ_WRITE,
    )
    assert _find(presenter.tree(), estate["prod"]).marker == "■ Production · writes allowed"


def test_every_connection_state_has_a_symbol_and_words() -> None:
    texts = {state: state_text(state) for state in ConnectionState}
    assert texts == {
        ConnectionState.NOT_CONFIGURED: "— Not configured",
        ConnectionState.DISCONNECTED: "○ Disconnected",
        ConnectionState.CONNECTING: "◌ Connecting",
        ConnectionState.VERIFIED: "✓ Verified",
        ConnectionState.EXPIRED: "⚠ Expired",
        ConnectionState.IDENTITY_MISMATCH: "⚠ Identity mismatch",
        ConnectionState.UNAVAILABLE: "✕ Unavailable",
    }
    assert len({text.split(" ", 1)[1] for text in texts.values()}) == 7


def test_archived_nodes_show_only_with_show_archived(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    registry.archive_environment(estate["dev"])
    registry.archive_family(estate["service"])
    tree = presenter.tree()
    assert _labels(tree[1].children) == ["Sales"]
    assert _labels(tree[1].children[0].children) == ["PROD", "UAT"]
    assert tree[1].children[0].detail == "org · 2 environments"
    presenter.set_show_archived(True)
    assert presenter.show_archived
    tree = presenter.tree()
    assert _labels(tree[1].children) == ["Sales", "Service"]
    dev = _find(tree, estate["dev"])
    assert dev.archived
    assert dev.state == "Archived"
    assert dev.text.endswith(", Archived")
    assert _find(tree, estate["service"]).detail == "org · archived"


def test_twenty_five_families_are_listed(registry: RegistryService) -> None:
    client = registry.create_client("Big Synthetic")
    for n in range(25):
        registry.create_family(client.id, f"Family {n:02d}")
    tree = EnvironmentPresenter(registry).tree()
    assert len(tree[0].children) == 25


# The filter (ENV-03)


def test_filter_keeps_parents_of_matches_and_children_of_matched_nodes(
    presenter: EnvironmentPresenter,
) -> None:
    tree = presenter.tree()
    filtered = filter_nodes(tree, "uat")
    assert _labels(filtered) == ["Northwind"]
    assert _labels(filtered[0].children) == ["Sales"]
    assert _labels(filtered[0].children[0].children) == ["UAT"]
    by_family = filter_nodes(tree, "  SALES ")
    assert _labels(by_family[0].children[0].children) == ["DEV", "PROD", "UAT"]
    by_client = filter_nodes(tree, "contoso")
    assert _labels(by_client) == ["Contoso Bank"]
    assert _labels(by_client[0].children) == ["Savings"]
    assert filter_nodes(tree, "") == tree
    assert filter_nodes(tree, "nothing like this") == []


# Context actions (ENV-04)


def _keys(actions: list) -> list[str]:  # type: ignore[type-arg]
    return [a.key for a in actions]


def test_client_and_family_actions_add_children_and_never_connect(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    client = presenter.actions(NodeKind.CLIENT, estate["northwind"])
    assert _keys(client) == ["add_family", "rename", "archive"]
    assert all(a.enabled for a in client)
    family = presenter.actions(NodeKind.FAMILY, estate["sales"])
    assert _keys(family) == ["add_environment", "rename", "archive"]
    assert [a.label for a in family] == ["Add environment…", "Rename…", "Archive…"]
    assert presenter.actions(NodeKind.UNASSIGNED, None) == []


def test_environment_actions_are_leaf_only_with_sign_in_disabled_offline(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    actions = presenter.actions(NodeKind.ENVIRONMENT, estate["uat"])
    assert _keys(actions) == [
        "connect",
        "disconnect",
        "test",
        "refresh",
        "view_org",
        "set_source",
        "set_target",
        "query_editor",
        "scoped_workspace",
        "rename",
        "edit",
        "archive",
    ]
    enabled = {a.key for a in actions if a.enabled}
    assert enabled == {"set_source", "set_target", "rename", "edit", "archive"}
    for action in actions:
        if not action.enabled:
            assert action.reason == SIGN_IN_LATER == "Arrives with sign-in in 0.3.0."


def test_archived_nodes_have_no_actions(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    registry.archive_environment(estate["dev"])
    actions = presenter.actions(NodeKind.ENVIRONMENT, estate["dev"])
    assert actions
    assert not any(a.enabled for a in actions)
    assert {a.reason for a in actions} == {"Archived: kept for history, nothing new can start."}


# Details panel (ENV-06, ENV-07)


def test_environment_details_say_what_is_not_proven(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    details = presenter.details(NodeKind.ENVIRONMENT, estate["prod"])
    assert details.title == "PROD"
    assert details.breadcrumb == "Northwind / Sales / PROD"
    rows = dict(details.rows)
    assert rows["Declared type"] == "Production (your label, not proof)"
    assert rows["Verified type"] == "Not verified"
    assert rows["Org ID"] == "Not verified"
    assert rows["State"] == "— Not configured"
    assert rows["API version"] == "Set when connected"
    assert rows["Write access"] == "Allowed"  # INT-148
    assert rows["Environment ID"] == f"{estate['prod'][:8]}… (stable, renaming is safe)"
    assert details.profiles == "No sign-in profiles yet. Sign-in arrives in 0.3.0."
    assert [b.key for b in details.buttons] == [
        "connect",
        "test",
        "set_source",
        "set_target",
        "scoped_workspace",
        "archive",
    ]
    uat = dict(presenter.details(NodeKind.ENVIRONMENT, estate["uat"]).rows)
    assert uat["Write access"] == "Allowed"


def test_client_and_family_details_count_their_children(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    client = presenter.details(NodeKind.CLIENT, estate["northwind"])
    assert client.breadcrumb == "Northwind"
    assert dict(client.rows) == {"Org families": "2", "Environments": "4", "Status": "Active"}
    family = presenter.details(NodeKind.FAMILY, estate["sales"])
    assert family.breadcrumb == "Northwind / Sales"
    assert dict(family.rows) == {
        "Environments": "3",
        "Production": "PROD",
        "Status": "Active",
    }
    savings = presenter.details(NodeKind.FAMILY, estate["savings"])
    assert dict(savings.rows)["Production"] == "None yet"
    assert client.profiles == ""
    assert [b.key for b in family.buttons] == ["add_environment", "rename", "archive"]


# Adding, editing and archiving (ENV-01, ENV-02, ENV-10)


def test_one_production_rule_is_explained_before_saving(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    message = presenter.production_conflict(estate["sales"], ExpectedType.PRODUCTION)
    assert message == (
        "Sales already has a production environment (PROD). An org family can have only "
        "one. Pick Sandbox, or archive PROD first."
    )
    assert presenter.production_conflict(estate["sales"], ExpectedType.SANDBOX) is None
    assert presenter.production_conflict(estate["service"], ExpectedType.PRODUCTION) is None
    assert (
        presenter.production_conflict(
            estate["sales"], ExpectedType.PRODUCTION, environment_id=estate["prod"]
        )
        is None
    )


def test_add_rename_and_edit_go_through_the_registry(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    client = presenter.add_client("Fabrikam")
    family = presenter.add_family(client.id, "Retail")
    env = presenter.add_environment(family.id, "PROD", ExpectedType.PRODUCTION)
    assert env.access_policy is AccessPolicy.READ_WRITE  # INT-148
    presenter.rename(NodeKind.CLIENT, client.id, "Fabrikam Inc")
    presenter.rename(NodeKind.FAMILY, family.id, "Retail Banking")
    presenter.rename(NodeKind.ENVIRONMENT, env.id, "Production")
    presenter.edit_environment(
        env.id, "Production", ExpectedType.PRODUCTION, AccessPolicy.READ_WRITE
    )
    assert registry.get_client(client.id).display_name == "Fabrikam Inc"
    assert registry.get_family(family.id).display_name == "Retail Banking"
    stored = registry.get_environment(env.id)
    assert (stored.alias, stored.access_policy) == ("Production", AccessPolicy.READ_WRITE)
    with pytest.raises(ValueError, match="not a name"):
        presenter.rename(NodeKind.UNASSIGNED, None, "x")


def test_archive_asks_with_history_kept_and_then_archives(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    text = presenter.archive_text(NodeKind.ENVIRONMENT, estate["dev"])
    assert text == (
        "Archive DEV? Jobs, plans and audit links stay for history. New operations are "
        "blocked. Nothing is deleted."
    )
    family_text = presenter.archive_text(NodeKind.FAMILY, estate["sales"])
    assert family_text.startswith("Archive Sales? Its 3 environments go with it.")
    presenter.archive(NodeKind.ENVIRONMENT, estate["dev"])
    assert not registry.get_environment(estate["dev"]).active
    with pytest.raises(RegistryArchivedError):
        presenter.archive(NodeKind.ENVIRONMENT, estate["dev"])


def test_archiving_a_family_blocks_its_environments_without_touching_their_rows(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    presenter.set_source(estate["uat"])
    presenter.archive(NodeKind.FAMILY, estate["sales"])
    assert not registry.get_family(estate["sales"]).active
    # Archive never cascades in the registry; the rows stay as they were (ENV-10).
    assert registry.get_environment(estate["prod"]).active
    assert presenter.source_text() == "Not set"
    presenter.set_show_archived(True)
    prod = _find(presenter.tree(), estate["prod"])
    assert prod.archived
    assert not any(a.enabled for a in presenter.actions(NodeKind.ENVIRONMENT, estate["prod"]))
    with pytest.raises(RegistryArchivedError):
        presenter.set_target(estate["prod"])
    presenter.archive(NodeKind.CLIENT, estate["northwind"])
    assert not registry.get_client(estate["northwind"]).active
    assert _find(presenter.tree(), estate["svc"]).archived


# Browsing, source and target (ENV-08)


def test_browsing_location_and_client_of_each_node(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    assert presenter.client_of(NodeKind.ENVIRONMENT, estate["uat"]) == estate["northwind"]
    assert presenter.client_of(NodeKind.FAMILY, estate["savings"]) == estate["contoso"]
    assert presenter.client_of(NodeKind.CLIENT, estate["contoso"]) == estate["contoso"]
    assert presenter.client_of(NodeKind.UNASSIGNED, None) is None
    assert presenter.location(NodeKind.ENVIRONMENT, estate["uat"]) == ("Sales", "UAT")
    assert presenter.location(NodeKind.FAMILY, estate["sales"]) == ("Sales", None)
    assert presenter.location(NodeKind.CLIENT, estate["northwind"]) == (None, None)


def test_source_and_target_are_separate_full_breadcrumbs(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    assert presenter.source_text() == "Not set"
    assert presenter.target_text() == "Not set"
    presenter.set_source(estate["prod"])
    presenter.set_target(estate["uat"])
    assert presenter.source_text() == "Northwind / Sales / PROD · org ID not verified"
    assert presenter.target_text() == "Northwind / Sales / UAT · org ID not verified"
    presenter.set_target(estate["dev"])
    assert presenter.source_text() == "Northwind / Sales / PROD · org ID not verified"
    assert presenter.target_text() == "Northwind / Sales / DEV · org ID not verified"


def test_archiving_the_source_clears_it(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    presenter.set_source(estate["dev"])
    presenter.set_target(estate["uat"])
    presenter.archive(NodeKind.ENVIRONMENT, estate["dev"])
    assert presenter.source_text() == "Not set"
    assert presenter.target_text().startswith("Northwind / Sales / UAT")


def test_an_archived_environment_cannot_be_a_source(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    registry.archive_environment(estate["dev"])
    with pytest.raises(RegistryArchivedError):
        presenter.set_source(estate["dev"])


# Expanded nodes (ENV-03, ENV-05)


def test_expanded_nodes_are_saved_through_the_registry(
    registry: RegistryService, presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    assert presenter.expanded() == frozenset()
    presenter.save_expanded({estate["northwind"], estate["sales"]})
    assert EnvironmentPresenter(registry).expanded() == {estate["northwind"], estate["sales"]}


# INT-055: every add action in one "+ Add" menu that follows the selection, and one main
# button in the details pane.


def test_the_add_menu_follows_the_selection(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    def menu(kind: NodeKind, node_id: str | None) -> list[tuple[str, str, str | None]]:
        return [(c.key, c.label, c.parent_id) for c in presenter.add_menu(kind, node_id)]

    assert menu(NodeKind.UNASSIGNED, None) == [("add_client", "Client…", None)]
    assert menu(NodeKind.CLIENT, estate["northwind"]) == [
        ("add_client", "Client…", None),
        ("add_family", "Org family in Northwind…", estate["northwind"]),
    ]
    assert menu(NodeKind.FAMILY, estate["sales"]) == [
        ("add_client", "Client…", None),
        ("add_family", "Org family in Northwind…", estate["northwind"]),
        ("add_environment", "Environment in Sales…", estate["sales"]),
    ]
    assert menu(NodeKind.ENVIRONMENT, estate["uat"]) == [
        ("add_client", "Client…", None),
        ("add_family", "Org family in Northwind…", estate["northwind"]),
        ("add_environment", "Environment in Sales…", estate["sales"]),
    ]


def test_an_archived_selection_only_offers_a_client(
    presenter: EnvironmentPresenter, registry: RegistryService, estate: dict[str, str]
) -> None:
    registry.archive_client(estate["contoso"])
    assert [c.key for c in presenter.add_menu(NodeKind.CLIENT, estate["contoso"])] == ["add_client"]


def test_details_name_one_main_button(
    presenter: EnvironmentPresenter, estate: dict[str, str]
) -> None:
    assert presenter.details(NodeKind.CLIENT, estate["northwind"]).main == "add_family"
    assert presenter.details(NodeKind.FAMILY, estate["sales"]).main == "add_environment"
    env = presenter.details(NodeKind.ENVIRONMENT, estate["uat"])
    assert env.main == "connect"
    assert env.main in {b.key for b in env.buttons}
    assert presenter.details(NodeKind.UNASSIGNED, None).main is None


def test_an_archived_node_has_no_main_button(
    presenter: EnvironmentPresenter, registry: RegistryService, estate: dict[str, str]
) -> None:
    registry.archive_client(estate["contoso"])
    assert presenter.details(NodeKind.CLIENT, estate["contoso"]).main is None


def test_has_clients(presenter: EnvironmentPresenter, registry: RegistryService) -> None:
    assert presenter.has_clients()
    empty = EnvironmentPresenter(_EmptyRegistry())  # type: ignore[arg-type]
    assert not empty.has_clients()


class _EmptyRegistry:
    def list_clients(self, *, include_archived: bool = False) -> list[object]:
        return []
