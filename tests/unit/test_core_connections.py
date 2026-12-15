"""INT-020: connection profile contracts (CON-02, CON-03, CON-07, CON-13, ENV-07)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from dataloaderpp.core.connections import (
    ConnectionContext,
    ConnectionProfile,
    KeyringRef,
    LoginHost,
    SignInMethod,
    keyring_ref,
    new_profile_id,
)
from dataloaderpp.core.errors import ContractError, parse_contract

NOW = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)
CLIENT = f"client_{1:032x}"
ENV = f"env_{2:032x}"
PROFILE = f"profile_{3:032x}"


def _profile(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": PROFILE,
        "environment_id": ENV,
        "display_name": "Main sign-in",
        "method": SignInMethod.PKCE,
        "login_host": LoginHost.SANDBOX,
        "created_at": NOW,
    }
    return base | changes


def test_new_profile_id_shape() -> None:
    first, second = new_profile_id(), new_profile_id()
    assert first.startswith("profile_")
    assert len(first) == len("profile_") + 32
    assert first != second


def test_pkce_profile_without_a_secret_yet() -> None:
    profile = ConnectionProfile.model_validate(_profile())
    assert profile.secret_ref is None
    assert profile.sf_target is None
    assert profile.login_url == "https://test.salesforce.com"
    assert profile.active


def test_pkce_profile_with_a_keyring_reference() -> None:
    ref = keyring_ref(CLIENT, PROFILE)
    profile = ConnectionProfile.model_validate(_profile(secret_ref=ref))
    assert profile.secret_ref == ref
    assert ref.service == f"dataloaderpp/{CLIENT}"
    assert ref.account == f"{PROFILE}/refresh_token"
    assert ref.client_id == CLIENT


def test_production_host() -> None:
    profile = ConnectionProfile.model_validate(_profile(login_host=LoginHost.PRODUCTION))
    assert profile.login_url == "https://login.salesforce.com"


@pytest.mark.parametrize(
    "host",
    ["acme.my.salesforce.com", "acme--uat.sandbox.my.salesforce.com", "ACME.My.Salesforce.com"],
)
def test_my_domain_hosts(host: str) -> None:
    profile = ConnectionProfile.model_validate(
        _profile(login_host=LoginHost.MY_DOMAIN, my_domain=host)
    )
    assert profile.my_domain == host.lower()
    assert profile.login_url == f"https://{host.lower()}"


@pytest.mark.parametrize(
    "host",
    [
        "https://acme.my.salesforce.com",
        "acme.my.salesforce.com/path",
        "acme.my.salesforce.com.evil.example",
        "acme.salesforce.com",
        "login.salesforce.com",
        "my.salesforce.com",
        "acme..my.salesforce.com",
        "-acme.my.salesforce.com",
        "acme.my.salesforce.com:443",
        "",
    ],
)
def test_bad_my_domain_hosts_are_refused(host: str) -> None:
    with pytest.raises(ContractError):
        parse_contract(ConnectionProfile, _profile(login_host=LoginHost.MY_DOMAIN, my_domain=host))


def test_my_domain_host_needs_the_my_domain_choice() -> None:
    with pytest.raises(ContractError):
        parse_contract(ConnectionProfile, _profile(my_domain="acme.my.salesforce.com"))
    with pytest.raises(ContractError):
        parse_contract(ConnectionProfile, _profile(login_host=LoginHost.MY_DOMAIN))


def test_sf_cli_profile_names_a_target_and_keeps_no_secret() -> None:
    profile = ConnectionProfile.model_validate(
        _profile(method=SignInMethod.SF_CLI, sf_target="acme-uat")
    )
    assert profile.sf_target == "acme-uat"
    with pytest.raises(ContractError):
        parse_contract(ConnectionProfile, _profile(method=SignInMethod.SF_CLI))
    with pytest.raises(ContractError):
        parse_contract(
            ConnectionProfile,
            _profile(
                method=SignInMethod.SF_CLI,
                sf_target="acme-uat",
                secret_ref=keyring_ref(CLIENT, PROFILE),
            ),
        )


def test_pkce_profile_names_no_sf_target() -> None:
    with pytest.raises(ContractError):
        parse_contract(ConnectionProfile, _profile(sf_target="acme-uat"))


@pytest.mark.parametrize("target", ["acme-uat", "admin@acme.example.sandbox", "a.b_c+d"])
def test_good_sf_targets(target: str) -> None:
    profile = ConnectionProfile.model_validate(
        _profile(method=SignInMethod.SF_CLI, sf_target=target)
    )
    assert profile.sf_target == target


@pytest.mark.parametrize(
    "target",
    [
        "",
        "has space",
        "semi;colon",
        "--target-org",
        "a" * 256,
        "00D000000000001!AQ0Ab1CdEf2GhIjK3LmNo4PqRs5",
    ],
)
def test_bad_sf_targets_are_refused(target: str) -> None:
    with pytest.raises(ContractError):
        parse_contract(ConnectionProfile, _profile(method=SignInMethod.SF_CLI, sf_target=target))


def test_keyring_reference_is_built_not_typed() -> None:
    with pytest.raises(ContractError):
        parse_contract(KeyringRef, {"service": "dataloaderpp/anything", "account": "x"})
    with pytest.raises(ContractError):
        parse_contract(
            KeyringRef,
            {"service": f"dataloaderpp/{CLIENT}", "account": f"{PROFILE}/password"},
        )
    with pytest.raises(ValueError, match="client"):
        keyring_ref("not-a-client", PROFILE)


@pytest.mark.parametrize("key", ["password", "security_token", "access_token", "session_id"])
def test_secret_keys_are_refused(key: str) -> None:
    with pytest.raises(ContractError) as caught:
        parse_contract(ConnectionProfile, _profile(**{key: "hunter2-synthetic"}))
    assert "hunter2-synthetic" not in str(caught.value)


def test_profile_is_frozen() -> None:
    profile = ConnectionProfile.model_validate(_profile())
    with pytest.raises(Exception, match="frozen"):
        profile.display_name = "Other"  # type: ignore[misc]


def test_connection_context_is_frozen_and_complete() -> None:
    context = ConnectionContext(
        client_id=CLIENT,
        family_id=f"family_{4:032x}",
        environment_id=ENV,
        profile_id=PROFILE,
        method=SignInMethod.PKCE,
        access_policy="read_only",
    )
    assert context.read_only
    with pytest.raises(Exception, match="frozen"):
        context.profile_id = new_profile_id()  # type: ignore[misc]


CONSUMER_KEY = "3MVG9SyntheticConsumerKey.0123456789_abcdefABCDEF"  # nosecret: public client id


def test_pkce_profile_names_its_consumer_key() -> None:
    """INT-022: a browser profile carries its External Client App's consumer key."""
    profile = ConnectionProfile.model_validate(_profile(consumer_key=CONSUMER_KEY))
    assert profile.consumer_key == CONSUMER_KEY


@pytest.mark.parametrize(
    "key",
    [
        "short",
        "has space 0123456789abcdef",
        "-3MVG9StartsWithADash0123456789",
        "x" * 257,
        "a/b" * 10,
    ],
)
def test_bad_consumer_keys_are_refused(key: str) -> None:
    with pytest.raises(ContractError) as caught:
        parse_contract(ConnectionProfile, _profile(consumer_key=key))
    assert key not in str(caught.value)


def test_only_a_pkce_profile_has_a_consumer_key() -> None:
    with pytest.raises(ContractError):
        parse_contract(
            ConnectionProfile,
            _profile(method=SignInMethod.SF_CLI, sf_target="acme-uat", consumer_key=CONSUMER_KEY),
        )
