"""INT-035: the API router, the cost estimate and the budget check (§9.3, ADV-04, BUD-01-05)."""

import datetime as dt

import pytest

from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR, ExitCode, exit_code_for
from dataloaderpp.core import routing
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.load_settings import Adapter, Assignment, LoadSettings
from dataloaderpp.core.models import ExecutionPlan
from dataloaderpp.core.routing import (
    BULK_JOB_REQUESTS,
    DEFAULT_THRESHOLD,
    Allocation,
    BudgetBlockedError,
    BudgetDroppedError,
    BudgetPolicy,
    BudgetState,
    Chooser,
    LimitsUnavailableError,
    LimitValue,
    OrgLimits,
    RoutingInputError,
    check_budget,
    estimate_cost,
    recheck_budget,
    recommend,
    route_settings,
)

NOW = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.UTC)


def _limits(
    requests: tuple[int, int] | None = (100_000, 90_000),
    batches: tuple[int, int] | None = (15_000, 15_000),
    *,
    read_at: dt.datetime = NOW,
) -> OrgLimits:
    values: dict[Allocation, LimitValue] = {}
    if requests is not None:
        values[Allocation.DAILY_API_REQUESTS] = LimitValue(
            maximum=requests[0], remaining=requests[1]
        )
    if batches is not None:
        values[Allocation.DAILY_BULK_API_BATCHES] = LimitValue(
            maximum=batches[0], remaining=batches[1]
        )
    return OrgLimits(values=values, read_at=read_at)


def _line(report: routing.BudgetReport, name: str) -> routing.BudgetLine:
    return next(line for line in report.lines if line.name == name)


# The router.


@pytest.mark.parametrize(
    ("records", "adapter"),
    [
        (0, Adapter.COLLECTIONS),
        (1, Adapter.COLLECTIONS),
        (2_000, Adapter.COLLECTIONS),
        (2_001, Adapter.BULK2),
        (5_000_000, Adapter.BULK2),
    ],
)
def test_router_picks_collections_up_to_the_threshold(records: int, adapter: Adapter) -> None:
    route = recommend(records, "Account", LoadSettings())
    assert route.adapter is adapter
    assert route.records == records
    assert route.threshold == DEFAULT_THRESHOLD == 2_000
    assert route.chosen_by is Chooser.ROUTER
    assert "2,000" in route.reason
    assert route.trade_off


def test_router_threshold_can_be_set() -> None:
    assert recommend(600, "Account", LoadSettings(), threshold=500).adapter is Adapter.BULK2
    assert recommend(500, "Account", LoadSettings(), threshold=500).adapter is Adapter.COLLECTIONS
    with pytest.raises(RoutingInputError):
        recommend(10, "Account", LoadSettings(), threshold=0)
    with pytest.raises(RoutingInputError):
        recommend(-1, "Account", LoadSettings())


def test_user_choice_wins_and_says_so() -> None:
    route = recommend(10, "Account", LoadSettings(), preferred=Adapter.BULK2)
    assert route.adapter is Adapter.BULK2
    assert route.chosen_by is Chooser.USER
    assert "chose" in route.reason
    big = recommend(50_000, "Account", LoadSettings(), preferred=Adapter.COLLECTIONS)
    assert big.adapter is Adapter.COLLECTIONS
    assert big.chosen_by is Chooser.USER


def test_route_carries_the_adapter_gaps() -> None:
    settings = LoadSettings(assignment=Assignment.ACTIVE, duplicate_header=True)
    bulk = recommend(10_000, "Contact", settings)
    assert {gap.code for gap in bulk.gaps} == {
        "duplicate_rules_not_on_bulk",
        "assignment_active_not_on_bulk",
    }
    assert recommend(10, "Contact", settings).gaps == ()


def test_route_settings_bind_the_adapter_into_the_plan_hash() -> None:
    def plan(route: routing.Route) -> ExecutionPlan:
        return ExecutionPlan(
            id="pln_" + "0" * 32,
            artifact_id="art_" + "0" * 32,
            artifact_sha256="a" * 64,
            mapping_sha256="b" * 64,
            target_org_id="00D000000000001AAA",
            target_environment_id="env_" + "0" * 32,
            target_binding_id="bnd_" + "0" * 32,
            target_profile_id="prf_" + "0" * 32,
            operation="insert",
            api_version="62.0",
            settings=(*LoadSettings().to_plan_settings(), *route_settings(route)),
            policy_version="1",
            created_at=NOW,
        )

    small = recommend(10, "Account", LoadSettings())
    assert dict(route_settings(small)) == {
        "route.adapter": "collections",
        "route.chosen_by": "router",
        "route.threshold": "2000",
    }
    forced = recommend(10, "Account", LoadSettings(), preferred=Adapter.BULK2)
    assert plan(small).plan_hash != plan(forced).plan_hash
    assert plan(small).setting("route.adapter") == "collections"


# The estimate (AC-29).


@pytest.mark.parametrize(
    ("records", "batch", "requests"),
    [(0, 200, 0), (1, 200, 1), (200, 200, 1), (201, 200, 2), (2_000, 200, 10), (2_000, 50, 40)],
)
def test_collections_estimate(records: int, batch: int, requests: int) -> None:
    settings = LoadSettings(collections_batch_size=batch)
    route = recommend(records, "Account", settings, preferred=Adapter.COLLECTIONS)
    estimate = estimate_cost(route, settings)
    assert estimate.adapter is Adapter.COLLECTIONS
    assert estimate.api_requests == requests
    assert estimate.bulk_jobs == 0
    assert estimate.bulk_batches == 0
    assert estimate_cost(route, settings, extra_requests=3).api_requests == requests + 3


def test_bulk_job_costs_sixteen_requests() -> None:
    assert BULK_JOB_REQUESTS == 16  # create, upload, close, 10 status checks, 3 result reads


@pytest.mark.parametrize(
    ("records", "per_job", "jobs", "batches"),
    [
        (2_001, 1_000_000, 1, 1),
        (10_000, 1_000_000, 1, 1),
        (10_001, 1_000_000, 1, 2),
        (250_000, 1_000_000, 1, 25),
        (2_500_000, 1_000_000, 3, 250),
        (25_000, 10_000, 3, 3),
        (25_000, 20_000, 2, 3),
    ],
)
def test_bulk_estimate(records: int, per_job: int, jobs: int, batches: int) -> None:
    settings = LoadSettings(bulk_records_per_job=per_job)
    route = recommend(records, "Account", settings, preferred=Adapter.BULK2)
    estimate = estimate_cost(route, settings, extra_requests=2)
    assert estimate.bulk_jobs == jobs
    assert estimate.bulk_batches == batches
    assert estimate.api_requests == jobs * 16 + 2
    assert estimate.bulk_records == records


def test_bulk_estimate_takes_job_sizes_from_the_serializer() -> None:
    settings = LoadSettings()
    route = recommend(30_000, "Account", settings)
    estimate = estimate_cost(route, settings, bulk_jobs=(15_000, 15_000))
    assert estimate.bulk_jobs == 2
    assert estimate.bulk_batches == 4
    assert estimate.api_requests == 32
    with pytest.raises(RoutingInputError):
        estimate_cost(route, settings, bulk_jobs=(15_000, 10_000))
    with pytest.raises(RoutingInputError):
        estimate_cost(route, settings, bulk_jobs=(30_000, 0))
    with pytest.raises(RoutingInputError):
        estimate_cost(route, settings, extra_requests=-1)
    small = recommend(10, "Account", settings)
    with pytest.raises(RoutingInputError):
        estimate_cost(small, settings, bulk_jobs=(10,))


# The budget check.


def test_policy_defaults_and_order() -> None:
    policy = BudgetPolicy()
    assert (policy.warn_below_percent, policy.block_below_percent) == (20, 5)
    with pytest.raises(ValueError, match="BudgetPolicy"):
        BudgetPolicy(warn_below_percent=5, block_below_percent=10)


def test_offline_every_line_is_not_checked() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(10, "Account", settings), settings)
    report = check_budget(estimate, None)
    assert report.state is BudgetState.NOT_CHECKED
    line = _line(report, Allocation.DAILY_API_REQUESTS)
    assert (line.needed, line.remaining, line.left_after) == (1, None, None)
    assert report.limits is None
    assert any("planning aid" in text for text in report.summary_lines())


@pytest.mark.parametrize(
    ("remaining", "needed_records", "state"),
    # maximum 1,000 requests; Collections, 200 per request.
    [
        (1_000, 200, BudgetState.WITHIN),  # 999 left
        (201, 200, BudgetState.WITHIN),  # 200 left: exactly 20% is still within
        (200, 200, BudgetState.WARNING),  # 199 left
        (51, 200, BudgetState.WARNING),  # 50 left: exactly 5% is a warning
        (50, 200, BudgetState.BLOCKED),  # 49 left
        (0, 200, BudgetState.BLOCKED),  # more than remains
    ],
)
def test_budget_states(remaining: int, needed_records: int, state: BudgetState) -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(needed_records, "Account", settings), settings)
    report = check_budget(estimate, _limits(requests=(1_000, remaining)))
    line = _line(report, Allocation.DAILY_API_REQUESTS)
    assert line.state is state
    assert line.maximum == 1_000
    assert line.remaining == remaining
    assert line.left_after == remaining - 1
    assert report.state is state


def test_bulk_plan_checks_batches_too() -> None:
    settings = LoadSettings()
    route = recommend(1_000_000, "Account", settings)
    estimate = estimate_cost(route, settings)
    report = check_budget(estimate, _limits(batches=(15_000, 150)))
    batches = _line(report, Allocation.DAILY_BULK_API_BATCHES)
    assert batches.needed == 100
    assert batches.state is BudgetState.BLOCKED
    assert _line(report, Allocation.DAILY_API_REQUESTS).state is BudgetState.WITHIN
    assert report.state is BudgetState.BLOCKED
    assert report.blocked_names() == (Allocation.DAILY_BULK_API_BATCHES.value,)


def test_collections_plan_has_no_batch_line() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(10, "Account", settings), settings)
    report = check_budget(estimate, _limits(batches=(15_000, 1)))
    assert [line.name for line in report.lines] == [Allocation.DAILY_API_REQUESTS.value]
    assert report.state is BudgetState.WITHIN


def test_missing_allocation_is_not_checked_and_the_plan_ceiling_still_applies() -> None:
    settings = LoadSettings(bulk_records_per_job=20_000_000)
    route = recommend(160_000_000, "Account", settings)
    estimate = estimate_cost(route, settings)
    report = check_budget(estimate, _limits(batches=None))
    assert _line(report, Allocation.DAILY_BULK_API_BATCHES).state is BudgetState.NOT_CHECKED
    records = _line(report, routing.CEILING_BULK_RECORDS)
    assert (records.maximum, records.state) == (150_000_000, BudgetState.BLOCKED)
    batches = _line(report, routing.CEILING_BULK_BATCHES)
    assert batches.needed == 16_000
    assert (batches.maximum, batches.state) == (15_000, BudgetState.BLOCKED)
    assert report.state is BudgetState.BLOCKED


def test_ceilings_within_and_the_batch_ceiling_only_without_the_allocation() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(50_000, "Account", settings), settings)
    with_org = check_budget(estimate, _limits())
    names = [line.name for line in with_org.lines]
    assert routing.CEILING_BULK_RECORDS in names
    assert routing.CEILING_BULK_BATCHES not in names
    assert _line(with_org, routing.CEILING_BULK_RECORDS).state is BudgetState.WITHIN
    offline = check_budget(estimate, None)
    assert _line(offline, routing.CEILING_BULK_BATCHES).state is BudgetState.WITHIN
    assert offline.state is BudgetState.NOT_CHECKED


def test_zero_maximum_blocks_a_plan_that_needs_it() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(10, "Account", settings), settings)
    report = check_budget(estimate, _limits(requests=(0, 0)))
    assert report.state is BudgetState.BLOCKED


def test_report_keeps_the_limits_it_read_and_summarizes() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(10, "Account", settings), settings)
    limits = _limits()
    report = check_budget(estimate, limits)
    assert report.limits == limits
    lines = report.summary_lines()
    assert any(Allocation.DAILY_API_REQUESTS.value in text for text in lines)
    assert any("planning aid" in text for text in lines)


# The check at submit.


def test_recheck_passes_and_stops_on_a_drop() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(2_000, "Account", settings), settings)
    fine = recheck_budget(estimate, _limits(requests=(1_000, 900)), now=NOW)
    assert fine.state is BudgetState.WITHIN
    warn = recheck_budget(estimate, _limits(requests=(1_000, 200)), now=NOW)
    assert warn.state is BudgetState.WARNING
    with pytest.raises(BudgetDroppedError) as error:
        recheck_budget(estimate, _limits(requests=(1_000, 40)), now=NOW)
    assert Allocation.DAILY_API_REQUESTS.value in error.value.message
    assert error.value.report.state is BudgetState.BLOCKED


def test_recheck_refuses_an_old_read() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(10, "Account", settings), settings)
    old = _limits(read_at=NOW - dt.timedelta(minutes=6))
    with pytest.raises(LimitsUnavailableError):
        recheck_budget(estimate, old, now=NOW)
    recheck_budget(estimate, _limits(read_at=NOW - dt.timedelta(minutes=5)), now=NOW)


def test_limits_need_an_aware_time() -> None:
    with pytest.raises(ValueError, match="OrgLimits"):
        OrgLimits(values={}, read_at=dt.datetime(2026, 12, 13))  # noqa: DTZ001


def test_blocked_error_names_the_allocation() -> None:
    settings = LoadSettings()
    estimate = estimate_cost(recommend(10, "Account", settings), settings)
    report = check_budget(estimate, _limits(requests=(100, 1)))
    error = BudgetBlockedError(report)
    assert Allocation.DAILY_API_REQUESTS.value in error.message
    assert error.report is report


def test_every_routing_error_has_an_exit_code() -> None:
    import inspect

    classes = [
        cls
        for _, cls in inspect.getmembers(routing, inspect.isclass)
        if issubclass(cls, DataLoaderError) and cls is not DataLoaderError
    ]
    assert len(classes) >= 7
    assert [cls.__name__ for cls in classes if cls.code not in EXIT_FOR_ERROR] == []
    assert EXIT_FOR_ERROR["budget_blocked"] is ExitCode.BUDGET_BLOCKED
    assert EXIT_FOR_ERROR["budget_dropped"] is ExitCode.BUDGET_BLOCKED
    report = check_budget(
        estimate_cost(recommend(1, "Account", LoadSettings()), LoadSettings()), None
    )
    assert exit_code_for(BudgetDroppedError(report)) is ExitCode.BUDGET_BLOCKED
