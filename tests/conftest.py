"""
Shared pytest fixtures for gptpolice test suite.

Dev dependencies required (add to requirements-dev.txt):
    pytest>=8.0
    pytest-asyncio>=0.23
    pytest-mock>=3.12
    pytest-cov>=4.1
    freezegun>=1.4
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest


# --- Skip markers for optional binaries ---------------------------------------

def _has_gpg() -> bool:
    return shutil.which("gpg") is not None


requires_gpg = pytest.mark.skipif(not _has_gpg(), reason="gpg binary not available")


# --- Path / import helpers ----------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def _add_project_root_to_syspath() -> None:
    """Make gptpolice.py + cops/ importable during tests."""
    root = str(PROJECT_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


# --- Task / state dir fixtures ------------------------------------------------

@pytest.fixture
def task_dir(tmp_path: Path) -> Path:
    """Per-test isolated task dir with standard opuspolice layout."""
    td = tmp_path / "task-abc123"
    td.mkdir()
    (td / "drafts").mkdir()
    (td / "verdicts").mkdir()
    (td / "emergency").mkdir()
    (td / "audit").mkdir()
    return td


@pytest.fixture
def state_dir(task_dir: Path) -> Path:
    return task_dir


@pytest.fixture
def sample_state() -> dict[str, Any]:
    return {
        "task_id": "task-abc123",
        "phase": 1,
        "loop_count": 0,
        "drafts": [],
        "verdicts": [],
        "status": "running",
        "critical": False,
        "created_at": "2026-04-20T00:00:00Z",
        "updated_at": "2026-04-20T00:00:00Z",
        "model": "gpt-5",
    }


@pytest.fixture
def state_file(task_dir: Path, sample_state: dict[str, Any]) -> Path:
    p = task_dir / "state.json"
    p.write_text(json.dumps(sample_state))
    return p


# --- OpenAI client mock -------------------------------------------------------

@pytest.fixture
def mock_openai_response():
    """Factory producing a minimal OpenAI response shaped like Agents SDK output."""
    def _make(text: str = "PASS", role: str = "cop") -> MagicMock:
        resp = MagicMock()
        resp.output_text = text
        resp.role = role
        resp.choices = [MagicMock(message=MagicMock(content=text))]
        resp.id = "resp_test_001"
        return resp
    return _make


@pytest.fixture
def mock_openai_client(mock_openai_response):
    """Mocked async OpenAI client. No real network."""
    client = MagicMock()
    client.chat = MagicMock()
    client.chat.completions = MagicMock()
    client.chat.completions.create = AsyncMock(return_value=mock_openai_response("PASS"))
    client.responses = MagicMock()
    client.responses.create = AsyncMock(return_value=mock_openai_response("PASS"))
    return client


@pytest.fixture
def patch_openai(mocker, mock_openai_client):
    """Patch OpenAI client constructors across likely import paths."""
    targets = [
        "openai.OpenAI",
        "openai.AsyncOpenAI",
    ]
    for t in targets:
        try:
            mocker.patch(t, return_value=mock_openai_client)
        except (AttributeError, ModuleNotFoundError):
            pass
    return mock_openai_client


# --- GPG keyring fixture ------------------------------------------------------

@pytest.fixture
def gpg_keyring(tmp_path: Path):
    """Ephemeral GPG home with a test key. Skips if gpg missing."""
    if not _has_gpg():
        pytest.skip("gpg not available")

    gnupghome = tmp_path / "gnupg"
    gnupghome.mkdir(mode=0o700)
    env = {**os.environ, "GNUPGHOME": str(gnupghome)}

    batch = tmp_path / "batch.gpg"
    batch.write_text(
        "%no-protection\n"
        "Key-Type: RSA\n"
        "Key-Length: 2048\n"
        "Name-Real: Test Police\n"
        "Name-Email: police@test.local\n"
        "Expire-Date: 0\n"
        "%commit\n"
    )
    try:
        subprocess.run(
            ["gpg", "--batch", "--generate-key", str(batch)],
            env=env, check=True, capture_output=True, timeout=30,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        pytest.skip(f"gpg key generation failed: {e}")

    pubkey_path = tmp_path / "pubkey.asc"
    subprocess.run(
        ["gpg", "--armor", "--export", "police@test.local"],
        env=env, check=True, stdout=pubkey_path.open("wb"),
    )

    return {
        "gnupghome": gnupghome,
        "env": env,
        "pubkey_path": pubkey_path,
        "signer_email": "police@test.local",
    }


@pytest.fixture
def signed_token(gpg_keyring, tmp_path: Path):
    """Produce a GPG-signed emergency override token."""
    import time
    payload = {
        "nonce": "nonce-xyz-001",
        "issued_at": int(time.time()),
        "expires_at": int(time.time()) + 300,
        "command": "EMERGENCY_OVERRIDE",
        "task_id": "task-abc123",
    }
    token_in = tmp_path / "token.json"
    token_in.write_text(json.dumps(payload))

    token_signed = tmp_path / "token.json.asc"
    subprocess.run(
        ["gpg", "--armor", "--clearsign", "--output", str(token_signed),
         "--local-user", "police@test.local", str(token_in)],
        env=gpg_keyring["env"], check=True, capture_output=True,
    )
    return {"path": token_signed, "payload": payload}


# --- Misc helpers -------------------------------------------------------------

@pytest.fixture
def frozen_time():
    from freezegun import freeze_time
    with freeze_time("2026-04-20 12:00:00") as f:
        yield f


@pytest.fixture
def sample_verdicts_pass() -> list[dict]:
    return [
        {"cop": "architect", "verdict": "PASS", "reasons": []},
        {"cop": "security", "verdict": "PASS", "reasons": []},
    ]


@pytest.fixture
def sample_verdicts_reject() -> list[dict]:
    return [
        {"cop": "architect", "verdict": "REJECT", "reasons": ["design flaw"]},
        {"cop": "security", "verdict": "REJECT", "reasons": ["no input validation"]},
    ]


@pytest.fixture
def sample_verdicts_split() -> list[dict]:
    return [
        {"cop": "architect", "verdict": "PASS", "reasons": []},
        {"cop": "security", "verdict": "REJECT", "reasons": ["leaky abstraction"]},
    ]
