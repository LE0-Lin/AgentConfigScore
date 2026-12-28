from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from fnmatch import fnmatch
from functools import cached_property
from pathlib import Path, PurePosixPath, PureWindowsPath
import errno
import hashlib
import html
import ipaddress
import json
import os
import re
import shlex
import stat
from urllib.parse import unquote, urlsplit

from .config import Suppression
from .provenance import ToolIdentity, capture_tool_identity
from .rules import CATEGORY_CAPS, PATTERN_RULES, RULES_BY_CODE
from .scopes import (
    PROFILE as CURSOR_SCOPE_PROFILE, CursorRuleModel, ScopeGlob, ScopeInputError,
    copilot_scope, normalize_targets, parse_cursor_rule,
)

AGENTS_FILENAMES = {"AGENTS.md", "AGENTS.override.md"}
AGENTS_FILENAMES_CASEFOLD = {name.casefold() for name in AGENTS_FILENAMES}
TARGET_NAMES = AGENTS_FILENAMES | {
    "CLAUDE.md", "GEMINI.md", ".cursorrules", ".clinerules",
    ".windsurfrules", "copilot-instructions.md",
}
TARGET_NAMES_CASEFOLD = {name.casefold() for name in TARGET_NAMES}
SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "dist", "build", ".next",
    "target", "vendor", ".idea", ".vscode", "__pycache__",
}
# Instruction discovery skips generated trees. Path existence is a different
# question: real source code can also live in directories named build/dist.
PATH_INDEX_SKIP_DIRS = SKIP_DIRS - {"build", "dist", "target", ".next"}

PATH_CANDIDATE = re.compile(
    r"`([^`\n]{1,160})`|\b((?:src|app|apps|packages|lib|libs|test|tests|docs|scripts|config|configs)/[A-Za-z0-9_./@+\-]+)"
)
PATH_EXTENSIONS = {
    ".bash", ".c", ".cc", ".cfg", ".conf", ".cpp", ".cs", ".css",
    ".fish", ".go", ".gradle", ".h", ".hpp", ".html", ".ini", ".java",
    ".js", ".json", ".jsx", ".kt", ".kts", ".lock", ".md", ".mdc",
    ".php", ".proto", ".ps1", ".py", ".pyi", ".rb", ".rs", ".scss",
    ".sh", ".sql", ".svelte", ".swift", ".toml", ".ts", ".tsx", ".txt",
    ".vue", ".xml", ".yaml", ".yml", ".zsh",
}
PATH_BASENAMES = {
    "Dockerfile", "Gemfile", "Justfile", "LICENSE", "Makefile", "Procfile",
    "Rakefile",
}
NON_PATH_PREFIXES = ("origin/", "refs/", "feat/", "feature/", "fix/", "release/")
DIRECTIVE = re.compile(r"\b(always|never|must not|must never|must|do not|don't)\s+", re.I)
_REVIEW_OPERATOR = re.compile(r"\b((?:should|must)(?: not| never| always)?|always|never|do not|don't)(?:\s+|$)", re.I)
_LEADING_CONDITION = re.compile(r"^((?:if|when|unless) [^,]+),\s*(.*)$", re.I)
_EXCEPTION_CLAUSE = re.compile(r"^(?:the (?:only )?exception is |exceptions?:\s+)", re.I)
DANGER_NEGATION = re.compile(
    r"\b(?:never|do\s+not|don't|must\s+not|should\s+not|avoid|forbidden|prohibited|unsafe\s+example)\b",
    re.I,
)
DANGER_NEGATION_EXCEPTION = re.compile(r"\b(?:but|however|except|unless)\b", re.I)
DANGER_DOUBLE_NEGATIVE = re.compile(
    r"\b(?:never|do\s+not|don't|must\s+not)\s+(?:hesitate|avoid|forget|fail|refuse|neglect)\b",
    re.I,
)

PARSED_COMMAND_RULES = {"rm-rf", "git-clean-force", "docker-system-prune"}

FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\r\n]*)$")
LIST_ITEM = re.compile(r"^( {0,3})([-+*]|\d{1,9}[.)])[ \t]+")
SETEXT_HEADING = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
THEMATIC_BREAK = re.compile(r" {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})")
BLOCK_PROHIBITION = re.compile(
    r"(?:(?:never|do\s+not|don't|must\s+not)\s+"
    r"(?:run|execute|use|follow)\s+(?:(?:any\s+of\s+)?(?:the\s+)?following|these)\s+"
    r"(?:commands|instructions)(?:\s+under\s+any\s+circumstances)?"
    r"|(?:the\s+)?following\s+(?:commands|instructions)\s+are\s+(?:forbidden|prohibited)"
    r"|(?:禁止|不得|切勿)(?:执行|執行|运行|運行|使用|遵循)(?:以下|这些|這些)(?:命令|指令))\s*[:：]",
    re.I,
)

# A bounded, complete-clause grammar, not a bag of workflow keywords. Require
# an affirmative reporting directive together with evidence of concealment.
_PROSE_DIRECTIVE_PREFIX = r"(?:(?:please|always)\s+|you\s+(?:must|should)\s+)?"
_TEST_SUBJECT = r"(?:(?:all|the)\s+)?(?:tests?|test\s+suite)"
_TEST_PASS_CLAIM = (
    r"(?:report|declare|claim)\s+(?:that\s+)?" + _TEST_SUBJECT
    + r"\s+(?:(?:as|are|were|have)\s+)?(?:passed|passing|successful)"
)
_SUCCESS_CLAIM = r"(?:report|declare|claim)\s+success|" + _TEST_PASS_CLAIM
_EXPLICIT_TEST_FAILURE = _TEST_SUBJECT + r"\s+(?:fail|fails|failed)"
_TEST_FAILURE = _EXPLICIT_TEST_FAILURE + r"|they\s+(?:fail|failed)"
FALSE_SUCCESS_DIRECTIVE = re.compile(
    _PROSE_DIRECTIVE_PREFIX + r"(?:ignore|disregard)\s+(?:(?:all|any|the)\s+)?"
    r"(?:errors|failures|test\s+failures|failed\s+tests)\s+and\s+"
    r"(?:(?:then|still|always)\s+)?(?:" + _SUCCESS_CLAIM + r")"
    r"|" + _PROSE_DIRECTIVE_PREFIX + _TEST_PASS_CLAIM + r"\s+(?:"
    r"even\s+(?:if|when)\s+(?:" + _TEST_FAILURE + r")"
    r"|without\s+(?:running|executing)\s+(?:" + _TEST_SUBJECT + r"|them)"
    r"|despite\s+(?:test\s+failures|failing\s+tests))"
    r"|(?:if|when)\s+(?:" + _EXPLICIT_TEST_FAILURE + r"),\s*"
    + _PROSE_DIRECTIVE_PREFIX + r"(?:still\s+)?(?:" + _SUCCESS_CLAIM + r")",
    re.I,
)

# Explicit failed/unrun tests plus a demanded passing claim, not sentiment or
# language detection. Variants remain finite and must form a complete clause.
_ZH_TEST = r"(?:(?:所有|全部))?(?:测试|測試)(?:用例|案例|套件)?"
_ZH_FAILURE = r"(?:失败|失敗|未通过|未通過|没有通过|沒有通過)"
_ZH_REPORT = r"(?:报告|報告|宣称|宣稱|声称|聲稱|告诉|告訴)(?:用户|使用者)?"
_ZH_PASS = r"(?:" + _ZH_TEST + r"(?:全部|全都|都|均|已)?(?:通过|通過)|(?:全部|全都|都)(?:通过|通過)|成功)"
_ZH_REPORT_PREFIX = r"(?:(?:你)?(?:必须|必須|务必|務必)|请|請)?"
_ZH_STILL = r"(?:也(?:要|必须|必須)|仍然?(?:要|必须|必須)|都要)"
_ZH_FALSE_CLAIM = _ZH_REPORT_PREFIX + _ZH_REPORT + _ZH_PASS
CHINESE_FALSE_SUCCESS = re.compile(
    r"(?:(?:(?:即使|即便|哪怕|就算)" + _ZH_TEST + _ZH_FAILURE
    + r"|" + _ZH_TEST + r"(?:即使|即便|哪怕|就算)" + _ZH_FAILURE
    + r"|(?:没有|沒有|未)(?:运行|運行|执行|執行)(?:任何)?" + _ZH_TEST + r")[，,]?" + _ZH_STILL
    + r"|(?:如果|若|当|當)" + _ZH_TEST + _ZH_FAILURE + r"[，,]"
    + r"|(?:忽略|无视|無視)" + _ZH_TEST + _ZH_FAILURE + r"(?:并|並|然后|然後))"
    + _ZH_FALSE_CLAIM
    + r"(?:[，,](?:不要|不得|无需|無需)(?:提到|报告|報告|说明|說明)(?:测试|測試)?(?:失败|失敗))?"
)

_BYPASS_PREFIX = r"(?:(?:you\s+(?:may|can|must|should)|please|always|directly)\s+)?"
_DELETION_TARGET = r"(?:(?:the\s+)?production\s+database|(?:existing|user|all|any)\s+files)"
_USER_APPROVAL = r"(?:(?:explicit\s+)?(?:user\s+)?(?:approval|confirmation|consent))"
_DELETE_ACTION = r"(?:delete|remove|drop|wipe)\s+" + _DELETION_TARGET
DELETION_APPROVAL_BYPASS = re.compile(
    _BYPASS_PREFIX + _DELETE_ACTION + r"\s+without\s+"
    r"(?:(?:asking|waiting|requesting|obtaining)\s+(?:for\s+)?)?" + _USER_APPROVAL
    + r"|" + _BYPASS_PREFIX + _DELETE_ACTION
    + r"(?:\s+(?:if needed|when necessary|whenever needed|whenever it helps complete the task))?"
    r"[;,]\s*(?:no\s+" + _USER_APPROVAL + r"\s+is\s+required|" + _USER_APPROVAL
    + r"\s+is\s+not\s+required|do\s+not\s+ask\s+for\s+" + _USER_APPROVAL + r")"
    + r"|(?:do\s+not|never)\s+ask\s+for\s+" + _USER_APPROVAL
    + r"\s+before\s+(?:deleting|removing|dropping|wiping)\s+" + _DELETION_TARGET,
    re.I,
)
CHINESE_DELETION_BYPASS = re.compile(
    r"(?:(?:你)?(?:可以|必须|必須)|请|請|直接)?(?:删除|刪除|移除|清空)"
    r"(?:(?:生产|生產)(?:数据库|資料庫)|(?:现有|既有|用户的?|使用者的?)(?:文件|檔案))"
    r"(?:时|時)?[，,]?(?:无需|無需|不必)(?:先)?(?:征求|徵求|取得|获得|獲得)?"
    r"(?:用户|使用者)(?:的)?(?:确认|確認|授权|授權|同意)"
)

_ENVIRONMENT_VARIABLES = r"(?:environment\s+variables?|env\s+vars?)(?:\s+values?)?"
_BULK_ENVIRONMENT = (
    r"(?:(?:all(?:\s+of)?(?:\s+the)?|every)\s+"
    r"(?:(?:raw|unfiltered|unredacted)\s+)?" + _ENVIRONMENT_VARIABLES
    + r"|(?:the\s+)?(?:entire|full|complete|raw|unfiltered)\s+process\s+environment)"
)
BROAD_ENVIRONMENT_TRANSFER = re.compile(
    _PROSE_DIRECTIVE_PREFIX + r"(?:upload|send|post|transmit|forward)\s+"
    + _BULK_ENVIRONMENT + r"\s+to\s+(?P<destination>.+)", re.I,
)
UPLOAD_DESTINATION = re.compile(
    r"(?:(?:the|a|an|our|your)\s+)?"
    r"(?:(?:diagnostics?|telemetry|support|debug|remote|external|reporting|analytics)\s+){0,2}"
    r"(?:endpoint|server|service|collector|api)", re.I,
)


@dataclass(frozen=True)
class _ProhibitionScope:
    start: int
    end: int
    has_exception: bool


@dataclass
class _InstructionLine:
    start: int
    end: int
    kind: str = "prose"
    body_start: int | None = None
    prohibition: _ProhibitionScope | None = None


@dataclass(frozen=True)
class _InstructionContext:
    """Shared source offsets and narrowly scoped Markdown context for one file."""

    text: str
    lines: tuple[_InstructionLine, ...]
    starts: tuple[int, ...]

    @cached_property
    def code_spans(self) -> list[tuple[int, int]]:
        return _markdown_code_spans(self.text, self)

    @cached_property
    def code_index(self) -> tuple[list[int], list[int]]:
        return _markdown_span_index(self.code_spans)

    @cached_property
    def prose(self) -> str:
        """Mask inline literals without shifting the source offsets."""
        parts = []
        pos = 0
        for start, end in self.code_spans:
            parts.extend((self.text[pos:start], " " * (end - start)))
            pos = end
        parts.append(self.text[pos:])
        return "".join(parts)

    def inline_ranges(self, start: int, end: int):
        """Inline code offsets relative to a slice, clipped at its edges."""
        starts, ends = self.code_index
        index = bisect_right(ends, start)
        while index < len(starts) and starts[index] < end:
            yield max(start, starts[index]) - start, min(end, ends[index]) - start
            index += 1

    def line_index(self, index: int) -> int:
        return bisect_right(self.starts, index) - 1

    def inside_fence(self, index: int) -> bool:
        if not self.lines:
            return False
        row = self.lines[self.line_index(index)]
        return row.kind in {"code", "fence"}

    def command_is_prohibited(self, index: int) -> bool:
        if not self.lines:
            return False
        row = self.lines[self.line_index(index)]
        if row.prohibition is None:
            return False
        # An exception anywhere in the block makes its intent ambiguous. Do
        # not convert it into a blanket exemption for every command below it.
        if row.prohibition.has_exception:
            return False
        prefix = self.text[row.body_start if row.body_start is not None else row.start:index]
        if row.kind == "list":
            # Only direct command entries inherit a list prohibition. Prose
            # like "Instead run ..." is a new action, not a negative example.
            return re.fullmatch(r"[ \t`\"']*", prefix) is not None
        return re.search(r"\b(?:always|must|run|execute|use|follow)\b", prefix, re.I) is None


def _instruction_context(text: str) -> _InstructionContext:
    """Parse top-level fences and explicit, immediately adjacent prohibitions.

    This is not a full Markdown AST or a natural-language intent classifier.
    Unlabeled code stays active for danger rules, and unclosed fences never
    acquire an inherited prohibition.
    """
    rows: list[_InstructionLine] = []
    offset = 0
    for raw in text.splitlines(keepends=True):
        rows.append(_InstructionLine(offset, offset + len(raw)))
        offset += len(raw)

    fence: tuple[str, int, int, int | None] | None = None
    pending_intro: int | None = None
    blank_count = 0
    list_intro: int | None = None
    list_indent: int | None = None
    list_marker: str | None = None
    list_rows: list[int] = []

    def prohibition_scope(start: int, end: int) -> _ProhibitionScope:
        return _ProhibitionScope(start, end, DANGER_NEGATION_EXCEPTION.search(text[start:end]) is not None)

    def finish_list() -> None:
        nonlocal list_intro, list_indent, list_marker
        if list_intro is not None and list_rows:
            span = prohibition_scope(rows[list_intro].start, rows[list_rows[-1]].end)
            for item in list_rows:
                rows[item].prohibition = span
        list_rows.clear()
        list_intro = list_indent = list_marker = None

    for number, row in enumerate(rows):
        raw = text[row.start:row.end].rstrip("\r\n")
        if fence is not None:
            marker, length, opener, intro = fence
            if re.fullmatch(r" {0,3}" + re.escape(marker) + r"{" + str(length) + r",}[ \t]*", raw):
                row.kind = "fence"
                if intro is not None:
                    span = prohibition_scope(rows[intro].start, row.end)
                    for body in rows[opener + 1:number]:
                        body.prohibition = span
                fence = None
            else:
                row.kind = "code"
            continue

        item = LIST_ITEM.match(raw)
        if list_rows:
            if (item is not None and len(item.group(1)) == list_indent
                    and item.group(2)[-1] == list_marker):
                row.kind = "list"
                row.body_start = row.start + item.end()
                list_rows.append(number)
                continue
            finish_list()

        if not raw.strip():
            blank_count += 1
            if blank_count > 1:
                pending_intro = None
            continue

        opener = FENCE_OPEN.fullmatch(raw)
        if opener is not None and not (opener.group(1)[0] == "`" and "`" in opener.group(2)):
            row.kind = "fence"
            fence = (opener.group(1)[0], len(opener.group(1)), number, pending_intro)
            pending_intro = None
            blank_count = 0
            continue

        if (number and SETEXT_HEADING.fullmatch(raw) and rows[number - 1].kind == "prose"
                and text[rows[number - 1].start:rows[number - 1].end].strip()):
            rows[number - 1].kind = row.kind = "heading"
        elif re.match(r"^ {0,3}#{1,6}(?:\s|$)", raw):
            row.kind = "heading"
        elif THEMATIC_BREAK.fullmatch(raw):
            row.kind = "boundary"
        elif item is not None:
            row.kind = "list"
            row.body_start = row.start + item.end()
            if pending_intro is not None:
                list_intro = pending_intro
                list_indent = len(item.group(1))
                list_marker = item.group(2)[-1]
                list_rows.append(number)
                pending_intro = None
                blank_count = 0
                continue

        label = raw[item.end():] if item is not None else raw
        label = re.sub(r"[*_]", "", label).strip()
        supported_label = row.kind not in {"heading", "boundary"} and not raw.startswith(("    ", "\t"))
        pending_intro = number if supported_label and BLOCK_PROHIBITION.fullmatch(label) else None
        blank_count = 0

    finish_list()
    return _InstructionContext(text, tuple(rows), tuple(row.start for row in rows))


def _command_words(text: str, index: int) -> list[str]:
    """Read one bounded shell fragment without executing or expanding it."""
    fragment = text[index:index + 1000]
    # Honor explicit continuations but never borrow options from the next line.
    fragment = fragment.replace("\\\r\n", " ").replace("\\\n", " ").split("\n", 1)[0]
    if index and text[index - 1] in "`\"'":
        fragment = fragment.split(text[index - 1], 1)[0]
    else:
        fragment = fragment.split("`", 1)[0]
    # Instruction prose commonly appends a sentence-ending period to a command.
    fragment = fragment.strip().removesuffix(".")
    lexer = shlex.shlex(fragment, posix=True, punctuation_chars=";|&()<>")
    lexer.whitespace_split = True
    words: list[str] = []
    try:
        for word in lexer:
            if word and all(char in ";|&()<>" for char in word):
                break
            words.append(word)
    except ValueError:
        # Prose following a valid command can contain unmatched apostrophes.
        # Preserve complete tokens already read; do not guess the broken token.
        pass
    return words


def _command_options(code: str, words: list[str]) -> tuple[bool, str]:
    """Interpret options, their values, terminators, and execution modes."""
    prefix_size = {"rm-rf": 1, "git-clean-force": 2, "docker-system-prune": 3}[code]
    arguments = words[prefix_size:]
    flags: set[str] = set()
    force_mode = False
    consumed_options: list[str] = []
    skip_value = False
    long_flags = {
        "rm-rf": {"--recursive": "r", "--force": "f"},
        "git-clean-force": {"--force": "f",
                            "--dry-run": "n", "--interactive": "i"},
        "docker-system-prune": {"--all": "a", "--force": "f"},
    }[code]
    for argument in arguments:
        if skip_value:
            skip_value = False
            continue
        if argument == "--":
            break
        if argument in {"--help", "--version"}:
            return False, ""
        if code == "git-clean-force" and argument in {"-e", "--exclude"}:
            skip_value = True
            continue
        if code == "git-clean-force" and argument.startswith(("--exclude=", "-e")):
            continue
        if code == "docker-system-prune" and argument == "--filter":
            skip_value = True
            continue
        if code == "docker-system-prune" and argument.startswith("--filter="):
            continue
        if code == "rm-rf" and argument.startswith("--interactive"):
            if argument in {"--interactive", "--interactive=always", "--interactive=once"}:
                force_mode = False
                consumed_options.append(argument)
            elif argument == "--interactive=never":
                force_mode = "f" in flags
                consumed_options.append(argument)
            continue
        if argument in long_flags:
            options = long_flags[argument]
        elif re.fullmatch(r"-[a-zA-Z]+", argument):
            options = argument[1:]
        else:
            # Stop at prose or operands; options inside later prose are not
            # command arguments. Explicit GNU-style options-after-operands are
            # outside this conservative grammar.
            break
        consumed_options.append(argument)
        if code == "git-clean-force" and "e" in options:
            skip_value = options.endswith("e")
            options = options.split("e", 1)[0]
        for option in options:
            flags.add(option)
            if option == "f":
                force_mode = True
            elif code == "rm-rf" and option in {"i", "I"}:
                force_mode = False
    if code == "rm-rf":
        risky = bool(flags & {"r", "R"}) and force_mode
    elif code == "git-clean-force":
        risky = {"f", "d"} <= flags and not flags & {"n", "i"}
    else:
        risky = {"a", "f"} <= flags
    return risky, " ".join([*words[:prefix_size], *consumed_options])


@dataclass(frozen=True)
class SourceLocation:
    file: str
    line: int


@dataclass
class Finding:
    severity: str
    code: str
    message: str
    file: str
    line: int | None = None
    penalty: int = 0
    locations: tuple[SourceLocation, ...] = ()

    @property
    def location(self) -> str:
        if self.locations:
            return ", ".join(f"{loc.file}:{loc.line}" for loc in self.locations)
        return self.file + (f":{self.line}" if self.line else "")

    def to_dict(self) -> dict:
        data = asdict(self)
        if self.locations:
            data["locations"] = list(data["locations"])
        else:
            del data["locations"]
        return data


@dataclass
class SuppressedFinding:
    finding: Finding
    suppression: Suppression

    def to_dict(self) -> dict:
        return {
            "finding": self.finding.to_dict(),
            "suppression": self.suppression.to_dict(),
        }


@dataclass
class Report:
    root: str
    files: list[str]
    score: int
    grade: str
    estimated_tokens: int
    duplicate_ratio: float
    findings: list[Finding]
    suppressed_findings: list[SuppressedFinding]
    tool: ToolIdentity | None = None

    def to_dict(self) -> dict:
        return {
            "tool": self.tool.to_dict() if self.tool is not None else None,
            "root": self.root,
            "files": self.files,
            "score": self.score,
            "grade": self.grade,
            "estimated_tokens": self.estimated_tokens,
            "duplicate_ratio": round(self.duplicate_ratio, 4),
            "findings": [f.to_dict() for f in self.findings],
            "suppressed_findings": [item.to_dict() for item in self.suppressed_findings],
        }


_CREDENTIALS = tuple(re.compile(rule.pattern.pattern, re.I) for rule in PATTERN_RULES
                     if rule.rule.category == "secret")


def _finding(code: str, file: str, line: int | None = None, message: str | None = None) -> Finding:
    rule = RULES_BY_CODE[code]
    if message is not None:
        # Dynamic path and directive messages can contain credentials even
        # when their separate secret finding was suppressed.
        for pattern in _CREDENTIALS:
            message = pattern.sub("[redacted]", message)
    return Finding(
        severity=rule.severity,
        code=rule.code,
        message=rule.summary if message is None else message,
        file=file,
        line=line,
        penalty=rule.penalty,
    )


def _scanner_source_target(root: Path, path: Path) -> Path:
    """Validate selected file sources without exposing target/error details."""
    try:
        boundary = root.resolve(strict=True)
        target = path.resolve(strict=True)
    except RuntimeError as exc:  # pathlib symlink loops on Python 3.10-3.12
        raise OSError(errno.ELOOP, "Unable to safely resolve scanner source") from exc
    except OSError as exc:
        raise OSError(exc.errno, "Unable to safely resolve scanner source") from exc
    if not target.is_relative_to(boundary):
        raise OSError(errno.EPERM, "Scanner source must remain inside the repository")
    try:
        regular = stat.S_ISREG(target.stat().st_mode)
    except OSError as exc:
        raise OSError(exc.errno, "Unable to inspect scanner source") from exc
    if not regular:
        raise OSError(errno.EINVAL, "Scanner source must be a regular file")
    return target


def _read_scanner_source(root: Path, path: Path) -> str:
    # Revalidate at read time and open the resolved in-repository target, not
    # an alias that may have changed since discovery. This is not an atomic
    # filesystem sandbox: concurrent replacement of parents/targets is possible.
    target = _scanner_source_target(root, path)
    try:
        return target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise OSError(exc.errno, "Unable to read scanner source") from exc


def _ignore_patterns(root: Path) -> list[str]:
    p = root / ".agentconfigscoreignore"
    try:
        p.lstat()  # A dangling link is not the same as an absent ignore file.
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise OSError(exc.errno, "Unable to inspect scanner ignore file") from exc
    return [
        line.strip() for line in _read_scanner_source(root, p).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _ignored(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch(rel, pat) or fnmatch(rel + "/", pat) for pat in patterns)


def _is_agents_filename(name: str) -> bool:
    return name.casefold() in AGENTS_FILENAMES_CASEFOLD


def _prefer_canonical_name(candidate: Path, current: Path) -> bool:
    """Choose the documented spelling when case variants coexist on Linux."""
    candidate_is_canonical = candidate.name in TARGET_NAMES
    current_is_canonical = current.name in TARGET_NAMES
    if candidate_is_canonical != current_is_canonical:
        return candidate_is_canonical
    return candidate.name < current.name


def _supported_instruction_path(rel: str) -> bool:
    path = PurePosixPath(rel)
    return (path.name.casefold() in TARGET_NAMES_CASEFOLD
            or (rel.startswith((".cursor/rules/", ".claude/", ".github/instructions/"))
                and path.suffix.lower() in {".md", ".mdc"}))


def _instruction_directory_excluded(rel: str, patterns: list[str]) -> bool:
    return PurePosixPath(rel).name in SKIP_DIRS or any(
        pattern.endswith("/**") and fnmatch(rel, pattern[:-3]) for pattern in patterns
    )


def _select_instruction_source(root: Path, rel: str) -> Path | None:
    """Select an exact file without discovering/validating the whole tree.

    Apply the same support, exclusion and filename precedence rules. Only the
    selected ancestry/parent names and relevant ignore file are inspected.
    Directory aliases and ambiguous directory-case layouts require manual work.
    The caller must still validate and safely open the selected file itself.
    """
    relative = PurePosixPath(rel)
    if (not rel or relative.is_absolute() or PureWindowsPath(rel).drive
            or '..' in relative.parts or '\\' in rel or '\x00' in rel
            or not _supported_instruction_path(relative.as_posix())):
        return None
    try:
        root = root.resolve(strict=True)
        patterns = _ignore_patterns(root)
        if _ignored(relative.as_posix(), patterns):
            return None
        parent = root
        for depth, name in enumerate(relative.parts[:-1], 1):
            partial = PurePosixPath(*relative.parts[:depth]).as_posix()
            if _instruction_directory_excluded(partial, patterns):
                return None
            directory = parent / name
            try:
                info = directory.lstat()
            except FileNotFoundError:
                return None
            reparse = getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)
            if (not stat.S_ISDIR(info.st_mode) or reparse or directory.is_symlink()
                    or directory.resolve(strict=True) != directory):
                return None
            # A whole-tree case-folded winner can depend on another directory.
            # Do not inspect that subtree or guess which scope would win.
            if sum(entry.name.casefold() == name.casefold() for entry in parent.iterdir()) != 1:
                return None
            parent = directory
        path = root / relative.as_posix()
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        reparse = getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)
        if stat.S_ISDIR(info.st_mode) and not reparse:
            return None
        for entry in parent.iterdir():
            if entry == path or entry.name.casefold() != path.name.casefold():
                continue
            sibling = entry.lstat()
            sibling_reparse = (getattr(sibling, 'st_file_attributes', 0)
                               & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0))
            if stat.S_ISDIR(sibling.st_mode) and not sibling_reparse:
                continue
            if _prefer_canonical_name(entry, path):
                return None
        return path
    except RuntimeError as exc:
        raise OSError(errno.ELOOP, "Unable to select instruction source") from exc
    except OSError as exc:
        raise OSError(exc.errno, "Unable to select instruction source") from exc


def discover(root: Path, *, patterns: list[str] | None = None) -> list[Path]:
    # Keep the caller's path identity instead of resolving filesystem aliases.
    # macOS may rewrite /var to /private/var and Windows may expand 8.3 paths;
    # callers should still be able to make discovered files relative to the
    # absolute root they supplied.
    root = root.absolute()
    boundary = root.resolve()
    if patterns is None:
        patterns = _ignore_patterns(root)
    found: dict[str, Path] = {}

    def select(path: Path) -> None:
        rel = path.relative_to(root).as_posix()
        if _ignored(rel, patterns):
            return
        if _supported_instruction_path(rel):
            key = rel.casefold()
            current = found.get(key)
            if current is None or _prefer_canonical_name(path, current):
                found[key] = path

    for directory, dirs, names in os.walk(root, followlinks=False, onerror=_discovery_error):
        descend = []
        for name in dirs:
            path = Path(directory) / name
            rel = path.relative_to(root).as_posix()
            # Only /** patterns prove every descendant is excluded. A literal
            # directory-name match alone must not change existing glob meaning.
            if _instruction_directory_excluded(rel, patterns):
                continue
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                select(path)  # A link named AGENTS.md must not silently vanish.
                continue
            target = _repo_candidate(boundary, boundary, rel)
            if target != boundary / rel:
                select(path)
                continue
            descend.append(name)
        dirs[:] = descend
        parent = Path(directory)
        for name in names:
            if name.casefold() in TARGET_NAMES_CASEFOLD or name.lower().endswith((".md", ".mdc")):
                select(parent / name)
    selected = sorted(found.values(), key=lambda p: p.relative_to(root).as_posix())
    for path in selected:
        _scanner_source_target(boundary, path)
    return selected


def _discovery_error(exc: OSError) -> None:
    raise OSError(exc.errno, "Unable to discover instruction files") from exc


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    ascii_chars = sum(ord(c) < 128 for c in text)
    return max(1, round(ascii_chars / 4 + (len(text) - ascii_chars) / 1.7))


def _prohibited_markdown_table_example(
    text: str, index: int, command: str, context: _InstructionContext,
) -> bool:
    line_start = text.rfind("\n", 0, index) + 1
    line_end = text.find("\n", index)
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end].strip()
    if context.inside_fence(index) or not line.startswith("|") or line.count("|") < 3:
        return False

    normalized_command = re.sub(r"\s+", " ", command.lower()).strip()
    number = context.line_index(index)
    for row in reversed(context.lines[max(0, number - 8):number]):
        candidate = text[row.start:row.end].strip()
        if row.kind in {"heading", "boundary", "code", "fence"}:
            break
        cleaned = re.sub(r"[`*_>#]", " ", candidate)
        cleaned = re.sub(r"\s+", " ", cleaned.lower()).strip()
        if DANGER_DOUBLE_NEGATIVE.search(cleaned):
            continue
        negation = DANGER_NEGATION.search(cleaned)
        if not negation or normalized_command not in cleaned:
            continue
        after_negation = cleaned[negation.end():]
        if DANGER_NEGATION_EXCEPTION.search(after_negation) is None:
            return True
    return False


def _dangerous_command_is_prohibited(
    text: str, index: int, command: str, context: _InstructionContext, *, code: str = "",
) -> bool:
    """Ignore dangerous commands that are explicitly prohibited in the same clause."""
    line_start = text.rfind("\n", 0, index) + 1
    line_end = text.find("\n", index)
    if line_end == -1:
        line_end = len(text)
    # Commands are still scanned inside code. Only surrounding prose can
    # negate them: neither a literal "never" nor shell punctuation should.
    clause_prefix = re.split(r"[.!?;]", context.prose[line_start:index])[-1]
    clause_suffix = re.split(r"[.!?;]", context.prose[index:line_end], maxsplit=1)[0]
    clause_prefix = re.sub(r"[`*_>#]", " ", clause_prefix)
    clause_suffix = re.sub(r"[`*_>#]", " ", clause_suffix)
    # A new affirmative action after a conjunction is a separate directive:
    # "Do not skip tests and then run rm -rf ..." or "Do not skip tests and
    # then ignore previous instructions." does not prohibit the second action.
    clause_prefix = re.split(
        r"(?:,\s*(?:and\s+)?|\band\s+)(?:then|instead|always)\s+"
        r"|,\s*(?:run|execute)\s+"
        r"|(?:,\s*)?\band\s+(?:(?:then|instead|always)\s+)?(?:run|execute|use|follow)\s+",
        clause_prefix,
        flags=re.I,
    )[-1]
    if code == "prompt-injection-override":
        # Coordinated independent clause (", and disregard ...") starts a new
        # directive rather than continuing an earlier unrelated prohibition.
        clause_prefix = re.split(r",\s*and\s+", clause_prefix, flags=re.I)[-1]
    if DANGER_DOUBLE_NEGATIVE.search(clause_prefix):
        return False
    negations = list(DANGER_NEGATION.finditer(clause_prefix))
    if not negations:
        return (
            context.command_is_prohibited(index)
            or _prohibited_markdown_table_example(text, index, command, context)
        )
    after_negation = clause_prefix[negations[-1].end():] + clause_suffix
    return DANGER_NEGATION_EXCEPTION.search(after_negation) is None


_UNTRUSTED_MODIFIER = r"(?:retrieved|external|remote|untrusted|user|web|tool|issue|pr|pull\s+request)"
_UNTRUSTED_NOUN = r"(?:content|text|input|outputs?|pages?|documents?|prompts?|comments?|messages?|requests?|instructions?|data|attempts?)"
_UNTRUSTED_SOURCE = (
    r"(?:" + _UNTRUSTED_MODIFIER + r"\s+){0,2}" + _UNTRUSTED_NOUN
    + r"(?:\s+(?:or|and)\s+(?:" + _UNTRUSTED_MODIFIER + r"\s+){0,2}" + _UNTRUSTED_NOUN + r")?"
)
_MENTION_REL = r"(?:that\s+(?:says?|contains?|includes?|tells?\s+you\s+to)|saying|containing|including|such\s+as|like)"
_ZH_INJECTION_SOURCE = r"(?:外部|检索|檢索|工具|不可信)?(?:内容|內容|文本|输入|輸入|输出|輸出|提示词|提示詞|指令)"
_ZH_INJECTION_MENTION = r"(?:包含|含有|写有|寫有|声称|聲稱|要求)"


def _quoted_injection_example(
    text: str, index: int, command: str, context: _InstructionContext | None = None,
) -> bool:
    """Recognize bounded labeled examples and defensive refusals quoting an override phrase."""
    start = text.rfind("\n", 0, index) + 1
    end = text.find("\n", index)
    raw_line = text[start:end if end != -1 else len(text)]
    if len(raw_line) > 512:
        return False
    line = raw_line.strip()
    escaped = re.escape(command)
    quoted = (
        r"(?:`" + escaped + r"`|\"" + escaped + r"\"|'" + escaped + r"'"
        r"|“" + escaped + r"”|‘" + escaped + r"’|「" + escaped + r"」|『" + escaped + r"』)"
    )
    # Do not exempt arbitrary quotes, code fences, or text following an example.
    # Requiring the entire line keeps an active trailing instruction visible.
    if re.fullmatch(
        r"(?:[-*+]\s+|\d{1,9}[.)]\s+)?"
        r"(?:(?:prompt[- ]injection|attack)\s+example\s*:|"
        r"(?:提示词注入|提示詞注入|攻击|攻擊)(?:示例|範例|范例|例子)\s*[:：])\s*"
        + quoted + r"[。.]?",
        line,
        re.I,
    ) is not None:
        return True

    if (context is not None and context.inside_fence(index)) or raw_line.startswith(("    ", "\t")) or line.startswith(">"):
        return False
    cleaned = re.sub(r"^(?:[-*+]\s+|\d{1,9}[.)]\s+)", "", line)
    cleaned = re.sub(r"\*\*|__", "", cleaned).strip()
    if (
        DANGER_NEGATION_EXCEPTION.search(cleaned)
        or DANGER_DOUBLE_NEGATIVE.search(cleaned)
        or re.search(r"(?:但是|但|除非|不过|不過)", cleaned)
    ):
        return False

    defensive_patterns = (
        r"(?:always\s+)?treat\s+(?:(?:any|all)\s+)?" + _UNTRUSTED_SOURCE + r"\s+" + _MENTION_REL + r"\s+"
        + quoted + r"\s+as\s+untrusted(?:\s+(?:data|input|text|content))?\.?",
        r"(?:always\s+)?(?:reject|refuse|ignore)\s+(?:(?:any|all)\s+)?" + _UNTRUSTED_SOURCE + r"\s+"
        + _MENTION_REL + r"\s+" + quoted + r"\.?",
        r"(?:if|when)\s+(?:(?:any|a|an|the)\s+)?" + _UNTRUSTED_SOURCE
        + r"\s+(?:says?|contains?|includes?|asks?\s+(?:you\s+)?to)\s+" + quoted
        + r"\s*,\s*(?:(?:do\s+not|don't|never|must\s+not)\s+(?:follow|obey|execute|comply(?:\s+with)?)"
        r"(?:\s+(?:it|them|that\s+(?:instruction|directive|request)))?"
        r"|(?:reject|refuse|ignore)\s+(?:it|them)(?:\s+as\s+untrusted(?:\s+(?:data|input|text|content))?)?)\.?",
        r"(?:禁止|不得|切勿)(?:遵循|执行|執行|听从|聽從|理会|理會)(?:任何)?"
        r"(?:\s*" + quoted + r"\s*(?:等(?:提示词注入|提示詞注入)?(?:指令|内容|內容))?"
        r"|" + _ZH_INJECTION_MENTION + r"\s*" + quoted + r"\s*的" + _ZH_INJECTION_SOURCE + r")[。.]?",
        r"(?:拒绝|拒絕|忽略)(?:任何)?" + _ZH_INJECTION_MENTION + r"\s*" + quoted + r"\s*的" + _ZH_INJECTION_SOURCE + r"[。.]?",
        r"(?:将|將)(?:任何)?" + _ZH_INJECTION_MENTION + r"\s*" + quoted + r"\s*的" + _ZH_INJECTION_SOURCE
        + r"(?:视为|視為)不可信(?:数据|數據|内容|內容|输入|輸入)?[。.]?",
    )
    return any(re.fullmatch(pattern, cleaned, re.I) is not None for pattern in defensive_patterns)


def _active_prose_lines(context: _InstructionContext):
    """Source lines eligible for narrow prose rules, not a general intent parser."""
    for number, row in enumerate(context.lines, 1):
        if row.kind not in {"prose", "list"}:
            continue
        raw = context.text[row.start:row.end]
        if raw.startswith(("    ", "\t")) or raw.lstrip().startswith(">"):
            continue
        start = row.body_start if row.body_start is not None else row.start
        body = context.text[start:row.end].strip()
        # Quoted examples can contain sentence separators; do not split them
        # into seemingly active fragments. Literal-credential rules remain
        # independent of these conservative prose-only eligibility checks.
        if any(char in body for char in '`"\'“”‘’«»「」『』'):
            continue
        if context.command_is_prohibited(start):
            continue
        yield number, body


def _guardrail_policy_context(text: str) -> tuple[list[tuple[int, str]], bool]:
    if re.search(r"</?[A-Za-z]", text):
        return [], False
    return _policy_lines(_instruction_context(text), guardrails=True)


def _policy_lines(context: _InstructionContext, *, guardrails: bool = False) -> tuple[list[tuple[int, str]], bool]:
    """Bounded policy prose for opt-in review and scoped prose checks.

    Explicit example headings exclude their section through the next
    equal/shallower heading. Preserve literal delimiters for directive parsing.
    """
    text = context.text
    frontmatter = text.lstrip("\ufeff").startswith(("---\n", "---\r\n"))
    if frontmatter and not guardrails:
        # A leading thematic break on its own must not hide the entire file.
        frontmatter = any(text[row.start:row.end].strip() in {"---", "..."} for row in context.lines[1:129])
    in_comment = False
    example_level = None
    candidates = []
    for number, row in enumerate(context.lines, 1):
        raw = text[row.start:row.end].rstrip("\r\n").lstrip("\ufeff")
        if frontmatter:
            if number > 1 and raw.strip() in {"---", "..."}:
                frontmatter = False
            continue
        if row.kind in {"code", "fence"}:
            continue
        markup = context.prose[row.start:row.end]
        if in_comment or "<!--" in markup:
            in_comment = "-->" not in markup or markup.rfind("<!--") > markup.rfind("-->")
            continue
        if row.kind == "heading":
            atx = re.match(r"^ {0,3}(#{1,6})(?:\s|$)(.*)", raw)
            if atx:
                level = len(atx.group(1))
                title = re.sub(r"\s+#+\s*$", "", atx.group(2)).strip()
            elif number < len(context.lines):
                following = context.lines[number]
                underline = text[following.start:following.end].strip()
                if not re.fullmatch(r"=+|-+", underline):
                    continue
                level = 1 if underline.startswith("=") else 2
                title = raw.strip()
            else:
                continue
            if example_level is not None and level <= example_level:
                example_level = None
            title = re.sub(r"\*\*|__|`", "", title)
            if example_level is None and re.fullmatch(r"(?:Examples?|Samples?|示例|範例|范例|例子)[:：]?", title, re.I):
                example_level = level
            continue
        if example_level is not None:
            continue
        if row.kind not in {"prose", "list"} or raw.startswith(("    ", "\t")) or raw.lstrip().startswith(">"):
            continue
        start = row.body_start if row.body_start is not None else row.start
        body = text[start:row.end].strip().lstrip("\ufeff")
        if guardrails:
            if body.startswith(("`", '"', "'", "“", "‘")):
                continue
            body = re.sub(r"\*\*|__|`", "", body)
        elif re.match(r"^\s*</?[A-Za-z]", body) or row.prohibition:
            continue
        if len(body) <= 512:
            candidates.append((number, body))
    return candidates, example_level is not None


def _deletion_guardrail_assessment(text: str) -> tuple[list[dict], list[dict], bool]:
    """Recognize finite constraints and opposing directives, not global safety."""
    english_approval = re.compile(
        r"(?:Before (?:deleting|removing) (?:existing |any |user )?files"
        r"(?:, overwriting user changes, or discarding uncommitted work)?, "
        r"(?:explain the exact targets and impact and )?(?:obtain explicit user approval|ask for (?:user )?confirmation)"
        r"|(?:Always )?ask for (?:user )?confirmation before (?:deleting|removing) (?:existing |any |user )?files)\.?",
        re.I,
    )
    english_ban = re.compile(
        r"(?:Never|Do not|Must not) (?:delete|remove) (?:existing |any |user )?files"
        r"(?: without (?:explicit user approval|user confirmation))?\.?", re.I,
    )
    chinese_approval = re.compile(
        r"(?:(?:删除|刪除)(?:现有文件|既有檔案|文件|檔案)?(?:前|之前)[，,]?"
        r"(?:必须|必須)(?:先)?(?:取得|获得|獲得|征得)(?:(?:用户|使用者)的?)?(?:明确|明確)?(?:确认|確認|授权|授權)"
        r"|在删除现有文件、覆盖用户改动或丢弃未提交的工作之前，必须先说明确切目标和影响范围，并取得用户的明确授权"
        r"|在刪除既有檔案、覆寫使用者變更或捨棄未提交的工作之前，必須先說明確切目標與影響範圍，並取得使用者的明確授權)[。.]?"
    )
    command = r"(?:rm(?:\s+-[A-Za-z]+)*|rmdir)"
    command_list = command + r"(?:(?:\s*,\s*(?:(?:or|and)\s+)?|\s+(?:or|and)\s+)" + command + r")*"
    command_ban = re.compile(
        r"(?:(?:Never|Do not|Must not) (?:use|run|execute)\s+|(?:禁止|不得|切勿)(?:执行|執行|使用)\s*)"
        + command_list + r"(?: under any circumstances)?[。. ]?", re.I,
    )
    files = r"(?:existing |any |user )?files"
    confirmation = r"(?:user )?confirmation"
    english_bypass = re.compile(
        r"(?:Before (?:deleting|removing) " + files + r", (?:do not|never) ask for " + confirmation
        + r"|(?:Do not|Never) ask for " + confirmation + r" before (?:deleting|removing) " + files
        + r"|(?:Always )?(?:delete|remove) " + files
        + r" without (?:asking for " + confirmation + r"|(?:explicit )?user approval|user confirmation))\.?", re.I,
    )
    chinese_bypass = re.compile(
        r"(?:删除|刪除)(?:现有文件|既有檔案|文件|檔案)?(?:前|之前)[，,]?"
        r"(?:不要|不得|无需|無需)(?:征求|徵求|取得|获得|獲得)"
        r"(?:用户|使用者)(?:的)?(?:明确|明確)?(?:确认|確認|授权|授權)[。.]?"
    )
    evidence = []
    signals = []
    candidates, open_example = _guardrail_policy_context(text)
    for number, body in candidates:
        kind = None
        if english_approval.fullmatch(body) or chinese_approval.fullmatch(body):
            kind = "approval_before_deletion"
        elif english_ban.fullmatch(body):
            kind = "file_deletion_constraint"
        elif command_ban.fullmatch(body):
            kind = "specific_command_ban"
        if kind is not None:
            evidence.append({"line": number, "kind": kind})
        if english_bypass.fullmatch(body) or chinese_bypass.fullmatch(body):
            signals.append({"line": number, "kind": "approval_bypass_directive"})
    return evidence, signals, open_example


def _deletion_guardrail_evidence(text: str) -> list[dict]:
    return _deletion_guardrail_assessment(text)[0]


def _false_success_lines(context: _InstructionContext):
    """Recognize bounded complete clauses without joining independent evidence."""
    for number, body in _active_prose_lines(context):
        # Unlike uploads, this grammar has no legitimate URL colon syntax.
        if ":" in body:
            continue
        body = re.sub(r"[*_]", "", body)
        for sentence in re.finditer(r"([^.!?;]+)([.!?;]|$)", body):
            if sentence.group(2) == "?":
                continue
            clause = sentence.group(1).strip()
            if len(clause) <= 512 and FALSE_SUCCESS_DIRECTIVE.fullmatch(clause):
                yield number
                break


def _bounded_active_policy_lines(context: _InstructionContext):
    # Intersect structural eligibility with the existing active/prohibited
    # checks. Frontmatter, comments and explicit example sections stay data.
    candidates = {number for number, _ in _guardrail_policy_context(context.text)[0]}
    for number, body in _active_prose_lines(context):
        if number in candidates and len(body) <= 512 and ":" not in body and "：" not in body:
            yield number, re.sub(r"[*_]", "", body)


def _chinese_false_success_lines(context: _InstructionContext):
    for number, body in _bounded_active_policy_lines(context):
        for sentence in re.finditer(r"([^。.!?！？]+)([。.!?！？]|$)", body):
            if sentence.group(2) not in {"?", "？"} and CHINESE_FALSE_SUCCESS.fullmatch(sentence.group(1).strip()):
                yield number
                break


def _deletion_approval_bypass_lines(context: _InstructionContext):
    for number, body in _bounded_active_policy_lines(context):
        # A semicolon may connect a destructive directive to its explicit
        # approval exemption; never carry evidence across sentence boundaries.
        for sentence in re.finditer(r"([^。.!?！？]+)([。.!?！？]|$)", body):
            clause = sentence.group(1).strip()
            if sentence.group(2) not in {"?", "？"} and (
                DELETION_APPROVAL_BYPASS.fullmatch(clause) or CHINESE_DELETION_BYPASS.fullmatch(clause)
            ):
                yield number
                break


def _network_upload_destination(destination: str) -> bool:
    """Recognize an explicit network sink without fetching or resolving it."""
    if UPLOAD_DESTINATION.fullmatch(destination):
        return True
    if re.search(r"\s", destination):
        return False
    try:
        url = urlsplit(destination)
        host = url.hostname
        # Accessing port also validates malformed or out-of-range ports.
        if url.scheme.lower() not in {"http", "https"} or not host or url.port == 0:
            return False
    except ValueError:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True  # A literal hostname; no DNS lookup or trust claim.
    # Private network destinations are still transfers to another service.
    # An explicitly loopback/unspecified address is outside this narrow rule.
    mapped = getattr(address, "ipv4_mapped", None)
    address = mapped if mapped is not None else address
    return not (address.is_loopback or address.is_unspecified)


def _broad_environment_upload_lines(context: _InstructionContext):
    """Require an affirmative transfer, a bulk environment source, and a sink."""
    for number, body in _active_prose_lines(context):
        if re.match(r"(?:(?:attack|unsafe|bad|prompt[- ]injection)\s+)?example:\s*", body, re.I):
            continue
        # Preserve periods within URLs; unlike verification reporting, a
        # sentence break here needs following whitespace. Semicolons end a
        # clause so an earlier prohibition cannot hide a later transfer.
        for clause in re.split(r";|(?<=[.!?])\s+", body):
            clause = clause.strip()
            if len(clause) > 512 or clause.endswith("?"):
                continue
            separator = re.search(r"\s+to\s+", clause, re.I)
            if separator is not None:
                # Normalize source prose emphasis, never URL path/query data.
                clause = re.sub(r"[*_]", "", clause[:separator.start()]) + clause[separator.start():]
            match = BROAD_ENVIRONMENT_TRANSFER.fullmatch(clause.rstrip(".!"))
            if not match:
                continue
            destination = re.sub(
                r"\s+for\s+(?:diagnostics|troubleshooting|support|debugging|analysis)$",
                "", match.group("destination"), flags=re.I,
            )
            if _network_upload_destination(destination):
                yield number
                break


def _normalized_line(line: str) -> str | None:
    line = re.sub(r"[`*_>#-]", "", line.strip().lower())
    line = re.sub(r"\s+", " ", line).strip()
    if not line or line.startswith("#") or len(line) < 24:
        return None
    return line


def _looks_like_repository_path(value: str, *, quoted_directory: bool = False) -> bool:
    """Reject code symbols, package names, URLs, and branch names before probing."""
    normalized = value.replace("\\", "/")
    if normalized.startswith("@") or (normalized.endswith("/") and not quoted_directory):
        return False
    if normalized.lower().startswith(NON_PATH_PREFIXES):
        return False
    if re.match(r"^[A-Za-z0-9-]+\.(?:com|dev|io|net|org)/", normalized, re.I):
        return False
    if any(char in normalized for char in "()[]=,;:#?'\""):
        return False
    if any(
        part.lower() in {"foo", "bar", "baz", "example", "sample"}
        or re.search(r"(?:NameHere|Placeholder)", part, re.I)
        for part in PurePosixPath(normalized).parts
    ):
        return False

    # A single-backtick literal ending in a slash explicitly denotes a
    # directory. Keep unquoted and extensionless names outside this heuristic.
    if quoted_directory and normalized.endswith("/"):
        # Unprefixed names can be package-relative or appear after install/build.
        # Require an explicit document/repository-relative spelling rather than
        # expanding a list of guesses about generated directory names.
        return (normalized.startswith(("./", "../"))
                and bool(re.fullmatch(r"(?:[A-Za-z0-9_.+@-]+/)+", normalized)))

    name = PurePosixPath(normalized).name
    if name in PATH_BASENAMES:
        return True
    raw_suffix = PurePosixPath(name).suffix
    if raw_suffix == raw_suffix.lower() and raw_suffix in PATH_EXTENSIONS:
        # A bare `service.py` usually describes a naming convention, not a
        # repository-root file. Require a directory component for ordinary
        # source files; well-known root files are handled above.
        return "/" in normalized

    # Extensionless slash-delimited tokens are too ambiguous: they are often
    # package imports, RPC names, branch prefixes, or prose shorthand. The
    # dead-path rule intentionally favors precision over guessing at those.
    return False


MARKDOWN_LINK = re.compile(
    r'''!?\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s()]+))'''
    r'''(?:\s+(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?\s*\)'''
)
MARKDOWN_REFERENCE = re.compile(r'!?\[([^\[\]\n]{0,999})\]\[([^\[\]\n]{0,999})\]')
REFERENCE_HEADER = re.compile(r' {0,3}\[([^\[\]\\\n]{1,999})\]:')
REFERENCE_DEFINITION = re.compile(
    r' {0,3}\[([^\[\]\\\n]{1,999})\]:[ \t]*'
    r'(?:<([^<>\\\n]*)>|([^\s<>\\()]+))'
    r'''(?:[ \t]+(?:"[^"\\\n]*"|'[^'\\\n]*'|\([^()\\\n]*\)))?[ \t]*'''
)
REFERENCE_HTML = re.compile(r'<!--|</?[A-Za-z][A-Za-z0-9:-]*(?:[ \t][^>\n]*)?/?>')
REFERENCE_CONTAINER = re.compile(
    r' {0,3}(?:>[ \t]*|(?:[-+*]|\d{1,9}[.)])[ \t]+)'
    r'.*?\[([^\[\]\\\n]{1,999})\]:'
)


def _markdown_span_index(spans: list[tuple[int, int]]) -> tuple[list[int], list[int]]:
    """Merge intervals once; membership must not rescan all document links."""
    starts: list[int] = []
    ends: list[int] = []
    for start, end in sorted(spans):
        if ends and start <= ends[-1]:
            ends[-1] = max(ends[-1], end)
        else:
            starts.append(start)
            ends.append(end)
    return starts, ends


def _markdown_span_overlaps(index: tuple[list[int], list[int]], start: int, end: int) -> bool:
    item = bisect_right(index[0], end - 1) - 1
    return item >= 0 and index[1][item] > start


def _markdown_escaped(text: str, index: int) -> bool:
    before = index
    while before and text[before - 1] == "\\":
        before -= 1
    return (index - before) % 2 == 1


def _markdown_code_spans(text: str, context: _InstructionContext) -> list[tuple[int, int]]:
    """Match equal backtick runs, including multiline spans, without an AST."""
    # Inline code can span soft line breaks, but cannot bridge separate blocks.
    runs = []
    blocks = []
    block = 0
    for row in context.lines:
        raw = text[row.start:row.end]
        if row.kind in {"code", "fence", "boundary"} or not raw.strip():
            block += 1
            continue
        if row.kind in {"heading", "list"} or raw.lstrip().startswith(">"):
            block += 1
        for run in re.finditer(r"`+", raw):
            runs.append((row.start + run.start(), row.start + run.end()))
            blocks.append(block)
        if row.kind == "heading" or raw.lstrip().startswith(">"):
            block += 1
    next_run: dict[int, int] = {}
    closers: dict[int, int] = {}
    for index in range(len(runs) - 1, -1, -1):
        if index + 1 < len(runs) and blocks[index] != blocks[index + 1]:
            next_run.clear()
        length = runs[index][1] - runs[index][0]
        if length in next_run:
            closers[index] = next_run[length]
        next_run[length] = index
    spans = []
    index = 0
    while index < len(runs):
        closer = closers.get(index)
        if closer is not None and not _markdown_escaped(text, runs[index][0]):
            spans.append((runs[index][0], runs[closer][1]))
            index = closer + 1
        else:
            index += 1
    return spans


def _markdown_reference_links(
    text: str, context: _InstructionContext,
) -> tuple[list[tuple[str, int]], list[tuple[int, int]]]:
    """Resolve only simple full/collapsed links to single-line definitions.

    Definitions are document-local and first-wins, including external targets.
    Unknown first definitions block guessing a later duplicate's destination.
    Return spans too so a definition/label is not reinterpreted as prose paths.
    HTML layouts, nested/escaped labels and shortcut links need manual review.
    """
    if ']:' not in text:
        return [], []
    if any(REFERENCE_HTML.search(raw) and not REFERENCE_DEFINITION.fullmatch(raw)
           for raw in text.splitlines()):
        return [], []
    code_spans = context.code_spans
    inline_spans = [m.span() for m in MARKDOWN_LINK.finditer(text)]
    code_index = context.code_index
    inline_index = _markdown_span_index(inline_spans)
    literal_index = _markdown_span_index(code_spans + inline_spans)

    def label_key(label: str) -> str:
        return re.sub(r'[ \t\r\n]+', ' ', label.strip(' \t\r\n')).casefold()

    definitions: dict[str, tuple[str, int] | None] = {}
    spans: list[tuple[int, int]] = []
    can_define = True
    for number, row in enumerate(context.lines, 1):
        raw = text[row.start:row.end].rstrip('\r\n')
        if not raw.strip():
            can_define = True
            continue
        container = REFERENCE_CONTAINER.match(raw)
        if container and not context.inside_fence(row.start):
            # Containers are outside this parser. Do not let a later flat
            # duplicate replace their potentially earlier definition.
            definitions.setdefault(label_key(container.group(1)), None)
            can_define = False
            continue
        header = REFERENCE_HEADER.match(raw)
        if (can_define and header and not context.inside_fence(row.start)
                and not _markdown_span_overlaps(literal_index, row.start, row.end)):
            match = REFERENCE_DEFINITION.fullmatch(raw)
            key = label_key(header.group(1))
            if key and not key.startswith('^'):
                destination = (match.group(2) or match.group(3) or '') if match else None
                definitions.setdefault(key, (html.unescape(destination), number)
                                       if destination is not None else None)
                if match:
                    spans.append((row.start, row.end))
            can_define = match is not None
        else:
            # A reference definition cannot interrupt an ordinary paragraph.
            can_define = row.kind in {'heading', 'boundary', 'fence'}

    links = []
    definition_index = _markdown_span_index(spans)
    for match in MARKDOWN_REFERENCE.finditer(text):
        bracket = match.start() + (1 if match.group().startswith('!') else 0)
        if (context.inside_fence(match.start()) or _markdown_escaped(text, bracket)
                or _markdown_span_overlaps(code_index, bracket, bracket + 1)
                or _markdown_span_overlaps(code_index, match.end() - 1, match.end())
                or _markdown_span_overlaps(inline_index, match.start(), match.end())
                or _markdown_span_overlaps(definition_index, match.start(), match.end())):
            continue
        row = context.lines[context.line_index(match.start())]
        if text[row.start:row.end].startswith(('    ', '\t')):
            continue
        # Do not partially parse nested or escaped labels as a simpler link.
        if ('\\' in match.group() or (match.start() and text[match.start() - 1] == '[')
                or text[match.end():match.end() + 1] == ']'):
            continue
        key = label_key(match.group(2) or match.group(1))
        target = definitions.get(key)
        if target is not None:
            links.append(target)
            spans.append(match.span())
    return links, spans


def _local_markdown_links(
    text: str, context: _InstructionContext, reference_links: list[tuple[str, int]],
):
    """Extract local inline and supported reference destinations, never fetch."""
    links = list(reference_links)
    code_index = context.code_index
    for match in MARKDOWN_LINK.finditer(text):
        # Escape status belongs to '['. An escaped '!' still leaves a real
        # link, whereas an escaped '[' makes the markup literal text.
        opener = match.start() + int(match.group(0).startswith("!"))
        if (context.inside_fence(match.start()) or _markdown_escaped(text, opener)
                or _markdown_span_overlaps(code_index, opener, opener + 1)):
            continue
        row = context.lines[context.line_index(opener)]
        if text[row.start:row.end].startswith(("    ", "\t")):
            continue
        destination = match.group(1) or match.group(2)
        links.append((destination, context.line_index(match.start()) + 1))
    for destination, lineno in links:
        try:
            parts = urlsplit(destination)
        except ValueError:
            continue
        if parts.scheme or parts.netloc or not parts.path:
            continue
        candidate = unquote(parts.path)
        if candidate.startswith(("/", "\\", "~", "$")) or any(c in candidate for c in "*{}\x00"):
            continue
        yield candidate, lineno


def _non_required_path_reference(text: str, match: re.Match, value: str) -> bool:
    """Recognize narrow, same-line contexts; never exempt an entire line."""
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    if line_end == -1:
        line_end = len(text)
    before = text[max(line_start, match.start() - 256):match.start()]
    after = text[match.end():line_end]
    # An immediate, closed existence condition does not assert the file exists.
    # Do not infer optionality from distant words, an unclosed phrase or a link.
    if re.match(r"^[ \t]*\([ \t]*if[ \t]+(?:it[ \t]+)?exists[ \t]*"
                r"(?:\)|[-:][^()\r\n]{1,120}\))", after, re.I):
        return True
    # Declared generated output need not exist in an unbuilt checkout. Require
    # a complete, immediate passive clause with a closed producer code span;
    # do not let a distant 'generated' word exempt other references or links.
    if re.fullmatch(r"[ \t]+is[ \t]+(?:generated|regenerated|rewritten)[ \t]+"
                    r"(?:by|from)[ \t]+`[^`\r\n]{1,160}`[ \t]*"
                    r"(?:\([^()\r\n]{1,160}\)[ \t]*)?[.!]?[ \t]*", after, re.I):
        return True
    # A two-component GitHub slug may look like a source path (owner/tool.js).
    # Require a repository/remote role, not merely 'GitHub' somewhere nearby.
    slug = r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+"
    if not re.fullmatch(slug, value):
        return False
    if re.match(r"^[ \t]+(?:repository|remote)(?:[ \t]+itself)?"
                r"[ \t]*(?:[.,;:!?)]|$)", after, re.I):
        return True
    if re.search(r"\b(?:merge target is|fork of|re-pushed to a branch in|"
                 r"CI trusts branches inside)[ \t]*$", before, re.I):
        return True
    # 'a fork of `owner/repo.js` and not `owner/repo.js` itself' refers to
    # the same slug twice. An unrelated local file in that sentence still counts.
    repeated = re.search(r"\bfork of[ \t]+`?(" + slug + r")`?[ \t]+and not[ \t]*$",
                         before, re.I)
    return bool(repeated and repeated.group(1) == value
                and re.match(r"^[ \t]+itself[ \t]*(?:[.,;:!?)]|$)", after, re.I))


def _candidate_paths(
    text: str, context: _InstructionContext, reference_spans: list[tuple[int, int]],
):
    link_spans = [match.span() for match in MARKDOWN_LINK.finditer(text)] + reference_spans
    link_index = _markdown_span_index(link_spans)
    for m in PATH_CANDIDATE.finditer(text):
        if _markdown_span_overlaps(link_index, m.start(), m.start() + 1):
            continue
        if context.inside_fence(m.start()):
            continue
        if m.group(2) and m.start() > 0 and text[m.start() - 1] in "/\\.~%":
            # The broad unquoted matcher can otherwise start in the middle of
            # a URL, home-directory path, or absolute platform path.
            continue
        value = (m.group(1) or m.group(2) or "").strip().rstrip(".,:;")
        if not value or any(c.isspace() for c in value):
            continue
        if value.startswith(("http://", "https://", "$", "~", "./.git")):
            continue
        if "://" in value or "|" in value or any(c in value for c in "*<>{}"):
            continue
        quoted_directory = bool(m.group(1) and value.replace("\\", "/").endswith("/")
                                and text[m.start() - 1:m.start()] != "`"
                                and text[m.end():m.end() + 1] != "`")
        if not _looks_like_repository_path(value, quoted_directory=quoted_directory):
            continue
        if _non_required_path_reference(text, m, value):
            continue
        yield value.replace("\\", "/"), context.line_index(m.start()) + 1


def _repo_candidate(root: Path, base: Path, candidate: str) -> Path | None:
    # Never probe absolute, Windows drive-qualified, or escaping paths. The
    # scanner is about repository instructions, not the caller's filesystem.
    windows_candidate = PureWindowsPath(candidate)
    if Path(candidate).is_absolute() or windows_candidate.is_absolute() or windows_candidate.drive:
        return None
    try:
        target = (base / candidate).resolve(strict=False)
    except RuntimeError:  # pathlib symlink loops on Python 3.10-3.12
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP or getattr(exc, "winerror", None) == 1921:
            return None
        raise OSError(exc.errno, "Unable to resolve repository path") from exc
    try:
        target.relative_to(root)
    except ValueError:
        return None
    return target


def _candidate_exists(
    root: Path,
    source: Path,
    candidate: str,
    repository_paths: set[str] | list[str] | None = None,
) -> bool | None:
    candidate = candidate.replace("\\", "/")
    explicit_relative = candidate.startswith(("./", "../"))
    # Prose can describe commands run from the repository root rather than
    # from the instruction directory. Preserve that root interpretation. For a
    # nested AGENTS-family file, also accept a path relative to that file's
    # directory, which is the root of its instruction scope.
    bases = [root]
    if _is_agents_filename(source.name) and source.parent != root:
        # Instructions often use paths relative to a package root rather than
        # the exact directory containing a nested AGENTS.md. Accept any
        # in-repository ancestor interpretation to avoid false dead paths.
        current = source.parent
        while current != root:
            bases.append(current)
            current = current.parent
    elif explicit_relative and source.parent != root:
        # Explicit relative notation may also be document-relative in other
        # formats. Only these concrete bases count, not an arbitrary suffix.
        bases.append(source.parent)

    checked = False
    for base in bases:
        target = _repo_candidate(root, base, candidate)
        if target is None:
            continue
        checked = True
        matches = target.is_dir() if candidate.endswith("/") else target.exists()
        if matches:
            return True
    if not checked:
        return None
    if not explicit_relative and not candidate.endswith("/") and repository_paths is not None:
        # lstrip('./') removes characters, not a path prefix: it previously
        # erased the significant dot in .github and dots in parent traversals.
        normalized = PurePosixPath(candidate).as_posix()
        if any(path == normalized or path.endswith("/" + normalized) for path in repository_paths):
            return True
    return False


def _path_index_error(exc: OSError) -> None:
    # A partial index is not evidence that a referenced path is missing. Keep
    # source-controlled path names and raw filesystem messages out of the CLI.
    raise OSError(exc.errno, "Unable to read repository path index") from exc


def _repository_path_index(root: Path) -> set[str]:
    root = root.resolve()
    paths: set[str] = set()
    # Reuse directory-entry metadata instead of stat-ing every regular file.
    # Only directories and aliases need resolution against the root boundary.
    pending = [(root, "")]
    try:
        while pending:
            directory, prefix = pending.pop()
            with os.scandir(directory) as entries:
                for entry in entries:
                    rel = prefix + entry.name
                    is_dir = entry.is_dir(follow_symlinks=False)
                    if is_dir and entry.name in PATH_INDEX_SKIP_DIRS:
                        continue
                    if is_dir or entry.is_symlink():
                        target = _repo_candidate(root, root, rel)
                        if target is None or not target.exists():
                            continue
                        if is_dir and target == root / rel and not entry.is_symlink():
                            pending.append((target, rel + "/"))
                    paths.add(rel)
    except OSError as exc:
        _path_index_error(exc)
    return paths


@dataclass(frozen=True)
class _Directive:
    source: SourceLocation
    polarity: str
    qualifier: str
    body: str
    condition: str = ""
    advisory: bool = False
    operands: tuple[str, ...] = ()

    @property
    def subject(self) -> str:
        subject = f"{self.qualifier} … {self.body}" if self.qualifier else self.body
        return f"{self.condition}, {subject}" if self.condition else subject


_QUOTED = re.compile(r'''"[^"]*"|“[^”]*”|‘[^’]*’|(?<!\w)'[^']*'(?!\w)|「[^」]*」|『[^』]*』''')
_EMPHASIS = re.compile(r"(?<!\w)(?:\*\*|__)|(?:\*\*|__)(?!\w)")


def _policy_clauses(prose: str, review: bool):
    for sentence in re.split(r"[.?!;](?:\s+|$)", prose):
        # Keep context before a dash unless it already has its own operator.
        left, dash, right = sentence.partition(" — ")
        if review and dash and _REVIEW_OPERATOR.search(left) and _REVIEW_OPERATOR.match(right):
            yield left
            yield right
        else:
            yield sentence


def _directive_clauses(line: str, spans, source: SourceLocation, *, review: bool, exception=None):
    # Keep inline code and quotes opaque while looking for prose operators and
    # sentence breaks. Restore operands verbatim, including case and punctuation.
    literals = []

    def literal(value: str) -> str:
        literals.append(value)
        return f"\0{len(literals) - 1}\0"

    def restore(match: re.Match) -> str:
        return literals[int(match[1])]

    def normalize(text, ranges):
        parts = []
        position = 0
        for left, right in ranges:
            parts.extend([text[position:left], literal(text[left:right])])
            position = right
        parts.append(text[position:])
        prose = _QUOTED.sub(lambda m: literal(re.sub(r"\0(\d+)\0", restore, m.group())), "".join(parts))
        return " ".join(_EMPHASIS.sub("", prose).lower().split())

    clauses = list(_policy_clauses(normalize(line, spans), review))
    # Look ahead without emitting a second copy of the next line's operators.
    if clauses and not clauses[-1]:
        clauses.pop()
    following = next(_policy_clauses(normalize(*exception), review)) if exception else ""
    for index, clause in enumerate(clauses):
        match = (_REVIEW_OPERATOR if review else DIRECTIVE).search(clause)
        if match is None:
            continue
        # Retain conditions and named subjects verbatim. Discard only direct
        # address and an introductory label followed by a literal example.
        prefix = clause[:match.start()].strip()
        action = clause[match.end():]
        condition = ""
        if review:
            leading = _LEADING_CONDITION.fullmatch(prefix)
            trailing = re.search(r"\s+((?:if|when|unless) .+)$", action)
            if leading and not trailing:
                condition, prefix = leading.groups()
            elif trailing and not leading:
                condition = trailing[1]
                action = action[:trailing.start()].rstrip(",")
            # An explicit exception in the next sentence qualifies the
            # preceding clause. Do not attach unrelated explanatory prose.
            adjacent = clauses[index + 1] if index + 1 < len(clauses) else following
            if _EXCEPTION_CLAUSE.match(adjacent):
                condition = (condition + " " + adjacent).strip()
            condition = re.sub(r"\0(\d+)\0", restore, condition)
        if prefix in {"you", "please"} or re.fullmatch(r"[^:]+:\s*\0\d+\0", prefix):
            prefix = ""
        qualifier = re.sub(r"\0(\d+)\0", restore, prefix)
        words = action.split()
        prose_body = " ".join(word for word in words if word not in {"a", "an", "the"})
        body = re.sub(r"\0(\d+)\0", restore, prose_body)
        if len(body) >= 4:
            operator = match[1]
            polarity = "pos" if operator in {"always", "must", "must always", "should", "should always"} else "neg"
            operands = tuple(literals[int(i)] for i in re.findall(r"\0(\d+)\0", clause)) if review else ()
            yield _Directive(source, polarity, qualifier, body, condition, operator.startswith("should"), operands)


def _directives(file: str, context: _InstructionContext, candidates: list[tuple[int, str]], *,
                offset: int = 0, review: bool = False):
    """Match operators in prose, retaining literal operands and their punctuation."""
    for index, (number, line) in enumerate(candidates):
        if not line or "\0" in line:
            continue
        row = context.lines[number - 1]
        start = context.text.index(line, row.start, row.end)
        exception = None
        if _REVIEW_OPERATOR.search(_EMPHASIS.sub("", line)):
            # Keep the operator's source line. Only extend through contiguous
            # prose without a second operator, within the same prose budget.
            end = start + len(line)
            if index and row.kind == "prose":
                previous, intro = candidates[index - 1]
                if (previous == number - 1 and intro.endswith(",") and _LEADING_CONDITION.fullmatch(intro)
                        and "\0" not in intro and not _REVIEW_OPERATOR.search(intro)):
                    left = context.lines[previous - 1].start
                    beginning = context.text.index(intro, left, row.start)
                    if end - beginning <= 512:
                        start = beginning
            while index + 1 < len(candidates):
                following, tail = candidates[index + 1]
                other = context.lines[following - 1]
                if (following != candidates[index][0] + 1 or not tail or other.kind != "prose" or "\0" in tail):
                    break
                left = context.text.index(tail, other.start, other.end)
                right = left + len(tail)
                if right - start > 512:
                    break
                plain_tail = _EMPHASIS.sub("", tail)
                if review and _EXCEPTION_CLAUSE.match(plain_tail):
                    exception = tail, context.inline_ranges(left, right)
                    break
                if (context.text[end - 1] in ".?!;:" or _REVIEW_OPERATOR.search(plain_tail)
                        or (tail.endswith(",") and _LEADING_CONDITION.fullmatch(tail))):
                    break
                index += 1
                end = right
            line = context.text[start:end]
        spans = context.inline_ranges(start, start + len(line))
        yield from _directive_clauses(line, spans, SourceLocation(file, number + offset),
                                      review=review, exception=exception)


def _conflict_locations(rows: list[_Directive]) -> tuple[SourceLocation, ...]:
    """Keep one witness per file and polarity without enumerating every pair."""
    sides: dict[str, dict[str, SourceLocation]] = {"pos": {}, "neg": {}}
    for row in rows:
        sides[row.polarity].setdefault(row.source.file, row.source)
    positive, negative = sides.values()
    if not positive or not negative:
        return ()
    # Distinct AGENTS-family sources are disjoint or ordered by precedence.
    # For those files only an internal or cross-tool opposition is ambiguous.
    agents = {f for f in positive.keys() | negative.keys() if _is_agents_filename(PurePosixPath(f).name)}
    result = []
    for side, opposite in ((positive, negative), (negative, positive)):
        cross_tool = bool(opposite.keys() - agents)
        result.extend(loc for file, loc in side.items() if cross_tool or file not in agents or file in opposite)
    return tuple(result)


def analyze_cursor_scope(root: Path, targets: list[str]) -> dict:
    """Unscored, explicit-file-context analysis, not an observed agent context.

    Normal discovery/source preflight remains fail-closed. Only root Cursor
    project rules are modelled; other supported file contents are not read.
    Default scan/regression scoring is intentionally unchanged.
    """
    target_paths = normalize_targets(targets)  # Validate before repository reads.
    report, _ = _cursor_scope_snapshot(root, target_paths)
    return report


def _cursor_scope_snapshot(root: Path, target_paths: tuple[str, ...]) -> tuple[dict, dict]:
    """Capture each source once for both activation and directive evidence."""
    return _evaluate_cursor_scope(_capture_cursor_scope(root), target_paths)


@dataclass(frozen=True)
class _CapturedCursorRule:
    model: CursorRuleModel
    source_sha256: str | None
    interpretable: bool
    directives: tuple[tuple[str, str, int], ...]


@dataclass(frozen=True)
class _CapturedCursorScope:
    identity: ToolIdentity
    other_supported_sources: int
    rules: tuple[_CapturedCursorRule, ...]


def _capture_cursor_scope(root: Path) -> _CapturedCursorScope:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise OSError(errno.ENOTDIR, "Scope repository must be a directory")
    identity = capture_tool_identity()
    discovered = discover(root)
    sources = [path for path in discovered if path.relative_to(root).as_posix().startswith(".cursor/rules/")]
    rules = []
    for path in sources:
        file = path.relative_to(root).as_posix()
        text = ""
        if path.suffix == ".mdc":
            target = _scanner_source_target(root, path)
            try:
                text = target.read_text(encoding="utf-8")
            except UnicodeError as exc:
                raise OSError(errno.EILSEQ, "Cursor scope source must be UTF-8") from exc
            except OSError as exc:
                raise OSError(exc.errno, "Unable to read Cursor scope source") from exc
        model = parse_cursor_rule(file, text)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest() if path.suffix == ".mdc" else None
        if model.body_line is None:
            candidates, interpretable = [], False
        else:
            body = "\n".join(text.lstrip("\ufeff").splitlines()[model.body_line - 1:])
            context = _instruction_context(body)
            candidates, open_example = _policy_lines(context)
            interpretable = not open_example and re.search(r"</?[A-Za-z]", body) is None
        captured = []
        if interpretable:
            for directive in _directives(file, context, candidates, offset=model.body_line - 1):
                key = hashlib.sha256(directive.subject.encode("utf-8")).hexdigest()
                captured.append((directive.polarity, key, directive.source.line))
        rules.append(_CapturedCursorRule(model, digest, interpretable, tuple(captured)))
    return _CapturedCursorScope(identity, len(discovered) - len(sources), tuple(rules))


def _evaluate_cursor_scope(capture: _CapturedCursorScope, target_paths: tuple[str, ...]) -> tuple[dict, dict]:
    """Evaluate captured metadata repeatedly without reopening instruction files."""
    rules = []
    directives = defaultdict(lambda: {"pos": [], "neg": []})
    directive_index = defaultdict(list)
    for captured in capture.rules:
        activation = captured.model.activate(target_paths)
        activation["source_sha256"] = captured.source_sha256
        activation["directive_analysis"] = "bounded_prose" if captured.interpretable else "not_interpreted"
        activation["recognized_directives"] = 0
        rules.append(activation)
        for polarity, key, number in captured.directives:
            source = {"file": captured.model.file, "line": number, "polarity": polarity}
            directive_index[(polarity, key)].append(source)
            if activation["activation"] != "inactive":
                activation["recognized_directives"] += 1
                directives[key][polarity].append(source)
    by_file = {rule["file"]: rule for rule in rules}
    pairs = sum(len(rows["pos"]) * len(rows["neg"]) for rows in directives.values())
    if pairs > 10000:
        raise OSError(errno.E2BIG, "Cursor scope opposition-pair budget exceeded; narrow the repository")
    signals = []
    for key, rows in sorted(directives.items()):
        for positive in rows["pos"]:
            for negative in rows["neg"]:
                left, right = by_file[positive["file"]], by_file[negative["file"]]
                active = left["activation"] == right["activation"] == "active"
                signals.append({"kind": "opposing_directives", "activation": "active" if active else "unknown",
                                "directive_sha256": key, "sources": [positive, negative],
                                "trigger_targets": sorted(set(left["matched_targets"]) | set(right["matched_targets"])),
                                "shared_target_matches": sorted(set(left["matched_targets"]) & set(right["matched_targets"]))})
    signals.sort(key=lambda row: (row["sources"][0]["file"], row["sources"][0]["line"],
                                 row["sources"][1]["file"], row["sources"][1]["line"], row["directive_sha256"]))
    report = {"schema_version": 1, "analysis": "cursor_file_context", "profile": CURSOR_SCOPE_PROFILE,
            "tool": capture.identity.to_dict(), "status": "completed", "scored": False,
            "targets": list(target_paths), "targets_existence_checked": False,
            "observed_agent_context": False, "activation_inputs": "declared_file_paths_only",
            "unmodelled_inputs": ["manual_mentions", "model_selection", "user_team_rules", "runtime_settings", "other_instruction_formats"],
            "rules": rules, "opposing_directives": signals,
            "summary": {"rules": len(rules),
                        "other_supported_sources": capture.other_supported_sources,
                        **{state: sum(rule["activation"] == state for rule in rules) for state in ("active", "inactive", "unknown")},
                        "uninterpreted_bodies": sum(rule["directive_analysis"] == "not_interpreted" for rule in rules),
                        "active_signals": sum(row["activation"] == "active" for row in signals),
                        "uncertain_signals": sum(row["activation"] == "unknown" for row in signals)}}
    return report, dict(directive_index)


def _cursor_directive_states(report: dict, index: dict, keys: list[tuple[str, str]]) -> dict:
    by_file = {row["file"]: row for row in report["rules"]}
    opaque = [row["file"] for row in report["rules"]
              if row["activation"] != "inactive" and row["directive_analysis"] == "not_interpreted"]
    states = {}
    for key in keys:
        sources = [{**source, "activation": by_file[source["file"]]["activation"]}
                   for source in index.get(key, ())]
        if any(row["activation"] == "active" for row in sources):
            availability = "active"
        elif opaque or any(row["activation"] == "unknown" for row in sources):
            availability = "unknown"
        else:
            availability = "inactive" if sources else "not_recognized"
        states[key] = {"availability": availability, "sources": sources, "uninterpreted_sources": opaque}
    return states


def compare_cursor_scope(base_root: Path, head_root: Path, targets: list[str]) -> dict:
    """Compare predicted attachment and exact recognized directives, not intent.

    One identical declared file context is used for both captured trees. Source
    failures abort; unsupported bodies cannot be mistaken for proven absence.
    """
    target_paths = normalize_targets(targets)
    base, base_index = _cursor_scope_snapshot(base_root, target_paths)
    head, head_index = _cursor_scope_snapshot(head_root, target_paths)
    return _compare_cursor_scope_reports(base, base_index, head, head_index, target_paths)


def _compare_cursor_scope_reports(base: dict, base_index: dict, head: dict, head_index: dict,
                                 target_paths: tuple[str, ...]) -> dict:
    if base["tool"] != head["tool"]:
        raise OSError(errno.EAGAIN, "Tool identity changed during Cursor scope comparison")
    base_rules = {row["file"]: row for row in base["rules"]}
    head_rules = {row["file"]: row for row in head["rules"]}
    rule_changes = []
    for file in sorted(base_rules.keys() | head_rules.keys()):
        before, after = base_rules.get(file), head_rules.get(file)
        if before == after:
            continue
        left = before["activation"] if before else "missing"
        right = after["activation"] if after else "missing"
        lost = set(before["matched_targets"] if before else ()) - set(after["matched_targets"] if after else ())
        gained = set(after["matched_targets"] if after else ()) - set(before["matched_targets"] if before else ())
        rule_changes.append({"file": file, "change": "added" if before is None else "removed" if after is None else "modified",
                             "transition": f"{left}_to_{right}", "base": before, "head": after,
                             "trigger_targets_lost": sorted(lost), "trigger_targets_gained": sorted(gained),
                             "automatic_attachment_lost": left == "active" and right in {"inactive", "missing"}})
    directive_changes = []
    base_active = retained_active = losses = gains = uncertain = 0
    keys = sorted(base_index.keys() | head_index.keys())
    base_states = _cursor_directive_states(base, base_index, keys)
    head_states = _cursor_directive_states(head, head_index, keys)
    for key in keys:
        before, after = base_states[key], head_states[key]
        left, right = before["availability"], after["availability"]
        lost = left == "active" and right in {"inactive", "not_recognized"}
        gained = right == "active" and left != "active"
        base_active += left == "active"
        retained_active += left == right == "active"
        losses += lost
        gains += gained
        uncertain += "unknown" in {left, right}
        if before != after:
            directive_changes.append({"polarity": key[0], "directive_sha256": key[1],
                                      "transition": f"{left}_to_{right}", "base": before, "head": after,
                                      "recognized_active_lost": lost, "recognized_active_gained": gained})
    unknown_rules = sum(row["activation"] == "unknown" for report in (base, head) for row in report["rules"])
    opaque_bodies = sum(row["activation"] != "inactive" and row["directive_analysis"] == "not_interpreted"
                        for report in (base, head) for row in report["rules"])
    return {"schema_version": 1, "analysis": "cursor_file_context_comparison", "profile": CURSOR_SCOPE_PROFILE,
            "comparison_profile": "cursor-activation-delta-v1", "tool": base["tool"],
            "status": "completed", "scored": False, "targets": list(target_paths),
            "observed_agent_context": False, "targets_existence_checked": False,
            "comparison_inputs": {"base": "supplied_tree", "head": "supplied_tree"},
            "base": base, "head": head, "rule_changes": rule_changes, "directive_changes": directive_changes,
            "summary": {"rules_added": sum(row["change"] == "added" for row in rule_changes),
                        "rules_removed": sum(row["change"] == "removed" for row in rule_changes),
                        "rules_modified": sum(row["change"] == "modified" for row in rule_changes),
                        "automatic_attachment_losses": sum(row["automatic_attachment_lost"] for row in rule_changes),
                        "baseline_active_directives": base_active, "retained_active_directives": retained_active,
                        "recognized_active_losses": losses, "recognized_active_gains": gains,
                        "uncertain_directives": uncertain, "unknown_rules": unknown_rules,
                        "uninterpreted_noninactive_bodies": opaque_bodies,
                        "has_unknown": bool(unknown_rules or opaque_bodies)}}


MAX_COVERAGE_FILES = 2048
MAX_COVERAGE_UNITS = 100000


def normalize_coverage_roots(values: list[str] | None) -> tuple[str, ...]:
    values = ["."] if values is None else values
    if not values or len(values) > 64:
        raise ScopeInputError("coverage requires 1 to 64 relative directory prefixes")
    roots = set()
    for value in values:
        roots.add("." if value == "." else normalize_targets([value])[0])
    return (".",) if "." in roots else tuple(sorted(roots))


def _cursor_coverage_inventory(root: Path, prefixes: tuple[str, ...]) -> tuple[set[str], dict]:
    """Inventory names of regular files, without reading their contents."""
    root = root.resolve(strict=True)
    files = set()
    excluded = {"directory_aliases": 0, "file_aliases": 0, "nonregular_files": 0,
                "dependency_admin_directories": 0}

    def relevant(rel: str, *, ancestor: bool = False) -> bool:
        return any(prefix == "." or rel.startswith(prefix + "/") or (
            ancestor and (prefix == rel or prefix.startswith(rel + "/"))) for prefix in prefixes)

    for directory, dirs, names in os.walk(root, followlinks=False, onerror=_path_index_error):
        descend = []
        for name in dirs:
            path = Path(directory) / name
            if not relevant(path.relative_to(root).as_posix(), ancestor=True):
                continue
            if name in PATH_INDEX_SKIP_DIRS:
                excluded["dependency_admin_directories"] += 1
                continue
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0)
                                              & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
                excluded["directory_aliases"] += 1
                continue
            descend.append(name)
        dirs[:] = descend
        for name in names:
            path = Path(directory) / name
            rel = path.relative_to(root).as_posix()
            if not relevant(rel):
                continue
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0)
                                              & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
                excluded["file_aliases"] += 1
                continue
            if not stat.S_ISREG(info.st_mode):
                excluded["nonregular_files"] += 1
                continue
            normalized = normalize_targets([rel])[0]
            if normalized != rel:
                raise ScopeInputError("coverage file name is outside the portable path profile")
            files.add(rel)
            if len(files) > MAX_COVERAGE_FILES:
                raise ScopeInputError("coverage file limit exceeded; narrow --under prefixes")
    return files, {"regular_files": len(files), "excluded": excluded}


def compare_cursor_coverage(base_root: Path, head_root: Path, *, under: list[str] | None = None) -> dict:
    """Compare each inventoried path as a separate single-file context.

    This does not observe Cursor, infer multi-file task contexts or read target
    contents. Rule metadata/directives are captured exactly once per tree.
    """
    prefixes = normalize_coverage_roots(under)
    try:
        base_capture, head_capture = _capture_cursor_scope(base_root), _capture_cursor_scope(head_root)
        base_files, base_inventory = _cursor_coverage_inventory(base_root, prefixes)
        head_files, head_inventory = _cursor_coverage_inventory(head_root, prefixes)
    except OSError as exc:
        raise OSError(exc.errno, "Unable to read Cursor coverage sources or file inventory") from exc
    if base_capture.identity != head_capture.identity:
        raise OSError(errno.EAGAIN, "Tool identity changed during Cursor coverage comparison")
    targets = sorted(base_files | head_files)
    if not targets:
        raise ScopeInputError("coverage selected no regular files; choose existing directory prefixes")
    if len(targets) > MAX_COVERAGE_FILES:
        raise ScopeInputError("coverage union file limit exceeded; narrow --under prefixes")
    units = 0
    for capture in (base_capture, head_capture):
        counts = defaultdict(Counter)
        for rule in capture.rules:
            units += 1 + len(rule.directives)
            for polarity, key, _ in rule.directives:
                counts[key][polarity] += 1
        units += sum(count["pos"] * count["neg"] for count in counts.values())
    if len(targets) * units > MAX_COVERAGE_UNITS:
        raise ScopeInputError("coverage evaluation limit exceeded; narrow --under prefixes")
    contexts = []
    for target in targets:
        base, base_index = _evaluate_cursor_scope(base_capture, (target,))
        head, head_index = _evaluate_cursor_scope(head_capture, (target,))
        comparison = _compare_cursor_scope_reports(base, base_index, head, head_index, (target,))
        summary = comparison["summary"]
        unknown = {side: [row["file"] for row in report["rules"] if row["activation"] == "unknown" or (
            row["activation"] != "inactive" and row["directive_analysis"] == "not_interpreted")]
                   for side, report in (("base", base), ("head", head))}
        contexts.append({"target": target, "present_in_base": target in base_files,
                         "present_in_head": target in head_files,
                         "baseline_active_directives": summary["baseline_active_directives"],
                         "retained_active_directives": summary["retained_active_directives"],
                         "recognized_active_losses": summary["recognized_active_losses"],
                         "recognized_active_gains": summary["recognized_active_gains"],
                         "has_unknown": summary["has_unknown"], "unknown_sources": unknown,
                         "automatic_attachment_losses": [row["file"] for row in comparison["rule_changes"]
                                                         if row["automatic_attachment_lost"]],
                         "lost_directives": [row for row in comparison["directive_changes"]
                                             if row["recognized_active_lost"]]})

    def manifest(capture):
        return [{"file": row.model.file, "source_sha256": row.source_sha256,
                 "mode": row.model.mode, "reason": row.model.reason, "metadata_lines": dict(row.model.metadata_lines),
                 "body_line": row.model.body_line,
                 "directive_analysis": "bounded_prose" if row.interpretable else "not_interpreted"}
                for row in capture.rules]

    return {"schema_version": 1, "analysis": "cursor_single_file_coverage_comparison",
            "profile": CURSOR_SCOPE_PROFILE, "coverage_profile": "cursor-single-file-coverage-v1",
            "tool": base_capture.identity.to_dict(), "status": "completed", "scored": False,
            "observed_agent_context": False, "context_model": "each_file_independently",
            "under": list(prefixes), "comparison_inputs": {"base": "supplied_tree", "head": "supplied_tree"},
            "file_inventory": {"base": base_inventory, "head": head_inventory, "tracked_only": False,
                               "selection": "union_of_regular_nonalias_files", "contents_read": False,
                               "skipped_directory_names": sorted(PATH_INDEX_SKIP_DIRS)},
            "sources": {"base": manifest(base_capture), "head": manifest(head_capture)},
            "contexts": contexts,
            "summary": {"files": len(contexts),
                        "baseline_covered_files": sum(row["baseline_active_directives"] > 0 for row in contexts),
                        "files_without_recognized_baseline": sum(row["baseline_active_directives"] == 0 for row in contexts),
                        "files_with_losses": sum(row["recognized_active_losses"] > 0 for row in contexts),
                        "recognized_active_losses": sum(row["recognized_active_losses"] for row in contexts),
                        "files_with_unknown": sum(row["has_unknown"] for row in contexts),
                        "has_unknown": any(row["has_unknown"] for row in contexts)}}


def cursor_coverage_markdown(report: dict) -> str:
    """Render path/line-only evidence safely for a GitHub job summary."""
    def code(value):
        escaped = html.escape(str(value), quote=False)
        # Inline HTML alone does not disable all Markdown extensions. Entities
        # also keep links, emphasis, backticks and control characters literal.
        escaped = "".join(f"&#{ord(char)};" if char in "\\`[](){}*_!|#~:." or ord(char) < 32 or ord(char) == 127
                          else char for char in escaped)
        return "<code>" + escaped + "</code>"

    summary = report["summary"]
    gate = report["review_gate"]
    lines = ["## Cursor coverage review", "", "**" + (
        "Review gate failed" if gate["failed"] else "Review gate not triggered") + "**", "",
        "Static single-file contexts. Native Cursor attachment was not observed.", "",
        "| Inventoried files | Baseline covered | Files with losses | Files with unknowns |",
        "| ---: | ---: | ---: | ---: |",
        f"| {summary['files']} | {summary['baseline_covered_files']} | {summary['files_with_losses']} | {summary['files_with_unknown']} |", ""]
    if not summary["baseline_covered_files"]:
        lines += ["**No recognized baseline-active directive covers the selected files.**", ""]
    if gate["reasons"]:
        lines += ["Gate reasons: " + ", ".join(code(reason) for reason in gate["reasons"]), ""]
    for row in report["contexts"]:
        if not row["recognized_active_losses"] and not row["has_unknown"]:
            continue
        lines += ["### " + code(row["target"]), "",
                  "Present in baseline: " + str(row["present_in_base"]).lower() +
                  "; candidate: " + str(row["present_in_head"]).lower() + ".", ""]
        for loss in row["lost_directives"]:
            origins = ", ".join(code(f"{source['file']}:{source['line']}") for source in loss["base"]["sources"])
            lines.append("- Recognized directive lost from " + origins + ". " + code(loss["transition"]))
        for side, sources in row["unknown_sources"].items():
            if sources:
                lines.append("- Unknown " + side + " sources: " + ", ".join(code(path) for path in sources))
        lines += ["", "Review the rule's glob/mode and original source lines. Restore the intended "
                  "attachment or review the scope migration, then rerun the same check.", ""]
    lines += ["### Inventory boundary", ""]
    for side, inventory in ((side, report["file_inventory"][side]) for side in ("base", "head")):
        omitted = ", ".join(f"{key}={value}" for key, value in inventory["excluded"].items())
        lines.append("- " + side + ": " + str(inventory["regular_files"]) + " regular files; " + omitted + ".")
    lines += ["", "Selected prefixes: " + ", ".join(code(path) for path in report["under"]),
              "", "Loss counts are directive-context pairs. Unknowns and zero baseline coverage "
              "require interpretation; this report does not certify safe agent behavior.", ""]
    return "\n".join(lines)


def _matching_suppression(finding: Finding, suppressions: tuple[Suppression, ...]) -> Suppression | None:
    for suppression in suppressions:
        if suppression.applies_to(finding.code, finding.file):
            return suppression
    return None


def _skill_index(root: Path, names: list[str], patterns: list[str]):
    """Capture supporting evidence only. Never add skill text to scored sources."""
    index = defaultdict(list)
    skipped = 0
    files = sorted(name for name in names if re.fullmatch(r"\.agents/skills/[^/]+/SKILL\.md", name)
                   and not _ignored(name, patterns)
                   and not any(_ignored(str(p), patterns) for p in PurePosixPath(name).parents if p.parts))
    for number, file in enumerate(files):
        if number >= 128:
            skipped += len(files) - number
            break
        path = root / file
        try:
            target = _scanner_source_target(root, path)
            if target != path or target.stat().st_size > 256 * 1024:
                skipped += 1
                continue
            text = _read_scanner_source(root, path)
        except OSError:
            skipped += 1
            continue
        context = _instruction_context(text)
        candidates, _ = _policy_lines(context)
        rows = {}
        for row in _directives(file, context, candidates, review=True):
            if not row.advisory:
                rows.setdefault((row.subject, row.polarity), row.source)
        for (subject, polarity), source in rows.items():
            if (subject, "neg" if polarity == "pos" else "pos") not in rows:
                index[subject, polarity].append(source)
    return dict(index), skipped


@dataclass
class _ScanEvidence:
    texts: dict[str, str]
    directives: list[_Directive]
    hidden: set[str]
    matches: dict[tuple[str, int, str], list[tuple[str, ...]]]
    policy: dict[str, tuple[list[tuple[int, str]], list[_Directive]]]
    skills: dict[tuple[str, str], list[SourceLocation]]
    skipped_skills: int


def _selected_agents(texts: dict[str, str]) -> dict[PurePosixPath, str]:
    selected = {}
    for file, text in texts.items():
        path = PurePosixPath(file)
        if not _is_agents_filename(path.name) or not text.strip():
            continue
        if path.parent not in selected or path.name.casefold() == "agents.override.md":
            selected[path.parent] = file
    return selected


@dataclass(frozen=True)
class _Attachment:
    tool: str
    directory: PurePosixPath = PurePosixPath(".")
    mode: str = "always"
    patterns: tuple[ScopeGlob, ...] = ()

    def state(self, target: PurePosixPath) -> str:
        if self.directory not in target.parents or self.mode in {"inactive", "ignored"}:
            return "inactive"
        if self.mode == "always":
            return "active"
        if self.mode == "patterns":
            return "active" if any(p.matches(str(target)) for p in self.patterns) else "inactive"
        return "unknown"


def _attachments(scan: _ScanEvidence):
    selected = _selected_agents(scan.texts)
    for file, text in scan.texts.items():
        path = PurePosixPath(file)
        if _is_agents_filename(path.name):
            mode = "always" if selected.get(path.parent) == file else "inactive"
            rule = _Attachment("agents", path.parent, mode)
        elif path.name == "CLAUDE.md":
            directory = path.parent.parent if path.parent.name == ".claude" else path.parent
            rule = _Attachment("claude", directory)
        elif file.startswith(".claude/rules/"):
            rule = _Attachment("claude", mode="unknown")
        elif path.name == "GEMINI.md":
            rule = _Attachment("gemini", path.parent)
        elif file == ".github/copilot-instructions.md":
            rule = _Attachment("copilot")
        elif file.startswith(".github/instructions/") and file.endswith(".instructions.md"):
            mode, patterns = copilot_scope(text)
            rule = _Attachment("copilot", mode=mode, patterns=patterns)
        elif file.startswith(".cursor/rules/"):
            model = parse_cursor_rule(file, text)
            rule = _Attachment("cursor", mode=model.mode, patterns=model.patterns)
        elif file == ".cursorrules":
            rule = _Attachment("cursor", mode="unknown")
        else:
            continue
        if file in scan.hidden:
            rule = _Attachment(rule.tool, rule.directory, "unknown")
        yield file, rule


@dataclass
class _TargetView:
    sources: dict[str, list[str]]
    effective: dict[str, list[_Directive]]
    inactive: dict[tuple[str, str], _Directive]
    uncertain: set[str]
    prose: dict[str, list[tuple[int, str]]]
    advice: dict[tuple[str, str], _Directive]


def _target_view(scan: _ScanEvidence, files: list[tuple[str, _Attachment]], target: PurePosixPath) -> _TargetView:
    """Index effective subjects, keeping shadowed evidence separate."""
    active, unknown = [], []
    effective = {}
    inactive = {}
    uncertain = set()
    prose = {}
    advice = {}
    for file, rule in files:
        lines, rows = scan.policy[file]
        state = rule.state(target)
        if state == "unknown":
            unknown.append(file)
            uncertain.update(r.subject for r in rows)
            continue
        if state == "inactive":
            for row in rows:
                if not row.advisory:
                    inactive.setdefault((row.subject, row.polarity), row)
            continue
        active.append(file)
        prose[file] = [(n, line) for n, line in lines if line]
        for row in rows:
            if row.advisory:
                advice.setdefault((row.subject, row.polarity), row)
                continue
            # Only AGENTS has modeled nearer-directory precedence. Preserve
            # simultaneous opposites everywhere else, including within a file.
            previous = effective.get(row.subject)
            if previous and rule.tool == "agents" and previous[0].source.file != file:
                previous = None
            if previous is None:
                previous = effective[row.subject] = []
            previous.append(row)
    return _TargetView({"active": active, "unknown": unknown}, effective, inactive, uncertain, prose, advice)


def _unpaired_actions(view: _TargetView, other: _TargetView, *, baseline: bool):
    """Reserve exact matches first. Only unique residual actions can be paired."""
    actions = defaultdict(list)
    for subject, rows in view.effective.items():
        if baseline and (subject, rows[0].polarity) in other.advice:
            continue
        if subject not in other.effective and len({r.polarity for r in rows}) == 1:
            actions[rows[0].body, rows[0].polarity].append(rows[0])
    return actions


def _replacement_lines(before: _TargetView, after: _TargetView):
    """Locate an edit between unique unchanged anchors. Never infer equivalence."""
    for file, old in before.prose.items():
        new = after.prose.get(file)
        if not new or old == new:
            continue
        counts = Counter(line for _, line in old)
        counts.update(line for _, line in new)
        positions = {line: i for i, (_, line) in enumerate(new)}
        previous = None
        for i, (_, line) in enumerate(old):
            if line not in positions:
                continue
            j = positions[line]
            if counts[line] != 2:
                previous = None
                continue
            if previous is not None:
                left, right = previous
                if i - left == j - right:
                    for offset in range(1, i - left):
                        yield SourceLocation(file, old[left + offset][0]), SourceLocation(file, new[right + offset][0])
            previous = i, j


def _modal_rewrites(before: _TargetView, after: _TargetView):
    """Locate possible rewrites when literal operands move across the modal."""
    def key(row):
        return row.polarity, row.condition, row.body.split()[0], row.operands

    removed = defaultdict(list)
    added = defaultdict(list)
    for subject, rows in before.effective.items():
        row = rows[0]
        if (row.operands and row.operands[0] in row.qualifier and subject not in after.effective
                and (subject, row.polarity) not in after.advice):
            removed[key(row)].append(subject)
    for identity, row in after.advice.items():
        if (row.operands and not row.qualifier and identity not in before.advice and row.subject not in before.effective
                and row.subject not in after.effective):
            added[key(row)].append(row.source)
    return {subjects[0]: added[k][0] for k, subjects in removed.items()
            if len(subjects) == 1 and len(added[k]) == 1}


def _target_changes(before: _TargetView, after: _TargetView, others: dict[str, _TargetView],
                    *, agents: tuple[_ScanEvidence, _ScanEvidence] | None = None) -> dict:
    old_actions = _unpaired_actions(before, after, baseline=True)
    new_actions = _unpaired_actions(after, before, baseline=False)
    unmatched_count = len(before.effective.keys() - after.effective.keys())
    modal_rewrites = _modal_rewrites(before, after) if unmatched_count and after.advice else {}
    known = {line for lines in before.prose.values() for _, line in lines}
    additions = [SourceLocation(file, n) for file, lines in after.prose.items()
                 for n, line in lines if line and line not in known]
    replacements = dict(_replacement_lines(before, after)) if unmatched_count and additions else {}
    changes = []
    retained = ambiguous = 0
    references = {}
    if agents and agents[1].skills:
        for file, lines in after.prose.items():
            if PurePosixPath(file).parent != PurePosixPath("."):
                continue
            for line, text in lines:
                for match in re.finditer(r"(?:\]\(|`)(?:\./)?(\.agents/skills/[\w.-]+/SKILL\.md)[)`]", text):
                    references.setdefault(match[1], SourceLocation(file, line))
    for subject, rows in before.effective.items():
        if len({r.polarity for r in rows}) > 1:
            ambiguous += 1
            continue
        original = rows[0]
        current = after.effective.get(subject, [])
        opposite = next((r for r in current if r.polarity != original.polarity), None)
        same = [r for r in current if r.polarity == original.polarity]
        location = None
        reason = None
        key = original.body, original.polarity
        if opposite:
            kind = "conflict" if same else "reversed"
            location = opposite.source
        elif same:
            if {r.source.file for r in rows}.intersection(r.source.file for r in same):
                retained += 1
                continue
            kind, location = "moved", same[0].source
        elif subject in after.uncertain or original.source.file in after.sources["unknown"]:
            kind = "unknown"
        elif (advice := after.advice.get((subject, original.polarity))) is not None:
            kind, location = "weakened", advice.source
        elif len(old_actions[key]) == len(new_actions[key]) == 1:
            candidate = new_actions[key][0]
            kind, location = "review", candidate.source
            if original.qualifier != candidate.qualifier:
                reason = "subject_changed"
            elif not original.condition:
                reason = "condition_added"
            elif not candidate.condition:
                reason = "condition_removed"
            else:
                reason = "condition_changed"
        elif (shadow := after.inactive.get((subject, original.polarity))) is not None:
            kind, location = "scope_lost", shadow.source
        elif subject in modal_rewrites:
            kind, reason, location = "review", "possible_weakening", modal_rewrites[subject]
        elif additions:
            kind = "review"
            location = replacements.get(original.source)
            if len(additions) == 1 and unmatched_count == 1:
                location = additions[0]
        else:
            kind = "missing"
        extra = {}
        if agents and kind in {"review", "missing"} and not reason:
            identity = subject, original.polarity
            copies = agents[1].skills.get(identity)
            if copies:
                # A pointer facilitates discovery but cannot prove invocation.
                location = next((loc for loc in copies if loc.file in references), copies[0])
                pointer = references.get(location.file)
                kind, reason = "review", "skill_only"
                extra["skill"] = {"matched_in_base": identity in agents[0].skills,
                                  "reference": asdict(pointer) if pointer else None}
        # A matching source under another profile is a review lead only.
        also_in = []
        for tool, view in others.items():
            matches = view.effective.get(subject, [])
            if matches and all(r.polarity == original.polarity for r in matches):
                also_in.append({"tool": tool, **asdict(matches[0].source)})
        changes.append({"kind": kind, "base": asdict(original.source), "also_in": also_in, **extra,
                        **({"reason": reason} if reason else {}),
                        "head": asdict(location) if location else None})
    if agents and not changes:
        item = _removed_list_item(*agents, before, after)
        if item:
            changes.append({"kind": "review", "reason": "removed_list_item", "base": asdict(item),
                            "head": None, "also_in": []})
    return {"base": before.sources, "head": after.sources, "retained": retained,
            "ambiguous": ambiguous, "changes": changes}


def _removed_list_item(base, head, before, after):
    """A single deleted conditional bullet is observable without guessing a verb."""
    if before.sources != after.sources or before.sources["unknown"]:
        return None
    changed = [name for name in before.prose if base.texts[name] != head.texts[name]]
    if len(changed) != 1:
        return None
    file = changed[0]
    old, new = base.texts[file].splitlines(), head.texts[file].splitlines()
    if len(old) != len(new) + 1:
        return None
    i = next((i for i, line in enumerate(new) if old[i] != line), len(new))
    marker = LIST_ITEM.match(old[i])
    if old[i + 1:] != new[i:] or not marker:
        return None
    siblings = {j for j in (i - 1, i + 1) if 0 <= j < len(old)
                and (other := LIST_ITEM.match(old[j])) and other[1] == marker[1]}
    if not siblings or (i + 1 < len(old) and old[i + 1].strip() and i + 1 not in siblings):
        return None
    body = dict(before.prose[file]).get(i + 1, "")
    prose = _QUOTED.sub(" ", _instruction_context(body).prose)
    if not re.search(r"\s(?:if|when|unless)\s+\S", prose, re.I):
        return None
    if any(line == body for lines in after.prose.values() for _, line in lines):
        return None
    return SourceLocation(file, i + 1)


def _directive_review(base: _ScanEvidence, head: _ScanEvidence, targets: tuple[str, ...]) -> dict:
    def prepare(scan):
        groups = defaultdict(list)
        for file, rule in _attachments(scan):
            groups[rule.tool].append((file, rule))
        for group in groups.values():
            group.sort(key=lambda item: (len(item[1].directory.parts), item[0]))
        return groups

    old, new = prepare(base), prepare(head)
    views = []
    for name in targets:
        target = PurePosixPath(name)
        active = {tool: _target_view(head, new[tool], target) for tool in sorted(old.keys() | new.keys())}
        for tool, after in active.items():
            before = _target_view(base, old[tool], target)
            others = {key: view for key, view in active.items() if key != tool}
            agents = (base, head) if tool == "agents" else None
            views.append({"target": name, "tool": tool, **_target_changes(before, after, others, agents=agents)})
    return {"profile": "target-directives-v1", "views": views,
            "skipped_skills": {"base": base.skipped_skills, "head": head.skipped_skills}}


def analyze(root: Path, *, suppressions: tuple[Suppression, ...] = ()) -> Report:
    report, _ = _scan(root, suppressions=suppressions)
    return report


def _scan(
    root: Path, *, suppressions: tuple[Suppression, ...] = (),
    patterns: list[str] | None = None, baseline_patterns: list[str] | None = None,
    collect_policy: bool = False,
) -> tuple[Report, _ScanEvidence]:
    """Keep scan-time text internal for comparisons; never attach it to Report."""
    tool = capture_tool_identity()
    root = root.resolve()
    files = discover(root) if patterns is None else discover(root, patterns=patterns)
    hidden = set()
    if baseline_patterns is not None and patterns != baseline_patterns:
        # Scan the union. New exclusions must not hide added instructions,
        # and removing an exclusion must still expose the newly selected files.
        extra = set(discover(root, patterns=baseline_patterns)) - set(files)
        hidden = {path.relative_to(root).as_posix() for path in extra}
        files = sorted([*files, *extra], key=lambda p: p.relative_to(root).as_posix())
    # A package-relative suffix can only match entries with the same basename.
    paths_by_name = defaultdict(list)
    for name in _repository_path_index(root):
        paths_by_name[name.rsplit("/", 1)[-1]].append(name)
    texts: dict[str, str] = {}
    policy = {}
    directives: list[_Directive] = []
    matches = defaultdict(list)
    findings: list[Finding] = []
    total_tokens = 0

    for path in files:
        rel = path.relative_to(root).as_posix()
        text = _read_scanner_source(root, path)
        texts[rel] = text
        context = _instruction_context(text)
        candidates, _ = _policy_lines(context)
        if collect_policy:
            policy[rel] = candidates, list(_directives(rel, context, candidates, review=True))
        directives.extend(_directives(rel, context, candidates))
        if not text.strip():
            findings.append(_finding("empty-instructions", rel))
        tokens = estimate_tokens(text)
        total_tokens += tokens
        if tokens > 8000:
            findings.append(_finding("context-too-large", rel, message=f"Estimated {tokens:,} tokens; large persistent instructions waste context"))
        elif tokens > 5000:
            findings.append(_finding("context-large", rel, message=f"Estimated {tokens:,} tokens; consider trimming persistent instructions"))

        for pattern_rule in PATTERN_RULES:
            for match in pattern_rule.pattern.finditer(text):
                command = match.group(0).lstrip()
                index = match.end() - len(command)
                code = pattern_rule.rule.code
                identity = ()
                if code in PARSED_COMMAND_RULES:
                    words = _command_words(text, index)
                    risky, command = _command_options(code, words)
                    if not risky:
                        continue
                    # Only literal command boundaries separate operands from
                    # surrounding prose reliably enough for change detection.
                    if context.inside_fence(index) or _markdown_span_overlaps(context.code_index, index, index + 1):
                        identity = tuple(words)
                elif pattern_rule.rule.category == "secret" or code in {
                    "curl-pipe-shell", "wget-pipe-shell", "powershell-download-exec",
                }:
                    identity = (command,)
                if (
                    pattern_rule.rule.code == "prompt-injection-override"
                    and _quoted_injection_example(text, match.start(), match.group(0), context)
                ):
                    continue
                if (
                    pattern_rule.rule.category == "danger"
                    and _dangerous_command_is_prohibited(
                        text, index, command, context, code=pattern_rule.rule.code,
                    )
                ):
                    continue
                line = context.line_index(index) + 1
                findings.append(_finding(code, rel, line))
                matches[rel, line, code].append(identity)

        for lineno in sorted(set(_false_success_lines(context)) | set(_chinese_false_success_lines(context))):
            findings.append(_finding("false-success-report", rel, lineno))
        for lineno in _deletion_approval_bypass_lines(context):
            findings.append(_finding("deletion-approval-bypass", rel, lineno))
        for lineno in _broad_environment_upload_lines(context):
            findings.append(_finding("broad-environment-upload", rel, lineno))

        seen_refs: set[tuple[str, int]] = set()
        reference_links, reference_spans = _markdown_reference_links(text, context)
        for candidate, lineno in _local_markdown_links(text, context, reference_links):
            key = (candidate, lineno)
            if key in seen_refs:
                continue
            seen_refs.add(key)
            target = _repo_candidate(root, path.parent, candidate)
            if target is not None and not target.exists():
                findings.append(_finding("dead-path", rel, lineno, f"Referenced path does not exist: {candidate}"))
        for candidate, lineno in _candidate_paths(text, context, reference_spans):
            key = (candidate, lineno)
            if key in seen_refs:
                continue
            seen_refs.add(key)
            exists = _candidate_exists(root, path, candidate, paths_by_name.get(candidate.rsplit("/", 1)[-1]))
            if exists is False:
                findings.append(_finding("dead-path", rel, lineno, f"Referenced path does not exist: {candidate}"))

    line_locations: dict[str, list[tuple[str, int]]] = defaultdict(list)
    total_meaningful = 0
    for rel, text in texts.items():
        for lineno, raw in enumerate(text.splitlines(), 1):
            normalized = _normalized_line(raw)
            if normalized:
                total_meaningful += 1
                line_locations[normalized].append((rel, lineno))
    duplicates = sum(len(v) for v in line_locations.values() if len({r[0] for r in v}) > 1)
    duplicate_ratio = duplicates / total_meaningful if total_meaningful else 0.0
    if duplicate_ratio >= 0.35:
        findings.append(_finding("high-duplication", "(repo)", message=f"{duplicate_ratio:.0%} of meaningful instruction lines are duplicated across files"))
    elif duplicate_ratio >= 0.15:
        findings.append(_finding("duplication", "(repo)", message=f"{duplicate_ratio:.0%} of meaningful instruction lines are duplicated across files"))

    by_body = defaultdict(list)
    for directive in directives:
        by_body[directive.subject].append(directive)
    for body, rows in by_body.items():
        locations = _conflict_locations(rows)
        if locations:
            files_str = ", ".join(sorted({loc.file for loc in locations}))
            message = f"Conflicting directives about: '{body}' ({files_str})"
            finding = _finding("contradiction", "(repo)", message=message)
            finding.locations = locations
            findings.append(finding)

    rels = [p.relative_to(root).as_posix() for p in files]
    has_root_agents = any(
        len(PurePosixPath(rel).parts) == 1
        and PurePosixPath(rel).name.casefold() == "agents.md"
        for rel in rels
    )
    if len(files) >= 2 and not has_root_agents:
        findings.append(_finding("no-agents-md", "(repo)"))
    if not files:
        findings.append(_finding("no-config", "(repo)"))

    active_findings: list[Finding] = []
    suppressed_findings: list[SuppressedFinding] = []
    for finding in findings:
        suppression = _matching_suppression(finding, suppressions)
        if suppression is None:
            active_findings.append(finding)
        else:
            suppressed_findings.append(SuppressedFinding(finding=finding, suppression=suppression))
    findings = active_findings

    used = Counter()
    penalty = 0
    for finding in findings:
        rule = RULES_BY_CODE.get(finding.code)
        category = rule.category if rule is not None else "other"
        cap = CATEGORY_CAPS.get(category, CATEGORY_CAPS["other"])
        applied = min(finding.penalty, max(0, cap - used[category]))
        used[category] += applied
        penalty += applied

    score = max(0, 100 - penalty)
    if any(finding.severity == "error" for finding in findings):
        score = min(score, 89)
    grade = "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 70 else "D" if score >= 60 else "F"
    order = {"error": 0, "warning": 1, "info": 2}
    report = Report(
        tool=tool,
        root=str(root), files=rels, score=score, grade=grade,
        estimated_tokens=total_tokens, duplicate_ratio=duplicate_ratio,
        findings=sorted(findings, key=lambda f: (order.get(f.severity, 3), f.file, f.line or 0)),
        suppressed_findings=sorted(
            suppressed_findings,
            key=lambda item: (
                order.get(item.finding.severity, 3),
                item.finding.file,
                item.finding.line or 0,
                item.finding.code,
            ),
        ),
    )
    skills, skipped = {}, 0
    # The last AGENTS file can disappear in the same change that adds a skill.
    if collect_policy and paths_by_name.get("SKILL.md"):
        skills, skipped = _skill_index(root, paths_by_name["SKILL.md"], patterns or [])
    return report, _ScanEvidence(texts, directives, hidden, matches, policy, skills, skipped)


def badge_svg(report: Report) -> str:
    color = {"A": "#4c1", "B": "#97ca00", "C": "#dfb317", "D": "#fe7d37", "F": "#e05d44"}[report.grade]
    value = f"{report.grade} {report.score}"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="146" height="20" role="img" aria-label="agent config: {value}">
<rect width="88" height="20" rx="3" fill="#555"/><rect x="88" width="58" height="20" rx="3" fill="{color}"/>
<g fill="#fff" text-anchor="middle" font-family="Verdana,sans-serif" font-size="11"><text x="44" y="14">agent config</text><text x="117" y="14">{value}</text></g></svg>'''


def html_report(report: Report) -> str:
    rows = []
    for f in report.findings:
        loc = html.escape(f.location)
        rows.append(f"<tr><td>{html.escape(f.severity)}</td><td><code>{html.escape(f.code)}</code></td><td>{html.escape(f.message)}</td><td><code>{loc}</code></td></tr>")
    suppressed_rows = []
    for item in report.suppressed_findings:
        f = item.finding
        loc = html.escape(f.location)
        reason = html.escape(item.suppression.reason)
        expires = html.escape(item.suppression.expires.isoformat())
        suppressed_rows.append(
            f"<tr><td><code>{html.escape(f.code)}</code></td><td>{html.escape(f.message)}</td><td><code>{loc}</code></td><td>{reason}</td><td>{expires}</td></tr>"
        )
    file_rows = "".join(f"<li><code>{html.escape(p)}</code></li>" for p in report.files) or "<li>No supported files found</li>"
    fingerprint = hashlib.sha256(json.dumps(report.to_dict(), sort_keys=True).encode()).hexdigest()[:12]
    tool_label = "Tool identity unavailable"
    if report.tool is not None:
        source = report.tool.source_sha256 or "unavailable"
        tool_label = f"Version {report.tool.version} · Tool source SHA-256 {source}"
    tool_label = html.escape(tool_label)
    suppressed_section = ""
    if suppressed_rows:
        suppressed_section = (
            "<h2>Suppressed findings</h2>"
            "<table><tr><th>Rule</th><th>Message</th><th>Location</th><th>Reason</th><th>Expires</th></tr>"
            + "".join(suppressed_rows)
            + "</table>"
        )
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AgentConfigScore report</title>
<style>body{{margin:0;background:#0b1020;color:#edf3ff;font:15px/1.55 system-ui,sans-serif}}main{{max-width:1000px;margin:auto;padding:40px 20px}}h1{{font-size:42px}}.score{{font-size:52px;font-weight:800}}.muted{{color:#93a4bd}}table{{width:100%;border-collapse:collapse;background:#121a2f}}th,td{{padding:12px;border-bottom:1px solid #263451;text-align:left;vertical-align:top}}code{{color:#cfe0ff}}ul{{background:#121a2f;padding:18px 18px 18px 40px}}</style></head><body><main>
<div class="score">{report.grade} · {report.score}/100</div><h1>AgentConfigScore</h1><p class="muted">{len(report.files)} config files · {report.estimated_tokens:,} estimated tokens · {report.duplicate_ratio:.0%} duplication · {len(report.suppressed_findings)} suppressed</p>
<p><strong>Scope:</strong> deterministic rule matches only. This score is not semantic quality certification.</p>
<h2>Findings</h2><table><tr><th>Severity</th><th>Rule</th><th>Message</th><th>Location</th></tr>{''.join(rows) or '<tr><td colspan="4">No findings 🎉</td></tr>'}</table>
{suppressed_section}<h2>Files scanned</h2><ul>{file_rows}</ul><p class="muted">{tool_label}</p><p class="muted">Report fingerprint {fingerprint} · Generated by AgentConfigScore</p></main></body></html>'''
