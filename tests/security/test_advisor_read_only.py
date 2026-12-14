"""INT-041: the advisor only reads (ADV-09, AC-35).

The connected path runs over a fake transport that fails on any method but GET, and no
advisor module imports the plan service, a serializer or anything that could submit.
"""

import ast
import json
from pathlib import Path

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.connectors.salesforce.limits import LimitsClient
from dataloaderpp.connectors.salesforce.schema.client import DescribeClient, HttpReply
from dataloaderpp.core.advisor import Mode, parse_scenario
from dataloaderpp.core.schema import ObjectDescribe

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "dataloaderpp"
FIXTURES = ROOT / "tests" / "fixtures"
FORBIDDEN = (
    "dataloaderpp.application.plans",
    "dataloaderpp.core.plans",
    "dataloaderpp.engines.serialization",
    "dataloaderpp.application.jobs",
    "dataloaderpp.connectors",
    "dataloaderpp.infrastructure",
)


def _describe(name: str, fields: list[dict[str, object]]) -> bytes:
    return json.dumps({"name": name, "label": name, "fields": fields}).encode()


def _field(name: str, **extra: object) -> dict[str, object]:
    return {"name": name, "label": name, "type": "string", **extra}


class GetOnlyTransport:
    """Answers GET; any other method fails the test."""

    def __init__(self) -> None:
        self.paths: list[str] = []

    def get(self, path: str) -> HttpReply:
        self.paths.append(path)
        if path.endswith("/limits/"):
            return HttpReply(200, (FIXTURES / "limits" / "limits.json").read_bytes())
        if "/sobjects/Account/" in path:
            return HttpReply(
                200,
                _describe(
                    "Account",
                    [_field("Name"), _field("Legacy_Key__c", externalId=True, unique=True)],
                ),
            )
        if "/sobjects/Contact/" in path:
            return HttpReply(
                200,
                _describe(
                    "Contact",
                    [
                        _field("LastName"),
                        _field("AccountId", type="reference", referenceTo=["Account"]),
                    ],
                ),
            )
        return HttpReply(404, b"")

    def _refuse(self, *args: object, **kwargs: object) -> HttpReply:
        raise AssertionError("the advisor sent something other than GET")

    post = put = patch = delete = request = _refuse


class Reader:
    def __init__(self, client: DescribeClient) -> None:
        self.client = client

    def describe(self, object_name: str) -> ObjectDescribe:
        return self.client.object_describe(object_name)


def test_connected_advice_only_reads() -> None:
    http = GetOnlyTransport()
    service = AdvisorService(
        describes=Reader(DescribeClient(http, "62.0")), limits=LimitsClient(http, "62.0")
    )
    scenario = parse_scenario((FIXTURES / "advisor" / "accounts-contacts.json").read_bytes())
    advice = service.advise(scenario)
    assert advice.mode is Mode.CONNECTED
    assert http.paths
    assert all(path.startswith("/services/data/v62.0/") for path in http.paths)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_no_advisor_module_can_reach_a_writer() -> None:
    files = [SRC / "core" / "advisor.py", *sorted((SRC / "application" / "advisor").glob("*.py"))]
    assert len(files) >= 3
    for path in files:
        bad = [name for name in _imports(path) if any(name.startswith(f) for f in FORBIDDEN)]
        assert bad == [], path.name
