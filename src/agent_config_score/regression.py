from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from pathlib import Path, PurePosixPath

from .config import Suppression
from .rules import rule_guidance
from .scanner import (
    Finding,
    Report,
    SuppressedFinding,
    _ScanEvidence,
    _finding,
    _ignore_patterns,
    _directive_review,
    _matching_suppression,
    _scan,
    _selected_agents,
)
from .scopes import normalize_targets


def _observations(findings: list[Finding], scan: _ScanEvidence):
    # Within one file, line and rule, stable sorting preserves match order.
    # Suppressions apply to the entire file/rule group. No source text or
    # credential-derived identifiers are added to the public Finding.
    matches = {key: iter(values) for key, values in scan.matches.items()}
    lines = {}
    for finding in findings:
        file, line, code = finding.file, finding.line, finding.code
        matched = matches.get((file, line, code))
        identity = next(matched) if matched is not None else ()
        # Estimated size varies with every edit. The rule ID already
        # distinguishes the two size thresholds.
        message = "" if code in {"context-large", "context-too-large"} else finding.message
        key = (finding.severity, code, file, message, identity)
        if line and file not in lines:
            lines[file] = scan.texts[file].splitlines()
        yield key, lines[file][line - 1].strip() if line else "", finding


def _unmatched(own, other) -> list[Finding]:
    """Subtract occurrences, using unchanged lines first to locate insertions."""
    available = Counter((key, line) for key, line, _ in other)
    remaining = Counter(key for key, _, _ in other)
    unmatched = []
    for key, line, finding in own:
        if available[key, line]:
            available[key, line] -= 1
            remaining[key] -= 1
        else:
            unmatched.append((key, finding))
    # A wording edit around an existing finding need not create a new error.
    result = []
    for key, finding in unmatched:
        if remaining[key]:
            remaining[key] -= 1
        else:
            result.append(finding)
    return result


def _regression_findings(base: _ScanEvidence, head: _ScanEvidence) -> list[Finding]:
    base_texts = base.texts
    head_texts = {rel: text for rel, text in head.texts.items() if rel not in head.hidden}
    # Only newly added files in the same directory may count as exact-text moves.
    # Consume each target once: an existing copy or one new file cannot hide
    # multiple deletions. Preserve literal whitespace; scan reads normalize EOLs.
    moved_contents = Counter(
        (PurePosixPath(rel).parent, head_texts[rel])
        for rel in head_texts.keys() - base_texts.keys()
        if head_texts[rel].strip()
    )
    findings: list[Finding] = []

    for rel in sorted(set(base_texts) - set(head_texts)):
        key = (PurePosixPath(rel).parent, base_texts[rel])
        if moved_contents[key] > 0:
            moved_contents[key] -= 1
            continue
        findings.append(
            _finding(
                "instruction-file-removed",
                rel,
                message=f"Supported instruction file was removed: {rel}",
            )
        )

    def directive_index(scan: _ScanEvidence) -> dict[tuple[str, str], list[tuple[str, int]]]:
        index: dict[tuple[str, str], list[tuple[str, int]]] = {}
        for row in scan.directives:
            index.setdefault((row.source.file, row.subject), []).append((row.polarity, row.source.line))
        return index

    base_directives = directive_index(base)
    head_directives = directive_index(head)
    # Preserve same-file checks. Also compare selected AGENTS sources when a
    # same-directory override is added or removed, never across subtrees.
    old = _selected_agents(base_texts)
    new = _selected_agents(head.texts)
    switched = {file: old[parent] for parent, file in new.items() if parent in old and old[parent] != file}
    for (rel, body), head_rows in sorted(head_directives.items()):
        current = {row[0] for row in head_rows}
        if len(current) != 1:
            continue
        for previous in dict.fromkeys((switched.get(rel, rel), rel)):
            base_rows = base_directives.get((previous, body), [])
            before = {row[0] for row in base_rows}
            if len(before) != 1 or before == current:
                continue
            message = f"Directive polarity changed for: '{body}'"
            if previous != rel:
                message += f" (baseline {previous}:{base_rows[0][1]})"
            findings.append(_finding("directive-polarity-flip", rel, head_rows[0][1], message))
            break
    return findings


@dataclass
class RegressionReport:
    base: Report
    head: Report
    delta: int
    new_findings: list[Finding]
    resolved_findings: list[Finding]
    directive_review: dict | None = None

    @property
    def new_errors(self) -> list[Finding]:
        return [finding for finding in self.new_findings if finding.severity == "error"]

    def to_dict(self) -> dict:
        return {
            **({"directive_review": self.directive_review} if self.directive_review is not None else {}),
            "base": self.base.to_dict(),
            "head": self.head.to_dict(),
            "delta": self.delta,
            "new_findings": [finding.to_dict() for finding in self.new_findings],
            "resolved_findings": [finding.to_dict() for finding in self.resolved_findings],
        }


def compare(
    base_root: Path,
    head_root: Path,
    *,
    suppressions: tuple[Suppression, ...] = (),
    targets: list[str] | None = None,
) -> RegressionReport:
    # The caller supplies the baseline repository suppressions. Applying the
    # same trusted suppression set to both trees prevents a candidate PR from
    # exempting its own newly introduced findings.
    # Reuse exactly the text that produced each scan's findings. A second,
    # unguarded read could see different text, skip an I/O failure, or follow
    # an instruction alias replaced after scanning.
    paths = normalize_targets(targets) if targets is not None else ()
    patterns = _ignore_patterns(base_root.resolve())
    base, before = _scan(base_root, suppressions=suppressions, patterns=patterns, collect_policy=bool(paths))
    head, after = _scan(head_root, suppressions=suppressions,
                        patterns=_ignore_patterns(head_root.resolve()), baseline_patterns=patterns,
                        collect_policy=bool(paths))
    old = list(_observations(base.findings, before))
    new = list(_observations(head.findings, after))
    candidate_findings = _unmatched(new, old)
    resolved = _unmatched(old, new)
    for finding in _regression_findings(before, after):
        suppression = _matching_suppression(finding, suppressions)
        if suppression is None:
            candidate_findings.append(finding)
        else:
            head.suppressed_findings.append(SuppressedFinding(finding=finding, suppression=suppression))

    head.suppressed_findings.sort(
        key=lambda item: (
            item.finding.severity != "error",
            item.finding.code,
            item.finding.file,
            item.finding.line or 0,
        )
    )

    new_findings = sorted(
        candidate_findings,
        key=lambda finding: (finding.severity != "error", finding.code, finding.file, finding.line or 0),
    )
    resolved_findings = sorted(
        resolved,
        key=lambda finding: (finding.severity != "error", finding.code, finding.file, finding.line or 0),
    )

    return RegressionReport(
        base=base,
        head=head,
        delta=head.score - base.score,
        new_findings=new_findings,
        resolved_findings=resolved_findings,
        directive_review=_directive_review(before, after, paths) if paths else None,
    )


def review_lines(review: dict):
    def location(row):
        return f"{row['file']}:{row['line']}"

    if not review["views"]:
        yield "No sources in the supported profiles."
    if any(review["skipped_skills"].values()):
        yield f"Skipped skills: base {review['skipped_skills']['base']}, head {review['skipped_skills']['head']}"
    for view in review["views"]:
        label = f"{view['tool']} / {view['target']}"
        unknown = sorted(set(view["base"]["unknown"] + view["head"]["unknown"]))
        yield (f"{label} | active files {len(view['base']['active'])} -> {len(view['head']['active'])}"
               f" | retained {view['retained']} | ambiguous baseline {view['ambiguous']}")
        for file in unknown:
            yield f"  unknown scope  {file}"
        groups = {}
        for change in view["changes"]:
            label = change["kind"]
            if "reason" in change:
                label += f" ({change['reason']})"
            key = (label, change["base"]["file"], (change["head"] or {}).get("file"))
            groups.setdefault(key, []).append(change)
        for (kind, _, file), group in groups.items():
            if len(group) > 3 and not any(c["also_in"] for c in group):
                destination = f" -> {file}" if file else ""
                yield f"  {kind}  {len(group)} directives starting at {location(group[0]['base'])}{destination} (details in JSON)"
                if "skill" in group[0]:
                    pointer = group[0]["skill"]["reference"]
                    if pointer:
                        yield f"    referenced at {location(pointer)}"
                    existing = sum(c["skill"]["matched_in_base"] for c in group)
                    if existing:
                        yield f"    {existing} also present in baseline skills"
                continue
            for change in group:
                destination = f" -> {location(change['head'])}" if change["head"] else ""
                yield f"  {kind}  {location(change['base'])}{destination}"
                if "skill" in change:
                    pointer = change["skill"]["reference"]
                    if pointer:
                        yield f"    referenced at {location(pointer)}"
                    if change["skill"]["matched_in_base"]:
                        yield "    also present in a baseline skill"
                for other in change["also_in"]:
                    yield f"    also in {other['tool']}  {location(other)}"


def markdown_report(report: RegressionReport, *, explain: bool = False) -> str:
    sign = "+" if report.delta > 0 else ""
    status = "✅ No regression" if report.delta >= 0 and not report.new_errors else "⚠️ Regression detected"
    if report.directive_review is not None and report.delta >= 0 and not report.new_errors:
        status = "No score drop or new errors"
    lines = [
        "## AgentConfigScore regression",
        "",
        f"**{status}**",
        "",
        "| Base | Head | Delta | New findings | Resolved |",
        "| ---: | ---: | ---: | ---: | ---: |",
        f"| {report.base.score}/100 ({report.base.grade}) | {report.head.score}/100 ({report.head.grade}) | {sign}{report.delta} | {len(report.new_findings)} | {len(report.resolved_findings)} |",
    ]

    if report.directive_review is not None:
        body = "\n".join(review_lines(report.directive_review))
        fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", body)), default=0))
        lines.extend(["", "### Target directives (advisory)", "", fence, body, fence])

    if report.new_findings:
        lines.extend(["", "### New findings", ""])
        for finding in report.new_findings:
            location = finding.location
            lines.append(f"- **{finding.severity.upper()}** `{finding.code}` — {finding.message} (`{location}`)")
            if explain:
                lines.append(f"  - Next step: {rule_guidance(finding.code)}")
        if explain:
            lines.extend(["", "Next steps are review guidance, not automatic fixes or a safety guarantee."])

    if report.resolved_findings:
        lines.extend(["", "### Resolved findings", ""])
        for finding in report.resolved_findings:
            location = finding.location
            lines.append(f"- ~~`{finding.code}` — {finding.message} (`{location}`)~~")

    suppressed = report.head.suppressed_findings
    if suppressed:
        lines.extend(["", "### Suppressed findings", ""])
        for item in suppressed:
            finding = item.finding
            location = finding.location
            suppression = item.suppression
            scope = f"; paths: {', '.join(suppression.paths)}" if suppression.paths else ""
            lines.append(
                f"- `{finding.code}` — {finding.message} (`{location}`) — "
                f"reason: {suppression.reason}; expires: {suppression.expires.isoformat()}{scope}"
            )

    lines.extend(["", "_Generated by AgentConfigScore. Only regressions matter._", ""])
    return "\n".join(lines)
