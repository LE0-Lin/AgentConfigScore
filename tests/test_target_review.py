"""File moves should preserve obligations only where the same profile can see them."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from agent_config_score.entrypoint import main
from agent_config_score.regression import compare, markdown_report
from agent_config_score.scopes import ScopeInputError

RULE = "Never push directly to `main`.\n"
COPILOT = ".github/instructions/build.instructions.md"


def scoped(pattern, body=RULE, extra=""):
    return f"---\napplyTo: '{pattern}'\n{extra}---\n{body}"


class TargetReviewTests(unittest.TestCase):
    def trees(self, before, after):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roots = Path(tmp.name) / "base", Path(tmp.name) / "head"
        for root, files in zip(roots, (before, after)):
            root.mkdir()
            for name, body in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
        return roots

    def views(self, before, after, *targets):
        report = compare(*self.trees(before, after), targets=list(targets or ["src/app.py"]))
        rows = report.to_dict()["directive_review"]["views"]
        return {(v["tool"], v["target"]): v for v in rows}

    def changes(self, before, after):
        return self.views(before, after)["agents", "src/app.py"]["changes"]

    def test_reformat_and_move_only_preserve_the_matching_subtree(self):
        before = {"AGENTS.md": RULE}
        after = {"src/AGENTS.md": "# Policy\n\n- **Do not** push directly to `main`!\n"}
        rows = self.views(before, after, "src/app.py", "src2/app.py", "src\\app.py")
        self.assertEqual(len(rows), 2)
        for path, kind in [("src/app.py", "moved"), ("src2/app.py", "scope_lost")]:
            change, = rows["agents", path]["changes"]
            self.assertEqual(change["kind"], kind)
            self.assertEqual(change["base"]["line"], 1)
            self.assertEqual(change["head"]["line"], 3)

    def test_copy_in_another_tool_does_not_preserve_coverage(self):
        rows = self.views({"AGENTS.md": RULE}, {"CLAUDE.md": RULE})
        change, = rows["agents", "src/app.py"]["changes"]
        self.assertEqual(change["kind"], "missing")
        self.assertEqual(change["also_in"], [{"tool": "claude", "file": "CLAUDE.md", "line": 1}])
        self.assertEqual(rows["claude", "src/app.py"]["head"]["active"], ["CLAUDE.md"])
        rows = self.views({"AGENTS.md": RULE}, {"lib/CLAUDE.md": RULE})
        self.assertEqual(rows["agents", "src/app.py"]["changes"][0]["also_in"], [])

    def test_many_losses_share_one_summary_but_keep_json_lines(self):
        body = "".join(f"Never edit module {i}.\n" for i in range(30))
        roots = self.trees({COPILOT: scoped("**", body)}, {COPILOT: scoped("web/**", body)})
        report = compare(*roots, targets=["src/main.py"])
        view, = report.directive_review["views"]
        self.assertEqual([c["base"]["line"] for c in view["changes"]], list(range(4, 34)))
        summary = markdown_report(report)
        self.assertIn("scope_lost", summary)
        self.assertIn("30 directives", summary)
        self.assertLess(summary.count(COPILOT), 4)

    def test_size_estimate_churn_does_not_create_new_size_findings(self):
        for count in (22000, 33000):
            body = "x" * count + "\n"
            roots = self.trees({"AGENTS.md": body + RULE}, {"AGENTS.md": body})
            report = compare(*roots)
            self.assertNotEqual(report.head.estimated_tokens, report.base.estimated_tokens)
            self.assertEqual(report.new_findings, [])
            self.assertEqual(report.resolved_findings, [])
        roots = self.trees({"AGENTS.md": "x" * 22000}, {"AGENTS.md": "x" * 33000})
        self.assertEqual([f.code for f in compare(*roots).new_findings], ["context-too-large"])

    def test_rewording_and_changed_operands_are_unresolved(self):
        base = {"AGENTS.md": "Intro\n" + RULE}
        for replacement in ["Avoid direct pushes to `main`.", "Never push directly to `MAIN`.",
                            "If possible, never push directly to `main`.", "You should avoid pushing to main."]:
            with self.subTest(replacement=replacement):
                change, = self.changes(base, {"AGENTS.md": "Intro\n" + replacement})
                self.assertEqual(change["kind"], "review")
                self.assertEqual(change["head"]["line"], 2)
        self.assertEqual(self.changes(base, {"AGENTS.md": "\nYou must not push directly to `main`."}), [])
        for replacement in ["", "> " + RULE, "```md\n" + RULE + "```", "# Examples\n" + RULE]:
            change, = self.changes(base, {"AGENTS.md": "Intro\n" + replacement})
            self.assertEqual(change["kind"], "missing")

    def test_ancestor_precedence_and_override_are_separate(self):
        before = {"AGENTS.md": RULE, "src/AGENTS.md": RULE.replace("Never", "Always")}
        after = {**before, "src/AGENTS.override.md": "# Local\n"}
        change, = self.changes(before, after)
        self.assertEqual(change["kind"], "reversed")
        self.assertEqual(change["base"]["file"], "src/AGENTS.md")
        self.assertEqual(change["head"]["file"], "AGENTS.md")
        self.assertEqual(self.changes(before, {**before, "src/AGENTS.override.md": "   "}), [])
        change, = self.changes({"AGENTS.md": RULE}, {"AGENTS.md": RULE, "AGENTS.override.md": "# Local"})
        self.assertEqual(change["kind"], "scope_lost")

    def test_wrapped_operand_changes_and_reflow(self):
        before = {"AGENTS.md": "- Never push directly\n  to `main`.\n"}
        self.assertEqual(self.changes(before, {"AGENTS.md": RULE}), [])
        change, = self.changes(before, {"AGENTS.md": "- Never push directly\n  to `release`.\n"})
        self.assertEqual(change["kind"], "review")
        self.assertEqual(change["base"]["line"], 1)
        for tail in ["\nNotes.", "- Notes.", "> Notes.", "## Notes", "```\nNotes\n```"]:
            body = "Never push directly\n" + tail
            self.assertEqual(self.changes({"AGENTS.md": body}, {"AGENTS.md": "Never push directly"}), [])

    def test_unchanged_unsupported_file_does_not_mask_proven_scope_change(self):
        unknown = ".github/instructions/unsupported.instructions.md"
        before = {COPILOT: scoped("**"), unknown: scoped("[ab]/**", "Use type hints.")}
        after = {**before, COPILOT: scoped("**/*.tsx")}
        row = self.views(before, after)["copilot", "src/app.py"]
        self.assertEqual(row["head"]["unknown"], [unknown])
        self.assertEqual(row["changes"][0]["kind"], "scope_lost")

    def test_mixed_edit_distinguishes_new_scope_from_new_prose(self):
        old = {COPILOT: scoped("**")}
        new = {COPILOT: scoped("**/*.tsx"), ".github/copilot-instructions.md": "Run tests."}
        row = self.views(old, new)["copilot", "src/app.py"]
        self.assertEqual(row["changes"][0]["kind"], "scope_lost")

    def test_unknown_and_ambiguous_evidence_cannot_prove_loss_or_retention(self):
        base = {"AGENTS.md": RULE}
        change, = self.changes(base, {**base, ".agentconfigscoreignore": "AGENTS.md\n"})
        self.assertEqual(change["kind"], "unknown")
        both = {"AGENTS.md": RULE + RULE.replace("Never", "Always")}
        self.assertEqual(self.changes(base, both)[0]["kind"], "conflict")
        self.assertEqual(self.changes(both, base), [])
        self.assertEqual(self.changes({"AGENTS.md": RULE * 2}, base), [])

    def test_copilot_comma_braces_exclusion_and_unknown(self):
        before = {COPILOT: scoped("app/**/*.{ts,tsx}, tests/**/*.py")}
        after = {COPILOT: scoped("app/**/*.ts")}
        rows = self.views(before, after, "app/a.ts", "app/a.tsx", "tests/sub/a.py", "docs/a.ts")
        for path in ("app/a.tsx", "tests/sub/a.py"):
            change, = rows["copilot", path]["changes"]
            self.assertEqual(change["kind"], "scope_lost")
            self.assertEqual(change["head"]["line"], 4)
        self.assertEqual(rows["copilot", "app/a.ts"]["retained"], 1)
        self.assertEqual(rows["copilot", "docs/a.ts"]["changes"], [])
        for pattern, extra, kind in [("**", 'excludeAgent: "coding-agent"\n', "scope_lost"),
                                     ("[ab]/**", "", "unknown"), ("**", "applyTo: '**'\n", "unknown"),
                                     ("**", "other: true\n", "unknown")]:
            row = self.views(before, {COPILOT: scoped(pattern, extra=extra)}, "app/a.ts")["copilot", "app/a.ts"]
            self.assertEqual(row["changes"][0]["kind"], kind)

    def test_same_profile_migration_glob_and_manual_selection(self):
        before = {".github/copilot-instructions.md": RULE}
        after = {COPILOT: scoped("**/*.py")}
        self.assertEqual(self.views(before, after)["copilot", "src/app.py"]["changes"][0]["kind"], "moved")
        cursor = ".cursor/rules/build.mdc"
        for pattern, kind in [("**/*.ts", "scope_lost"), ("", "unknown")]:
            rows = self.views({cursor: "---\nalwaysApply: true\n---\n" + RULE},
                              {cursor: f"---\nalwaysApply: false\nglobs: '{pattern}'\n---\n" + RULE})
            self.assertEqual(rows["cursor", "src/app.py"]["changes"][0]["kind"], kind)

    def test_separate_directory_profiles(self):
        before = {".claude/CLAUDE.md": RULE, "src/GEMINI.md": RULE}
        after = {"src/CLAUDE.md": RULE, "lib/GEMINI.md": RULE}
        rows = self.views(before, after)
        self.assertEqual(rows["claude", "src/app.py"]["changes"][0]["kind"], "moved")
        self.assertEqual(rows["gemini", "src/app.py"]["changes"][0]["kind"], "scope_lost")

    def test_cli_review_is_additive_private_and_does_not_change_the_gate(self):
        roots = self.trees({"AGENTS.md": "# Policy\n" + RULE}, {"AGENTS.md": "# Policy\n"})
        plain = compare(*roots).to_dict()
        self.assertNotIn("directive_review", plain)
        out = io.StringIO()
        args = ["compare", *map(str, roots), "--target", "src/app.py"]
        with contextlib.redirect_stdout(out):
            self.assertEqual(main([*args, "--json"]), 0)
        data = json.loads(out.getvalue())
        self.assertNotIn("push directly", json.dumps(data.pop("directive_review")))
        self.assertEqual(data, plain)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(args), 0)
        summary = markdown_report(compare(*roots, targets=["src/app.py"]))
        for text in [out.getvalue(), summary]:
            self.assertIn("AGENTS.md:2", text)
            self.assertIn("missing", text)
            self.assertNotIn("No active agent-config changes", text)
            self.assertNotIn("No regression", text)
        with self.assertRaises(ScopeInputError):
            compare(*roots, targets=["../other"])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([*args, "--target", "../other"]), 2)
