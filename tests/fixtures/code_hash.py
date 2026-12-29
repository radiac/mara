"""
Guard against third-party code changing under code which relies on its internals
"""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
from typing import Any


HASH_FILE = Path(__file__).parent.parent / "code_hashes.json"


def assert_code_hash(target: Any):
    """
    Check the source of a class, function or method has not changed since it was
    last reviewed

    The hash is saved the first time a target is checked. If the source changes later
    the check fails: review what changed in the code which depends on it, then delete
    its entry from ``tests/code_hashes.json`` and run the test again.
    """
    name = f"{target.__module__}.{target.__qualname__}"
    current = hashlib.sha256(inspect.getsource(target).encode("utf-8")).hexdigest()

    hashes: dict[str, str] = {}
    if HASH_FILE.exists():
        hashes = json.loads(HASH_FILE.read_text())

    if name not in hashes:
        hashes[name] = current
        HASH_FILE.write_text(json.dumps(hashes, indent=4, sort_keys=True) + "\n")
        return

    assert hashes[name] == current, (
        f"Source of {name} has changed. Check the code which relies on it, then "
        f"delete its entry in {HASH_FILE.name} and re-run the test."
    )
