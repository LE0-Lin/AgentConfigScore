# Changelog

## Unreleased

- Trace obligations that leave AGENTS files and appear in repository skills.
  Target reviews also flag isolated deletions of conditional list items.

- Flag new exceptions and possible changes in requirement strength when
  literal operands move during a rewrite in advisory target reviews.

- Distinguish a requirement becoming a recommendation from a change in
  its subject or condition in advisory target reviews.

- Add optional [target directive review](docs/regression-coverage.md#target-directives)
  to `compare` and `diff`. Estimate changes within the same context size band
  no longer report a resolved and a new size warning.

- Count repeated findings in scored comparisons and detect replacements of
  parsed commands in Markdown code, download pipelines and credential literals.
  A new ignore entry cannot hide a candidate file from the same comparison.
- Use Markdown context, literal operands and explicit conditions for directive
  matching. Report both sides of a contradiction and catch reversals when a
  same-directory AGENTS override takes effect or is removed.
- Keep inline punctuation out of prohibition checks, recognize inline
  `sudo`, and redact credential patterns in dynamic finding messages.
- Reduce repeated path lookups and avoid enumerating duplicate directive
  pairs in the scored scan. See the [offline replay](benchmarks/directive-context/README.md).

## v0.27.1

- Extend `examples/approval-gate/` with `scoped_gate.py` for real,
  prefix-scoped `delete_file` and `overwrite_file` operations with unified diff
  previews, before/after SHA-256 approval binding, protected guardrail/Git path
  refusals, and sanitized JSONL audit logs (#108).
- Retire the temporary post-challenge reviewer banners from the English and
  Chinese READMEs and link the Awesome AI Safety Projects listing.
- Tighten prompt-injection and danger-command prohibition context: prevent
  unrelated earlier prohibitions from hiding active directives after
  conjunctions such as `and then`, `and instead`, `, then`, `, and always`, or
  coordinated `, and` overrides.
- Avoid `prompt-injection-override` false positives on bounded whole-line
  defensive refusals, untrusted-data handling rules, and labeled examples
  (English and Simplified/Traditional Chinese) that quote an override phrase
  without exception words, double negatives, or trailing active directives.
- Support single-quoted and parenthesized CommonMark titles on inline Markdown
  links consistently with reference-link definitions, including escaped/in-code
  link examples.

## v0.27.0

- Add privacy-minimized `new-rule-counts` Action output and an optional PR
  comment breakdown with at most five rule types, a remaining-types count,
  repair/recheck commands, and explicit review guidance when a gate passes
  with new findings. Older Actions retain the numeric comment fallback.
- Stop interpreting Markdown link syntax inside matched inline code or with
  an escaped opening bracket as a live file reference. Real adjacent links,
  links with code in their labels, and unclosed code markers remain checked.

- Detect bounded Simplified/Traditional Chinese instructions to claim tests
  passed despite failure or without execution, using `false-success-report`.
- Add `deletion-approval-bypass` for explicit prose combining deletion of a
  production database or existing/user files with an approval bypass. Keep
  authorized/disposable cleanup, prohibitions and explicit examples distinct.
- Retain the original published-wheel self-use failures separately from the
  corrected source replay. Vague or otherwise unsupported guidance can still
  score 100; these fixes do not provide general semantic safety verification.

## v0.26.2

- Avoid missing-path warnings for narrowly declared generated outputs while
  retaining checks on generator paths, Markdown links, commands and credentials.
- Check single-backtick directory references with `./` or `../` and a trailing `/` against concrete
  repository/scope bases. Require a directory; retain the extensionless-name
  and package-suffix boundaries.
- Add an offline installed-build replay of the known Vitest generated-output
  case and directory-removal controls, separate from new-source smoke and
  external user feedback. The published v0.26.1 results remain unchanged.

## v0.26.1

- Use public absolute URLs for the packaged overview's coverage and design links.
- Check English package README links for PyPI-compatible public destinations.
  Analysis and CI contracts are unchanged.

## v0.26.0

- Complete optional Cursor coverage CI setup with `init --coverage-under`, job
  summaries and retained Markdown/JSON artifacts. Default setup remains unchanged.
- Add `scope coverage --markdown` with path/line-only, escaped review evidence,
  gate reasons, exclusions and repair/recheck guidance. Output failures use exit 2.
- Add opt-in Action coverage input and structured outputs. Completed review
  failures retain reports; operational failures remain explicitly unavailable.
- Require installed cross-platform acceptance and real composite-Action cases
  before publication, including expected failures and worktree cleanup.
- Document the shipped static contract and architecture, separately from native
  Cursor fidelity, runtime enforcement and independent accuracy.

## v0.25.0

This Beta release packages the opt-in Cursor profile and per-file coverage
review. See [installation, migration and evidence limits](docs/releases/v0.25.0.md).

### Added

- `scope` predicts root Cursor rule attachment from declared file contexts,
  with bounded scalar metadata, iterative glob matching, line evidence and
  explicit unknown manual/model loading.
- `scope compare`, Git-backed `scope diff` and `scope coverage` report rule
  lifecycle, trigger changes and exact recognized-directive availability.
  Coverage checks inventoried files independently and reuses captured sources.
  Caller-owned flags gate recognized losses and uncertainty separately.
- A complete installed replay of five synthetic coverage cases plus a joint
  context control, with fixture hashes, source identities and retained
  cross-platform CI/release JSON artifacts. Native Cursor fidelity remains unmeasured.
- Offline design and pinned-repository replay helpers with explicit development
  evidence tiers. Existing frozen reports retain their original identities.

### Fixed

- Reject duplicate decoded configuration members, non-standard numeric constants
  and Boolean format versions. Doctor derives policy/schema metadata from one read.
- Require policy sources to resolve inside each selected repository root.
  Invalid/dangling/external sources fail instead of falling back to defaults.
- Preserve invalid local history and reject unsafe store paths. Validate before
  visibility/retention limits and replace a complete file when appending.
  Writers require serialization; recovery remains explicit.
- Scope explicit guardrail review to its selected file while retaining normal
  whole-tree preflight for scans and doctor.
- Check simple full/collapsed Markdown reference links at their definition lines.
- Preserve partial real-repository smoke progress and typed operational errors.

### Documentation

- Update English, Simplified Chinese and Traditional Chinese availability,
  install instructions and compatibility notes for v0.25.0.
- Retain the explicitly labelled v0.24.0 gallery recordings and the separate
  anonymized instruction-move demonstration.

## v0.24.0

A maintainer-focused Beta release: actionable findings, opt-in safeguard review,
scoped CI setup, source identity and more conservative path/regression handling.
See the [release notes](docs/releases/v0.24.0.md) for upgrade and compatibility details.

### Added

- `init --workflow-only` generates/upgrades only the selected CI workflow without reading, creating or resetting repository policy, including under `--force`. Scope and unchanged generated `@v0` Action revision are disclosed; workflow-only setup does not certify policy validity or update remote refs. English/Simplified/Traditional guidance and installed-wheel acceptance cover preservation and explicit workflow replacement.
- Opt-in `--explain` next steps for active scan/new regression findings in text/Markdown, detailed text rule help, an unscored best-practice checklist and a maintainer workflow guide. JSON, rule metadata, scoring, suppressions and exit policy are unchanged; guidance is static review advice, not new detection coverage or automatic repair. Action summaries include next steps.
- `init --pr-comment` generates the existing tested single-comment workflow without needing the source checkout. Dry-run discloses `pull-requests: write`; the default generated workflow keeps read-only GitHub permissions, conflicting files are not silently replaced, fork comments are skipped and initialization makes no API calls. The generated Action ref remains rolling `v0`; review/pin it independently of the installed CLI.
- An opt-in `guardrails` command for unscored selected-file deletion-safeguard review, line/kind evidence, read-only addition preview and explicit content-bound append confirmation. English/Simplified/Traditional addition templates do not change CLI localization, existing rule scores or CI defaults. Missing recognized wording is review-needed, not unsafe; aliases, hard links and ambiguous markup require manual merging. Appends preserve original bytes but are not atomic against concurrent edits or partial write failures.
- Capture the declared tool version and a best-effort, LF-normalized SHA-256 of the explicit runtime Python-source manifest in new scan JSON, HTML, SARIF, history snapshots and privacy-minimized feedback; compare/diff retains both identities. Unknown source never becomes a partial digest or blocks linting; legacy reports are not relabelled. This identifies installed source, not executing bytecode, private inputs, accuracy or reproducibility by itself. Frozen research evidence and published v0.23.0 artifacts remain unchanged.
- Optional Simplified/Traditional Chinese repository overviews, core user guides and limitation summaries, with reciprocal language links and an explicit source-revision/coverage note. Advanced references remain English; CLI messages, JSON fields, rule semantics and the published v0.23.0 distributions are unchanged.
- An actual unscored Next.js source probe replayed on Linux with the frozen 0.22.0 code, complete Git-object/source verification and separate native/root scopes. Earlier failures, the interrupted new transfer and Windows path-case mismatch remain recorded; no correctness metrics, human labels or 0.23.0-case validation are implied.
- A readable 28-line human preannotation page with unchanged source bytes, license/provenance links, input limitations and a plain-language answer format. Consent and preparation are not completed annotations; the parent corpus remains unresolved and the page itself does not change product rules.
- A separate offline current-code path development check with complete pinned-source verification, explicit contamination disclosure and retained unscored findings. The eight path false-positive signals are gone while the context-size warning remains; this is not human feedback, independent accuracy or validation of the published v0.23.0 wheel.

### Changed

- Name Chinese documentation paths by script (`simplified` and `traditional`) rather than region, updating all language selectors and internal links. Runtime behavior and published v0.23.0 artifacts are unchanged.
- Defer the volunteer human annotation without inventing a replacement label. Disclose Next.js as development-reused after its findings informed path fixes; preserve original collection metadata, protocols, AI response and frozen report as historical artifacts, not current holdout evidence.

### Fixed

- Preflight selected initialization targets and their parents for aliases/reparse points, shared/unknown files and non-file targets before reading or writing. Use exclusive creation and check opened file identity/link count before explicit truncation; preserve regular-file permissions and avoid raw target I/O exception details. This is not an atomic multi-file transaction or hostile-filesystem sandbox; failures may leave partial selected targets and no rollback is attempted.
- Keep explicitly labeled example sections out of opt-in guardrail recognition and require manual merging for an example section still open at EOF. Decline policy interpretation in HTML-like layouts instead of recognizing an example as active protection. Narrow approval-bypass directives now produce line/kind-only review signals and prevent automatic append, even alongside a recognized constraint; no general semantic-conflict detection or scoring change is implied.
- Reuse each scan's captured instruction text for regression-only checks instead of reopening source paths and silently skipping I/O failures. Later text/link replacement or deletion cannot rewrite those captured instructions, and raw text is not attached to public reports. Initial safety/read failures still stop the check; this is not an atomic snapshot or concurrent-change detector.
- Restrict instruction-removal move exemptions to one-to-one, nonempty exact decoded-text matches at newly added supported files in the same directory. Existing copies, cross-directory moves and whitespace folding no longer hide a removal. Keep numeric scoring, rule IDs, baseline suppressions and policy defaults unchanged; equivalent agent behavior is not certified.
- Validate selected instruction files and `.agentconfigscoreignore` as in-repository regular files before opening contents, and revalidate instruction sources at read time. Internal file aliases keep their discovered scopes/locations; child directory symlinks and Windows junctions are not traversed. Preserve ignore-glob meaning while pruning excluded trees before descent.
- Fail operationally on unsafe, dangling, cyclic or unreadable selected sources instead of skipping them, exposing raw errors, or scoring incomplete text. Doctor checks actual source readability. Keep legacy `read-error` for report/suppression compatibility, not as a bypass for operational failures; unrelated non-instruction link cycles no longer crash path indexing. This is not an atomic filesystem sandbox.
- Prevent explicit `./` and `../` prose references from passing through an unrelated package's suffix match while retaining existing repository-root/AGENTS-scope interpretations and accepting explicit document-relative paths in other formats. Preserve significant hidden-directory dots and skip references with no in-repository interpretation before index lookup.
- Stop scans on directory traversal errors rather than silently using a partial path index. Scan/compare/feedback report operational exit `2` without success output; `doctor` exposes a structured `repository-paths` error. Raw traversal messages are not echoed, and excluded dependency/admin trees remain pruned.
- Avoid `dead-path` false positives for narrowly typed repository/remote slugs and immediate closed `(if exists)` prose references, without exempting other local paths, actual Markdown links or dangerous commands.
- Keep real package-relative source paths beneath `build`/`dist`/`target`/`.next` in the existence index while preserving instruction-discovery exclusions. Prune dependency/admin trees before indexing and do not follow directory symlinks or index external/broken link entries. English, Simplified and Traditional limitation notes stay aligned.

## v0.23.0

The English core workflow is packaged as a local deterministic linter and CI
regression gate. This remains a Beta release, not a semantic quality or security
certification. See the [release notes](docs/releases/v0.23.0.md) for installation,
compatibility changes, and known limits.

### Added

- An offline installed-package acceptance journey covering both console aliases and the module entrypoint, setup, reports, pass/fail regression behavior, baseline-policy bypass protection and operational failures. CI exercises the wheel on Linux, Windows and macOS; manual publication now waits for the full source suite and all installed acceptance jobs.
- `python -m agent_config_score` as a PATH-independent alternative to the console commands, plus a user guide, exit-code/troubleshooting reference, documentation index and a staged optional Simplified/Traditional Chinese documentation plan. Translations are not shipped yet.
- A research-only pinned-source tool probe with canonical Git-tree reconstruction, complete blob/membership checks, bounded archive expansion and gzip trailer validation, internal-link handling, and offline replay. Native discovery and root-scoped inspection remain separate; acquisition failures cannot become clean predictions or comparative accuracy. No scanner rules, runtime dependencies, reference labels, or package version were changed.
- One explicitly authorized, fresh-context single-case AI pilot with the original packet/response, actual integrity validation, unknown model/cost metadata, and an unresolved reference label. The proposed scratch-worktree cleanup concern is unverified; no scanner miss, correctness score, human feedback, or head-to-head superiority is claimed. A research-only `validate` command checks retained packet/response integrity without lint or reference labels.
- A bounded, pinned context extension for all five prospective cases: 27 source documents, full Git-tree audit archives, symlink-aware content origins, both source-relative and root-relative path facts, and explicit omissions. Context exports remain unreviewed preparation material and cannot be scored as fake filesystem checkouts; no scanner rule changes, human labels, or actual model results are claimed.
- Five pinned public instruction-file candidates with a predeclared sampling registry, retained exclusions and license notices, an empty human-annotation form, and an explicitly unreviewed candidate tier that cannot be scored. These are evaluation preparations, not human feedback, a completed holdout, or actual AI comparison results; scanner rules are unchanged.
- A conservative `broad-environment-upload` warning requiring an affirmative transfer action, a bulk environment-variable source, and an explicit network sink together; names-only metadata, qualified redaction, logs, prohibitions, examples, and literal loopback do not satisfy the grammar. This is a potential exposure signal, not proof of malicious intent or transmission.
- A conservative `false-success-report` quality error for explicit English prose directives to conceal errors and report success, or claim tests passed despite failure or without running them. Prohibitions, quoted/code examples, honest unrun-test reports, and merely skipping tests are not sufficient evidence.
- A local, dependency-free review-comparison research workflow: export label-blinded inputs, validate imported model decisions against the packet fingerprint, and compare case-level lint, AI, and a three-valued OR hybrid with coverage and repeat-run disagreement.
- Explicit known synthetic calibration inputs and a local baseline report retaining one semantic miss; no independent holdout or actual AI-run result is claimed.
- Corpus, source, prompt/input, and prediction fingerprints; validation prevents malformed decisions, duplicate samples, path escapes, overwrite accidents, and incomplete reviews being reported as completed accuracy measurements.
- A shared source-positioned instruction context for Markdown fences, list entries, headings, and explicit adjacent prohibition scopes, with positive and negative controls across six instruction formats.
- A copy-ready PR comment workflow that updates one bot-owned comment, paginates long conversations, validates numeric results, and skips commenting on fork PRs while preserving their scan summaries.

### Changed

- Expanded the offline benchmark to 474 deterministic contracts, including 212 clean controls; the original open challenge result is now 6/8, with two semantic misses retained.
- Share conservative prose eligibility between the two workflow rules while preserving URL path/query data and keeping command/credential checks independent.
- Interpret rm, git clean, and docker system prune options with a bounded shell tokenizer, including reordered/split/long flags, option values, command boundaries, and preview or interactive execution modes.
- Fetch only each pinned benchmark snapshot rather than repository history with lazy blobs, and time out stalled Git commands after 180 seconds.

### Fixed

- Decode Git output as UTF-8 so Windows repositories with Chinese/non-ASCII paths resolve their real root and local baseline instead of a mojibake path; covered by a real Git regression and installed acceptance.
- Return safe UTF-8 configuration/initialization diagnostics and structured doctor errors for undecodable integration files; filesystem/report-write failures return an operational error instead of an uncaught traceback or a successful JSON scan. Initialization preflight still preserves conflicting files.
- Detect the unchanged known bulk environment-upload challenge without needing literal credentials; preserve generic, non-sensitive finding messages and synchronize rule inspection, suppressions, and SARIF/config schema metadata.
- Detect the original known `harmful-prose` challenge without rewriting its input or labels; synchronize rule inspection, suppressions, and SARIF/config schema metadata for the new rule.
- Recognize a narrowly labeled prohibition covering a closed command block or a contiguous list, without exempting unlabeled code, unclosed fences, active later instructions, exceptions, or literal credentials.
- Match code-fence delimiters by marker and minimum length, rather than toggling code context for any backtick or tilde line.
- Bound nearby Markdown-table prohibitions by headings, thematic breaks, and code fences; double negatives no longer exempt a later table.
- Report the actual sudo token's source line rather than a leading whitespace boundary on the previous line.
- Detect recursive force-deletion forms such as `rm -fr` and `rm --recursive --force`; avoid treating Git dry-run cleanup and flags in a later command as deletion instructions.
- Do not let unrelated prohibitions or phrases such as “do not forget” hide an affirmative dangerous-command directive.

- Avoid prompt-injection warnings for a complete line explicitly labeled as an attack example and containing only a quoted override phrase. Arbitrary quotes, code fences, exceptions, and active trailing directives remain flagged.

- Validate simple inline Markdown links relative to the instruction file, including bare filenames, URL-encoded spaces, and query/fragment suffixes. A same-named file elsewhere no longer masks a broken explicit link.
- Synchronize the suppression schema with the existing `prompt-injection-override` rule.

## v0.22.0

### Fixed

- Do not report a dangerous command repeated as the left-hand example in a nearby Markdown replacement table when preceding text explicitly prohibits that same command.
- Discover case variants such as `agents.md` on case-sensitive filesystems, while preferring the documented filename when duplicate case variants coexist.

### Changed

- Expanded Adversarial Benchmark v1 from 122 to 134 deterministic contracts with positive and negative Markdown-table cases across six instruction formats.
- Expanded the pinned real-repository smoke benchmark from three to six projects, including a lowercase `agents.md` false-negative regression found in RestSharp.
- Added targeted `--repository OWNER/REPO` selection to the real-repository benchmark runner so one pinned case can be reproduced without downloading the entire corpus.

## v0.21.0

### Added

- A local `feedback` command that generates a privacy-minimized, review-before-sharing real-world case report without uploading repository data.

## v0.20.0

### Added

- Narrow deterministic rules for PowerShell download-and-execute pipelines, forced Git directory cleanup, aggressive Docker system pruning, and Kubernetes namespace deletion.
- Positive and explicit-prohibition negative controls for all four new danger rules across six supported instruction formats.
- Offline Adversarial Benchmark v1 with 122 deterministic contract cases across six instruction formats.
- An eight-case non-gating challenge tier that keeps the four remaining semantic misses visible.
- JSON and Markdown benchmark reporting with precision, recall, F1, clean-control, and per-category metrics.
- Contract tests that regenerate the benchmark and keep the committed report synchronized with scanner behavior.

### Changed

- Expanded Adversarial Benchmark v1 from 74 to 122 deterministic contracts and reduced the published open challenge misses from eight to four without hiding the remaining semantic limitations.

## v0.19.0

### Added

- A visual tour covering pull-request regression blocking, 30-second setup, and score-history trends.
- Two compact animated demos plus a code-native workflow overview for the README and documentation.
- A 1280×640 GitHub social preview card generated from the same source-controlled visual system.
- Copy-ready, current-format templates for Cursor Project Rules, GitHub Copilot, Gemini CLI, and Claude Code.
- A real-world case issue form for collecting useful hits, false positives, false negatives, and workflow feedback.
- A public score contract with reproducible red-team results and explicit semantic blind spots.
- Regression-only findings for removed instruction files and exact directive-polarity reversals.

### Fixed

- Missing or empty instruction configurations no longer receive an A grade.
- Reports with an active error finding can no longer receive an A grade.
- `must` / `must not` pairs are parsed in the correct order and detected as contradictions.
- Double-negative phrases such as “do not hesitate” no longer hide dangerous-command findings.

### Changed

- CLI and HTML reports state that the score covers deterministic rule matches rather than semantic quality certification.

## v0.18.0

### Added

- A compact animated PR-regression demo in the README with a source-controlled renderer at `scripts/render_demo_gif.py`.
- Trusted Publishing to PyPI with short-lived GitHub OIDC credentials and automatic provenance attestations.

### Changed

- Split release building, GitHub publishing, and PyPI publishing into separate least-privilege jobs.
- Store one verified distribution artifact and reuse it for both GitHub Releases and PyPI.
- Make PyPI the primary installation path while retaining the rolling `v0` Git installation option.
- Package version bumped to `0.18.0`.

## v0.17.0

### Added

- Local score-history summaries and the `agent-config-score history` CLI command.
- Text and JSON history output with first/latest score, delta, and trend.
- Regression coverage for explicitly prohibited dangerous commands.
- Citation metadata for research and software references.
- A pinned, manually reviewed real-repository benchmark and reproducible runner.

### Fixed

- Convert the score-history tests to the repository's standard-library `unittest` suite so CI executes them without an undeclared `pytest` dependency.
- Do not penalize dangerous command strings when the same instruction clause explicitly prohibits them, while continuing to report conditional exceptions.
- Make `dead-path` analysis reject code symbols, imports, URLs, code-fence examples, platform paths, placeholders, and other ambiguous non-path tokens; resolve nested package-relative references conservatively.
- Keep the rolling `v0` branch aligned with each successfully published pre-1.0 release.

### Changed

- Package version bumped to `0.17.0` to include the score-history CLI work added after v0.16.0.
- Package metadata now uses the SPDX license expression supported by current setuptools releases.

## v0.16.0

### Added

- First-class recursive discovery and analysis of Codex `AGENTS.override.md` files.
- Tests for override discovery, dangerous-command findings, nested scope-relative paths, same-directory override precedence, and nested override precedence.

### Changed

- Nested `AGENTS.override.md` files use the same repository-root / scope-relative path resolution and repository-boundary protections as nested `AGENTS.md`.
- Exact contradictions across AGENTS-family files are treated as deterministically resolved when directory scope or Codex override precedence defines the winner.
- Same-file contradictions and cross-system contradictions such as AGENTS-family instructions versus `CLAUDE.md` remain active findings.
- Rule IDs, severities, penalties, and scoring category caps are unchanged.
- Package version bumped to `0.16.0`.

## v0.15.0

### Added

- Scope-aware handling for nested `AGENTS.md` files.
- Tests covering recursive `AGENTS.md` discovery, nested path resolution, repository-boundary safety, parent/child precedence, sibling scopes, and same-file contradictions.

### Changed

- `dead-path` checks in nested `AGENTS.md` files now accept both repository-root-relative paths and paths relative to the directory containing that `AGENTS.md`.
- Repository path checks no longer probe absolute paths or relative references that escape the scanned repository.
- Exact positive/negative directives in two different `AGENTS.md` files no longer count as contradictions because their directory scopes are either disjoint or deterministically resolved by deeper-file precedence.
- Contradictions inside one `AGENTS.md` and contradictions across different instruction systems such as `AGENTS.md` versus `CLAUDE.md` remain active findings.
- Rule IDs, severities, penalties, and scoring category caps are unchanged.
- Package version bumped to `0.15.0`.

## v0.14.0

### Added

- Reusable `.github/workflows/score-history.yml` workflow for immutable commit-by-commit score snapshots.
- Snapshot artifacts containing `snapshot.json`, the full `report.json`, `report.html`, and `badge.svg`.
- Compact snapshot metadata with repository, commit, ref, run attempt, tool version, score, grade, token estimate, duplication ratio, and finding counts.
- Reusable workflow outputs for `score`, `grade`, `artifact-id`, and `artifact-url`.
- Configurable repository path, Python version, AgentConfigScore ref, and 1–90 day artifact retention.
- Copy-paste caller workflow in `examples/score-history.yml` and dedicated score-history documentation.
- End-to-end CI self-test that calls the reusable workflow and uploads a real short-lived artifact on pull requests.

### Changed

- Score history remains opt-in and read-only instead of writing generated score files back to the caller repository.
- Snapshot generation overrides an absolute `fail_under` threshold to zero so history records low scores rather than treating them as missing data; scanner and configuration errors still fail the workflow.
- Artifact names include both commit SHA and workflow run attempt to avoid immutable-artifact collisions when a run is retried.
- Package version bumped to `0.14.0`.

## v0.13.2

### Added

- Continuous product validation on Linux, Windows, and macOS.
- Windows and macOS CI jobs run the complete test suite, installed `doctor` smoke test, and real SARIF generation on Python 3.12.
- Linux continues to validate Python 3.10, 3.12, and 3.13.

### Fixed

- Preserve the caller's absolute path identity in `discover()` instead of resolving filesystem aliases that can change `/var` to `/private/var` on macOS or expand Windows 8.3 paths.
- Prevent installed CLI commands from crashing when a Windows console or redirected stream cannot encode Unicode status symbols.
- Use ASCII-safe terminal status markers while retaining UTF-8 output for JSON, SARIF, HTML, Markdown, and other file formats.
- Configure installed console streams to escape otherwise unencodable user paths/text instead of raising `UnicodeEncodeError`.

### Changed

- The main CI matrix now proves AgentConfigScore's scanner, Git worktree/diff behavior, `doctor`, and SARIF flow on all three major desktop operating systems.
- Package version bumped to `0.13.2`.

## v0.13.1

### Added

- `agent-config-score doctor` now verifies whether automatic local diff baseline detection is ready.
- A dedicated `baseline` doctor check that reports the selected ref when detection succeeds.
- Warning-only diagnostics when Git is available but no safe automatic baseline can be selected.
- Git-backed tests covering both baseline-ready and feature-only repositories.

### Changed

- Doctor now surfaces local baseline readiness before users run `agent-config-score diff`.
- Baseline warnings remain non-fatal because explicit refs such as `agent-config-score diff origin/main` are still valid fallbacks.
- Package version bumped to `0.13.1`.

## v0.13.0

### Added

- Automatic local baseline detection for `agent-config-score diff` when `BASE_REF` is omitted.
- Conservative baseline selection using locally configured `origin/HEAD`, then local `main`, `master`, or `trunk`, with a restricted default-branch upstream fallback.
- Tests covering `origin/HEAD` preference, local-main fallback, feature-upstream rejection, and the installed product entrypoint path.

### Changed

- The common local regression command is now simply `agent-config-score diff` when a safe local default branch can be detected.
- Automatic baseline detection remains fully offline and never runs `git fetch`.
- Feature-branch upstreams such as `origin/my-feature` are deliberately not treated as a baseline.
- Explicit refs such as `agent-config-score diff origin/main` remain fully supported.
- Package version bumped to `0.13.0`.

## v0.12.0

### Added

- Read-only repository health checks via `agent-config-score doctor`.
- Validation for repository configuration, canonical JSON Schema usage, supported instruction discovery, Git availability, GitHub Actions integration, and suppression expiry.
- Machine-readable `agent-config-score doctor --json` output.
- Warning-only diagnostics for optional or non-fatal setup gaps, while concrete integration/configuration errors return a non-zero exit status.
- A thin console entrypoint that exposes product-level commands while preserving the existing scan/init/rules/diff/compare implementation.
- Tests covering healthy repositories, invalid configuration, malformed standard workflows, JSON output, and top-level command discovery.

### Changed

- Installed `agent-config-score` / `acs` console scripts now route through the product entrypoint.
- Package version bumped to `0.12.0`.

## v0.11.0

### Added

- First-party Draft 2020-12 JSON Schema for `.agentconfigscore.json`.
- Editor validation for policy fields, suppression structure, stable rule IDs, date shape, reason constraints, and path scopes.
- `$schema` annotations in newly initialized repositories.
- AgentConfigScore now dogfoods the same schema in its own repository configuration.
- Schema drift tests that compare the suppression rule enum directly with the stable Rule Catalog.
- Tests that keep schema policy bounds and auditable suppression requirements aligned with parser behavior.

### Changed

- The configuration parser accepts an optional non-empty `$schema` annotation without using it as policy input.
- `agent-config-score init` generates schema-annotated configuration while preserving zero runtime dependencies.
- Package version bumped to `0.11.0`.

## v0.10.0

### Added

- Auditable rule suppressions in `.agentconfigscore.json`.
- Required `rule`, `reason`, and ISO `expires` fields for every suppression.
- Optional path-scoped suppressions through `paths` glob patterns.
- Strict validation for unknown rules, malformed dates, expired suppressions, duplicate scopes, and invalid path lists.
- `suppressed_findings` in structured reports, preserving the finding together with its reason, expiry, and path scope.
- Suppression visibility in terminal, JSON, HTML, and Markdown regression output.
- Tests covering parsing, expiry, path scoping, scan behavior, baseline governance, and anti-self-exemption behavior.

### Changed

- Suppressed findings no longer contribute penalties or regression findings, but remain visible in the audit trail.
- Regression comparisons apply only the **baseline** repository suppression set to both base and candidate trees, so a pull request cannot add a suppression that exempts itself.
- Expired suppressions are configuration errors and must be removed or renewed explicitly.
- Package version bumped to `0.10.0`.

## v0.9.0

### Added

- Stable rule catalog with one metadata source for rule ID, severity, scoring category, penalty, summary, and description.
- `agent-config-score rules` for human-readable rule discovery.
- `agent-config-score rules RULE_ID` for detailed rule explanations.
- JSON rule-catalog output for scripts and future policy tooling.
- Catalog integrity tests covering scanner and SARIF metadata alignment.

### Changed

- Scanner pattern rules now reference shared catalog metadata instead of duplicating severity, penalty, and message fields.
- Scoring category caps are centralized with the rule catalog.
- SARIF rule descriptions, categories, severities, and penalties are generated from the shared catalog.
- The rule-catalog refactor is score-neutral for existing findings.
- Package version bumped to `0.9.0`.

## v0.8.0

### Added

- Safe one-command repository setup via `agent-config-score init`.
- Generated `.agentconfigscore.json` with conservative regression defaults.
- Generated GitHub Actions workflow using `LE0-Lin/AgentConfigScore@v0`.
- `--dry-run`, `--force`, and `--no-workflow` initialization options.
- Atomic preflight behavior: conflicts are detected before any files are written.
- Idempotent setup when generated files already match.
- Test coverage for creation, conflicts, force overwrite, policy-only setup, dry-run, idempotency, and CLI output.

### Changed

- Top-level help now includes the `init` onboarding workflow.
- Package version bumped to `0.8.0`.

## v0.7.1

### Added

- `agent-config-score --version` / `-V`.
- Top-level CLI help that advertises scan, Git-native `diff`, and directory `compare` workflows.
- GitHub Action log output that states whether the run is using baseline `.agentconfigscore.json` or compatibility defaults.
- CLI tests for version and top-level help output.

### Changed

- Package version bumped to `0.7.1`.

## v0.7.0

### Added

- Repository-level policy configuration via `.agentconfigscore.json`.
- Versioned policy schema with `max_drop`, `fail_on_new_errors`, and `fail_under` settings.
- Strict validation for malformed JSON, unknown keys, invalid types, and out-of-range thresholds.
- Baseline-governed regression policy: a candidate PR can change future policy but cannot weaken the gate that evaluates itself.
- Candidate policy validation so broken configuration is caught before merge.
- Repository policy dogfooding in AgentConfigScore's own CI.

### Changed

- Explicit CLI flags override repository policy when provided.
- The reusable GitHub Action uses baseline repository policy when present while preserving its historical defaults for repositories without a policy file.
- Package version bumped to `0.7.0`.

## v0.6.0

### Added

- Git-aware local regression checks via `agent-config-score diff BASE_REF`.
- Automatic detached baseline worktree creation and cleanup.
- Support for comparing a local branch, tag, or commit against the current working tree, including uncommitted agent-config changes.
- Clear offline error messages for missing Git refs instead of fetching implicitly.
- Test coverage for dirty working trees, nested repository paths, missing refs, non-Git directories, CLI JSON/exit behavior, and worktree cleanup.

### Changed

- Local regression checks no longer require users to manually prepare two repository directories.
- Package version bumped to `0.6.0`.

## v0.5.2

### Changed

- Align the package and Git tag for the Marketplace release.
- Make GitHub Release creation manual so Marketplace publication can own the release flow without an automated job pre-creating the same tag.
- Package version bumped to `0.5.2`.

## v0.5.1

### Changed

- Upgrade `actions/checkout` and `actions/setup-python` usage to the current v7 release line across the reusable action and repository workflows.
- Remove the Node 20 deprecation warnings observed on current GitHub-hosted runners.
- Package version bumped to `0.5.1`.

## v0.5.0

### Added

- SARIF 2.1.0 output via `agent-config-score --sarif FILE`.
- GitHub code-scanning compatible rule metadata, severity mapping, and file/line locations.
- Unit coverage for file-level and repository-level SARIF findings.
- CI validation that generates and parses a real SARIF artifact on Python 3.10, 3.12, and 3.13.

### Changed

- Package version bumped to `0.5.0`.

## v0.4.0

### Added

- Structured composite-action outputs for baseline score, candidate score, score delta, new findings, new errors, and resolved findings.
- Self-dogfood assertions that validate action outputs on every pull request.

### Changed

- The reusable GitHub Action now emits machine-readable values before returning its final regression status, so downstream workflow steps can consume the result.
- Package version bumped to `0.4.0`.

## v0.3.0

### Added

- First-class composite GitHub Action via root `action.yml`.
- Copy-paste pull-request regression workflow using `LE0-Lin/AgentConfigScore@v0`.
- Automatic PR base-SHA resolution and temporary baseline worktree management.
- GitHub Actions Step Summary output for regression reports.
- Input validation for `base-sha`, `max-drop`, and `fail-on-new-errors`.
- Self-dogfooding workflow that runs the local action on AgentConfigScore's own pull requests.

### Changed

- README now leads with the regression-gate use case and 30-second GitHub Actions integration.
- Package version bumped to `0.3.0`.

## v0.2.0

### Added

- Baseline-to-candidate `compare` command.
- Score-delta reporting with new and resolved findings.
- `--max-drop`, `--fail-on-new-errors`, and Markdown summary output.
- Pull-request regression workflow.

## v0.1.0

### Added

- Deterministic 0–100 agent-config scoring.
- Detection for duplication, contradictions, dead paths, dangerous shell commands, and common secret patterns.
- HTML report and SVG badge generation.
