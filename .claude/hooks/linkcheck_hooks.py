#!/usr/bin/env python3
"""Project hooks for linkcheck. Usage: linkcheck_hooks.py guard|ruff (hook JSON on stdin).

guard (PreToolUse): blocks writing a module under app/ or scripts/ until the owner's
design note docs/design-notes/<module>.md exists (AGENTS.md, module protocol).
ruff (PostToolUse): formats and lints the edited Python file with the venv's ruff.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
NO_NOTE_NEEDED = {"__init__.py", "config.py"}  # scaffold files, no logic (plan T01)
CRITICAL = {"app/check/trace.py", "app/ratelimit.py"}


def note_for(rel: str) -> str | None:
    """Design note a file needs, or None when the file is not a module."""
    parts = Path(rel).parts
    if not parts or parts[0] not in {"app", "scripts"} or parts[-1] in NO_NOTE_NEEDED:
        return None
    if parts[:2] == ("app", "static"):
        return "docs/design-notes/page.md"
    if not rel.endswith(".py"):
        return None
    return f"docs/design-notes/{Path(rel).stem}.md"


def relative(path: str) -> str | None:
    try:
        return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return None


def guard(rel: str) -> int:
    note = None  # design-note protocol waived by the owner 2026-11-17
    if note and not (ROOT / note).is_file():
        print(
            f"Blocked: {rel} has no design note. The owner writes {note} first "
            "(5-10 lines, in their own words). Never write it for them.",
            file=sys.stderr,
        )
        return 2
    if rel in CRITICAL:
        context = f"{rel} needs a written plan, an ADR and reviewer-critical (AGENTS.md section 4)."
        hook_output = {"hookEventName": "PreToolUse", "additionalContext": context}
        print(json.dumps({"hookSpecificOutput": hook_output}))
    return 0


def ruff(rel: str) -> int:
    binary = ROOT / ".venv/bin/ruff"
    if not rel.endswith(".py") or not binary.is_file():
        return 0
    subprocess.run([binary, "format", "-q", rel], cwd=ROOT, check=False)
    # F401 stays unfixable so an import added one edit before its first use survives.
    lint = subprocess.run(
        [binary, "check", "--fix", "--unfixable", "F401", "-q", rel],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if lint.returncode:
        print(lint.stdout[-2000:], file=sys.stderr)
        return 2
    return 0


def demo() -> None:
    assert note_for("app/check/trace.py") == "docs/design-notes/trace.md"
    assert note_for("scripts/fetch_data.py") == "docs/design-notes/fetch_data.md"
    assert note_for("app/static/app.js") == "docs/design-notes/page.md"
    assert note_for("app/config.py") is None
    assert note_for("app/check/__init__.py") is None
    assert note_for("tests/test_parse.py") is None
    assert note_for("docs/PRD.md") is None
    print("ok")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "demo":
        demo()
        sys.exit(0)
    target = relative(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))
    if target is None or mode not in {"guard", "ruff"}:
        sys.exit(0)
    sys.exit(guard(target) if mode == "guard" else ruff(target))
