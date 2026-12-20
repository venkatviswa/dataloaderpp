"""INT-039: Bulk 2.0 query contracts and polling policy (§9.3). Synthetic only."""

import pytest

from dataloaderpp.core import bulk_query
from dataloaderpp.core.bulk_query import (
    MAX_SOQL_CHARS,
    QueryJob,
    QueryJobState,
    QueryOperation,
    QueryPolicy,
    QueryRequest,
    ResultPage,
    poll_delays,
)
from dataloaderpp.core.errors import DataLoaderError

JOB_ID = "750R0000000zLfWIAU"


def test_operations_use_salesforce_names() -> None:
    assert QueryOperation.QUERY.value == "query"
    assert QueryOperation.QUERY_ALL.value == "queryAll"
    assert "deleted" in (QueryOperation.__doc__ or "")


def test_job_states_are_salesforce_states() -> None:
    assert {s.value for s in QueryJobState} == {
        "UploadComplete",
        "InProgress",
        "JobComplete",
        "Failed",
        "Aborted",
    }
    assert QueryJobState.JOB_COMPLETE.finished
    assert QueryJobState.FAILED.finished
    assert not QueryJobState.IN_PROGRESS.finished


def test_request_defaults_and_checks() -> None:
    request = QueryRequest(soql="SELECT Id FROM Contact")
    assert request.operation is QueryOperation.QUERY
    assert request.page_size is None
    QueryRequest(soql="  select Id, Name from Account  ", page_size=50_000)


@pytest.mark.parametrize(
    "fields",
    [
        {"soql": ""},
        {"soql": "DELETE FROM Contact"},
        {"soql": "UPDATE Contact SET x = 1"},
        {"soql": "SELECT Id FROM Contact\x00"},
        {"soql": "S" * (MAX_SOQL_CHARS + 1)},
        {"soql": "SELECT Id FROM Contact", "page_size": 0},
        {"soql": "SELECT Id FROM Contact", "page_size": 1_000_001},
        {"soql": "SELECT Id FROM Contact", "operation": "hardDelete"},
        {"soql": "SELECT Id FROM Contact", "extra": 1},
    ],
)
def test_bad_requests_are_refused_without_quoting(fields: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="QueryRequest") as caught:
        QueryRequest(**fields)  # type: ignore[arg-type]
    assert "Contact" not in str(caught.value)


def test_job_id_is_checked() -> None:
    job = QueryJob(id=JOB_ID, state=QueryJobState.UPLOAD_COMPLETE)
    assert job.records_processed == 0
    QueryJob(id="750R0000000zLfW", state=QueryJobState.IN_PROGRESS)
    for bad in ("001R0000000zLfWIAU", "750/../../x", "750R0000000zLfWIA"):
        with pytest.raises(ValueError, match="QueryJob"):
            QueryJob(id=bad, state=QueryJobState.IN_PROGRESS)


def test_result_page() -> None:
    page = ResultPage(body=b"Id\n1\n", locator="MTAwMDA", records=1)
    assert page.locator == "MTAwMDA"
    assert ResultPage(body=b"", locator=None, records=0).locator is None
    with pytest.raises(ValueError, match="ResultPage"):
        ResultPage(body=b"", locator="not/safe", records=0)


def test_policy_delays_double_to_the_cap() -> None:
    policy = QueryPolicy()
    assert policy.first_poll_seconds == 1
    assert policy.max_poll_seconds == 30
    assert policy.timeout_seconds == 3600
    assert policy.max_pages == 10_000
    assert policy.max_page_bytes == 256 * 1024 * 1024
    delays = poll_delays(policy)
    assert [next(delays) for _ in range(8)] == [1, 2, 4, 8, 16, 30, 30, 30]
    with pytest.raises(ValueError, match="QueryPolicy"):
        QueryPolicy(first_poll_seconds=10, max_poll_seconds=5)


def test_errors_have_codes_and_author_messages() -> None:
    codes = {
        bulk_query.QueryInputError: "bulk_query_input_invalid",
        bulk_query.QueryRefusedError: "bulk_query_refused",
        bulk_query.QueryAccessDeniedError: "bulk_query_access_denied",
        bulk_query.QueryFetchError: "bulk_query_fetch_failed",
        bulk_query.QueryJobFailedError: "bulk_query_failed",
        bulk_query.QueryJobAbortedError: "bulk_query_aborted",
        bulk_query.QueryTimeoutError: "bulk_query_timeout",
        bulk_query.QueryResponseInvalidError: "bulk_query_response_invalid",
        bulk_query.QueryIncompleteError: "bulk_query_incomplete",
    }
    for error, code in codes.items():
        assert issubclass(error, DataLoaderError)
        assert error.code == code
    refused = bulk_query.QueryRefusedError(400, "MALFORMED_QUERY")
    assert "MALFORMED_QUERY" in str(refused)
    assert "400" in str(refused)
    assert "error code" not in str(bulk_query.QueryRefusedError(400, None))


def test_the_port_has_four_methods() -> None:
    assert {"create", "status", "page", "abort"} <= set(dir(bulk_query.BulkQuerySource))


# -- INT-123 -------------------------------------------------------------------------


def test_order_by_or_limit_on_a_large_job_gets_the_chunking_hint() -> None:
    hint = bulk_query.chunking_hint(ordered=True, limited=False, expected_rows=1_284_330)
    assert hint is not None
    assert "ORDER BY" in hint
    assert "chunks" in hint
    both = bulk_query.chunking_hint(ordered=True, limited=True, expected_rows=500_000)
    assert both is not None
    assert "ORDER BY and LIMIT" in both
    assert bulk_query.chunking_hint(ordered=False, limited=False, expected_rows=10**7) is None
    small = bulk_query.LARGE_JOB_ROWS - 1
    assert bulk_query.chunking_hint(ordered=True, limited=True, expected_rows=small) is None
    assert bulk_query.chunking_hint(ordered=True, limited=False, expected_rows=None) is not None


def test_a_job_may_say_whether_it_splits_into_chunks() -> None:
    job = QueryJob(id=JOB_ID, state=QueryJobState.IN_PROGRESS)
    assert job.pk_chunking is None
    assert QueryJob(id=JOB_ID, state=QueryJobState.IN_PROGRESS, pk_chunking=True).pk_chunking


def test_the_app_reads_query_pages_up_to_a_gigabyte() -> None:
    assert bulk_query.QUERY_PAGE_BYTES == 1024**3
