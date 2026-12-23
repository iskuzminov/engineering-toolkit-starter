"""Shared paths and state helpers for the Engineering Toolkit."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = Path('.toolkit/state.json')


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_state(target: Path) -> dict:
    path = target / STATE_PATH
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))


def state_bytes(state: dict) -> bytes:
    return (json.dumps(state, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def write_state(target: Path, state: dict) -> None:
    path = target / STATE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    data = state_bytes(state)
    if path.exists() and path.read_bytes() == data:
        return
    path.write_bytes(data)
