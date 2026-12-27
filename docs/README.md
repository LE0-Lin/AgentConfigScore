# Documentation

[Design and shipped product boundary](architecture.md)

[English](user-guide.md) | [简体中文](simplified/user-guide.md) | [繁體中文](traditional/user-guide.md)

Start with the [user guide](user-guide.md): install, initialize, check a change,
read the result, and troubleshoot a failing gate.

## Using the tool

- [User guide and exit codes](user-guide.md)
- [CLI, policy, suppressions and integration reference](reference.md)
- [Maintainer setup, actionable next steps and PR results](maintainer-workflow.md) (v0.24.0+)
- [Unscored instruction-file best-practice checklist](best-practices.md)
- [Visual tour](visual-tour.md)
- [Deletion approval prototype: configuration review and a separate host gate](ai-safety-challenge.md)
- [Instruction templates](../examples/README.md)
- [Opt-in deletion safeguard review and completion](guardrail-suggestions.md) (v0.24.0+)
- [Cursor rule activation for declared file context](cursor-scope.md) (v0.25.0+, unscored)
- [Cursor attachment changes and opt-in review gate](cursor-scope-impact.md) (v0.25.0+)
- [Per-file Cursor coverage and installed replay](cursor-coverage.md) (v0.25.0+)
- [Repository doctor](doctor.md)
- [Optional PR comments](pr-comments.md)
- [Score-history workflow](score-history.md) and [local history command](score-history-cli.md)
- [Report tool identity and source fingerprints](report-identity.md) (v0.24.0+)
- [Policy and suppression schema](../schema/agentconfigscore.schema.json)

## Understanding findings

- [Score contract and limitations](limitations.md)
- [Case study: generated-output warnings and explicit directory checks](path-case-study.md) (v0.26.2+)
- [Regression input consistency and file-removal checks](regression-coverage.md)
- [Directive changes on 51 pinned documents and scan timings](../benchmarks/directive-context/README.md)
- [Runnable design lab: scores, baseline gates and caller overrides](../examples/regression-lab/README.md) (synthetic development example)
- [Path-reference grammar and limits](limitations.md#plain-prose-path-references)
- [Instruction context and prohibition scopes](instruction-context.md)
- [False success-reporting checks](verification-reporting.md)
- [Explicit destructive-action approval bypass](deletion-approval-bypass.md) (v0.27.0+)
- [Bulk environment-transfer checks](environment-upload.md)

Use `agent-config-score rules` for the installed version's actual catalog, and
`agent-config-score rules RULE_ID` for an individual rule's evidence and penalty.

## Development and evidence

- [Public maintainer feedback mapped to delivered features](feedback-to-delivery.md)
- [Self-use acceptance: working checks and high-score semantic blind spots](self-use-check.md)

- [Release acceptance and localization sequence](release-readiness.md)
- [Maintained benchmarks](../benchmarks/README.md)
- [Frozen local-link existence pilot and sampling limits](../benchmarks/link-existence-v1/README.md)
- [AI-comparison protocol and limitations](review-comparison.md)
- [Unreviewed prospective corpus](../benchmarks/prospective-review-v1/README.md)
- [Changelog](../CHANGELOG.md), [contribution guide](../CONTRIBUTING.md), and [license](../LICENSE)

Research preparations are separate from the product's installation and CI path.
They do not need to complete before you can use the deterministic regression
gate, and they do not establish its real-world accuracy.
