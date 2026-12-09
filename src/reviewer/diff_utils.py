"""Unified-diff helpers.

GitHub only accepts inline review comments on lines that appear in the diff
hunk. We parse each patch to know which line numbers (in the new file) are
valid targets.
"""

from __future__ import annotations

import fnmatch
import re

from reviewer.models import FileChange

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_patch_lines(patch: str) -> tuple[list[int], list[int]]:
    """Return (added_lines, commentable_lines) in new-file numbering.

    commentable = added + unchanged context lines inside a hunk.
    """
    added: list[int] = []
    commentable: list[int] = []
    new_line = 0
    in_hunk = False
    for raw in patch.splitlines():
        match = HUNK_RE.match(raw)
        if match:
            new_line = int(match.group(3))
            in_hunk = True
            continue
        if not in_hunk or raw.startswith("\\"):  # "\ No newline at end of file"
            continue
        if raw.startswith("+"):
            added.append(new_line)
            commentable.append(new_line)
            new_line += 1
        elif raw.startswith("-"):
            continue  # removed line: exists only in the old file
        else:
            commentable.append(new_line)
            new_line += 1
    return added, commentable


def annotate_patch(patch: str) -> str:
    """Prefix each new-side line with its line number so the LLM can cite it."""
    out: list[str] = []
    new_line = 0
    for raw in patch.splitlines():
        match = HUNK_RE.match(raw)
        if match:
            new_line = int(match.group(3))
            out.append(raw)
            continue
        if raw.startswith("-"):
            out.append(f"     {raw}")
        elif raw.startswith("\\"):
            continue
        else:
            out.append(f"{new_line:>4} {raw}")
            new_line += 1
    return "\n".join(out)


def is_ignored(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def build_file_change(
    path: str, patch: str, status: str = "modified", additions: int = 0, deletions: int = 0
) -> FileChange:
    added, commentable = parse_patch_lines(patch)
    return FileChange(
        path=path,
        status=status,
        patch=patch,
        additions=additions or len(added),
        deletions=deletions,
        added_lines=added,
        commentable_lines=commentable,
    )


def parse_unified_diff(diff_text: str) -> list[FileChange]:
    """Split a full `git diff` output into FileChange objects (used offline/evals)."""
    files: list[FileChange] = []
    chunks = re.split(r"(?m)^diff --git ", diff_text)
    for chunk in chunks:
        if not chunk.strip():
            continue
        lines = chunk.splitlines()
        path = None
        status = "modified"
        for line in lines[:6]:
            if line.startswith("+++ "):
                target = line[4:].strip()
                path = target.removeprefix("b/")
            if line.startswith("new file mode"):
                status = "added"
            if line.startswith("deleted file mode"):
                status = "removed"
        if path in (None, "/dev/null"):
            continue
        hunk_start = next((i for i, ln in enumerate(lines) if ln.startswith("@@")), None)
        if hunk_start is None:
            continue
        patch = "\n".join(lines[hunk_start:])
        deletions = sum(
            1 for ln in lines[hunk_start:] if ln.startswith("-") and not ln.startswith("---")
        )
        files.append(build_file_change(path, patch, status=status, deletions=deletions))
    return files
