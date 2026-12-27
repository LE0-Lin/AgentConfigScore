# Architecture and scope

AgentConfigScore is a dependency-free Python CLI and GitHub Action for local
instruction linting and deterministic PR regression checks.

```mermaid
flowchart LR
  A[Selected repository trees] --> B[Discovery and source validation]
  B --> C[Captured instruction text]
  C --> D[Rule findings and baseline-governed score gate]
  C --> E[Optional Cursor attachment model]
  E --> F[Declared-context or per-file comparisons]
  D --> G[CLI decision and review evidence]
  F --> G
  G --> H[JSON / Markdown / CI summary / artifacts]
```

## Core design decisions

- **Baseline ownership:** `diff` and `compare` apply the baseline repository's
  policy and suppressions to both trees. A candidate PR cannot lower its own
  threshold or suppress its own new errors. Explicit CLI/Action overrides remain
  caller-owned. During scored comparisons a supported candidate file stays
  in scope unless both revisions exclude it.
- **Captured source.** A scan records the text, normalized directives with
  polarity and location, and selected command or credential matches. Comparison
  reuses that private evidence without reopening instruction files or
  parsing their directives again. See [comparison examples](regression-coverage.md).
- **Lookup costs.** Scored contradictions group witnesses by directive, file
  and polarity. Repeating the same sentence does not multiply the number of
  pairs visited. Path fallback checks only entries with the same final name.
  [Reproducible measurements](../benchmarks/directive-context/README.md)
  include both workloads.
- **Two Cursor context views:** `scope compare`/`diff` evaluates a declared
  multi-file task context; `scope coverage` evaluates each inventoried regular
  file independently so an API-only rule loss is not masked by a matching
  frontend file.
- **Explicit uncertainty:** manual/model-selected rules, unsupported metadata,
  and uninterpreted rule bodies stay `unknown` rather than being treated as
  clean.
- **Reproducible decisions:** stable rule IDs, source-line locations, typed exit
  codes (`0` pass, `1` gate failed, `2` operational failure), and tool source
  fingerprints make CI decisions auditable.

## Shipped surfaces and verification

| Surface | Shipped behavior | Verification |
|---|---|---|
| Packaging | Wheel, sdist, `agent-config-score`, `acs`, and `python -m agent_config_score` | Installed-package acceptance on Linux, Windows, and macOS |
| Setup | `init` with dry-run, conflict refusal, idempotence, `--force`, and `--workflow-only` | Disposable repo tests and input-byte preservation checks |
| Review | Scored regressions plus opt-in unscored Cursor coverage with source lines | Positive, repair, rename, unchanged, and unknown controls |
| CI | Read-only Action gate, optional PR comment recipe, summaries, and artifacts | Composite Action tests on disposable Git fixtures |
| Failure handling | Operational errors exit `2` without emitting a success report | Invalid/unreadable inputs and report-write failure tests |

## Out of scope

Runtime agent enforcement, native Cursor attachment observation, arbitrary-prose
semantics, and independent real-world accuracy benchmarks are outside the
shipped static CLI contract. See the separate
[native Cursor smoke report](../benchmarks/cursor-native-v1/README.md) and
[limitations](limitations.md) for details.
