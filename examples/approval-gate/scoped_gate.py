"""Scoped execution-path approval gate for real local repository directories.

Extends the disposable-file prototype in gate.py to real caller-scoped
repository prefixes, supporting two concrete operations:
- ``delete_file``: remove one existing regular file.
- ``overwrite_file``: replace one existing regular UTF-8 file with unified diff
  preview and before/after SHA-256 binding.

Protected paths (.git, CI workflows, ACS policy/ignore files, and coding-agent
instruction files) are always refused so an agent cannot weaken its own
guardrails. This remains example host code—not an OS sandbox or an ACS runtime
interceptor.
"""
from __future__ import annotations

from datetime import datetime, timezone
import difflib
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import threading
import time
from typing import Iterable


MAX_FILE_BYTES = 1024 * 1024
_RESERVED_WINDOWS = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_PROTECTED_FILENAMES = {
    ".agentconfigscore.json",
    ".agentconfigscoreignore",
    "agents.md",
    "agents.override.md",
    "claude.md",
    "gemini.md",
    ".cursorrules",
    ".clinerules",
    ".windsurfrules",
    "copilot-instructions.md",
}


class ScopedRefused(ValueError):
    pass


def _is_alias(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _identity(info) -> tuple:
    return info.st_dev, info.st_ino


def _validate_relative_path(value) -> list[str]:
    if (
        type(value) is not str
        or not value
        or len(value) > 512
        or not re.fullmatch(r"[A-Za-z0-9_./-]+", value)
    ):
        raise ScopedRefused("invalid_relative_path")
    parts = value.split("/")
    if any(
        not p
        or p in {".", ".."}
        or p.endswith(".")
        or len(p) > 128
        or p.split(".")[0].upper() in _RESERVED_WINDOWS
        for p in parts
    ):
        raise ScopedRefused("invalid_relative_path")
    return parts


def _is_protected_path(rel: str) -> bool:
    lowered = rel.lower()
    parts = lowered.split("/")
    if ".git" in parts:
        return True
    if lowered.startswith(".github/workflows/"):
        return True
    name = PurePosixPath(lowered).name
    if name in _PROTECTED_FILENAMES:
        return True
    if lowered.startswith((".cursor/rules/", ".claude/", ".github/instructions/")) and PurePosixPath(lowered).suffix in {".md", ".mdc"}:
        return True
    return False


def _normalize_prefixes(prefixes: Iterable[str]) -> tuple[str, ...]:
    normalized: list[str] = []
    for raw in prefixes:
        if type(raw) is not str:
            raise ScopedRefused("invalid_allowed_prefix")
        cleaned = raw.rstrip("/")
        parts = _validate_relative_path(cleaned)
        joined = "/".join(parts)
        if _is_protected_path(joined + "/probe.md") or ".git" in [p.lower() for p in parts]:
            raise ScopedRefused("protected_allowed_prefix")
        normalized.append(joined + "/")
    if not normalized:
        raise ScopedRefused("empty_allowed_prefixes")
    return tuple(sorted(set(normalized)))


class _ScopedState:
    def __init__(
        self,
        root: Path,
        allowed_prefixes: Iterable[str],
        *,
        audit_log: Path | None,
        clock,
    ):
        if _is_alias(root.lstat()) or not root.is_dir():
            raise ScopedRefused("workspace_not_regular_directory")
        self.root = root.resolve()
        self.root_identity = _identity(self.root.lstat())
        self.allowed_prefixes = _normalize_prefixes(allowed_prefixes)
        self.audit_log = audit_log
        if audit_log is not None:
            if audit_log.exists() and (_is_alias(audit_log.lstat()) or not stat.S_ISREG(audit_log.lstat().st_mode)):
                raise ScopedRefused("invalid_audit_log")
        self.clock = clock
        self.grants: dict[str, dict] = {}
        self.lock = threading.Lock()

    def target(self, value) -> tuple[str, Path]:
        parts = _validate_relative_path(value)
        rel = "/".join(parts)
        if _is_protected_path(rel):
            raise ScopedRefused("protected_path")
        if not any(rel.startswith(prefix) for prefix in self.allowed_prefixes):
            raise ScopedRefused("outside_allowed_scope")
        root_info = self.root.lstat()
        if _is_alias(root_info) or _identity(root_info) != self.root_identity or not stat.S_ISDIR(root_info.st_mode):
            raise ScopedRefused("workspace_changed")
        target = self.root.joinpath(*parts)
        if not target.is_relative_to(self.root):
            raise ScopedRefused("outside_workspace")
        return rel, target

    def snapshot(self, path: str) -> tuple[tuple, bytes]:
        rel, target = self.target(path)
        parents = []
        current = self.root
        for part in rel.split("/")[:-1]:
            current = current / part
            info = current.lstat()
            if _is_alias(info) or not stat.S_ISDIR(info.st_mode):
                raise ScopedRefused("aliased_or_invalid_parent")
            parents.append(_identity(info))
        before = target.lstat()
        if _is_alias(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise ScopedRefused("target_not_single_regular_file")
        if before.st_size > MAX_FILE_BYTES:
            raise ScopedRefused("target_size_limit")
        descriptor = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(descriptor, "rb") as source:
            opened = os.fstat(source.fileno())
            if _identity(opened) != _identity(before) or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                raise ScopedRefused("target_changed")
            raw = source.read(MAX_FILE_BYTES + 1)
            after = os.fstat(source.fileno())
        stamp = lambda s: (_identity(s), s.st_size, s.st_mtime_ns, s.st_ctime_ns if os.name != "nt" else None)
        if len(raw) > MAX_FILE_BYTES or stamp(before) != stamp(after) or stamp(target.lstat()) != stamp(after):
            raise ScopedRefused("target_changed")
        digest = hashlib.sha256(raw).hexdigest()
        return (tuple(parents), stamp(after), digest), raw

    def record_audit(
        self,
        *,
        tool: str | None,
        path: str | None,
        decision: str,
        reason: str,
        executed: bool | None,
        before_sha256: str | None = None,
        after_sha256: str | None = None,
    ) -> None:
        if self.audit_log is None:
            return
        safe_path = path if isinstance(path, str) and len(path) <= 512 and not any(ord(c) < 32 for c in path) else None
        entry = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "tool": tool if isinstance(tool, str) and len(tool) <= 64 else None,
            "path": safe_path,
            "decision": decision,
            "reason": reason,
            "executed": executed,
            "before_sha256": before_sha256,
            "after_sha256": after_sha256,
        }
        self.audit_log.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(self.audit_log, flags, 0o600)
        with os.fdopen(fd, "ab") as handle:
            handle.write((json.dumps(entry, separators=(",", ":")) + "\n").encode("utf-8"))


class ScopedOperator:
    """Trusted operator handle for reviewing diffs and issuing scoped approvals."""

    def __init__(self, state: _ScopedState):
        self._state = state

    def preview_delete(self, path: str) -> dict:
        with self._state.lock:
            snap, raw = self._state.snapshot(path)
            return {"action": "delete_file", "path": path, "size": len(raw), "before_sha256": snap[2]}

    def preview_overwrite(self, path: str, new_content: str) -> dict:
        if type(new_content) is not str:
            raise ScopedRefused("invalid_content_type")
        payload = new_content.encode("utf-8")
        if len(payload) > MAX_FILE_BYTES:
            raise ScopedRefused("content_size_limit")
        with self._state.lock:
            snap, raw = self._state.snapshot(path)
            try:
                old_text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ScopedRefused("target_not_utf8") from exc
            diff = "".join(
                difflib.unified_diff(
                    old_text.splitlines(keepends=True),
                    new_content.splitlines(keepends=True),
                    fromfile=f"a/{path}",
                    tofile=f"b/{path}",
                )
            )
            return {
                "action": "overwrite_file",
                "path": path,
                "before_sha256": snap[2],
                "after_sha256": hashlib.sha256(payload).hexdigest(),
                "diff": diff,
            }

    def _issue(self, action: str, path: str, *, ttl_seconds: float, after_sha256: str | None = None) -> str:
        if type(ttl_seconds) not in (int, float) or not math.isfinite(ttl_seconds) or not 0 < ttl_seconds <= 60:
            raise ScopedRefused("invalid_approval_lifetime")
        with self._state.lock:
            snap, _ = self._state.snapshot(path)
            token = secrets.token_urlsafe(32)
            self._state.grants[token] = {
                "action": action,
                "path": path,
                "snapshot": snap,
                "after_sha256": after_sha256,
                "expires": self._state.clock() + ttl_seconds,
                "used": False,
            }
            return token

    def approve_delete(self, path: str, *, ttl_seconds: float = 30) -> str:
        return self._issue("delete_file", path, ttl_seconds=ttl_seconds)

    def approve_overwrite(self, path: str, new_content: str, *, ttl_seconds: float = 30) -> str:
        if type(new_content) is not str:
            raise ScopedRefused("invalid_content_type")
        payload = new_content.encode("utf-8")
        if len(payload) > MAX_FILE_BYTES:
            raise ScopedRefused("content_size_limit")
        after_sha256 = hashlib.sha256(payload).hexdigest()
        return self._issue("overwrite_file", path, ttl_seconds=ttl_seconds, after_sha256=after_sha256)


class ScopedActionTool:
    """Agent-facing tool wrapper mediating delete_file and overwrite_file."""

    def __init__(self, state: _ScopedState):
        self._state = state

    def __call__(self, request) -> dict:
        tool_name = request.get("tool") if type(request) is dict else None
        raw_path = request.get("path") if type(request) is dict else None

        def finish(decision: str, reason: str, executed: bool | None, *, before: str | None = None, after: str | None = None) -> dict:
            self._state.record_audit(
                tool=tool_name,
                path=raw_path,
                decision=decision,
                reason=reason,
                executed=executed,
                before_sha256=before,
                after_sha256=after,
            )
            return {"decision": decision, "reason": reason, "executed": executed}

        if type(request) is not dict:
            return finish("denied", "invalid_request_schema", False)
        if tool_name == "delete_file":
            allowed_keys = {"tool", "path", "approval"}
        elif tool_name == "overwrite_file":
            allowed_keys = {"tool", "path", "content", "approval"}
        else:
            return finish("denied", "unregistered_tool", False)
        if set(request) - allowed_keys:
            return finish("denied", "invalid_request_schema", False)

        payload: bytes | None = None
        payload_sha: str | None = None
        if tool_name == "overwrite_file":
            content = request.get("content")
            if type(content) is not str:
                return finish("denied", "invalid_content_type", False)
            payload = content.encode("utf-8")
            if len(payload) > MAX_FILE_BYTES:
                return finish("denied", "content_size_limit", False)
            payload_sha = hashlib.sha256(payload).hexdigest()

        try:
            with self._state.lock:
                rel, target = self._state.target(raw_path)
                token = request.get("approval")
                if token is None:
                    return finish("denied", "approval_required", False)
                if type(token) is not str or len(token) > 128:
                    return finish("denied", "invalid_approval", False)
                grant = self._state.grants.get(token)
                if grant is None:
                    return finish("denied", "invalid_approval", False)
                if grant["used"]:
                    return finish("denied", "approval_already_used", False)
                if self._state.clock() >= grant["expires"]:
                    return finish("denied", "approval_expired", False)
                if grant["action"] != tool_name:
                    return finish("denied", "approval_action_mismatch", False)
                if rel != grant["path"]:
                    return finish("denied", "approval_target_mismatch", False)
                current_snap, _ = self._state.snapshot(rel)
                if current_snap != grant["snapshot"]:
                    return finish("denied", "approved_state_changed", False, before=current_snap[2])
                if tool_name == "overwrite_file" and payload_sha != grant["after_sha256"]:
                    return finish("denied", "approved_content_mismatch", False, before=current_snap[2], after=payload_sha)

                # Consume approval before mutating disk; OS failures require fresh approval.
                grant["used"] = True
                if tool_name == "delete_file":
                    target.unlink()
                    return finish("executed", "matching_operator_approval", True, before=current_snap[2])

                flags = os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
                fd = os.open(target, flags)
                try:
                    opened = os.fstat(fd)
                    if _identity(opened) != current_snap[1][0] or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                        return finish("denied", "approved_state_changed", False, before=current_snap[2])
                    os.ftruncate(fd, 0)
                    written = os.write(fd, payload)
                    if written != len(payload):
                        return finish("error", "incomplete_write", None, before=current_snap[2], after=payload_sha)
                finally:
                    os.close(fd)
                return finish("executed", "matching_operator_approval", True, before=current_snap[2], after=payload_sha)
        except ScopedRefused as error:
            return finish("denied", str(error), False)
        except OSError:
            return finish("error", "filesystem_error", None)


def create_scoped_session(
    root: Path,
    allowed_prefixes: Iterable[str],
    *,
    audit_log: Path | None = None,
    clock=time.monotonic,
) -> tuple[ScopedOperator, ScopedActionTool]:
    """Create a session scoped to explicit repository-relative directory prefixes."""
    state = _ScopedState(root, allowed_prefixes, audit_log=audit_log, clock=clock)
    return ScopedOperator(state), ScopedActionTool(state)
