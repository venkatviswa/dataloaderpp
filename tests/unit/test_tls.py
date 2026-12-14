"""INT-020: the OS trust store with checks always on (CON-02)."""

import ssl

import truststore

from dataloaderpp.infrastructure.tls import trusted_ssl_context


def test_context_checks_certificates_and_host_names() -> None:
    context = trusted_ssl_context()
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_context_uses_the_operating_systems_trust_store() -> None:
    assert isinstance(trusted_ssl_context(), truststore.SSLContext)


def test_each_call_gives_a_fresh_context() -> None:
    assert trusted_ssl_context() is not trusted_ssl_context()
