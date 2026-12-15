"""Read which org and user a session reached (INT-021; CON-04).

The org comes from its own ``Organization`` record, never from the host name: sandbox
status from ``IsSandbox``, Developer Edition from ``OrganizationType``, scratch orgs from
``TrialExpirationDate``. The user ID is looked up by the username `sf org display` gave,
the way `sf org display user` does it. The newest API version the org offers is used,
60.0 at least.
"""

from __future__ import annotations

import json
import ssl
from collections.abc import Mapping
from typing import Final
from urllib.parse import quote

from dataloaderpp.connectors.salesforce.schema.client import HttpGet, HttpReply
from dataloaderpp.core.bindings import (
    OrgIdentity,
    VerifiedType,
    canonical_org_id,
    canonical_user_id,
    verified_type_of,
)
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError
from dataloaderpp.core.signin import (
    SalesforceAuthError,
    SalesforceReplyError,
    SalesforceUnreachableError,
    SfCliFailedError,
)

ORG_QUERY: Final = (
    "SELECT Id, IsSandbox, OrganizationType, TrialExpirationDate FROM Organization LIMIT 1"
)
MAX_ANSWER_BYTES: Final = 4 * 1024 * 1024
_UNAUTHORIZED: Final = 401
_FORBIDDEN: Final = 403


def soql_quote(value: str) -> str:
    """``value`` as a SOQL string literal: backslashes and single quotes escaped."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _unreadable() -> SalesforceReplyError:
    return SalesforceReplyError("Salesforce sent an answer DataLoader++ couldn't read.")


def _get(http: HttpGet, path: str) -> object:
    try:
        reply: HttpReply = http.get(path)
    except ssl.SSLCertVerificationError:
        msg = (
            "Salesforce's certificate couldn't be checked against this computer's trusted "
            "certificates. On a company network, your IT team's root certificate must be in "
            "the operating system's certificate store."
        )
        raise SalesforceUnreachableError(msg) from None
    except OSError:
        msg = "Salesforce couldn't be reached. Check the network connection and try again."
        raise SalesforceUnreachableError(msg) from None
    if reply.status == _UNAUTHORIZED:
        raise SalesforceAuthError
    if reply.status == _FORBIDDEN:
        msg = "Salesforce refused the request (HTTP 403). The user may need API access."
        raise SalesforceReplyError(msg)
    if reply.status != 200:
        msg = f"Salesforce answered with HTTP {reply.status}."
        raise SalesforceReplyError(msg)
    if len(reply.body) > MAX_ANSWER_BYTES:
        raise _unreadable()
    try:
        return json.loads(reply.body.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        raise _unreadable() from None


def _newest_version(http: HttpGet) -> ApiVersion:
    data = _get(http, "/services/data/")
    if not isinstance(data, list):
        raise _unreadable()
    versions: list[ApiVersion] = []
    for item in data:
        text = item.get("version") if isinstance(item, Mapping) else None
        try:
            versions.append(ApiVersion(str(text)))
        except UnsupportedApiVersionError:
            continue
    if not versions:
        raise _unreadable()
    newest = max(versions)
    if newest < ApiVersion(MIN_API_VERSION):
        msg = f"This org offers API version {newest} at most; DataLoader++ needs {MIN_API_VERSION}."
        raise UnsupportedApiVersionError(msg)
    return newest


def _records(http: HttpGet, version: ApiVersion, soql: str) -> list[Mapping[str, object]]:
    data = _get(http, f"/services/data/v{version}/query?q={quote(soql, safe='')}")
    records = data.get("records") if isinstance(data, Mapping) else None
    if not isinstance(records, list) or not all(isinstance(r, Mapping) for r in records):
        raise _unreadable()
    return records


def _org(http: HttpGet, version: ApiVersion) -> tuple[str, VerifiedType, str]:
    """The org's canonical ID, verified type and organization type, from its own record."""
    org_rows = _records(http, version, ORG_QUERY)
    if len(org_rows) != 1:
        raise _unreadable()
    org = org_rows[0]
    is_sandbox, organization_type = org.get("IsSandbox"), org.get("OrganizationType")
    trial = org.get("TrialExpirationDate")
    if (
        not isinstance(is_sandbox, bool)
        or not isinstance(organization_type, str)
        or not (trial is None or isinstance(trial, str))
    ):
        raise _unreadable()
    try:
        org_id = canonical_org_id(org.get("Id"))
        verified = verified_type_of(
            is_sandbox=is_sandbox, organization_type=organization_type, trial_expiration=trial
        )
    except ValueError:
        raise _unreadable() from None
    return org_id, verified, organization_type


def _identity(
    org: tuple[str, VerifiedType, str],
    *,
    user_id: str,
    version: ApiVersion,
    instance_url: str,
) -> OrgIdentity:
    org_id, verified, organization_type = org
    try:
        return OrgIdentity(
            org_id=org_id,
            user_id=user_id,
            verified_type=verified,
            organization_type=organization_type,
            api_version=str(version),
            instance_url=instance_url,
        )
    except ValueError:
        raise _unreadable() from None


def read_identity(
    http: HttpGet, *, username: str, expected_org_id: str, instance_url: str
) -> OrgIdentity:
    """The org and user ``http`` is signed in to; the org must be ``expected_org_id``."""
    version = _newest_version(http)
    org = _org(http, version)
    if org[0] != canonical_org_id(expected_org_id):
        msg = (
            "Salesforce reported a different org than the Salesforce CLI did, so the "
            "sign-in was not used."
        )
        raise SfCliFailedError(msg)
    users = _records(
        http,
        version,
        f"SELECT Id FROM User WHERE Username = {soql_quote(username)} LIMIT 2",  # noqa: S608 - SOQL literal escaped by soql_quote
    )
    if len(users) != 1:
        msg = "Salesforce did not find exactly one user for this sign-in."
        raise SalesforceReplyError(msg)
    try:
        user_id = canonical_user_id(users[0].get("Id"))
    except ValueError:
        raise _unreadable() from None
    return _identity(org, user_id=user_id, version=version, instance_url=instance_url)


def read_identity_for_user(
    http: HttpGet, *, user_id: str, expected_org_id: str, instance_url: str
) -> OrgIdentity:
    """The org and user a browser sign-in reached (INT-022). The user ID comes from the
    token answer's identity URL; the org's own record must be that URL's org, and the user
    must exist there and be active."""
    expected_user = canonical_user_id(user_id)
    version = _newest_version(http)
    org = _org(http, version)
    if org[0] != canonical_org_id(expected_org_id):
        msg = (
            "Salesforce reported a different org than the sign-in named, so the sign-in "
            "was not used."
        )
        raise SalesforceReplyError(msg)
    users = _records(
        http,
        version,
        f"SELECT Id, IsActive FROM User WHERE Id = {soql_quote(expected_user)} LIMIT 2",  # noqa: S608 - SOQL literal escaped by soql_quote
    )
    if len(users) != 1:
        msg = "Salesforce did not find the signed-in user in this org."
        raise SalesforceReplyError(msg)
    row = users[0]
    try:
        found = canonical_user_id(row.get("Id"))
    except ValueError:
        raise _unreadable() from None
    if found != expected_user:
        raise _unreadable()
    if row.get("IsActive") is not True:
        msg = "The signed-in Salesforce user is not active, so the sign-in was not used."
        raise SalesforceReplyError(msg)
    return _identity(org, user_id=found, version=version, instance_url=instance_url)
