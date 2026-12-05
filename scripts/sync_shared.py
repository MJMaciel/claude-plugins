#!/usr/bin/env python3
"""Keep code shared by several plugins in one source file; the plugins' copies are generated.

  python scripts/sync_shared.py                    # sync every copy, print what changed
  python scripts/sync_shared.py hook < input.json  # PostToolUse
  python scripts/sync_shared.py stop < input.json  # Stop

Why copies at all: once installed, a plugin can only use files inside its own folder
(`${CLAUDE_PLUGIN_ROOT}`), so each one ships its own copy. Why generated: the logic lives in one
file that is the only one anyone edits; the copies are build output, never read or edited by hand.

SHARED maps a source (repo-relative) to its path inside each plugin. A plugin gets the copy when it
has `hooks/hooks.json` (every hook runs through the launcher), so a new plugin gets it on the next sync.

Hook behavior (deterministic, no questions):
  - The source changed → copies are rewritten; exit 2 tells Claude which plugins changed (their
    versions are enforced by check_versions.py: above the pushed one, once per push).
  - A copy was edited (Edit/Write on it, or a shell command) → it is overwritten from the source;
    exit 2 tells Claude to edit the source instead.
  - Nothing out of sync → exit 0, silent.
Exit codes: 0 in sync, 2 something was synced or restored (hook), 1 changes written (CLI).
Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SHARED = {
    "scripts/run.sh": "scripts/run.sh",
}
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}


def targets(repo: Path) -> list[Path]:
    """Plugins that get the shared files: every plugin with hooks."""
    return sorted(p.parent.parent for p in repo.glob("plugins/*/hooks/hooks.json"))


def sync(repo: Path) -> list[tuple[Path, str]]:
    """Rewrite every copy that differs from its source. Returns (copy, source) pairs it changed."""
    changed = []
    for src_rel, dest_rel in SHARED.items():
        data = (repo / src_rel).read_bytes()
        for plugin in targets(repo):
            dest = plugin / dest_rel
            if dest.is_file() and dest.read_bytes() == data:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            changed.append((dest, src_rel))
    return changed


def rel(path: Path, repo: Path) -> str:
    return path.resolve().relative_to(repo.resolve()).as_posix()


def edited_copy(data: dict, repo: Path) -> str | None:
    """The generated copy an Edit/Write touched, if any."""
    if data.get("tool_name") not in EDIT_TOOLS:
        return None
    path = (data.get("tool_input") or {}).get("file_path") or ""
    if not path:
        return None
    try:
        r = rel(Path(path), repo)
    except ValueError:
        return None
    copies = {f"{rel(p, repo)}/{d}" for p in targets(repo) for d in SHARED.values()}
    return r if r in copies else None


def message(changed: list[tuple[Path, str]], repo: Path, copy_edited: str | None) -> str:
    plugins = sorted({rel(dest, repo).split("/")[1] for dest, _ in changed})
    sources = sorted({src for _, src in changed})
    lines = []
    if copy_edited:
        lines.append(f"`{copy_edited}` is a generated copy and was restored from its source. Make the "
                     f"change in {', '.join(f'`{s}`' for s in sources)} instead (rule in CLAUDE.md).")
    else:
        lines.append(f"Synced {', '.join(f'`{s}`' for s in sources)} into: {', '.join(plugins)}.")
        lines.append("Each of those plugins needs a version above the pushed one (plugin.json and "
                     "marketplace.json); check_versions.py enforces it when the turn ends.")
    lines.append("Never edit a generated copy, and never remove a plugin from the sync to avoid this.")
    return "\n".join(lines)


def repo_from(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


def hook(data: dict) -> int:
    repo = repo_from(data)
    copy_edited = edited_copy(data, repo)
    changed = sync(repo)
    if not changed:
        return 0
    print(message(changed, repo, copy_edited), file=sys.stderr)
    return 2


def stop(data: dict) -> int:
    """Safety net at the end of the turn: copies must match (sync always makes progress)."""
    repo = repo_from(data)
    changed = sync(repo)
    if not changed:
        return 0
    print(message(changed, repo, None), file=sys.stderr)
    return 2


def cli(_: dict) -> int:
    repo = Path(__file__).resolve().parent.parent
    changed = sync(repo)
    for dest, src in changed:
        print(f"synced {src} -> {rel(dest, repo)}")
    if not changed:
        print("shared files: in sync")
    return 1 if changed else 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.loads(sys.stdin.read() or "{}") if mode in {"hook", "stop"} else {}
        return {"hook": hook, "stop": stop}.get(mode, cli)(data)
    except Exception as exc:  # noqa: BLE001 - a crashed sync must block, not pass
        msg = (f"sync_shared.py crashed ({type(exc).__name__}: {exc}); shared copies were not checked. "
               "Tell the user; don't work around the hook.")
        if mode == "stop" and data.get("stop_hook_active"):  # a crash can't be fixed by Claude: block once
            print(json.dumps({"systemMessage": msg}))
            return 0
        print(msg, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
