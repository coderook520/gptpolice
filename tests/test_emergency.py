"""Tests for cops.emergency — GPG signature verification + replay/expiry defense."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

try:
    from cops import emergency  # type: ignore
except ImportError:  # pragma: no cover
    emergency = None  # TODO: adjust import once cops.emergency exists


pytestmark = [
    pytest.mark.gpg,
    pytest.mark.skipif(shutil.which("gpg") is None, reason="gpg binary not available"),
    pytest.mark.skipif(emergency is None, reason="cops.emergency not yet implemented"),
]


class TestGPGVerifyFlow:
    def test_valid_token_verifies(self, signed_token, gpg_keyring, monkeypatch):
        monkeypatch.setenv("GNUPGHOME", str(gpg_keyring["gnupghome"]))
        payload = emergency.verify_token(signed_token["path"], gpg_keyring["pubkey_path"])
        assert payload["nonce"] == signed_token["payload"]["nonce"]
        assert payload["command"] == "EMERGENCY_OVERRIDE"

    def test_tampered_token_rejected(self, signed_token, gpg_keyring, tmp_path, monkeypatch):
        monkeypatch.setenv("GNUPGHOME", str(gpg_keyring["gnupghome"]))
        raw = signed_token["path"].read_text()
        tampered = raw.replace("EMERGENCY_OVERRIDE", "HARMLESS_NOOP   ")
        bad = tmp_path / "tampered.asc"
        bad.write_text(tampered)
        with pytest.raises(Exception):
            emergency.verify_token(bad, gpg_keyring["pubkey_path"])

    def test_unsigned_payload_rejected(self, tmp_path, gpg_keyring, monkeypatch):
        monkeypatch.setenv("GNUPGHOME", str(gpg_keyring["gnupghome"]))
        plain = tmp_path / "plain.json"
        plain.write_text(json.dumps({"command": "EMERGENCY_OVERRIDE", "nonce": "n"}))
        with pytest.raises(Exception):
            emergency.verify_token(plain, gpg_keyring["pubkey_path"])


class TestExpiry:
    def test_expired_token_rejected(self, gpg_keyring, tmp_path, monkeypatch):
        import subprocess
        monkeypatch.setenv("GNUPGHOME", str(gpg_keyring["gnupghome"]))
        payload = {
            "nonce": "exp-nonce",
            "issued_at": int(time.time()) - 3600,
            "expires_at": int(time.time()) - 60,  # expired 1min ago
            "command": "EMERGENCY_OVERRIDE",
            "task_id": "task-abc123",
        }
        plain = tmp_path / "expired.json"
        plain.write_text(json.dumps(payload))
        signed = tmp_path / "expired.asc"
        subprocess.run(
            ["gpg", "--armor", "--clearsign", "--output", str(signed),
             "--local-user", gpg_keyring["signer_email"], str(plain)],
            env=gpg_keyring["env"], check=True, capture_output=True,
        )
        with pytest.raises(Exception):
            emergency.verify_token(signed, gpg_keyring["pubkey_path"])


class TestReplay:
    def test_nonce_replay_blocked(self, signed_token, gpg_keyring, monkeypatch, tmp_path):
        monkeypatch.setenv("GNUPGHOME", str(gpg_keyring["gnupghome"]))
        nonce_store = tmp_path / "nonces.db"
        monkeypatch.setenv("GPTPOLICE_NONCE_STORE", str(nonce_store))
        if hasattr(emergency, "NONCE_STORE_PATH"):
            monkeypatch.setattr(emergency, "NONCE_STORE_PATH", nonce_store)

        # First use succeeds
        emergency.verify_token(signed_token["path"], gpg_keyring["pubkey_path"])
        # Second use of same nonce must fail
        with pytest.raises(Exception):
            emergency.verify_token(signed_token["path"], gpg_keyring["pubkey_path"])


class TestUnauthorizedSigner:
    def test_signature_from_unknown_key_rejected(self, tmp_path, monkeypatch):
        import os
        import subprocess

        # Create a SECOND, separate keyring (different signer)
        other_home = tmp_path / "other_gnupg"
        other_home.mkdir(mode=0o700)
        other_env = {**os.environ, "GNUPGHOME": str(other_home)}
        batch = tmp_path / "b.gpg"
        batch.write_text(
            "%no-protection\nKey-Type: RSA\nKey-Length: 2048\n"
            "Name-Real: Attacker\nName-Email: attacker@evil.local\n"
            "Expire-Date: 0\n%commit\n"
        )
        try:
            subprocess.run(
                ["gpg", "--batch", "--generate-key", str(batch)],
                env=other_env, check=True, capture_output=True, timeout=30,
            )
        except Exception:
            pytest.skip("second gpg keyring failed")

        # Official pubkey = a DIFFERENT one; export from attacker keyring as the
        # "official" one, then sign with a key that doesn't exist in the official ring.
        official_pub = tmp_path / "official.asc"
        # Generate a third key for "official"
        batch2 = tmp_path / "b2.gpg"
        batch2.write_text(
            "%no-protection\nKey-Type: RSA\nKey-Length: 2048\n"
            "Name-Real: Official\nName-Email: official@legit.local\n"
            "Expire-Date: 0\n%commit\n"
        )
        official_home = tmp_path / "official_gnupg"
        official_home.mkdir(mode=0o700)
        official_env = {**os.environ, "GNUPGHOME": str(official_home)}
        try:
            subprocess.run(["gpg", "--batch", "--generate-key", str(batch2)],
                           env=official_env, check=True, capture_output=True, timeout=30)
        except Exception:
            pytest.skip("official key gen failed")
        subprocess.run(
            ["gpg", "--armor", "--export", "official@legit.local"],
            env=official_env, check=True, stdout=official_pub.open("wb"),
        )

        # Attacker signs a token
        payload = {
            "nonce": "atk-n",
            "issued_at": int(time.time()),
            "expires_at": int(time.time()) + 300,
            "command": "EMERGENCY_OVERRIDE",
            "task_id": "task-abc123",
        }
        plain = tmp_path / "atk.json"
        plain.write_text(json.dumps(payload))
        signed = tmp_path / "atk.asc"
        subprocess.run(
            ["gpg", "--armor", "--clearsign", "--output", str(signed),
             "--local-user", "attacker@evil.local", str(plain)],
            env=other_env, check=True, capture_output=True,
        )

        monkeypatch.setenv("GNUPGHOME", str(other_home))
        # Verify against OFFICIAL pubkey → must reject
        with pytest.raises(Exception):
            emergency.verify_token(signed, official_pub)
