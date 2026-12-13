# Libraries and shared packages

Read this when other projects import the package, whatever its profile. It also applies to an application that exposes a Python API to a sibling project.

## The public API

- **Name it.** One module (for example `my_project.api`) holds everything callers may import, with an explicit `__all__`. Everything else is internal, and callers must not reach into it.
- **Callers import from the public module only.** That includes exceptions: re-export them there, so a caller never imports `my_project.errors` or another internal module.
- **Results and errors are part of the API.** Return typed models, and raise typed exceptions that each carry a stable machine-readable `code`. Changing a field name or a code is a breaking change.
- **No side effects on import.** Importing the package must not read configuration, open files, start threads, configure logging or import a heavy optional dependency.
- **A library never configures logging and never prints.** Use `logging.getLogger(__name__)` and let the application decide where logs go.

## Typing

- **Ship `py.typed`.** Without the marker, a consumer's strict type checker treats the whole package as untyped and has to add overrides to work around it.
- Keep public signatures precise: no `Any`, no bare `dict`, `collections.abc` types for parameters.
- Run the type checker over the package and over a small consumer snippet that imports the public API.

## Versioning and change

- **Semantic versioning for the public API.** A patch fixes, a minor adds, a major removes or changes. State the version from which the API is stable.
- **Prefer additive change.** Add a field, a parameter with a default, or a new function. Never repurpose an existing name.
- **Deprecate before removing.** Mark the old name with `warnings.deprecated`, keep it working for at least one minor release, and say what replaces it.
- **One source for the version.** Declare it in `pyproject.toml` and read it with `importlib.metadata.version` if the code needs it.
- **A changelog with upgrade notes.** Each release lists what was added, changed and removed, and what a consumer must do. Call out anything that makes the first run after upgrading behave differently (a re-index, a migration, a new default).

## Dependencies

- **A library declares ranges, an application locks.** Give lower bounds you have tested, and cap only where a known break exists. The library's own `uv.lock` is for its development and CI, not for consumers.
- **Keep the core light.** Anything not needed by every consumer is an extra, imported lazily inside the function that uses it, with an error that names the install command when it is missing.
- **Test with and without each extra** in CI.

## Depending on a sibling package that is not published

While two of your own packages are developed together:

- Declare the normal requirement with a range (`sibling>=0.3,<0.4`) in `[project] dependencies`.
- Point uv at the source for development with `[tool.uv.sources]`, pinned to a **commit**, not a branch:

  ```toml
  [project]
  dependencies = ["sibling>=0.3,<0.4"]

  [tool.uv.sources]
  sibling = { git = "https://example.invalid/org/sibling", rev = "<full commit sha>" }
  ```

- Know the limit: a git source does not go into wheel metadata. `uv build --no-sources` proves the package builds without it, and installing that wheel elsewhere needs the sibling supplied separately. For anything beyond a small team, publish wheels to an internal index.
- When the sibling releases a new minor version, widening the range is a deliberate, reviewed change. Read its changelog first.
- CI needs read access to the sibling's repository. Store that as a secret with the narrowest scope, and fail with a clear message when it is absent.
- Record the release route (git pin now, internal index later) as a decision.

## Contract tests between the two

- **Call only the sibling's public API**, from one adapter module. Enforce it with an import contract.
- **Keep an in-memory fake** of the sibling for fast unit tests, and run the same contract cases against the fake and the real package so the fake cannot drift.
- **Map the sibling's errors in one place** to your own error types and exit codes.
- Add a test that fails when the installed sibling's version falls outside the declared range.

## Release checklist

- [ ] Public API changes are additive, or the major version changed.
- [ ] `py.typed` is in the built wheel.
- [ ] The changelog has the release's entry and its upgrade notes.
- [ ] `uv build --no-sources` passes, and the wheel installs into a clean environment and imports.
- [ ] Tests pass with no extras and with every extra.
- [ ] Consumers that pin a range have been told if the range must change.
