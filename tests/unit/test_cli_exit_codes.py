"""INT-008: the exit-code table is fixed and every typed error maps to a code (ADR-0020)."""

import importlib
import inspect
import pkgutil
from collections.abc import Iterator

import pytest

import dataloaderpp
from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR, ExitCode, exit_code_for
from dataloaderpp.core import (
    errors,
    imports,
    preferences,
    profiling,
    recipes,
    registry,
    transforms,
    workspace,
)
from dataloaderpp.core.errors import (
    ApprovalMismatchError,
    ContractError,
    DataLoaderError,
    InvalidTransitionError,
)


def test_table_matches_adr_0020() -> None:
    assert {code.name: code.value for code in ExitCode} == {
        "SUCCESS": 0,
        "FINDINGS": 1,
        "USAGE": 2,
        "REFUSED": 3,
        "INTERNAL": 4,
        "VALIDATION_BLOCKED": 10,
        "PRIVACY_GATE_BLOCKED": 11,
        "IDENTITY_MISMATCH": 12,
        "BUDGET_BLOCKED": 13,
        "APPROVAL_REQUIRED": 14,
        "PARTIAL": 20,
        "UNKNOWN_OUTCOME": 21,
    }


def test_every_typed_error_has_an_exit_code() -> None:
    classes = [
        cls
        for module in (
            errors,
            imports,
            preferences,
            profiling,
            recipes,
            registry,
            transforms,
            workspace,
        )
        for _, cls in inspect.getmembers(module, inspect.isclass)
        if issubclass(cls, DataLoaderError)
    ]
    assert classes
    missing = [cls.__name__ for cls in classes if cls.code not in EXIT_FOR_ERROR]
    assert missing == []


def _subclasses(cls: type[DataLoaderError]) -> Iterator[type[DataLoaderError]]:
    for sub in cls.__subclasses__():
        yield sub
        yield from _subclasses(sub)


def test_every_error_in_the_package_has_an_exit_code() -> None:
    """0.4.0 review: every typed error anywhere in the package (but the window) maps to a
    code, so none falls through to 4 as an internal error."""
    for found in pkgutil.walk_packages(dataloaderpp.__path__, "dataloaderpp."):
        name = found.name
        if name.startswith("dataloaderpp.ui") or name.endswith("__main__"):
            continue
        importlib.import_module(name)
    missing = sorted(
        {
            f"{cls.__module__}.{cls.__name__}: {cls.code}"
            for cls in _subclasses(DataLoaderError)
            if cls.__module__.startswith("dataloaderpp.")
            and not cls.__module__.startswith("dataloaderpp.ui")
            and cls.code not in EXIT_FOR_ERROR
        }
    )
    assert missing == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ContractError("Artifact", ()), ExitCode.REFUSED),
        (ApprovalMismatchError("No approval."), ExitCode.APPROVAL_REQUIRED),
        (InvalidTransitionError("Draft", "Running"), ExitCode.INTERNAL),
        (DataLoaderError("Something failed."), ExitCode.INTERNAL),
        (preferences.InvalidSettingError("DLPP_CLI_OUTPUT"), ExitCode.USAGE),
        (registry.RegistryConflictError("Clash."), ExitCode.REFUSED),
        (registry.RegistryNotFoundError("client"), ExitCode.REFUSED),
        (registry.RegistryArchivedError("client"), ExitCode.REFUSED),
        (registry.RegistryVersionError(2, 1), ExitCode.INTERNAL),
        (workspace.WorkspaceScopeError(), ExitCode.REFUSED),
        (workspace.WorkspaceMismatchError(), ExitCode.REFUSED),
        (workspace.WorkspaceVersionError(2, 1), ExitCode.INTERNAL),
        (workspace.ArtifactIntegrityError(), ExitCode.REFUSED),
        (RuntimeError("anything"), ExitCode.INTERNAL),
    ],
)
def test_exit_code_for(error: BaseException, expected: ExitCode) -> None:
    assert exit_code_for(error) is expected


def test_unmapped_error_code_is_internal() -> None:
    class NewError(DataLoaderError):
        code = "not_in_the_table"

    assert exit_code_for(NewError("x")) is ExitCode.INTERNAL


def test_schema_errors_have_exit_codes() -> None:
    """INT-032: the read commands meet these errors; none falls through to 4."""
    from dataloaderpp.application.environments import EnvironmentNotBoundError
    from dataloaderpp.core import schema

    classes = [
        cls
        for _, cls in inspect.getmembers(schema, inspect.isclass)
        if issubclass(cls, DataLoaderError) and cls is not DataLoaderError
    ]
    assert len(classes) >= 7
    missing = [cls.__name__ for cls in classes if cls.code not in EXIT_FOR_ERROR]
    assert missing == []
    assert EXIT_FOR_ERROR["schema_object_not_found"] is ExitCode.REFUSED
    assert EXIT_FOR_ERROR[EnvironmentNotBoundError.code] is ExitCode.REFUSED
