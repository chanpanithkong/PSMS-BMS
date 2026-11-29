"""Backup encryption (NFR-BKP-003, NFR-SEC-006): AES-256-GCM, streamed in 1 MiB chunks so large dumps never need to
fit in memory. The key (BACKUP_ENCRYPTION_KEY, 32 bytes as urlsafe base64) is kept outside the database and outside
the backups — without it a backup cannot be read.

File format: b"PSMSENC1" | 8-byte random nonce prefix | chunks of (4-byte big-endian length | ciphertext+tag).
Chunk i uses nonce = prefix | i (4 bytes) and the associated data "last" or "more", so truncating, reordering or
appending chunks is detected.

    python -m app.backup_crypto new-key
    python -m app.backup_crypto encrypt < psms-db.dump > psms-db.dump.enc
    python -m app.backup_crypto decrypt < psms-db.dump.enc > psms-db.dump
"""
import base64
import os
import secrets
import struct
import sys
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"PSMSENC1"
CHUNK = 1024 * 1024


class BackupCryptoError(ValueError):
    pass


def new_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def _key(raw: str | None = None) -> bytes:
    raw = raw if raw is not None else os.environ.get("BACKUP_ENCRYPTION_KEY", "")
    try:
        key = base64.urlsafe_b64decode(raw.strip().encode())
    except (ValueError, TypeError) as exc:
        raise BackupCryptoError("BACKUP_ENCRYPTION_KEY is not valid base64") from exc
    if len(key) != 32:
        raise BackupCryptoError("BACKUP_ENCRYPTION_KEY must be 32 bytes (create one with: python -m app.backup_crypto new-key)")
    return key


def _read(src: BinaryIO, n: int) -> bytes:
    out = b""
    while len(out) < n:
        b = src.read(n - len(out))
        if not b:
            break
        out += b
    return out


def encrypt(src: BinaryIO, dst: BinaryIO, key: str | None = None) -> None:
    aes, prefix = AESGCM(_key(key)), secrets.token_bytes(8)
    dst.write(MAGIC + prefix)
    i, cur = 0, _read(src, CHUNK)
    while True:
        nxt = _read(src, CHUNK) if cur else b""
        last = not nxt
        ct = aes.encrypt(prefix + struct.pack(">I", i), cur, b"last" if last else b"more")
        dst.write(struct.pack(">I", len(ct)) + ct)
        if last:
            return
        i, cur = i + 1, nxt


def decrypt(src: BinaryIO, dst: BinaryIO, key: str | None = None) -> None:
    aes = AESGCM(_key(key))
    head = _read(src, len(MAGIC) + 8)
    if head[:len(MAGIC)] != MAGIC:
        raise BackupCryptoError("Not a PSMS encrypted backup")
    prefix, i = head[len(MAGIC):], 0
    while True:
        raw = _read(src, 4)
        if len(raw) < 4:
            raise BackupCryptoError("Encrypted backup is truncated")
        ct = _read(src, struct.unpack(">I", raw)[0])
        nonce = prefix + struct.pack(">I", i)
        for aad in (b"more", b"last"):
            try:
                dst.write(aes.decrypt(nonce, ct, aad))
                break
            except InvalidTag:  # nosec B112 - the chunk carries the other end marker; tried next
                continue
        else:
            raise BackupCryptoError("Encrypted backup is damaged or the key is wrong")
        if aad == b"last":
            if src.read(1):
                raise BackupCryptoError("Unexpected data after the end of the encrypted backup")
            return
        i += 1


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    try:
        if cmd == "new-key":
            print(new_key())
        elif cmd == "encrypt":
            encrypt(sys.stdin.buffer, sys.stdout.buffer)
        elif cmd == "decrypt":
            decrypt(sys.stdin.buffer, sys.stdout.buffer)
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except BackupCryptoError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
