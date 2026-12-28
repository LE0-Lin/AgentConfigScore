# Directive changes on public Markdown files

## Skill migrations

```bash
PYTHONPATH=src python benchmarks/directive-context/transitions.py /repos --skills
```

[Seven first-parent pairs](skills.json) include root AGENTS files and
regular files at `.agents/skills/*/SKILL.md` on both sides. The declared
target is README.md. Use the same driver with `ef22f64` and the development
build. Six cases were selected for skill changes and one for an isolated
deletion. They overlap with earlier replays.

| Project and commit | Matched only in skills | Direct pointer found | Still unresolved |
| --- | ---: | ---: | ---: |
| apache/airflow 82b4d575 | 26 | 26 | 0 |
| rkondratowicz/planning-poker-backend 7b0f6cb0 | 3 | 0 | 0 |
| organizzolini/codebase f418f63d | 1 | 1 | 4 |
| Pumpkin-MC/Pumpkin fc1239f4 | 0 | 0 | 0 |
| willjordan615/AutoBattlerWIP 3e4b0d15 | 0 | 0 | 8 |
| nathawatc/howdy-next abeb75ec | 0 | 0 | 8 |

The earlier build returned 50 unpaired reviews. The new build locates
30 of them in skills. Pumpkin retained all 35 recognized root obligations
while adding four skills. The 20 unresolved items may include paraphrases.
These counts measure textual evidence, not observed activation or accuracy.

In [Airflow](https://github.com/apache/airflow/commit/82b4d5750d523ae78cc5ceeb4e985ae2f55a473f),
the prohibition on pushing directly to main moved from AGENTS.md line 281
to the publishing skill at line 87. The new root file links it at line 180
and provides fallback instructions when skills are unavailable. In temporary
copies, restoring the prohibition in the root preserved coverage, removing
the pointer left a skill match without a reference, and reversing the root
instruction produced a reversal despite the skill copy.

The [Codex deletion](https://github.com/openai/codex/commit/4875084025582f9443afeb907e2aa20644241dda)
now yields `removed_list_item` at line 299. This was the only change in the
239-pair root screen and the original 11-pair replay, which deliberately
keep reference files outside the scanned trees.

## First-parent changes in public repositories

Replay [11 selected commits](transitions.json) or the broader
[root-file screen](screen.tsv) from local project checkouts. Both commands
verify blob IDs and compare temporary trees without running project code.
Use the same driver and manifests for both builds.

```bash
PYTHONPATH=src python benchmarks/directive-context/transitions.py /repos
PYTHONPATH=src python benchmarks/directive-context/transitions.py /repos --screen
```

Use `--cache` if the directory contains raw files named by Git blob ID.
The screen takes up to 32 root file edits per project from available
default-branch history, excluding initial additions. Each row pairs the
commit with its actual first parent. Only the named root file is included.
The focused set also includes ancestor AGENTS files for the listed target
paths, including overrides where present. Targets are hypothetical. The
sets overlap and were selected for diagnosis, without independent labels.

| Case | Result |
| --- | --- |
| [Airflow](https://github.com/apache/airflow/commit/be28f7fe9c232a3985901073169eea77b38b1ea7) | The prohibition remained verbatim but gained an explicit exception. Line 26 changed from retained to review with `condition_added`. |
| [AWS CDK](https://github.com/aws/aws-cdk/commit/d3039bff83) | A linked-issue requirement became advice and the PR types moved into the action. Line 335 now has a `possible_weakening` review reason. |
| [WindieOS](https://github.com/buiilding/WindieOS/commit/68f0bed08a) | Both builds detected nine direct changes from requirement to recommendation. |
| [Puka](https://github.com/jhh/puka/commit/51a2cf54b8) | Two root obligations moved into separate subtrees. Across five targets this gave two preserved moves and eight losses of scope. |
| [Airflow](https://github.com/apache/airflow/commit/82b4d5750d523ae78cc5ceeb4e985ae2f55a473f) | 26 items need review. The two on-demand skills contain 59 and 108 distinct removed lines respectively, counting trimmed lines at least 40 characters long as substrings. These counts can overlap. Skills do not establish persistent coverage. |
| [Codex](https://github.com/openai/codex/commit/4875084025582f9443afeb907e2aa20644241dda) | Both builds missed deletion of an imperative documentation update at line 299. It lacks an explicit modal. |

Across the 239 root pairs from nine projects, only Airflow's new exception
changed the result relative to `de874b0`. In the focused set, only that edit
and the AWS CDK review changed. The comparison counts target-specific
observations. They cannot be interpreted as independent accuracy estimates.

## Strength and rewrite replay

```bash
PYTHONPATH=src python benchmarks/directive-context/strength.py /repos
```

Use `--checkout onnx=/path/to/onnx` for a differently named local repository.
The script verifies local blobs and prints locations and counts. Run the
same script with each implementation on `PYTHONPATH`. The source fingerprint
prefixes below identify the two development builds.

**History.** [history.json](history.json) lists locally available revisions
in ancestry order. Consecutive entries may span multiple commits. We compared
21 file pairs across Airflow, Fineract Backoffice UI, ONNX, PowerToys and
Agent Framework Durable Extension, one file at a time. One Airflow review
file was outside the coding-agent profile. Both builds produced 34 review
items. The new build identified two subject changes and returned candidate
locations for five items, up from three. Two items share ONNX line 24.

- Fineract Backoffice UI, `2eb620a` to `7bfea0c`, AGENTS.md line 53.
  A prohibition became a description of lint enforcement.
- ONNX, `703db9d` to `f80ff23`, CLAUDE.md line 24. Softer wording about
  dependencies came with explicit review and approval requirements.
- Airflow, `bec35ef` to `c688a6f`, root AGENTS.md. The large rewrite left
  26 items without a reliable candidate line.

No historical pair produced a `weakened` finding. These examples have no
independent labels and do not establish recall for real weakening.

**Controlled edits.** The existing complete-sentence selector found ten
instructions in the pinned Airflow and PyRIT snapshots in [inputs.json](inputs.json).
We changed each sentence four ways in its original file and recorded
changes at the baseline line. These are repeated probes of ten sentences.

| Edit | 4c161cd008e4 | b5926fcad0a5 |
| --- | --- | --- |
| Rephrase with must / must not | 10 unchanged | 10 unchanged |
| Replace requirement with should / should not | 10 review | 10 weakened |
| Add a publishing condition | 10 review | 10 condition_added |
| Change both modal and workspace | 10 review | 10 review |

## Target review

Run the following from the repository root with local Git objects available
under project names such as `/repos/airflow` and `/repos/PyRIT`.

```bash
PYTHONPATH=src python benchmarks/directive-context/targets.py /repos
PYTHONPATH=src python benchmarks/directive-context/targets.py /repos --legacy
```

[targets.py](targets.py) checks blob IDs against [inputs.json](inputs.json)
and five earlier snapshots. The historical comparisons use selected files,
including the new root AGENTS.md for PowerToys. Missing paths in those
partial trees are irrelevant to this experiment. Targets are hypothetical.

In the historical pairs, Airflow's UI directory change produced one review.
PowerToys produced three reviews in its shorter Copilot file. One matched
AGENTS.md line 59. The remaining three pairs produced no directive changes.
These observations have no independent labels.

We also made eleven controlled edits to pinned documents. Every score
delta was zero. The ordinary comparison caught the Airflow polarity flip.
Target review gave the following additional distinctions.

| Edited input | Observed result |
| --- | --- |
| Airflow root prohibition at line 271 | Deletion was missing, reformatting retained, paraphrase marked for review, reversal reported in both targets. |
| Airflow move | Moving into providers preserved only the providers target. Moving to CLAUDE.md left both AGENTS targets missing with a cross-profile match. |
| PyRIT frontend guide | Narrowing ts/tsx to ts lost 56 recognized subjects for tsx only. An unsupported character class gave unknown scope. |
| ONNX | Narrowing the definitions rule affected two subjects under nn and none under math. Reflowing a label instruction preserved it. Changing the wrapped operand prompted review. |

The counts describe this grammar and these inputs. They do not measure
agent behavior or the importance of the affected subjects.

## Earlier context replay

A maintainer needs a policy reversal to survive a formatting edit. Quoting the
old policy in an example should not create a second instruction. This replay
compares the scanner at `c6fb825` (v0.27.1) with the development build identified
in [results.json](results.json). Both report the same package version, so use
the source fingerprints to distinguish them.

## Results

[replay.py](replay.py) scans each original document in isolation. Neither build
reported a contradiction on those originals. We then edited the documents in
temporary directories and compared the corresponding findings.

| Change near the start of the document | Baseline | Development | Desired |
|---|---:|---:|---:|
| Put the opposite instruction in a fenced example | 51/51 | 0/51 | No conflict |
| Put the opposite instruction in a block quote | 51/51 | 0/51 | No conflict |
| Add the opposite instruction in prose | 51/51 | 51/51 | Conflict |
| Reverse the directive in prose | 51/51 | 51/51 | Reversal |
| Reverse the directive and bold its operator | 0/51 | 51/51 | Reversal |

The start probe follows any recognized leading frontmatter. We repeated the
same five operations at the end of each file. The two example counts were
unchanged. Each active control produced 51 baseline and 50 development
findings. PyRIT's `.github/instructions/docs.instructions.md` ends with an
unmatched opening fence at line 104. Appended prose falls inside it. This
case stays in the denominator.

**Edits to existing sentences.** A separate selector picked complete, short
lines starting with Always, Never or Do not, optionally after a list marker.
For each line, the runner reversed and bolded the operator while leaving the
rest of the document intact. The baseline located 0 of 10 edits. The
development build located 10 of 10 at the edited line. One came from Airflow
and nine from three PyRIT documents. [The retained results](results.json)
include the selected lines and observed reversal locations.

These are controlled mutations, including repeated uses of the same sentence.
They test the parser's response to edits. They do not estimate natural defect
rates, independent accuracy or agent behavior. Scores and path findings on the
isolated documents would be misleading and are excluded.

## Inputs

[inputs.json](inputs.json) pins paths, commits and blob IDs for 51 regular
files from eight locally available repositories. The sample covers PyRIT (16),
Airflow (13), PowerToys (11), Agent Framework Durable Extension (4), ONNX (3),
Transformers (2), SeaTunnel (1) and VS Code Containers (1). It is a convenience
sample of instruction files, not a complete inventory of each tool's inputs.
Symlinks and two unavailable Airflow blobs were excluded. The unavailable
paths were `.agents/skills/magpie-setup/agents.md` and `registry/AGENTS.md`.

Use local Git repositories named after the project component, for example
`/repos/airflow`. The runner reads only the specified blobs, checks their IDs,
disables lazy fetching, and stops on missing inputs. No upstream code runs.

```bash
PYTHONPATH=src python benchmarks/directive-context/replay.py /repos > candidate.json
PYTHONPATH=/path/to/baseline/src python benchmarks/directive-context/replay.py /repos > baseline.json
```

Use `--checkout transformers=/other/local/path` for a differently named checkout.
The JSON includes observations for every document, including misses.

## Scan cost

[measure.py](measure.py) times whole scans, including discovery, indexing and
rule evaluation. Each pass warms up once and records five calls. We ran
baseline, development, development, baseline on Windows with CPython 3.12.0.
Each cell shows the median of ten calls in milliseconds. Fixture creation and
process startup are outside the timer.

| Generated workload | Baseline (ms) | Development (ms) |
|---|---:|---:|
| 100 repetitions of two opposing directives | 23.76 | 15.37 |
| 300 repetitions | 102.69 | 34.12 |
| 600 repetitions | 364.73 | 67.02 |
| 10,000 files, no path references | 1,089.08 | 75.91 |
| 10,000 files, 300 missing file references | 1,678.06 | 182.42 |

The scored scan groups opposing directives by file and polarity, reuses
directory entry metadata and indexes candidate suffixes by basename. The
generated paths have few basename collisions. Repositories with many matching
names or different filesystem costs may see different results. These runs use
no persistent cache. Raw samples and finding counts are in [results.json](results.json).

```bash
PYTHONPATH=src python benchmarks/directive-context/measure.py
PYTHONPATH=/path/to/baseline/src python benchmarks/directive-context/measure.py
```
