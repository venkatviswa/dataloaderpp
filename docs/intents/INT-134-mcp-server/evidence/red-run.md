# INT-134 test runs

Dec 25, 2026, Linux.

The tool table and server were written together with `tests/unit/test_mcp_server.py` and `tests/security/test_mcp_cannot_load.py`; the first run passed (25 tests), so there is no red run for those.

Two gaps then showed up when the server was run by hand over stdio (`dlpp mcp serve` fed four messages):

1. `tools/list` and `tools/call` answers carried `resultType`, `ttlMs` and `cacheScope`, fields of the 2026-07-28 stateless protocol that the handshake versions don't define. The server now drops them; `test_answers_hold_only_handshake_fields`.
2. `list_workspaces` with no arguments reached `dlpp` and failed with "Give exactly one of --client and --unassigned". Every scoped tool now has an `unassigned` flag and refuses, before running anything, a call that gives neither or both; `test_unassigned_workspaces_are_reached_with_the_flag` and two cases in `test_bad_calls_are_refused_and_nothing_runs`.

`tests/gui/test_help_menu.py::test_the_notices_cover_every_runtime_library` failed once mcp-types was added (red), and passed after NOTICE named it and the help copy was refreshed (green).

Final targeted run: 29 MCP tests, 20 help and CLI coverage tests, the CLI security tests: all passed.
