# Regression input consistency and file-removal checks

The captured-source and exact-text move checks shipped in **v0.24.0**.
The changes below retain the existing penalty weights and policy defaults.

## Changes on the development branch

### Target directives

Use `compare BASE HEAD --target src/app.ts --target docs/example.ts` or
`diff HEAD --target src/app.ts` to review coverage for individual paths.
Moving a root instruction into `src/AGENTS.md` can preserve the rule for
`src/app.ts` while dropping it for `docs/example.ts`. The existing file
removal check still runs independently. Size warnings now match by file and
threshold even when the estimated token count changes within that band.

The optional JSON field `directive_review` uses profile `target-directives-v1`.
Each view lists active and unknown files on both sides. These are static
assumptions for files ACS discovered. ACS does not observe a running agent,
follow imports, combine tools, or infer which instructions matter most.

| Profile | Sources considered for one target |
| --- | --- |
| agents | One nonempty AGENTS file per ancestor directory, preferring AGENTS.override.md. The nearest directory wins for the same normalized subject. |
| claude | Ancestor CLAUDE.md and .claude/CLAUDE.md files. Other root .claude/rules/ files have unknown scope. |
| gemini | Ancestor GEMINI.md files. |
| copilot | .github/copilot-instructions.md plus matching .github/instructions/**/*.instructions.md files. The coding-agent profile skips explicit coding-agent exclusions. |
| cursor | Root .cursor/rules/ using the [Cursor model](cursor-scope.md). Manual selection and legacy .cursorrules stay unknown. |

Copilot accepts scalar `applyTo` patterns with literal paths, `*`, whole
`**` segments, comma lists and simple extension lists like `**/*.{ts,tsx}`.
Quote leading wildcards. Unsupported metadata and more than 32 expanded
patterns give unknown scope. New ignore exclusions also produce uncertainty.

ACS compares distinct explicit English directives. It normalizes emphasis,
direct address and equivalent operators such as “never” and “do not”.
It preserves qualifiers and literal operands and can join adjacent prose
after an operator within 512 characters. Complex conditions, implicit
obligations, and changes to surrounding headings can escape this model.

| Result | Evidence |
| --- | --- |
| retained / moved | The same subject and polarity remain active in the same file / another file of the same profile. |
| reversed / conflict | The opposite polarity is now active alone / alongside the original. Ambiguous baseline subjects are counted separately and skipped. |
| scope_lost | A matching directive exists in an inactive file and no active match remains. |
| unknown | Scope is unresolved for the original file or a matching subject. Check the unknown source list even when there are no changes. |
| weakened | A requirement no longer applies in that view and a matching `should` recommendation remains. |
| review | A condition or subject changed, or unmatched prose could be a rewrite. Even unrelated additions can trigger the fallback. |
| missing | No recognized match or new eligible prose explains the disappearance. |

For example, “When publishing, you must run tests” and “Always run tests
when publishing” retain the same obligation. Changing `must` to `should`
with that condition intact is `weakened`. This describes the wording of one
directive. Other safeguards may still enforce it. Recommendations alone
do not introduce baseline obligations.

The comparison reserves exact matches first. For a remaining action and
polarity with just one candidate on each side, a review may include a
`reason` of `condition_added`, `condition_removed`, `condition_changed`
or `subject_changed`. The parser handles simple `if`, `when` and `unless`
clauses. It does not order conditions by logical strength. A leading
condition needs a comma. Keep case-sensitive operands in inline code.

An explicit exception immediately following a directive in the same text
block can also change its condition. A separate list item or quoted example
does not qualify the preceding rule. When the same literal operands move
from the subject into a recommendation, a unique match on the action's
first word, polarity and condition can produce `review` with reason
`possible_weakening`. Inspect both lines to verify the actor and scope.
See the [first-parent replay](../benchmarks/directive-context/README.md#first-parent-changes-in-public-repositories).

For other rewrites, a single new line or an equal-length edit between
two unique unchanged lines can supply a location for review. These hints
cannot establish equivalent meaning. `also_in` gives a matching
location in another profile, which may have existed before the edit.
The advisory adds no gate, rule ID or score. See the
[offline replay](../benchmarks/directive-context/README.md#target-review).

### Moving instructions into skills

When reviewing `compare` or `diff` with `--target`, check the active AGENTS
chain first. Keeping a prohibition there and copying examples into a skill
preserves coverage. A matching skill cannot cancel a reversal, weakening
or scope change in persistent instructions.

If an unmatched obligation appears in a skill, `review (skill_only)` gives
its former location and a matching skill line. The match requires the same
normalized subject, condition and polarity. Opposing directives in one
skill disqualify that subject. ACS prefers a directly referenced match,
then the first match in path order. In JSON, `skill.reference` locates a
literal path in a Markdown link or inline code in the active root AGENTS
file. A null value means no such pointer was found. `skill.matched_in_base`
indicates whether any inspected baseline skill already had that obligation.

[Codex reads the full instructions on skill selection](https://learn.chatgpt.com/docs/build-skills).
Check whether the persistent guidance routes the task to the right skill
and what happens when it is unavailable. A reference alone does not prove
activation. ACS compares text without executing skills or validating their
metadata. It inspects up to 128 non-ignored `.agents/skills/*/SKILL.md`
files per tree in path order, each at most 256 KiB. Unreadable, oversized
or excess candidates are counted in `skipped_skills`. Ordinary scoring
does not read these files for migration evidence.

`review (removed_list_item)` records an isolated deletion from an active
AGENTS list when the item contains a prose condition such as “when API
behavior changes”. It requires a neighboring list item and unchanged
surrounding lines. This structural hint can include descriptive text.
It makes no judgment about the importance of a bullet.

See the [historical replay](../benchmarks/directive-context/README.md#skill-migrations).

### Which files enter the gate

When `.agentconfigscoreignore` changes, `compare` and `diff` inspect the union
of candidate paths selected under the old and new patterns. Adding a dangerous
instruction and ignoring it in the same change still produces a finding.
Removing an exclusion also brings the file into scope. A previously covered
file hidden by the candidate still participates in the removal check. The
candidate's file list and score can therefore differ from a standalone scan.
The optional Cursor commands continue to model each revision independently.

### Which findings count as new

Each occurrence consumes at most one match on the other side. The comparison
uses severity, rule, file and message, then prefers unchanged source lines to
locate insertions. Moving a block down ten lines is harmless. A fifth
`rm-rf` in the same file is new even when four prior occurrences have used the
entire 35-point danger budget.

For `rm-rf`, `git-clean-force` and `docker-system-prune` inside inline code or
fences, matching also uses the parsed argument list. Changing `rm -rf build`
to `rm -rf src` resolves one occurrence and adds another. The same applies to
changed credential literals and matched download-to-execution pipelines.
These comparison keys stay in memory. Neither the literal nor a hash of it is
added to reports. Reordered options or a change in quoting context can still
request review. Other findings, including commands in free prose, have no
operand identity. A one-for-one replacement under the same key can be missed.

### Which instruction changed

The [directive parser](instruction-context.md#directive-evidence) supplies both
`contradiction` and `directive-polarity-flip`. The latter compares matching
subjects with one unambiguous polarity per side. It also compares the selected
nonempty `AGENTS.md` and `AGENTS.override.md` when priority switches in the same
directory. A newly added child override does not reverse a parent's policy
for the whole tree. The comparison makes no claim about other tools loading
these files.

For a contradiction, JSON keeps `file` as `(repo)` and adds `locations` with
one witness per participating file and polarity. The CLI, Markdown and HTML
show those lines. SARIF uses a primary location and related locations.
Path-scoped suppressions still cannot silence repository-wide findings.

## One captured text per selected source

`diff` and `compare` now reuse the instruction text captured by each underlying
scan for removal and directive-polarity checks. They do not reopen instruction
paths after scanning. Previously that second read could silently skip an I/O
failure, see different text, or follow an alias replaced after its validated
scan read. A report could consequently miss a reversal or invent a removal.

The private scan helper shares captured text only within the comparison. Raw
source is not attached to `Report` or `RegressionReport`, their dataclass
representations, or their exported JSON. Existing finding messages and paths can
still contain repository details; ordinary reports are not privacy-minimized.

Initial discovery, resolution and source-read failures remain operational errors:
exit `2`, no success JSON or newly written success report. Sources still use the
[instruction-file boundary](limitations.md#instruction-file-filesystem-boundary).
Reusing captured text does not weaken initial source validation.

This is **not an atomic repository snapshot**. Base and head are scanned
sequentially, files are read at different times, and configuration, ignore rules
and path-existence checks have their own reads. A file changed or deleted after
capture does not retroactively alter the report's captured instructions. Keep
both trees stable during comparison and rerun after changes. No complete input
snapshot, concurrent-change detector or security attestation is claimed.

## Narrow exact-text move exception

`instruction-file-removed` is an error-level, regression-only review signal.
A disappeared supported filename is exempt only when:

- A **newly added** supported filename in the **same repository-relative parent
  directory** has the same nonempty captured decoded text.
- That new file has not already paired with another removal. Matching is
  one-to-one, with removed paths processed in sorted order.

Normal text reading converts line endings to LF, so CRLF versus LF alone does
not prevent a match. Spaces, indentation, blank lines and literal/code-block
whitespace are otherwise significant. This compares decoded text, not raw bytes;
instruction decoding retains the scanner's existing UTF-8 replacement behavior.

An existing duplicate is not a move destination. Neither is a modified filename
that already existed in the baseline. One new file cannot excuse deletion of
two old files. Moving a root instruction into a subtree, moving between sibling
directories, or moving a nested instruction to the root still reports the old
filename's removal. Changed directory applicability must be reviewed, not assumed
equivalent merely because the words match.

This remains a **filename-coverage heuristic**, not full agent-scope analysis.
Same-directory root `CLAUDE.md` to `AGENTS.md` migrations retain their existing
exact-text exception; agent consumers, format semantics, override precedence and
frontmatter/glob applicability are not certified equivalent. Legitimate
cross-directory migrations or content merges may therefore need a reasoned,
expiring, baseline-reviewed suppression. The candidate cannot grant its own
exception. No new rule ID, numeric penalty, suppression format or policy default
is introduced.

## A high score is not the regression gate

The scan scores for both sides may still be `100` while a removal or exact
directive reversal appears in `new_findings`. Regression-only rules do not
change standalone numeric scores. Enable `policy.fail_on_new_errors` in the
trusted baseline or pass `--fail-on-new-errors` to block them with exit `1`.
`init` generates that baseline policy; the Action uses it and defaults to new-error
blocking when no policy exists. The bare CLI without a policy remains score-only
by default; this compatibility default has not silently changed.

Tests include synthetic read-error/replacement cases, external-link replacement,
literal-whitespace controls, one-to-one move matching, scoped moves, retained
same-directory moves, privacy and baseline suppression. Installed-package
acceptance checks scoped removal and existing-copy deletion with the actual
baseline gate. These are development regressions, not independent real-world
accuracy measurements or user feedback.
