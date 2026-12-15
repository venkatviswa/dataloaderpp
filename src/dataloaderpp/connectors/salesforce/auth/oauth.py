"""The token endpoint client for browser sign-in (INT-022; CON-01, CON-02, CON-03, CON-10).

It exchanges the authorization code (with the PKCE verifier) and refreshes the session,
on the login host only: ``https`` on Salesforce's own domains, through ``HTTPS_PROXY`` when
set, with the operating system's trust store (the TLS context comes from the composition
root). There is no client secret; the consumer key is a public client ID.

The answer is checked before anything in it is used: a Bearer token, an ``https``
instance on Salesforce's domains, and an identity URL on Salesforce's domains whose path
names an org and a user. A refresh token is revoked best effort when a sign-in is not
kept.
"""

from __future__ import annotations

import http.client
import json
import re
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlencode, urlsplit

from dataloaderpp.connectors.salesforce.auth.sf_cli import BLOCKED_WORDS
from dataloaderpp.connectors.salesforce.transport import (
    ConnectionFactory,
    https_connection,
    instance_host,
    open_connection,
    proxy_for,
)
from dataloaderpp.core.bindings import canonical_org_id, canonical_user_id
from dataloaderpp.core.signin import (
    BrowserSignInExpiredError,
    ConnectedAppBlockedError,
    SalesforceReplyError,
    SalesforceUnreachableError,
    SignInRefusedError,
)

TOKEN_PATH: Final = "/services/oauth2/token"  # noqa: S105 - an endpoint path, not a secret
REVOKE_PATH: Final = "/services/oauth2/revoke"
FORM: Final = "application/x-www-form-urlencoded"
MAX_ANSWER_BYTES: Final = 1024 * 1024
TIMEOUT_SECONDS: Final = 60.0
_TOKEN: Final = re.compile(r"[!-~]{20,4096}")
_ID_PATH: Final = re.compile(
    r"/id/([A-Za-z0-9]{15}|[A-Za-z0-9]{18})/([A-Za-z0-9]{15}|[A-Za-z0-9]{18})"
)
_OK: Final = 200


@dataclass(frozen=True, slots=True)
class TokenGrant:
    """A checked token endpoint answer. The tokens are never shown."""

    access_token: str
    refresh_token: str | None
    instance_url: str
    org_id: str
    user_id: str
    identity_host: str

    def __repr__(self) -> str:
        return (
            f"TokenGrant(instance_url={self.instance_url!r}, "
            f"identity_host={self.identity_host!r}, <tokens hidden>)"
        )


def _bad(what: str) -> SalesforceReplyError:
    return SalesforceReplyError(
        f"Salesforce's sign-in answer had {what}, so the sign-in was not used."
    )


def _identity(value: object) -> tuple[str, str, str]:
    if not isinstance(value, str) or len(value) > 2048:
        raise _bad("no usable identity URL")
    parts = urlsplit(value)
    host = instance_host(f"{parts.scheme}://{parts.netloc}")
    match = _ID_PATH.fullmatch(parts.path)
    if match is None or parts.query or parts.fragment:
        raise _bad("an identity URL in an unexpected shape")
    try:
        return host, canonical_org_id(match.group(1)), canonical_user_id(match.group(2))
    except ValueError:
        raise _bad("an identity URL that doesn't name an org and a user") from None


def parse_grant(payload: object, *, need_refresh: bool) -> TokenGrant:
    """A checked ``TokenGrant`` from the token endpoint's JSON answer."""
    if not isinstance(payload, Mapping):
        raise _bad("an unexpected shape")
    token_type = payload.get("token_type", "Bearer")
    if not isinstance(token_type, str) or token_type.lower() != "bearer":
        raise _bad("a token type other than Bearer")
    access = payload.get("access_token")
    if not isinstance(access, str) or not _TOKEN.fullmatch(access):
        raise _bad("no usable access token")
    refresh = payload.get("refresh_token")
    if refresh is not None and (not isinstance(refresh, str) or not _TOKEN.fullmatch(refresh)):
        raise _bad("an unusable refresh token")
    if refresh is None and need_refresh:
        raise SignInRefusedError(
            hint=(
                "Salesforce gave no refresh token. The External Client App's OAuth scopes "
                "must include refresh_token (Perform requests at any time) as well as api."
            )
        )
    instance = payload.get("instance_url")
    if not isinstance(instance, str):
        raise _bad("no instance URL")
    host = instance_host(instance.rstrip("/"))
    identity_host, org_id, user_id = _identity(payload.get("id"))
    return TokenGrant(
        access_token=access,
        refresh_token=refresh,
        instance_url=f"https://{host}",
        org_id=org_id,
        user_id=user_id,
        identity_host=identity_host,
    )


class OAuthClient:
    """POSTs to one login host's token and revoke endpoints."""

    def __init__(
        self,
        login_url: str,
        ssl_context: ssl.SSLContext,
        *,
        connection_factory: ConnectionFactory | None = None,
        environ: Mapping[str, str] | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._host = instance_host(login_url.rstrip("/"))
        self._context = ssl_context
        self._factory = connection_factory or https_connection
        self._proxy = proxy_for(environ or {}, self._host)
        self._timeout = timeout

    def __repr__(self) -> str:
        return f"OAuthClient(host={self._host!r})"

    @property
    def host(self) -> str:
        return self._host

    @property
    def login_url(self) -> str:
        return f"https://{self._host}"

    def exchange_code(
        self, *, code: str, consumer_key: str, redirect_uri: str, verifier: str
    ) -> TokenGrant:
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": consumer_key,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        }
        return parse_grant(self._token(form, refreshing=False), need_refresh=True)

    def refresh(self, *, consumer_key: str, refresh_token: str) -> TokenGrant:
        form = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": consumer_key,
        }
        return parse_grant(self._token(form, refreshing=True), need_refresh=False)

    def revoke(self, token: str) -> bool:
        """Revoke ``token``, best effort: True if Salesforce accepted it, never raises."""
        try:
            status, _ = self._post(REVOKE_PATH, {"token": token})
        except Exception:  # noqa: BLE001 - revoking is best effort by design
            return False
        return status == _OK

    def _token(self, form: Mapping[str, str], *, refreshing: bool) -> object:
        status, body = self._post(TOKEN_PATH, form)
        payload = _json(body)
        if status == _OK:
            if payload is None:
                raise _bad("an unexpected shape")
            return payload
        error = payload.get("error") if isinstance(payload, Mapping) else None
        description = payload.get("error_description") if isinstance(payload, Mapping) else None
        said = f"{error if isinstance(error, str) else ''} {description if isinstance(description, str) else ''}"
        if BLOCKED_WORDS.search(said):
            raise ConnectedAppBlockedError(external_client_app=True)
        if refreshing and error == "invalid_grant":
            raise BrowserSignInExpiredError
        if error is None:
            msg = f"Salesforce's sign-in endpoint answered with HTTP {status}."
            raise SalesforceReplyError(msg)
        raise SignInRefusedError(error, description)

    def _post(self, path: str, form: Mapping[str, str]) -> tuple[int, bytes]:
        body = urlencode(form).encode("ascii")
        headers = {
            "Accept": "application/json",
            "Content-Type": FORM,
            "User-Agent": "DataLoaderPP",
        }
        try:
            connection = open_connection(
                self._host,
                factory=self._factory,
                proxy=self._proxy,
                context=self._context,
                timeout=self._timeout,
            )
            try:
                connection.request("POST", path, body, headers)
                response = connection.getresponse()
                data = response.read(MAX_ANSWER_BYTES + 1)
                status = response.status
            finally:
                connection.close()
        except ssl.SSLCertVerificationError:
            msg = (
                "The Salesforce login host's certificate couldn't be checked against this "
                "computer's trusted certificates. On a company network, your IT team's root "
                "certificate must be in the operating system's certificate store."
            )
            raise SalesforceUnreachableError(msg) from None
        except OSError, http.client.HTTPException:
            msg = "The Salesforce login host couldn't be reached. Check the network and try again."
            raise SalesforceUnreachableError(msg) from None
        if len(data) > MAX_ANSWER_BYTES:
            raise _bad("more data than a sign-in answer holds")
        return status, data


def _json(body: bytes) -> object | None:
    try:
        parsed: object = json.loads(body.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        return None
    return parsed


__all__ = ["FORM", "REVOKE_PATH", "TOKEN_PATH", "OAuthClient", "TokenGrant", "parse_grant"]
