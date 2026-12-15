"""INT-032: fake orgs for the connected read commands (no network)."""

from collections.abc import Sequence
from pathlib import Path

from dataloaderpp.connectors.salesforce.schema import HttpReply
from dataloaderpp.core.bindings import OrgIdentity, canonical_org_id, canonical_user_id
from tests.unit._signin_fakes import identity

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
VERSION = "66.0"
BASE = f"/services/data/v{VERSION}"
SOURCE_ORG = canonical_org_id("00DDn0000000Src")
TARGET_ORG = canonical_org_id("00DDn0000000Tgt")
SOURCE_USER = canonical_user_id("005Dn0000000Sus")
TARGET_USER = canonical_user_id("005Dn0000000Tus")

WORK_DESCRIBE = (
    b'{"name": "Work__c", "label": "Work", "keyPrefix": "a01", "custom": true,'
    b' "createable": true, "updateable": true, "queryable": true, "deletable": true,'
    b' "recordTypeInfos": [], "childRelationships": [], "fields": ['
    b'{"name": "Id", "label": "Id", "type": "id", "length": 18, "createable": false,'
    b' "updateable": false, "nillable": false},'
    b'{"name": "Name", "label": "Name", "type": "string", "length": 80, "createable": true,'
    b' "updateable": true, "nillable": true},'
    b'{"name": "OwnerId", "label": "Owner", "type": "reference", "length": 18,'
    b' "referenceTo": ["User", "Group"], "relationshipName": "Owner", "createable": true,'
    b' "updateable": true, "nillable": false, "defaultedOnCreate": true}]}'
)


class FakeOrgHttp:
    """One org's REST answers; records every request as (method, path, headers)."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, tuple[tuple[str, str], ...]]] = []
        self.unchanged = True
        self.routes: dict[str, bytes] = {
            f"{BASE}/sobjects/": (FIXTURES / "schema" / "global.json").read_bytes(),
            f"{BASE}/sobjects/Account/describe/": (
                FIXTURES / "schema" / "account.json"
            ).read_bytes(),
            f"{BASE}/sobjects/Case/describe/": (FIXTURES / "schema" / "case.json").read_bytes(),
            f"{BASE}/sobjects/Work__c/describe/": WORK_DESCRIBE,
            f"{BASE}/limits/": (FIXTURES / "limits" / "limits.json").read_bytes(),
        }

    @property
    def reads(self) -> list[str]:
        return [path for _, path, _ in self.requests]

    def get(self, path: str) -> HttpReply:
        self.requests.append(("GET", path, ()))
        body = self.routes.get(path)
        if body is None:
            return HttpReply(404, b'[{"errorCode": "NOT_FOUND"}]')
        return HttpReply(200, body)

    def send(
        self, method: str, path: str, body: bytes, *, headers: Sequence[tuple[str, str]]
    ) -> HttpReply:
        assert method == "GET"
        assert body == b""
        self.requests.append((method, path, tuple(headers)))
        if self.unchanged:
            return HttpReply(304, b"")
        found = self.routes.get(path)
        return HttpReply(200, found) if found is not None else HttpReply(404, b"[]")


class ReadSession:
    def __init__(self, found: OrgIdentity, http: FakeOrgHttp) -> None:
        self.found = found
        self.http = http

    def identity(self) -> OrgIdentity:
        return self.found


class ReadOpener:
    """Two fake orgs by `sf` alias: `source-dev` and `target-dev`."""

    def __init__(self) -> None:
        self.http = {"source-dev": FakeOrgHttp(), "target-dev": FakeOrgHttp()}
        self.found = {
            "source-dev": identity(org_id=SOURCE_ORG, user_id=SOURCE_USER),
            "target-dev": identity(org_id=TARGET_ORG, user_id=TARGET_USER),
        }
        self.targets: list[str] = []

    def open_sf_cli(self, target: str) -> ReadSession:
        self.targets.append(target)
        return ReadSession(self.found[target], self.http[target])
