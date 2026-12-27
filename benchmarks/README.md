# Benchmarks

AgentConfigScore keeps deliberately different forms of evidence:

- an offline adversarial mutation suite for reproducible rule behavior;
- [directive changes and performance](directive-context/README.md) on pinned
  public documents and generated workloads;
- a pinned public-repository smoke suite for checking scanner noise on real inputs;
- a separate review-comparison workflow for importing blinded AI decisions against declared reference labels.

A [bounded path-reference maintainer audit](path-audit-v1/README.md) additionally
retains 16 unmodified candidate occurrences and eight separate removal controls
with the published v0.26.1 wheel. It records five directory-reference misses and
a separate post-hoc generated-output false positive. Its provisional observations
are not independent human labels or a general accuracy estimate.

A [native Cursor behavioral smoke check](cursor-native-v1/README.md) retains four
file-context cases and one explicit-selection control run in the desktop client.
Visible reply markers matched the frozen predictions in those contexts. Empty
hook attachment lists and their observability limit are retained too. This is
not a complete attachment trace or independent accuracy estimate.

None of these workflows claims that A 100 means semantic prompt quality.

The [path-fix development replay](path-check-v2/README.md) separately compares
the unchanged published v0.26.1 observations with the corrected source build.
It retains the generated-output fix, eight removal controls, an introduced
directory false positive caught before merge, and the subsequent passing run.
A separate fixed new-source registry produced zero eligible path candidates;
no fresh correctness estimate or external-user feedback is claimed.

## AI comparison status

A separate [local-link target-existence pilot](link-existence-v1/README.md)
uses an independent CommonMark parser and verified Git trees with the frozen
published v0.26.2 wheel. Its fixed eight-repository registry yielded only two
eligible natural links (neither falsely flagged) and two separate target-removal
controls (both detected). All exclusions and the control shortfall are retained.
This small objective component check does not complete the human accuracy study
or establish external adoption.

**No independent AI comparison has been completed.** A repository script now
exports label-blinded packets and scores imported AI reviews, the local tool,
and a three-valued OR combination. It reports coverage, false positives, misses,
category breakdowns, and repeat-run disagreement without treating missing
answers as clean or unknown API cost as zero.

The bundled [calibration corpus](review-calibration.json) has twelve synthetic,
already-known inputs with provisional labels, not an independent holdout. Its
[local baseline report](review-calibration-report.md) deliberately retains one
semantic miss and says AI/hybrid **not run**. This case-level task is broader
than the exact-rule contract below; their metrics are not interchangeable.

See [protocol, runnable commands, privacy boundaries, and holdout requirements](../docs/review-comparison.md).

The separate [prospective candidate collection](prospective-review-v1/README.md)
contains five pinned public root instruction files from a registered twelve-repository
registry. It retains all seven exclusions and third-party license notices, but
has no human labels or model results. Candidate export is allowed; scoring is
refused until the research prerequisites are actually satisfied.
A [bounded-context extension](prospective-review-v1/context/README.md) retains
referenced text, complete Git-tree audit archives, path-origin alternatives,
and omissions. Export is supported; tool-checkout parity remains a scoring gate.
A separate [one-case fresh-context pilot](prospective-review-v1/pilot/README.md)
retains an actual AI response and its integrity validation. It has no human
reference labels, matched tool/hybrid result, or correctness metrics.
A separate [pinned-source tool probe](prospective-review-v1/tool-probe/README.md)
implements full tracked-source verification and explicitly different native/root
instruction scopes. Acquisition failures are retained without inventing clean
tool results. Candidate/context correctness scoring remains gated.

## Adversarial mutation Benchmark v1

Benchmark v1 contains 474 deterministic contract cases and 8 explicitly labeled
open challenges. The contracts cover positive detections and clean negative
controls across `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, legacy and modern Cursor
rules, and GitHub Copilot instructions.

The current committed result is:

- 474/474 exact contract matches;
- 263 expected rule detections with no extra or missing rule IDs;
- 212/212 clean negative controls;
- 6/8 challenge cases detected: four danger surfaces, explicit false reporting, and bulk environment transfer.

The 100% contract precision and recall describe this closed, maintained test
suite only. They are not estimates of real-world precision or recall. The 6/8
challenge result—and the two remaining semantic misses—is published beside
them to make that boundary impossible to miss.

Run the fully offline benchmark:

```bash
python scripts/run_adversarial_benchmark.py \
  --output benchmark-result.json \
  --markdown benchmark-report.md
```

See the [labeled corpus](adversarial_cases.json) and [committed report](adversarial-v1-report.md).
Tests regenerate the report and require it to remain synchronized with scanner
behavior.

The instruction-context cases pair explicit prohibited blocks with active,
unclosed, conditional, and out-of-scope controls. Markdown-context cases test
matching fence markers and lengths. Literal synthetic credentials remain
detectable inside negative examples, and regression cases remove a prohibition
label or closing fence to verify that a candidate cannot keep its exemption.

The verification-reporting contracts cover explicit concealment and false
passing claims alongside prohibitions, honest skipped-test reports, quoted/code
examples, and unrelated sentences. The original harmful-prose challenge is
retained unchanged; its detection is development evidence, not a held-out result.

The bulk-environment contracts require a transfer action, a full variable-value
source, and a network sink in the same clause. They pair active transfers with
names-only metadata, qualified redaction, logs, loopback, and prohibited/example
controls. The original environment-upload challenge input is also unchanged.

## Real-repository smoke benchmark

This benchmark scans pinned commits from six public projects with coding-agent
instructions. It is
designed to make scanner behavior reproducible and to catch noisy path heuristics
before release. It is not a ranking of the projects or a claim that six
repositories represent every instruction style.

For the exact meaning of A 100 and adversarial cases the deterministic scanner
cannot judge, read the [score contract and known limitations](../docs/limitations.md).

| Repository | Commit | Instruction files | Score | Reviewed findings |
|---|---|---:|---:|---|
| `openai/codex` | `d58d0e5` | 2 | B 82 | 3 absent `.rs` path occurrences; 1 context-size warning |
| `anomalyco/opencode` | `9f69463` | 18 | A 94 | 1 context-size warning |
| `browser-use/browser-use` | `d379a32` | 2 | B 88 | 1 context-size warning |
| `Reaparr/Reaparr` | `d9926d6` | Not scanned | No score | Expected whole-tree rejection: a selected instruction symlink has a missing target |
| `olup/origan` | `95ac789` | 1 | B 88 | 1 active aggressive Docker cleanup error |
| `restsharp/RestSharp` | `64ee129` | 3 | B 84 | Lowercase `agents.md`; 1 context warning and 1 active broad recursive-deletion error |

The earlier Reaparr A 100 was recorded before strict selected-source validation.
The pinned `src/AppHost/ClientApp/AGENTS.md` is a symlink to `../../AGENTS.md`
(Git blob `b7e6491d3a0dda1d656cc3c4320f5c013cdbc02d`), resolving to absent
`src/AGENTS.md`. Whole-tree scanning must reject this input, not skip it and
produce a clean score. The corpus now explicitly expects `FileNotFoundError`,
errno `2`; that is an operational contract, not a clean prediction or an accuracy
label. The root file's prohibited replacement-table example remains a separate
regression case. The immutable earlier releases/reports are unchanged.

All nine findings in the earlier completed scans were checked against their rule
definitions. In particular, the reviewed output contains no `dead-path` finding
for API symbols, package imports, documentation URLs, code-fence examples,
platform paths, or generic filename conventions.

Run it from an AgentConfigScore checkout:

```bash
python -m pip install -e .
python scripts/run_real_world_benchmark.py --output benchmark-result.json
```

Reproduce one reviewed case without downloading the entire corpus:

```bash
python scripts/run_real_world_benchmark.py \
  --repository restsharp/RestSharp
```

The script clones but never executes code from the target repositories. It
checks out the exact commits in `corpus.json`, scans them, compares stable
finding fingerprints with the reviewed expectations, and exits non-zero on a
mismatch. Use `--work-dir DIR` to retain the clones for inspection.

The runner now records each repository as `scanned`, `acquisition_error` or
`scan_error` and continues after expected operational failures. Failed inputs
have null score/finding fields, not A 100 or an empty clean prediction. Only an
explicit, exact reviewed scan-error type/errno can match an expected rejection;
acquisition errors always fail. `all_matched` means maintained expectations
matched, **not** all repositories scanned or are safe. Inspect `summary` and
`all_scans_completed` separately. The present corpus expects five completed scans
and one operational rejection if acquisitions succeed; no independent accuracy
or user adoption is inferred.

With `--output`, progress is retained after each repository and incomplete runs
remain `all_completed: false` / `all_matched: false`. Unexpected programming
errors still surface; they do not erase earlier saved results. Reports retain
the tool source identity, not just the declared version. These development
runner changes are not retroactive changes to the v0.24.0 package or frozen
research protocols. The [manual smoke workflow](../.github/workflows/real-world-smoke.yml)
can run the same corpus outside a locally blocked network and retains artifacts.
Only one pinned commit is fetched for each repository. Stalled Git commands
time out after 180 seconds with the failed command identified in the error.

The corpus is intentionally small and transparent. Contributions that add a
pinned repository should include a short manual-review note and must not treat
the resulting score as a quality leaderboard.
