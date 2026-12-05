#!/bin/sh
# Hook launcher: finds a Python that starts, then runs a hook script with it.
#
#   sh run.sh <script.py> [args...] < hook_input.json
#
# Why: when `python` itself is broken (a pyenv shim with no version set, a Store alias, a missing
# interpreter), the hook used to fail with "No stderr output" and every hook blocked; a Stop hook
# looped until Claude Code's own cap. This launcher never needs Python to explain the problem.
#
# Speed: the interpreter that worked last is cached (its real executable, from sys.executable) and
# tried first, so version-manager shims run only on a cache miss. A pyenv-win shim costs ~900 ms per
# call, more than the hook itself; the real interpreter starts in ~200 ms. Hook scripts use only the
# standard library (3.11+), so any working interpreter will do, not the project's pinned one.
#
# Order: the cached executable, then python3, python, and the Windows `py -3` launcher. A hook script
# always exits 0 or 2 (its main catches everything), so any other exit code means that interpreter
# didn't run it: drop it from the cache and try the next one. If none works:
#   - SessionStart / UserPromptSubmit: warn the user, don't block (blocking would drop the prompt).
#   - Stop / SubagentStop: block once with the reason; when Claude Code re-runs the hook after that
#     block (stop_hook_active), allow and warn, so it can't loop.
#   - any other event (PreToolUse, PostToolUse): block with the reason ("can't validate → block").
#
# GENERATED COPIES: the only source is scripts/run.sh at the repo root. scripts/sync_shared.py copies
# it into every plugin with hooks (a plugin can only use files inside its own folder once installed).
# Edit only the source; a hook in the repo restores any edited copy and rewrites them all on a change.

script="${0%/*}/$1"
shift
hook_args="$*"  # simple words (init, hook, stop...): passed unquoted below
cache="${TMPDIR:-/tmp}/claude-hook-python"

# Read the hook input with builtins only: on Windows (Git Bash) every external command or subshell
# costs 60-90 ms, so the fast path below starts no process but Python itself.
input=""
while IFS= read -r line || [ -n "$line" ]; do
  input="$input$line
"
done

# Fast path: the cached interpreter, stdout and stderr passed straight through.
exe=""
[ -f "$cache" ] && { IFS= read -r exe || true; } < "$cache"  # no trailing newline: read fails but sets exe
if [ -n "$exe" ] && [ -f "$exe" ]; then
  # shellcheck disable=SC2086
  "$exe" "$script" $hook_args <<EOF
$input
EOF
  rc=$?
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 2 ]; then
    exit "$rc"
  fi
fi
rm -f "$cache"  # missing or broken: resolve again below

tmp=$(mktemp 2>/dev/null || echo "${TMPDIR:-/tmp}/claude-hook-$$")
last=""

# try <label> <interpreter command...>: run the hook with it; exit with the hook's code if it ran.
try() {
  label=$1
  shift
  # shellcheck disable=SC2086
  out=$(printf '%s' "$input" | "$@" "$script" $hook_args 2>"$tmp")
  rc=$?
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 2 ]; then
    cat "$tmp" >&2
    rm -f "$tmp"
    [ -n "$out" ] && printf '%s\n' "$out"
    exit "$rc"
  fi
  detail=$(printf '%s %s' "$out" "$(cat "$tmp")" | tr '\r\n' '  ' | cut -c1-300)
  last="\`$label\` exited $rc: $detail"
}

for py in python3 python "py -3"; do
  # The real executable behind the name (a shim, the py launcher), with forward slashes.
  # shellcheck disable=SC2086
  exe=$($py -c 'import sys; print(sys.executable.replace(chr(92), "/"))' 2>/dev/null | tr -d '\r')
  if [ -n "$exe" ] && [ -f "$exe" ]; then
    printf '%s' "$exe" > "$cache" 2>/dev/null
    try "$py" "$exe"
    rm -f "$cache"
  else
    # shellcheck disable=SC2086
    try "$py" $py
  fi
done
rm -f "$tmp"

name=$(basename "$script")
msg="Hook $name could not start Python (tried python3, python, py -3; last: $last). Ask the user to check that \`python --version\` works in this project (e.g. a pyenv shim with no version set, or a .python-version naming a version that isn't installed). Don't work around the hook."
json_msg=$(printf '%s' "$msg" | sed 's/\\/\\\\/g; s/"/\\"/g')

event=$(printf '%s' "$input" | sed -n 's/.*"hook_event_name"[[:space:]]*:[[:space:]]*"\([A-Za-z]*\)".*/\1/p' | head -n 1)
case "$event" in
  SessionStart|UserPromptSubmit)
    printf '{"systemMessage": "%s"}\n' "$json_msg"
    exit 0 ;;
  Stop|SubagentStop)
    if printf '%s' "$input" | grep -q '"stop_hook_active"[[:space:]]*:[[:space:]]*true'; then
      printf '{"systemMessage": "%s Claude was allowed to stop after one block."}\n' "$json_msg"
      exit 0
    fi
    printf '%s\n' "$msg" >&2
    exit 2 ;;
  *)
    printf '%s\n' "$msg" >&2
    exit 2 ;;
esac
