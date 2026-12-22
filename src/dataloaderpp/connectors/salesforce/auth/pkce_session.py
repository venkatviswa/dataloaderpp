"""Browser PKCE sessions against an External Client App (INT-022; CON-01, CON-03, CON-04).

``PkceSessionOpener`` is the ``PkceOpener`` port: it runs the browser half
(``BrowserFlow``), exchanges the code on the login host, and hands back a session whose
access token lives in memory only. A 401 gets one refresh grant; a refresh that names a
different instance, org or user is refused, and a rotated refresh token replaces the old
one and is handed to the session's keeper to be saved. The identity is the token answer's identity URL, proved against the org's own
``Organization`` and ``User`` records.

Every token, the code and the verifier are registered with the redactor as soon as they
are known, so no log line can carry them.
"""

from __future__ import annotations

import contextlib
import os
import ssl
from collections.abc import Callable, Mapping
from typing import Protocol

from dataloaderpp.connectors.salesforce.auth.identity import read_identity_for_user
from dataloaderpp.connectors.salesforce.auth.oauth import OAuthClient, TokenGrant
from dataloaderpp.connectors.salesforce.auth.pkce import AuthorizationCode
from dataloaderpp.connectors.salesforce.transport import ConnectionFactory, SalesforceHttp
from dataloaderpp.core.bindings import BrowserPrompt, OrgIdentity
from dataloaderpp.core.redaction import MIN_SECRET_LENGTH, Redactor
from dataloaderpp.core.signin import SalesforceReplyError


class Flow(Protocol):
    def authorize(
        self, login_url: str, consumer_key: str, prompt: BrowserPrompt
    ) -> AuthorizationCode: ...


def _hide(redactor: Redactor | None, *values: str | None) -> None:
    if redactor is None:
        return
    for value in values:
        if value is not None and len(value) >= MIN_SECRET_LENGTH:
            redactor.register(value)


class PkceTokens:
    """The access token in memory, refreshed with the refresh grant on the login host."""

    def __init__(
        self,
        client: OAuthClient,
        consumer_key: str,
        grant: TokenGrant,
        refresh_token: str,
        *,
        redactor: Redactor | None = None,
    ) -> None:
        self._client = client
        self._consumer_key = consumer_key
        self._grant = grant
        self._access = grant.access_token
        self._refresh = refresh_token
        self._redactor = redactor
        self.on_rotated: Callable[[str], None] | None = None
        _hide(redactor, self._access, self._refresh)

    def __repr__(self) -> str:
        return "PkceTokens(<hidden>)"

    @property
    def refresh_token(self) -> str:
        return self._refresh

    def current(self) -> str:
        return self._access

    def refresh(self) -> str:
        fresh = self._client.refresh(consumer_key=self._consumer_key, refresh_token=self._refresh)
        _hide(self._redactor, fresh.access_token, fresh.refresh_token)
        if (fresh.instance_url, fresh.org_id, fresh.user_id) != (
            self._grant.instance_url,
            self._grant.org_id,
            self._grant.user_id,
        ):
            msg = (
                "Salesforce's refreshed sign-in named a different instance, org or user, so "
                "it was not used. Sign in again."
            )
            raise SalesforceReplyError(msg)
        self._access = fresh.access_token
        if fresh.refresh_token is not None and fresh.refresh_token != self._refresh:
            self._refresh = fresh.refresh_token
            if self.on_rotated is not None:
                # With rotation on, the old refresh token is dead now (review, Dec 22).
                self.on_rotated(self._refresh)
        return self._access


class PkceSession:
    """A live browser sign-in session: the HTTPS client and the identity it proves."""

    def __init__(self, grant: TokenGrant, tokens: PkceTokens, http: SalesforceHttp) -> None:
        self._grant = grant
        self._tokens = tokens
        self.http = http

    def __repr__(self) -> str:
        return f"PkceSession(instance_url={self._grant.instance_url!r})"

    @property
    def refresh_token(self) -> str:
        return self._tokens.refresh_token

    def keep_rotations(self, keeper: Callable[[str], None]) -> None:
        """Hand each refresh token rotated later in the session to ``keeper``, which saves
        it; the token saved at the start is dead once Salesforce rotates it."""
        self._tokens.on_rotated = keeper

    def identity(self) -> OrgIdentity:
        return read_identity_for_user(
            self.http,
            user_id=self._grant.user_id,
            expected_org_id=self._grant.org_id,
            instance_url=self._grant.instance_url,
        )


class PkceSessionOpener:
    """``PkceOpener`` for browser sign-in with an External Client App's consumer key."""

    def __init__(
        self,
        flow: Flow,
        *,
        ssl_context: Callable[[], ssl.SSLContext],
        redactor: Redactor | None = None,
        connection_factory: ConnectionFactory | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._flow = flow
        self._ssl_context = ssl_context
        self._redactor = redactor
        self._factory = connection_factory
        self._environ = os.environ if environ is None else environ

    def _client(self, login_url: str, context: ssl.SSLContext) -> OAuthClient:
        return OAuthClient(
            login_url, context, connection_factory=self._factory, environ=self._environ
        )

    def _session(
        self,
        client: OAuthClient,
        consumer_key: str,
        grant: TokenGrant,
        refresh_token: str,
        context: ssl.SSLContext,
    ) -> PkceSession:
        tokens = PkceTokens(client, consumer_key, grant, refresh_token, redactor=self._redactor)
        http = SalesforceHttp(
            grant.instance_url,
            tokens,
            context,
            connection_factory=self._factory,
            environ=self._environ,
        )
        return PkceSession(grant, tokens, http)

    def sign_in(self, login_url: str, consumer_key: str, prompt: BrowserPrompt) -> PkceSession:
        context = self._ssl_context()
        client = self._client(login_url, context)
        code = self._flow.authorize(client.login_url, consumer_key, prompt)
        _hide(self._redactor, code.code, code.verifier)
        grant = client.exchange_code(
            code=code.code,
            consumer_key=consumer_key,
            redirect_uri=code.redirect_uri,
            verifier=code.verifier,
        )
        _hide(self._redactor, grant.access_token, grant.refresh_token)
        if grant.refresh_token is None:  # pragma: no cover - parse_grant already refuses this
            raise SalesforceReplyError("Salesforce gave no refresh token.")
        return self._session(client, consumer_key, grant, grant.refresh_token, context)

    def resume(self, login_url: str, consumer_key: str, refresh_token: str) -> PkceSession:
        _hide(self._redactor, refresh_token)
        context = self._ssl_context()
        client = self._client(login_url, context)
        grant = client.refresh(consumer_key=consumer_key, refresh_token=refresh_token)
        _hide(self._redactor, grant.access_token, grant.refresh_token)
        return self._session(
            client, consumer_key, grant, grant.refresh_token or refresh_token, context
        )

    def revoke(self, login_url: str, refresh_token: str) -> None:
        # Revoking is best effort by design: a failure leaves nothing more to do.
        with contextlib.suppress(Exception):
            self._client(login_url, self._ssl_context()).revoke(refresh_token)


__all__ = ["Flow", "PkceSession", "PkceSessionOpener", "PkceTokens"]
