from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .config import ConfigError, Policy, load_policy
from .feedback import feedback_markdown
from .gitdiff import GitError, baseline_worktree, detect_base_ref, repository_root
from .history import HistoryError, load_history, summarize_history
from .guardrails import GuardrailError, TEMPLATES, review_guardrails
from .initializer import InitError, WORKFLOW_ACTION_REF, initialize_repository
from .regression import compare, markdown_report, review_lines
from .rules import RULES, get_rule, rule_guidance
from .sarif import sarif_report
from .scanner import (analyze, analyze_cursor_scope, compare_cursor_scope, compare_cursor_coverage,
                      normalize_coverage_roots, cursor_coverage_markdown, badge_svg, html_report)
from .scopes import ScopeInputError, normalize_targets

RESET = "\033[0m"
BOLD = "\033[1m"
COLORS = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[36m"}
GRADE_COLORS = {"A": "\033[32m", "B": "\033[32m", "C": "\033[33m", "D": "\033[33m", "F": "\033[31m"}

TOP_LEVEL_HELP = """usage:
  agent-config-score [PATH] [scan options]
  agent-config-score init [PATH] [options]
  agent-config-score rules [RULE_ID] [options]
  agent-config-score history [PATH] [options]
  agent-config-score feedback [PATH] [options]
  agent-config-score guardrails [PATH] [options]
  agent-config-score scope [PATH] --target FILE [options]
  agent-config-score scope compare BASE HEAD --target FILE [options]
  agent-config-score scope diff [BASE_REF] --target FILE [options]
  agent-config-score scope coverage BASE HEAD [--under DIRECTORY] [options]
  agent-config-score scope coverage --base-ref REF [--path PATH] [options]
  agent-config-score diff BASE_REF [options]
  agent-config-score compare BASE HEAD [options]

Score and regression-check AI coding-agent instruction files.

commands:
  init       Add a repository policy and GitHub Actions workflow safely.
  rules      List or explain the stable AgentConfigScore rule catalog.
  history    Show locally recorded score snapshots and overall trend.
  feedback   Generate a privacy-minimized real-world case report locally.
  guardrails Review local deletion safeguards and preview a confirmed append.
  scope      Analyze Cursor rule activation for declared file context (unscored).
  diff       Compare a Git ref with the current working tree.
  compare    Compare two already checked-out repository trees.

common examples:
  agent-config-score init
  agent-config-score rules
  agent-config-score rules curl-pipe-shell
  agent-config-score .
  agent-config-score history
  agent-config-score feedback . --output agent-config-score-case.md
  agent-config-score diff origin/main
  agent-config-score compare ../repo-base .

Run `agent-config-score <command> --help` for command-specific options.
Use `agent-config-score --version` to print the version.
"""


def _supports_color() -> bool:
    return sys.stdout.isatty()


def _c(text: str, color: str) -> str:
    return f"{color}{text}{RESET}" if _supports_color() else text


def _print_suppressed(report) -> None:
    if not report.suppressed_findings:
        return
    print(f"\nSuppressed findings: {len(report.suppressed_findings)}")
    for item in report.suppressed_findings:
        finding = item.finding
        suppression = item.suppression
        location = finding.location
        print(f"~ SUPPRESSED {finding.code:20} {finding.message}")
        print(f"             {location}")
        print(f"             reason: {suppression.reason}")
        print(f"             expires: {suppression.expires.isoformat()}")
        if suppression.paths:
            print(f"             paths: {', '.join(suppression.paths)}")


def print_report(report, *, explain: bool = False) -> None:
    grade = _c(report.grade, GRADE_COLORS[report.grade])
    print(f"\n{BOLD if _supports_color() else ''}AgentConfigScore{RESET if _supports_color() else ''}  {grade}  {report.score}/100")
    print(
        f"Files: {len(report.files)}   Estimated tokens: {report.estimated_tokens:,}   "
        f"Duplication: {report.duplicate_ratio:.0%}   Suppressed: {len(report.suppressed_findings)}\n"
    )
    print("Scope: deterministic rule matches only; this score is not semantic quality certification.\n")
    if not report.findings:
        print(_c("OK No active findings", "\033[32m"))
    else:
        for f in report.findings:
            icon = {"error": "X", "warning": "!", "info": "i"}.get(f.severity, "-")
            loc = f.location
            prefix = _c(f"{icon} {f.severity.upper():7}", COLORS.get(f.severity, ""))
            print(f"{prefix} {f.code:20} {f.message}")
            print(f"           {loc}")
            if explain:
                print(f"           Next step: {rule_guidance(f.code)}")
        if explain:
            print("\nNext steps are review guidance, not automatic fixes or a safety guarantee.")
    _print_suppressed(report)


def print_regression(report, *, explain: bool = False) -> None:
    sign = "+" if report.delta > 0 else ""
    print(
        f"\n{BOLD if _supports_color() else ''}AgentConfigScore regression{RESET if _supports_color() else ''}  "
        f"{report.base.grade} {report.base.score} -> {report.head.grade} {report.head.score} ({sign}{report.delta})"
    )
    print(
        f"New findings: {len(report.new_findings)}   Resolved: {len(report.resolved_findings)}   "
        f"Suppressed: {len(report.head.suppressed_findings)}\n"
    )
    print("Scope: deterministic rule matches only; this comparison is not semantic quality certification.\n")
    for finding in report.new_findings:
        location = finding.location
        prefix = _c(f"+ {finding.severity.upper():7}", COLORS.get(finding.severity, ""))
        print(f"{prefix} {finding.code:20} {finding.message}")
        print(f"           {location}")
        if explain:
            print(f"           Next step: {rule_guidance(finding.code)}")
    for finding in report.resolved_findings:
        location = finding.location
        print(f"- RESOLVED {finding.code:20} {finding.message}")
        print(f"           {location}")
    if report.directive_review is not None:
        print("Target directives (advisory)")
        for line in review_lines(report.directive_review):
            print(line)
    elif not report.new_findings and not report.resolved_findings:
        print("OK No active agent-config changes detected")
    if explain and report.new_findings:
        print("\nNext steps are review guidance, not automatic fixes or a safety guarantee.")
    _print_suppressed(report.head)


def build_scan_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agent-config-score", description="Score and audit coding-agent instruction files.")
    p.add_argument("path", nargs="?", default=".", help="Repository path (default: current directory)")
    p.add_argument("--json", action="store_true", help="Print JSON instead of text")
    p.add_argument("--explain", action="store_true", help="Include rule-specific next steps in text output; JSON is unchanged")
    p.add_argument("--html", metavar="FILE", help="Write a self-contained HTML report")
    p.add_argument("--badge", metavar="FILE", help="Write an SVG score badge")
    p.add_argument("--sarif", metavar="FILE", help="Write a SARIF 2.1.0 report for GitHub code scanning")
    p.add_argument("--fail-under", type=int, default=None, metavar="N", help="Override the repository policy score floor")
    return p


def build_init_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-config-score init",
        description="Initialize AgentConfigScore policy and CI files without overwriting existing files by default.",
    )
    p.add_argument("path", nargs="?", default=".", help="Repository directory (default: current directory)")
    workflow = p.add_mutually_exclusive_group()
    workflow.add_argument("--no-workflow", action="store_true", help="Create only .agentconfigscore.json")
    workflow.add_argument("--pr-comment", action="store_true", help="Opt into a generated same-repository PR comment workflow with pull-requests: write; forks use the job summary only")
    p.add_argument("--workflow-only", action="store_true", help="Generate only the workflow; do not read, create or overwrite .agentconfigscore.json")
    p.add_argument("--coverage-under", action="append", metavar="DIRECTORY", help="Opt into strict per-file Cursor coverage in CI; repeat for multiple directory prefixes")
    p.add_argument("--force", action="store_true", help="Overwrite conflicting generated files")
    p.add_argument("--dry-run", action="store_true", help="Show the initialization plan without writing files")
    return p


def build_rules_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-config-score rules",
        description="List all stable rule IDs or explain one rule in detail.",
    )
    p.add_argument("rule_id", nargs="?", help="Optional rule ID, for example: curl-pipe-shell")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    return p


def build_history_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-config-score history",
        description="Show locally recorded AgentConfigScore snapshots and their overall trend.",
    )
    p.add_argument("path", nargs="?", default=".", help="Repository path (default: current directory)")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    p.add_argument("--limit", type=int, default=20, metavar="N", help="Show at most the newest N snapshots (default: 20)")
    return p


def build_feedback_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-config-score feedback",
        description="Generate a privacy-minimized real-world case report without uploading anything.",
    )
    p.add_argument("path", nargs="?", default=".", help="Repository path (default: current directory)")
    p.add_argument("--output", metavar="FILE", help="Write Markdown to FILE instead of standard output")
    return p


def _add_regression_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--target", action="append", metavar="FILE",
                   help="Review effective directives per repository-relative file and tool (repeatable, advisory)")
    p.add_argument("--json", action="store_true", help="Print JSON instead of text")
    p.add_argument("--explain", action="store_true", help="Include rule-specific next steps for new findings in text/Markdown; JSON is unchanged")
    p.add_argument("--markdown", metavar="FILE", help="Write a Markdown regression summary")
    p.add_argument("--max-drop", type=int, default=None, metavar="N", help="Override the repository policy score-drop budget")
    p.add_argument(
        "--fail-on-new-errors",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Override whether newly introduced error findings fail the check",
    )


def build_compare_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-config-score compare",
        description="Compare two repository trees and fail only when agent configuration regresses.",
    )
    p.add_argument("base", help="Baseline repository directory")
    p.add_argument("head", help="Candidate repository directory")
    _add_regression_options(p)
    return p


def build_diff_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-config-score diff",
        description="Compare a Git ref with the current working tree without manually creating a baseline checkout.",
    )
    p.add_argument("base_ref", help="Baseline Git branch, tag, or commit (for example: origin/main)")
    p.add_argument("--path", default=".", metavar="DIR", help="Path inside the Git repository (default: current directory)")
    _add_regression_options(p)
    return p


def _existing_dir(value: str) -> Path | None:
    path = Path(value)
    return path if path.exists() and path.is_dir() else None


def _resolve_regression_policy(args, policy: Policy) -> None:
    args.max_drop = policy.max_drop if args.max_drop is None else args.max_drop
    args.fail_on_new_errors = policy.fail_on_new_errors if args.fail_on_new_errors is None else args.fail_on_new_errors
    if args.max_drop < 0:
        raise ConfigError("--max-drop must be >= 0")


def _finish_regression(report, args) -> int:
    if args.markdown:
        out = Path(args.markdown)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown_report(report, explain=args.explain), encoding="utf-8")

    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print_regression(report, explain=args.explain)
        if args.markdown:
            print(f"\nMarkdown report: {Path(args.markdown).resolve()}")

    if report.delta < -args.max_drop:
        return 1
    if args.fail_on_new_errors and report.new_errors:
        return 1
    return 0


def _main_init(argv: list[str]) -> int:
    args = build_init_parser().parse_args(argv)
    try:
        changes = initialize_repository(
            Path(args.path),
            include_config=not args.workflow_only,
            include_workflow=not args.no_workflow,
            pr_comment=args.pr_comment,
            coverage_under=args.coverage_under,
            force=args.force,
            dry_run=args.dry_run,
        )
    except InitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.pr_comment:
        print("PR comment workflow selected: pull-requests: write is included; fork PR comments are skipped. Review before committing.")
    if args.coverage_under is not None:
        print("Cursor coverage selected: caller-owned prefixes, strict loss/unknown review, job summary and retained reports. Requires an Action revision with coverage support.")
    if args.workflow_only:
        print("Policy file is out of scope: not read, created or modified.")
    if not args.no_workflow:
        print(f"Workflow uses {WORKFLOW_ACTION_REF}; it may differ from the installed CLI revision. Review/pin the Action revision before committing.")
    for change in changes:
        if change.action == "unchanged":
            label = "unchanged"
        elif args.dry_run:
            label = f"would {change.action}"
        else:
            label = f"{change.action}d" if change.action == "create" else "overwritten"
        print(f"{label:12} {change.path.as_posix()}")

    if args.dry_run:
        print("Dry run: no files written.")
    elif args.workflow_only:
        print("\nWorkflow setup complete. Review and commit the generated workflow; run doctor to validate the repository separately.")
    else:
        print("\nAgentConfigScore initialized. Review and commit the generated files.")
    return 0


def _main_rules(argv: list[str]) -> int:
    args = build_rules_parser().parse_args(argv)
    if args.rule_id:
        rule = get_rule(args.rule_id)
        if rule is None:
            print(f"error: unknown rule ID: {args.rule_id}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(rule.to_dict(), indent=2, ensure_ascii=False))
        else:
            print(rule.code)
            print(f"Severity: {rule.severity}")
            print(f"Category: {rule.category}")
            print(f"Penalty:  {rule.penalty}")
            print(f"Summary:  {rule.summary}")
            print(f"\n{rule.description}")
            print(f"\nNext step: {rule_guidance(rule.code)}")
        return 0

    if args.json:
        print(json.dumps([rule.to_dict() for rule in RULES], indent=2, ensure_ascii=False))
        return 0

    print(f"{'RULE ID':22} {'SEVERITY':8} {'CATEGORY':8} {'PENALTY':7} SUMMARY")
    for rule in RULES:
        print(f"{rule.code:22} {rule.severity:8} {rule.category:8} {rule.penalty:7} {rule.summary}")
    print(f"\n{len(RULES)} rules. Run `agent-config-score rules RULE_ID` for details.")
    return 0


def _format_timestamp(value: object) -> str:
    if not isinstance(value, str) or not value:
        return "-"
    return value[:19].replace("T", " ")


def _main_history(argv: list[str]) -> int:
    args = build_history_parser().parse_args(argv)
    root = Path(args.path)
    if not root.exists() or not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    if args.limit < 1:
        print("error: --limit must be >= 1", file=sys.stderr)
        return 2

    try:
        history = load_history(root)
    except HistoryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    visible = history[-args.limit:]
    summary = summarize_history(history)

    if args.json:
        print(json.dumps({"summary": summary, "history": visible}, indent=2, ensure_ascii=False))
        return 0

    print("\nAgentConfigScore history")
    if not visible:
        print("No local score history found.")
        print("Expected: .agentconfigscore/history/index.json")
        return 0

    print(f"\n{'DATE':19}  {'SCORE':>5}  {'GRADE':>5}  {'CHANGE':>7}  COMMIT")
    previous_score: int | float | None = None
    for item in visible:
        score = item.get("score")
        score_text = str(score) if isinstance(score, (int, float)) else "-"
        grade = str(item.get("grade", "-"))
        change = "-"
        if isinstance(score, (int, float)) and previous_score is not None:
            delta = score - previous_score
            change = f"{delta:+g}"
        if isinstance(score, (int, float)):
            previous_score = score
        commit = item.get("commit")
        commit_text = str(commit)[:12] if commit else "-"
        print(f"{_format_timestamp(item.get('timestamp')):19}  {score_text:>5}  {grade:>5}  {change:>7}  {commit_text}")

    delta = summary["delta"]
    if delta is None:
        trend_text = "unknown"
    else:
        arrow = {"up": "↑", "down": "↓", "flat": "→"}[summary["trend"]]
        trend_text = f"{arrow} {delta:+g} overall"
    print(f"\nTrend: {trend_text} across {summary['scored_count']} scored snapshots")
    return 0


def _main_feedback(argv: list[str]) -> int:
    args = build_feedback_parser().parse_args(argv)
    root = Path(args.path)
    if not root.exists() or not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    try:
        policy = load_policy(root)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    report = analyze(root, suppressions=policy.suppressions)
    markdown = feedback_markdown(report)
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
        print(f"Feedback report: {out.resolve()}")
        print("Nothing was uploaded. Review the report before sharing it.")
    else:
        print(markdown, end="")
    return 0


def _main_guardrails(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="agent-config-score guardrails",
        description="Unscored, selected-file deletion-constraint review. Default: preview only; no safety certification.",
    )
    parser.add_argument("path", nargs="?", default=".", help="Repository directory")
    parser.add_argument("--file", default="AGENTS.md", help="Existing supported instruction file, relative to repository root")
    parser.add_argument("--template-language", choices=tuple(TEMPLATES), default="en", help="Language of the proposed addition only, not CLI localization")
    parser.add_argument("--json", action="store_true", help="Print JSON without raw source text")
    parser.add_argument("--apply", metavar="TOKEN", help="Append only after reviewing the proposal and supplying its exact confirmation token")
    args = parser.parse_args(argv)
    try:
        report = review_guardrails(Path(args.path), file=args.file, template_language=args.template_language, apply=args.apply)
    except GuardrailError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(f"Guardrail review: {report.file} — {report.status}")
        print("Advisory only. No score change. Selected file only; not a safety or scope certification.")
        for item in report.evidence:
            print(f"Recognized {item['kind']} at line {item['line']} (bounded grammar only).")
        for item in report.review_signals:
            print(f"Review signal: {item['kind']} at line {item['line']} (bounded grammar; resolve policy manually).")
        if report.proposed_append:
            print("Review the full file, inherited policies and tool settings for conflicts before accepting this addition.")
            print("\nProposed append:\n" + report.proposed_append)
        if report.applied:
            print("The reviewed block was appended. Inspect the diff; this is not a security guarantee.")
        elif report.confirmation_token:
            print("No files changed. After review, rerun the same command with --apply " + report.confirmation_token)
        elif report.manual_review_reasons:
            print("No files changed. Resolve manually; automatic append unavailable: " + ", ".join(report.manual_review_reasons))
        else:
            print("No files changed. Recognizing a constraint does not prove it is complete or enforced.")
    return 0


def _main_scope(argv: list[str]) -> int:
    if argv and argv[0] == "coverage":
        return _main_scope_coverage(argv[1:])
    if argv and argv[0] in {"compare", "diff"}:
        return _main_scope_comparison(argv[0], argv[1:])
    parser = argparse.ArgumentParser(prog="agent-config-score scope", description=(
        "Unscored Cursor activation prediction. Use scope compare/diff for declared contexts, or scope coverage for inventoried single-file contexts."))
    parser.add_argument("path", nargs="?", default=".", help="Repository directory")
    parser.add_argument("--target", action="append", required=True, metavar="FILE",
                        help="Repository-relative file assumed in context; repeat for multi-file context; existence is not checked")
    parser.add_argument("--json", action="store_true", help="Print structured activation and source-line evidence")
    args = parser.parse_args(argv)
    try:
        report = analyze_cursor_scope(Path(args.path), args.target)
    except ScopeInputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Cursor file-context analysis ({report['profile']}; unscored)")
        print("Predicted automatic attachment only; manual/model selection and runtime settings are not observed.")
        print("Targets (existence not checked): " + ", ".join(report["targets"]))
        for rule in report["rules"]:
            print(f"{rule['activation']:8} {rule['file']} — {rule['mode']}: {rule['reason']}")
        for signal in report["opposing_directives"]:
            sources = " / ".join(f"{item['file']}:{item['line']} ({item['polarity']})" for item in signal["sources"])
            print(f"Review signal [{signal['activation']}]: opposing directives at {sources}")
        summary = report["summary"]
        print(f"Rules: {summary['active']} active, {summary['inactive']} not triggered, {summary['unknown']} unknown. "
              f"Signals: {summary['active_signals']} active, {summary['uncertain_signals']} uncertain.")
        print(f"Rule bodies not interpreted: {summary['uninterpreted_bodies']}.")
        print("No safety verdict. Different target globs can co-activate in a multi-file task; no signal is not a clean bill of health.")
    return 0


def _main_scope_comparison(command: str, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"agent-config-score scope {command}", description=(
        "Compare predicted Cursor attachment and exact recognized directives for the same declared file context."))
    if command == "compare":
        parser.add_argument("base", help="Baseline repository directory")
        parser.add_argument("head", help="Candidate repository directory")
    else:
        parser.add_argument("base_ref", nargs="?", help="Local baseline ref; autodetected when omitted (no fetch)")
        parser.add_argument("--path", default=".", help="Git repository directory; the candidate is its working tree")
    parser.add_argument("--target", action="append", required=True, metavar="FILE",
                        help="Logical repository-relative file in both contexts; repeat for multi-file context")
    parser.add_argument("--json", action="store_true", help="Print structured before/after evidence")
    parser.add_argument("--fail-on-lost-directives", action="store_true",
                        help="Exit 1 when a baseline-active exact directive becomes inactive or unrecognized")
    parser.add_argument("--fail-on-unknown", action="store_true",
                        help="Exit 1 when either tree has unknown rule activation or a non-inactive uninterpreted body")
    args = parser.parse_args(argv)
    try:
        # Reject bad logical paths before Git metadata changes or source reads.
        normalize_targets(args.target)
        if command == "compare":
            report = compare_cursor_scope(Path(args.base), Path(args.head), args.target)
        else:
            repo = repository_root(Path(args.path))
            ref = args.base_ref if args.base_ref is not None else detect_base_ref(repo)
            with baseline_worktree(repo, ref) as (base, sha):
                report = compare_cursor_scope(base, repo, args.target)
            report["comparison_inputs"] = {"base": "git_ref", "base_ref": ref, "base_commit": sha,
                                           "head": "working_tree"}
    except (ScopeInputError, GitError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    summary = report["summary"]
    reasons = []
    if args.fail_on_lost_directives and summary["recognized_active_losses"]:
        reasons.append("recognized_active_directives_lost")
    if args.fail_on_unknown and summary["has_unknown"]:
        reasons.append("unknown_scope_or_body")
    report["review_gate"] = {"fail_on_lost_directives": args.fail_on_lost_directives,
                             "fail_on_unknown": args.fail_on_unknown, "failed": bool(reasons), "reasons": reasons}
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Cursor scope comparison ({report['comparison_profile']}; unscored)")
        print("Same declared targets: " + ", ".join(report["targets"]))
        for change in report["rule_changes"]:
            print(f"{change['change']:8} {change['file']}: {change['transition']}")
            for side in ("base", "head"):
                row = change[side]
                if row:
                    evidence = ", ".join(f"{key}:{line}" for key, line in row["metadata_lines"].items())
                    print(f"  {side}: {row['reason']}; metadata lines [{evidence}]; matched {', '.join(row['matched_targets']) or '(none)'}")
        for change in report["directive_changes"]:
            locations = []
            for side in ("base", "head"):
                origins = ", ".join(f"{s['file']}:{s['line']}" for s in change[side]["sources"]) or "(no recognized source)"
                locations.append(f"{side} {origins}")
            print(f"Directive {change['polarity']} {change['directive_sha256'][:12]}: {change['transition']}; " + "; ".join(locations))
        print(f"Recognized active directives: {summary['baseline_active_directives']} baseline, "
              f"{summary['retained_active_directives']} retained, {summary['recognized_active_losses']} lost. "
              f"Unknown rules: {summary['unknown_rules']}; uninterpreted non-inactive bodies: {summary['uninterpreted_noninactive_bodies']}.")
        if not summary["baseline_active_directives"]:
            print("Baseline contains no recognized active directives to preserve.")
        print("Review gate: " + ("FAILED (" + ", ".join(reasons) + ")" if reasons else "not triggered"))
        print("Exact recognition and predicted attachment only; no semantic-equivalence, agent-behavior or safety verdict.")
    return 1 if reasons else 0


def _main_scope_coverage(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="agent-config-score scope coverage", description=(
        "Compare each regular file as an independent Cursor context. Predicted attachment, not observed agent behavior."))
    parser.add_argument("base", nargs="?", help="Baseline repository tree")
    parser.add_argument("head", nargs="?", help="Candidate repository tree")
    parser.add_argument("--base-ref", help="Compare this local Git ref with the working tree instead of supplying trees")
    parser.add_argument("--path", default=None, help="Git repository directory for --base-ref (default current directory)")
    parser.add_argument("--under", action="append", metavar="DIRECTORY",
                        help="Repository-relative directory prefix to inventory; repeat as needed (default filtered whole tree)")
    parser.add_argument("--fail-on-lost-directives", action="store_true", help="Exit 1 on a recognized active loss in any file context")
    parser.add_argument("--fail-on-unknown", action="store_true", help="Exit 1 on uncertain activation/body in any file context")
    parser.add_argument("--json", action="store_true", help="Print file inventory, source manifests and per-file evidence")
    parser.add_argument("--markdown", metavar="FILE", help="Write a path/line-only Markdown coverage review")
    args = parser.parse_args(argv)
    if args.base_ref is not None:
        if args.base is not None or args.head is not None:
            parser.error("--base-ref cannot be combined with supplied trees")
    elif args.base is None or args.head is None or args.path is not None:
        parser.error("supply BASE HEAD, or use --base-ref REF with optional --path")
    try:
        normalize_coverage_roots(args.under)  # Validate before Git mutations or source reads.
        if args.base_ref is None:
            report = compare_cursor_coverage(Path(args.base), Path(args.head), under=args.under)
        else:
            repo = repository_root(Path(args.path or "."))
            with baseline_worktree(repo, args.base_ref) as (base, sha):
                report = compare_cursor_coverage(base, repo, under=args.under)
            report["comparison_inputs"] = {"base": "git_ref", "base_ref": args.base_ref,
                                           "base_commit": sha, "head": "working_tree"}
    except (ScopeInputError, GitError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    summary = report["summary"]
    reasons = []
    if args.fail_on_lost_directives and summary["recognized_active_losses"]:
        reasons.append("recognized_active_directives_lost")
    if args.fail_on_unknown and summary["has_unknown"]:
        reasons.append("unknown_scope_or_body")
    report["review_gate"] = {"fail_on_lost_directives": args.fail_on_lost_directives,
                             "fail_on_unknown": args.fail_on_unknown, "failed": bool(reasons), "reasons": reasons}
    if args.markdown:
        out = Path(args.markdown)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(cursor_coverage_markdown(report), encoding="utf-8")
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Cursor single-file coverage ({report['coverage_profile']}; unscored)")
        print("Directory prefixes: " + ", ".join(report["under"]))
        print(f"Inventoried {summary['files']} paths, each checked independently. "
              f"Baseline recognized directives cover {summary['baseline_covered_files']} file contexts.")
        for row in report["contexts"]:
            if row["recognized_active_losses"] or row["has_unknown"]:
                print(f"Review {row['target']}: {row['recognized_active_losses']} recognized losses, unknown={row['has_unknown']}")
                for lost in row["lost_directives"]:
                    origins = ", ".join(f"{source['file']}:{source['line']}" for source in lost["base"]["sources"])
                    print(f"  {lost['polarity']} {lost['directive_sha256'][:12]} from {origins}: {lost['transition']}")
        print(f"File contexts with losses: {summary['files_with_losses']}; unknown: {summary['files_with_unknown']}; "
              f"without recognized baseline directives: {summary['files_without_recognized_baseline']}.")
        print("Review gate: " + ("FAILED (" + ", ".join(reasons) + ")" if reasons else "not triggered"))
        print("Filtered regular-file inventory only; aliases/dependency trees are excluded. No observed Cursor run or safety verdict.")
    return 1 if reasons else 0


def _main_compare(argv: list[str]) -> int:
    args = build_compare_parser().parse_args(argv)
    base = _existing_dir(args.base)
    head = _existing_dir(args.head)
    if base is None:
        print(f"error: not a directory: {args.base}", file=sys.stderr)
        return 2
    if head is None:
        print(f"error: not a directory: {args.head}", file=sys.stderr)
        return 2

    try:
        policy = load_policy(base)
        load_policy(head)
        _resolve_regression_policy(args, policy)
        report = compare(base, head, suppressions=policy.suppressions, targets=args.target)
    except (ConfigError, ScopeInputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return _finish_regression(report, args)


def _main_diff(argv: list[str]) -> int:
    args = build_diff_parser().parse_args(argv)

    try:
        repo = repository_root(Path(args.path))
        with baseline_worktree(repo, args.base_ref) as (base, sha):
            policy = load_policy(base)
            load_policy(repo)
            _resolve_regression_policy(args, policy)
            report = compare(base, repo, suppressions=policy.suppressions, targets=args.target)
        report.base.root = f"git:{args.base_ref}@{sha[:12]}"
        report.head.root = str(repo)
    except (GitError, ConfigError, ScopeInputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return _finish_regression(report, args)


def _main_scan(argv: list[str]) -> int:
    args = build_scan_parser().parse_args(argv)
    root = Path(args.path)
    if not root.exists() or not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    try:
        policy = load_policy(root)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    fail_under = policy.fail_under if args.fail_under is None else args.fail_under
    if fail_under is not None and not 0 <= fail_under <= 100:
        print("error: --fail-under must be between 0 and 100", file=sys.stderr)
        return 2

    report = analyze(root, suppressions=policy.suppressions)

    if args.html:
        out = Path(args.html)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html_report(report), encoding="utf-8")
    if args.badge:
        out = Path(args.badge)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(badge_svg(report), encoding="utf-8")
    if args.sarif:
        out = Path(args.sarif)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(sarif_report(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print_report(report, explain=args.explain)
        if args.html:
            print(f"\nHTML report: {Path(args.html).resolve()}")
        if args.badge:
            print(f"Badge: {Path(args.badge).resolve()}")
        if args.sarif:
            print(f"SARIF report: {Path(args.sarif).resolve()}")

    if fail_under is not None and report.score < fail_under:
        return 1
    return 0


def _run(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--version"] or args == ["-V"]:
        print(f"AgentConfigScore {__version__}")
        return 0
    if args == ["--help"] or args == ["-h"]:
        print(TOP_LEVEL_HELP, end="")
        return 0
    if args and args[0] == "init":
        return _main_init(args[1:])
    if args and args[0] == "rules":
        return _main_rules(args[1:])
    if args and args[0] == "history":
        return _main_history(args[1:])
    if args and args[0] == "feedback":
        return _main_feedback(args[1:])
    if args and args[0] == "guardrails":
        return _main_guardrails(args[1:])
    if args and args[0] == "scope":
        return _main_scope(args[1:])
    if args and args[0] == "compare":
        return _main_compare(args[1:])
    if args and args[0] == "diff":
        return _main_diff(args[1:])
    return _main_scan(args)


def main(argv: list[str] | None = None) -> int:
    # Expected filesystem/encoding failures are operational errors, not lint
    # successes. Keep stdout free of a success report when artifact writes fail.
    # Do not catch arbitrary exceptions: programming errors must stay visible.
    try:
        return _run(argv)
    except UnicodeError:
        print("error: encoding failure; use UTF-8 files and a supported terminal", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: filesystem operation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
