"""Schema migrations for registry.sqlite (INT-006, STO-05).

Each entry upgrades the file by one version and runs in one transaction with the
``PRAGMA user_version`` change. Entries are never edited once released; a change is a new
entry. A file newer than this list is refused, never downgraded.
"""

from __future__ import annotations

from typing import Final

_ACTIVE = "status = 'active'"

V1: Final[tuple[str, ...]] = (
    """
    CREATE TABLE clients (
        id TEXT PRIMARY KEY,
        display_name TEXT NOT NULL,
        name_key TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('active', 'archived')),
        created_at TEXT NOT NULL,
        archived_at TEXT,
        CHECK ((status = 'archived') = (archived_at IS NOT NULL))
    ) STRICT
    """,
    f"CREATE UNIQUE INDEX clients_active_name ON clients (name_key) WHERE {_ACTIVE}",
    """
    CREATE TABLE org_families (
        id TEXT PRIMARY KEY,
        client_id TEXT NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
        display_name TEXT NOT NULL,
        name_key TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('active', 'archived')),
        created_at TEXT NOT NULL,
        archived_at TEXT,
        CHECK ((status = 'archived') = (archived_at IS NOT NULL))
    ) STRICT
    """,
    "CREATE INDEX org_families_client ON org_families (client_id)",
    "CREATE UNIQUE INDEX org_families_active_name "
    f"ON org_families (client_id, name_key) WHERE {_ACTIVE}",
    """
    CREATE TABLE environments (
        id TEXT PRIMARY KEY,
        org_family_id TEXT NOT NULL REFERENCES org_families (id) ON DELETE RESTRICT,
        alias TEXT NOT NULL,
        name_key TEXT NOT NULL,
        expected_type TEXT NOT NULL
            CHECK (expected_type IN ('production', 'sandbox', 'developer', 'scratch')),
        access_policy TEXT NOT NULL CHECK (access_policy IN ('read_only', 'read_write')),
        status TEXT NOT NULL CHECK (status IN ('active', 'archived')),
        created_at TEXT NOT NULL,
        archived_at TEXT,
        CHECK ((status = 'archived') = (archived_at IS NOT NULL))
    ) STRICT
    """,
    "CREATE INDEX environments_family ON environments (org_family_id)",
    "CREATE UNIQUE INDEX environments_active_name "
    f"ON environments (org_family_id, name_key) WHERE {_ACTIVE}",
    # ENV-02: at most one active production leaf per org family.
    "CREATE UNIQUE INDEX environments_one_production ON environments (org_family_id) "
    f"WHERE expected_type = 'production' AND {_ACTIVE}",
    # ENV-10: registry rows are archived, never deleted.
    *(
        f"CREATE TRIGGER {table}_never_deleted BEFORE DELETE ON {table} "
        "BEGIN SELECT RAISE(ABORT, 'registry rows are archived, never deleted'); END"
        for table in ("clients", "org_families", "environments")
    ),
    # STO-08: client-scoped recents; scope_key is the client ID or '' for Unassigned.
    """
    CREATE TABLE recents (
        id TEXT PRIMARY KEY,
        scope_key TEXT NOT NULL,
        client_id TEXT REFERENCES clients (id) ON DELETE RESTRICT,
        kind TEXT NOT NULL CHECK (kind IN ('workspace', 'artifact', 'source_file')),
        ref_id TEXT,
        source_path TEXT,
        ref_key TEXT NOT NULL,
        opened_at TEXT NOT NULL,
        seq INTEGER NOT NULL,
        CHECK (scope_key = coalesce(client_id, '')),
        CHECK ((kind = 'source_file') = (source_path IS NOT NULL)),
        CHECK ((kind = 'source_file') = (ref_id IS NULL))
    ) STRICT
    """,
    "CREATE UNIQUE INDEX recents_item ON recents (scope_key, kind, ref_key)",
    """
    CREATE TABLE app_settings (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        remember_recents INTEGER NOT NULL DEFAULT 1 CHECK (remember_recents IN (0, 1))
    ) STRICT
    """,
    "INSERT INTO app_settings (id) VALUES (1)",
)

# INT-007, STO-06: the workspace index. A workspace belongs to a client or, with no client,
# to Unassigned (scope_key ''); names are unique among active workspaces of one scope, and
# no two workspaces share a folder.
V2: Final[tuple[str, ...]] = (
    """
    CREATE TABLE workspaces (
        id TEXT PRIMARY KEY,
        scope_key TEXT NOT NULL,
        client_id TEXT REFERENCES clients (id) ON DELETE RESTRICT,
        display_name TEXT NOT NULL,
        name_key TEXT NOT NULL,
        location TEXT NOT NULL CHECK (location IN ('default', 'custom')),
        folder TEXT NOT NULL UNIQUE,
        retention TEXT NOT NULL CHECK (retention IN ('keep', 'delete_on_close')),
        status TEXT NOT NULL CHECK (status IN ('active', 'archived')),
        created_at TEXT NOT NULL,
        archived_at TEXT,
        CHECK (scope_key = coalesce(client_id, '')),
        CHECK ((status = 'archived') = (archived_at IS NOT NULL))
    ) STRICT
    """,
    "CREATE INDEX workspaces_scope ON workspaces (scope_key)",
    f"CREATE UNIQUE INDEX workspaces_active_name ON workspaces (scope_key, name_key) WHERE {_ACTIVE}",
    "CREATE TRIGGER workspaces_never_deleted BEFORE DELETE ON workspaces "
    "BEGIN SELECT RAISE(ABORT, 'registry rows are archived, never deleted'); END",
)

# INT-013, ENV-03, ENV-05: the Environment Manager's expanded nodes, as IDs only.
V3: Final[tuple[str, ...]] = (
    """
    CREATE TABLE tree_state (
        node_id TEXT PRIMARY KEY
            CHECK (length(node_id) = 39 AND (
                (substr(node_id, 1, 7) = 'client_'
                    AND substr(node_id, 8) NOT GLOB '*[^0-9a-f]*')
                OR (substr(node_id, 1, 7) = 'family_'
                    AND substr(node_id, 8) NOT GLOB '*[^0-9a-f]*')
            ))
    ) STRICT
    """,
)

# INT-020, ENV-07, CON-03: connection profiles under an environment leaf. A profile keeps
# a keyring reference at most, never a secret; an sf CLI profile keeps none (CON-08).
V4: Final[tuple[str, ...]] = (
    """
    CREATE TABLE connection_profiles (
        id TEXT PRIMARY KEY,
        environment_id TEXT NOT NULL REFERENCES environments (id) ON DELETE RESTRICT,
        display_name TEXT NOT NULL,
        name_key TEXT NOT NULL,
        method TEXT NOT NULL CHECK (method IN ('sf_cli', 'pkce')),
        login_host TEXT NOT NULL CHECK (login_host IN ('production', 'sandbox', 'my_domain')),
        my_domain TEXT,
        sf_target TEXT,
        keychain_service TEXT,
        keychain_account TEXT,
        status TEXT NOT NULL CHECK (status IN ('active', 'archived')),
        created_at TEXT NOT NULL,
        archived_at TEXT,
        CHECK ((login_host = 'my_domain') = (my_domain IS NOT NULL)),
        CHECK ((method = 'sf_cli') = (sf_target IS NOT NULL)),
        CHECK ((keychain_service IS NULL) = (keychain_account IS NULL)),
        CHECK (method = 'pkce' OR keychain_service IS NULL),
        CHECK ((status = 'archived') = (archived_at IS NOT NULL))
    ) STRICT
    """,
    "CREATE INDEX connection_profiles_environment ON connection_profiles (environment_id)",
    "CREATE UNIQUE INDEX connection_profiles_active_name "
    f"ON connection_profiles (environment_id, name_key) WHERE {_ACTIVE}",
    "CREATE TRIGGER connection_profiles_never_deleted BEFORE DELETE ON connection_profiles "
    "BEGIN SELECT RAISE(ABORT, 'registry rows are archived, never deleted'); END",
)

# INT-021, ENV-12, CON-04, CON-07: the verified user of a profile, and every environment
# leaf's binding history. Bindings are added, never changed or deleted; a rebind adds the
# next version. No row holds a token, username or password.
_SF_ID_18: Final = (
    "length({0}) = 18 AND {0} NOT GLOB '*[^0-9A-Za-z]*' AND substr({0}, 1, 3) = '{1}'"
)
V5: Final[tuple[str, ...]] = (
    "ALTER TABLE connection_profiles ADD COLUMN verified_user_id TEXT "
    f"CHECK (verified_user_id IS NULL OR ({_SF_ID_18.format('verified_user_id', '005')}))",
    f"""
    CREATE TABLE environment_bindings (
        id TEXT PRIMARY KEY CHECK (length(id) = 40 AND substr(id, 1, 8) = 'binding_'),
        environment_id TEXT NOT NULL REFERENCES environments (id) ON DELETE RESTRICT,
        profile_id TEXT NOT NULL REFERENCES connection_profiles (id) ON DELETE RESTRICT,
        version INTEGER NOT NULL CHECK (version >= 1),
        org_id TEXT NOT NULL CHECK ({_SF_ID_18.format("org_id", "00D")}),
        verified_type TEXT NOT NULL
            CHECK (verified_type IN ('production', 'sandbox', 'developer', 'scratch')),
        auth_method TEXT NOT NULL CHECK (auth_method IN ('sf_cli_delegated', 'eca_pkce')),
        api_version TEXT NOT NULL,
        instance_url TEXT NOT NULL CHECK (substr(instance_url, 1, 8) = 'https://'),
        verified_at TEXT NOT NULL,
        UNIQUE (environment_id, version)
    ) STRICT
    """,
    "CREATE INDEX environment_bindings_org ON environment_bindings (org_id)",
    "CREATE TRIGGER environment_bindings_never_changed BEFORE UPDATE ON environment_bindings "
    "BEGIN SELECT RAISE(ABORT, 'bindings are added, never changed'); END",
    "CREATE TRIGGER environment_bindings_never_deleted BEFORE DELETE ON environment_bindings "
    "BEGIN SELECT RAISE(ABORT, 'bindings are added, never deleted'); END",
)

# INT-022, CON-01: the External Client App a browser sign-in profile uses. A consumer key
# is not a secret (a public PKCE client has none); only PKCE profiles carry one.
V6: Final[tuple[str, ...]] = (
    "ALTER TABLE connection_profiles ADD COLUMN consumer_key TEXT CHECK (consumer_key IS NULL "
    "OR (method = 'pkce' AND length(consumer_key) BETWEEN 20 AND 256 "
    "AND consumer_key NOT GLOB '*[^0-9A-Za-z._-]*' AND substr(consumer_key, 1, 1) <> '-'))",
)

# INT-115: the client picked last, so the app starts on it. An ID only (ADR-017 keeps IDs
# out of preferences.toml); '' is Unassigned and NULL means nothing picked yet.
V7: Final[tuple[str, ...]] = (
    "ALTER TABLE app_settings ADD COLUMN last_client TEXT CHECK (last_client IS NULL "
    "OR last_client = '' OR (length(last_client) = 39 AND substr(last_client, 1, 7) = 'client_' "
    "AND substr(last_client, 8) NOT GLOB '*[^0-9a-f]*'))",
)

# INT-143, REL-03: strict privacy mode, set on a client or a workspace; either one on makes
# the workspace strict.
V8: Final[tuple[str, ...]] = (
    "ALTER TABLE clients ADD COLUMN strict_privacy INTEGER NOT NULL DEFAULT 0 "
    "CHECK (strict_privacy IN (0, 1))",
    "ALTER TABLE workspaces ADD COLUMN strict_privacy INTEGER NOT NULL DEFAULT 0 "
    "CHECK (strict_privacy IN (0, 1))",
)

# INT-148: whether someone chose an environment's access policy. Rows saved before stay 0,
# so a production left read-only by the old default shows Allow writes.
V9: Final[tuple[str, ...]] = (
    "ALTER TABLE environments ADD COLUMN access_chosen INTEGER NOT NULL DEFAULT 0 "
    "CHECK (access_chosen IN (0, 1))",
)

#: Every migration in order; the schema version is its length.
MIGRATIONS: Final[tuple[tuple[str, ...], ...]] = (V1, V2, V3, V4, V5, V6, V7, V8, V9)
SCHEMA_VERSION: Final = len(MIGRATIONS)
