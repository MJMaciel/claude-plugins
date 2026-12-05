"""Shared by this repo's own hook scripts (not by plugins: they ship generated copies of `run.sh` only).

`stop_gate` is the deterministic Stop behavior every repo check uses: block while errors exist and
each retry makes progress; release, with a message for the user, after a retry with no progress at
all (same errors as the block before), because then something outside Claude stopped it (e.g. the
permission system refused an edit the user forbade). Blocking then would loop forever, and a hook
can't override the user's own permissions. The next turn starts forced again.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

STATE_DIR = Path(tempfile.gettempdir()) / "claude-repo-checks"


def repo_from(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def stop_gate(data: dict, check: str, errors: list[str], block_text: str) -> int:
    """Stop hook outcome for one check. `check` names its state file; `block_text` goes to Claude."""
    sid = re.sub(r"[^\w-]", "_", str(data.get("session_id") or "default"))
    state = STATE_DIR / f"{check}-{sid}.txt"
    if not errors:
        state.unlink(missing_ok=True)
        return 0
    digest = hashlib.sha256("\n".join(errors).encode()).hexdigest()
    previous = state.read_text(encoding="utf-8") if state.is_file() else ""
    if data.get("stop_hook_active") and previous == digest:
        state.unlink(missing_ok=True)
        print(json.dumps({"systemMessage": (
            f"The turn ended with {len(errors)} unresolved {check} problem(s): Claude made no progress after "
            "the Stop hook blocked (e.g. an edit was refused). The next turn will be required to fix them:\n"
            + "\n".join(f"- {e}" for e in errors))}))
        return 0
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state.write_text(digest, encoding="utf-8")
    print(block_text, file=sys.stderr)
    return 2


def crash(mode: str, data: dict, script: str, exc: Exception) -> int:
    """A crashed check blocks (can't validate → block), but a Stop hook only once: Claude can't fix it."""
    msg = (f"{script} crashed ({type(exc).__name__}: {exc}); nothing was checked. "
           "Tell the user; don't work around the hook.")
    if mode == "prompt" or (mode == "stop" and data.get("stop_hook_active")):
        print(json.dumps({"systemMessage": msg}))
        return 0
    print(msg, file=sys.stderr)
    return 2
