"""Encrypted backups (NFR-BKP-003): round trip, wrong key, tampering and truncation are all detected."""
import io
import secrets

import pytest

from app import backup_crypto as bc



@pytest.mark.parametrize("size", [0, 10, bc.CHUNK, bc.CHUNK * 2 + 17])
def test_round_trip(size):
    key, data = bc.new_key(), secrets.token_bytes(size)
    enc, out = io.BytesIO(), io.BytesIO()
    bc.encrypt(io.BytesIO(data), enc, key)
    assert data[:64] not in enc.getvalue()[16:] or size == 0
    bc.decrypt(io.BytesIO(enc.getvalue()), out, key)
    assert out.getvalue() == data


def test_wrong_key_tampering_and_truncation_are_refused():
    key, data = bc.new_key(), secrets.token_bytes(bc.CHUNK + 500)
    enc = io.BytesIO()
    bc.encrypt(io.BytesIO(data), enc, key)
    blob = enc.getvalue()
    with pytest.raises(bc.BackupCryptoError):
        bc.decrypt(io.BytesIO(blob), io.BytesIO(), bc.new_key())
    bad = bytearray(blob)
    bad[40] ^= 1
    with pytest.raises(bc.BackupCryptoError):
        bc.decrypt(io.BytesIO(bytes(bad)), io.BytesIO(), key)
    first_chunk = 16 + 4 + bc.CHUNK + 16                     # header + length + 1 MiB + tag: drop the last chunk
    with pytest.raises(bc.BackupCryptoError):
        bc.decrypt(io.BytesIO(blob[:first_chunk]), io.BytesIO(), key)
    with pytest.raises(bc.BackupCryptoError):
        bc.decrypt(io.BytesIO(blob + b"x"), io.BytesIO(), key)
    with pytest.raises(bc.BackupCryptoError):
        bc._key("too-short")
