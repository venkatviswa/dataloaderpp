"""TLS for every call to Salesforce (INT-020, CON-02).

``trusted_ssl_context`` trusts what the operating system trusts, through ``truststore``:
the macOS Keychain, the Windows certificate store, or the system bundle on Linux. That
includes a company's own root certificate where a TLS proxy re-signs traffic, which is
why INT-003's sign-in failed without ``SSL_CERT_FILE``. Certificate and host name checks
are always on, and there is no switch to turn them off.
"""

from __future__ import annotations

import ssl

import truststore


def trusted_ssl_context() -> ssl.SSLContext:
    """A new client context over the OS trust store, TLS 1.2 or later, checks on."""
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    return context


__all__ = ["trusted_ssl_context"]
