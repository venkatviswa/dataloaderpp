"""Sealed artifact files for strict privacy workspaces (INT-147, ENC-04, DEC-04).

A sealed file is AES-256-GCM over the whole artifact, written in 1 MiB pieces so a large
table never has to fit in memory:

``DLPPSEAL`` (8 bytes) | format 1 (1 byte) | nonce (12 bytes) | ciphertext | tag (16 bytes)

The nonce is random for every file and the key is the workspace's own data key. The
associated data is the workspace ID and the artifact ID, so a sealed file copied over
another artifact, or into another workspace, fails to open instead of being read as the
wrong table. Opening writes the plain copy to a ``.part`` file and moves it into place only
after the tag checks; a file that fails is removed, so nothing unchecked is ever read.

This is the only module that imports ``cryptography`` (an import contract checks it).
"""

from __future__ import annotations

import contextlib
import io
import os
import secrets
from pathlib import Path
from typing import BinaryIO, Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from dataloaderpp.core.workspace import ArtifactIntegrityError

MAGIC: Final = b"DLPPSEAL"
_FORMAT: Final = b"\x01"
_HEADER: Final = len(MAGIC) + len(_FORMAT)
_NONCE: Final = 12
_TAG: Final = 16
_PIECE: Final = 1024 * 1024
KEY_BYTES: Final = 32


def new_key() -> bytes:
    """A fresh 256-bit data key."""
    return secrets.token_bytes(KEY_BYTES)


def associated_data(workspace_id: str, artifact_id: str) -> bytes:
    return f"dataloaderpp/v1/{workspace_id}/{artifact_id}".encode()


def is_sealed(path: Path) -> bool:
    """Does this file start with the sealed header?"""
    with path.open("rb") as source:
        return source.read(_HEADER) == MAGIC + _FORMAT


def _check_key(key: bytes) -> None:
    if len(key) != KEY_BYTES:
        msg = "A data key is 32 bytes."
        raise ValueError(msg)


def _new_file(path: Path) -> BinaryIO:
    handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    return os.fdopen(handle, "wb")


def seal_file(source: Path, target: Path, key: bytes, aad: bytes) -> None:
    """Write ``source`` sealed to the new file ``target``, synced to disk."""
    with source.open("rb") as plain:
        _seal(plain, target, key, aad)


def seal_bytes(content: bytes, target: Path, key: bytes, aad: bytes) -> None:
    """Write ``content`` sealed to the new file ``target``, synced to disk, with no plain
    copy on disk on the way."""
    _seal(io.BytesIO(content), target, key, aad)


def _seal(plain: BinaryIO, target: Path, key: bytes, aad: bytes) -> None:
    _check_key(key)
    nonce = secrets.token_bytes(_NONCE)
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(aad)
    try:
        with _new_file(target) as out:
            out.write(MAGIC + _FORMAT + nonce)
            while piece := plain.read(_PIECE):
                out.write(encryptor.update(piece))
            out.write(encryptor.finalize())
            out.write(encryptor.tag)
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def _body(sealed: BinaryIO, size: int) -> tuple[bytes, bytes, int]:
    """The nonce, the tag and the ciphertext's length, after checking the header."""
    if size < _HEADER + _NONCE + _TAG or sealed.read(_HEADER) != MAGIC + _FORMAT:
        raise ArtifactIntegrityError
    nonce = sealed.read(_NONCE)
    sealed.seek(size - _TAG)
    tag = sealed.read(_TAG)
    sealed.seek(_HEADER + _NONCE)
    return nonce, tag, size - _HEADER - _NONCE - _TAG


def open_file(source: Path, target: Path, key: bytes, aad: bytes) -> None:
    """Write the plain content of the sealed ``source`` to the new file ``target``. A wrong
    key, a changed byte or another artifact's file raises ``ArtifactIntegrityError`` and
    leaves no ``target``."""
    _check_key(key)
    size = source.stat().st_size
    try:
        with source.open("rb") as sealed, _new_file(target) as out:
            nonce, tag, left = _body(sealed, size)
            decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
            decryptor.authenticate_additional_data(aad)
            while left > 0:
                piece = sealed.read(min(_PIECE, left))
                if not piece:
                    raise ArtifactIntegrityError
                left -= len(piece)
                out.write(decryptor.update(piece))
            try:
                out.write(decryptor.finalize())
            except InvalidTag:
                raise ArtifactIntegrityError from None
    except BaseException:
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
        raise


def open_bytes(source: Path, key: bytes, aad: bytes) -> bytes:
    """The plain content of a small sealed file, held in memory."""
    _check_key(key)
    size = source.stat().st_size
    with source.open("rb") as sealed:
        nonce, tag, left = _body(sealed, size)
        decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
        decryptor.authenticate_additional_data(aad)
        plain = decryptor.update(sealed.read(left))
        try:
            return plain + decryptor.finalize()
        except InvalidTag:
            raise ArtifactIntegrityError from None


__all__ = [
    "KEY_BYTES",
    "MAGIC",
    "associated_data",
    "is_sealed",
    "new_key",
    "open_bytes",
    "open_file",
    "seal_file",
]
