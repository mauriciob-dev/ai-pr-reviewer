"""Tools the per-file review agent can call.

They operate on the checked-out repository (actions/checkout puts the PR head
on disk), so they are fast, free and don't consume GitHub API quota.
All of them are read-only and sandboxed to the repo root.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from langchain_core.tools import BaseTool, tool

MAX_TOOL_OUTPUT = 6000


def _safe_path(repo_root: Path, rel_path: str) -> Path:
    """Resolve a path and refuse anything that escapes the repo (../../etc/passwd)."""
    root = repo_root.resolve()
    target = (root / rel_path).resolve()
    if root != target and root not in target.parents:
        raise ValueError(f"Path outside repository: {rel_path}")
    return target


def _truncate(text: str) -> str:
    if len(text) <= MAX_TOOL_OUTPUT:
        return text
    return text[:MAX_TOOL_OUTPUT] + f"\n... [truncated, {len(text) - MAX_TOOL_OUTPUT} chars more]"


def make_tools(repo_root: Path) -> list[BaseTool]:
    @tool
    def read_file(path: str, start_line: int = 1, end_line: int = 200) -> str:
        """Read a file from the repository (new version) with line numbers.
        Use it to see code around the change: callers, class definition, imports."""
        try:
            target = _safe_path(repo_root, path)
            lines = target.read_text(errors="replace").splitlines()
        except (ValueError, OSError) as exc:
            return f"ERROR: {exc}"
        start = max(start_line, 1)
        end = min(end_line, len(lines))
        body = "\n".join(f"{i:>4} {lines[i - 1]}" for i in range(start, end + 1))
        return _truncate(f"{path} (lines {start}-{end} of {len(lines)})\n{body}")

    @tool
    def search_code(pattern: str) -> str:
        """Search the repository for a literal string (e.g. a method or class name).
        Returns matching lines as path:line:content. Use it to find callers or definitions."""
        try:
            result = subprocess.run(
                [
                    "git",
                    "grep",
                    "--no-index",
                    "--exclude-standard",
                    "-n",
                    "-F",
                    "-I",
                    "--",
                    pattern,
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"ERROR: {exc}"
        if result.returncode not in (0, 1):
            return f"ERROR: {result.stderr.strip()}"
        return _truncate(result.stdout.strip() or "No matches")

    @tool
    def find_tests(path: str) -> str:
        """Find test/spec files related to a source file, by naming convention."""
        stem = Path(path).stem
        candidates = [
            f"{stem}_spec.rb",
            f"{stem}_test.rb",
            f"test_{stem}.py",
            f"{stem}_test.py",
            f"{stem}.spec.ts",
            f"{stem}.test.ts",
        ]
        root = repo_root.resolve()
        hits = [
            str(p.relative_to(root))
            for name in candidates
            for p in root.rglob(name)
            if ".git" not in p.parts and "node_modules" not in p.parts
        ]
        return "\n".join(sorted(set(hits))) or "No related tests found"

    return [read_file, search_code, find_tests]
