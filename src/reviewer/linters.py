"""Deterministic static analysis. Runs whatever linters are installed.

Cheap, fast and precise: anything a linter can catch should not cost LLM tokens.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

from reviewer.models import Category, FileChange, Finding, Severity

log = logging.getLogger(__name__)


def _run(cmd: list[str], cwd: Path) -> str:
    try:
        result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("Linter failed %s: %s", cmd[0], exc)
        return ""
    return result.stdout


def run_ruff(paths: list[str], repo_root: Path) -> list[Finding]:
    if not paths or not shutil.which("ruff"):
        return []
    raw = _run(["ruff", "check", "--output-format", "json", "--exit-zero", *paths], repo_root)
    findings = []
    for item in json.loads(raw or "[]"):
        rel = str(Path(item["filename"]).resolve().relative_to(repo_root.resolve()))
        code = item.get("code") or "ruff"
        findings.append(
            Finding(
                path=rel,
                line=item["location"]["row"],
                severity=Severity.medium if code.startswith(("F", "B", "S")) else Severity.low,
                category=Category.security if code.startswith("S") else Category.style,
                title=f"ruff {code}",
                message=item["message"],
                confidence=1.0,
                source="linter",
            )
        )
    return findings


def run_rubocop(paths: list[str], repo_root: Path) -> list[Finding]:
    if not paths or not shutil.which("rubocop"):
        return []
    raw = _run(["rubocop", "--format", "json", "--force-exclusion", *paths], repo_root)
    findings = []
    data = json.loads(raw or '{"files": []}')
    for file in data.get("files", []):
        for off in file.get("offenses", []):
            sev = off.get("severity", "convention")
            findings.append(
                Finding(
                    path=file["path"],
                    line=off["location"]["line"],
                    severity=Severity.medium if sev in ("error", "fatal") else Severity.low,
                    category=Category.security
                    if off["cop_name"].startswith("Security")
                    else Category.style,
                    title=f"rubocop {off['cop_name']}",
                    message=off["message"],
                    confidence=1.0,
                    source="linter",
                )
            )
    return findings


def run_linters(files: list[FileChange], repo_root: Path) -> list[Finding]:
    existing = [f for f in files if f.status != "removed" and (repo_root / f.path).exists()]
    py = [f.path for f in existing if f.path.endswith(".py")]
    rb = [f.path for f in existing if f.path.endswith((".rb", ".rake"))]
    findings = run_ruff(py, repo_root) + run_rubocop(rb, repo_root)
    # Only keep offenses on lines this PR actually added: we review the change,
    # not the legacy code around it.
    added = {f.path: set(f.added_lines) for f in files}
    return [f for f in findings if f.line in added.get(f.path, set())]
