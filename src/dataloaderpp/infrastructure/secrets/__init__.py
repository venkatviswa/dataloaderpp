"""Secrets in the OS keyring, never anywhere else (INT-020, CON-03)."""

from dataloaderpp.infrastructure.secrets.keyring_store import OsKeyringStore

__all__ = ["OsKeyringStore"]
