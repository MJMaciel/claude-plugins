#!/usr/bin/env python3
"""Every plugin that changed since the last push has a new version (repo-level check, not a plugin).

  python scripts/check_versions.py                  # print problems, exit 1 if any
  python scripts/check_versions.py stop < input.json  # Stop hook (see hooklib.stop_gate)

The rule (CLAUDE.md): a plugin whose files differ from the pushed state needs a version higher than
the pushed one, once per push, not once per change: if an earlier unpushed change already bumped it,
nothing more is needed. The pushed state is the branch's upstream (`@{upstream}`, else `origin/HEAD`,
`origin/main`, `origin/master`) as the local git last saw it: no network call, and a push updates it.
Also always: each plugin's version in `.claude-plugin/marketplace.json` equals its `plugin.json`.

Doesn't apply (allow): not a git repository, or no pushed branch yet. A new plugin (not in the pushed
state) needs no bump. Standard library only.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from hooklib import crash, repo_from, stop_gate

CANDIDATES = ("@{upstream}", "origin/HEAD", "origin/main", "origin/master")


def git(repo: Path, *args: str) -> tuple[int, str]:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout


def pushed_ref(repo: Path) -> str | None:
    if git(repo, "rev-parse", "--is-inside-work-tree")[0] != 0:
        return None
    for ref in CANDIDATES:
        code, out = git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if code == 0 and out.strip():
            return ref
    return None


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split(".") if x.isdigit())


def marketplace_versions(repo: Path) -> dict[str, str]:
    data = json.loads((repo / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    return {p["name"]: p.get("version", "") for p in data.get("plugins", [])}


def changed_plugins(repo: Path, ref: str) -> set[str]:
    names: set[str] = set()
    _, diff = git(repo, "diff", "--name-only", ref, "--", "plugins")
    _, new = git(repo, "ls-files", "--others", "--exclude-standard", "--", "plugins")
    for path in (diff + new).splitlines():
        parts = path.strip().split("/")
        if len(parts) > 2 and parts[0] == "plugins":  # plugins/<name>/..., not plugins/ROADMAP.md
            names.add(parts[1])
    return names


def problems(repo: Path) -> list[str]:
    errors = []
    market = marketplace_versions(repo)
    plugins = {p.parent.parent.name: p for p in repo.glob("plugins/*/.claude-plugin/plugin.json")}
    for name, pj in sorted(plugins.items()):
        version = json.loads(pj.read_text(encoding="utf-8")).get("version", "")
        if market.get(name) != version:
            errors.append(f"{name}: plugin.json says {version}, marketplace.json says {market.get(name)}; "
                          "make them equal.")
    ref = pushed_ref(repo)
    if ref is None:
        return errors
    for name in sorted(changed_plugins(repo, ref) & plugins.keys()):
        code, old = git(repo, "show", f"{ref}:plugins/{name}/.claude-plugin/plugin.json")
        if code != 0:
            continue  # new plugin: nothing pushed to compare with
        pushed = json.loads(old).get("version", "")
        current = json.loads(plugins[name].read_text(encoding="utf-8")).get("version", "")
        if version_tuple(current) <= version_tuple(pushed):
            errors.append(f"{name}: files changed since the last push ({ref}), but the version is still "
                          f"{current} (pushed: {pushed}); bump it (patch for fixes, minor for new behavior).")
    return errors


def report(errors: list[str]) -> str:
    return ("Plugin versions (rule in CLAUDE.md): a plugin changed since the last push needs a version above "
            "the pushed one, once per push; plugin.json and marketplace.json must match.\n"
            + "\n".join(f"- {e}" for e in errors)
            + "\nFix the versions; never revert the changes or edit this check to get past it.")


def stop(data: dict) -> int:
    errors = problems(repo_from(data))
    return stop_gate(data, "versions", errors, report(errors))


def cli() -> int:
    errors = problems(Path(__file__).resolve().parent.parent)
    print(report(errors) if errors else "versions: ok")
    return 1 if errors else 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    data: dict = {}
    try:
        if mode == "stop":
            data = json.loads(sys.stdin.read() or "{}")
            return stop(data)
        return cli()
    except Exception as exc:  # noqa: BLE001 - a crashed check must block, not pass
        return crash(mode, data, "check_versions.py", exc)


if __name__ == "__main__":
    sys.exit(main())
