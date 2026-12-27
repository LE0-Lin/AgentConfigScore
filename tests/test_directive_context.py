"""Paired policy edits with Markdown and source-location controls."""
import json
import tempfile
import unittest
from pathlib import Path

from agent_config_score.regression import compare, markdown_report
from agent_config_score.sarif import sarif_report
from agent_config_score.scanner import analyze, analyze_cursor_scope


class DirectiveContextTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base, self.head = (Path(directory.name) / side for side in ("base", "head"))

    def write(self, root, text, name="AGENTS.md"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def conflicts(self):
        return [f for f in analyze(self.head).findings if f.code == "contradiction"]

    def test_documentation_is_not_an_opposing_policy_or_a_reversal(self):
        for example in (
            "```markdown\n{}\n```", "~~~\n{}\n~~~", "> {}", "    {}", "# {}",
            "<!--\n{}\n-->", "## Examples\n{}\n## Policy", "Old rule: `{}`",
            'The example says "{}"', "See ``{}\nacross lines``.",
        ):
            with self.subTest(example=example):
                old, new = (example.format(verb + " run tests.") for verb in ("Always", "Never"))
                self.write(self.base, old)
                self.write(self.head, new)
                self.assertEqual(compare(self.base, self.head).new_errors, [])
                self.write(self.head, "Always run tests.\n\n" + new)
                self.assertEqual(self.conflicts(), [])

    def test_frontmatter_description_cannot_cancel_a_real_flip(self):
        for name, metadata in ((".cursor/rules/build.mdc", "alwaysApply: true"),
                               (".github/instructions/build.instructions.md", 'applyTo: "**/*.py"')):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                base, head = Path(tmp) / "base", Path(tmp) / "head"
                header = f"---\ndescription: Always run tests.\n{metadata}\n---\n"
                self.write(base, header + "Always run tests.\n", name)
                self.write(head, header + "Never run tests.\n", name)
                report = compare(base, head)
                self.assertEqual(report.head.score, 100)
                self.assertEqual([(f.file, f.line) for f in report.new_errors
                                  if f.code == "directive-polarity-flip"], [(name, 5)])

    def test_presentation_changes_do_not_hide_flips_or_create_them(self):
        self.write(self.base, "Always run `pytest -q`.\n")
        for template in ("- **{}** run `pytest -q`.", "1. __{} run `pytest -q`.__",
                         "You {} run `pytest -q`.", "{} run `pytest -q`."):
            for op in ("Must", "Must not", "Never"):
                with self.subTest(template=template, op=op):
                    self.write(self.head, "# Policy\n" + template.format(op))
                    report = compare(self.base, self.head)
                    expected = [] if op == "Must" else [("directive-polarity-flip", 2)]
                    self.assertEqual([(f.code, f.line) for f in report.new_errors], expected)
                    self.assertEqual(report.delta, 0)

    def test_inline_examples_do_not_swallow_active_sentence_on_same_line(self):
        self.write(self.head, "Always run tests.\nExample: `Always use tabs.` Never run tests.\nNever use tabs.")
        conflicts = self.conflicts()
        self.assertEqual(len(conflicts), 1)
        self.assertIn("run tests", conflicts[0].message)

    def test_article_folding_only_applies_to_standalone_prose_words(self):
        self.write(self.base, "Always run the tests.")
        self.write(self.head, "Never run tests.")
        self.assertEqual([f.code for f in compare(self.base, self.head).new_errors], ["directive-polarity-flip"])
        self.write(self.head, "Always edit a.py.\nNever edit the.py.")
        self.assertEqual(self.conflicts(), [])

    def test_distinct_conditions_and_subjects_are_not_a_shared_policy(self):
        for first, second in (
            ("On Windows, always use PowerShell.", "On Linux, never use PowerShell."),
            ("If online, always update dependencies.", "If offline, never update dependencies."),
            ("Test clients must use credentials.", "Production clients must not use credentials."),
            ("`api.py` must use type hints.", "`conftest.py` must not use type hints."),
        ):
            with self.subTest(first=first):
                self.write(self.base, first)
                self.write(self.head, second)
                self.assertEqual(compare(self.base, self.head).new_errors, [])
                self.write(self.head, first + "\n" + second)
                self.assertEqual(self.conflicts(), [])

    def test_same_condition_still_has_a_witness_and_a_flip(self):
        first = "On Linux, always run tests."
        second = "On Linux, **never** run tests."
        self.write(self.base, first)
        self.write(self.head, second)
        flip, = compare(self.base, self.head).new_errors
        self.assertEqual(flip.code, "directive-polarity-flip")
        self.assertIn("on linux", flip.message)
        self.write(self.head, first + "\n" + second)
        self.assertEqual(len(self.conflicts()), 1)

    def test_cursor_signals_preserve_the_qualifying_subject(self):
        header = "---\nalwaysApply: true\n---\n"
        self.write(self.head, header + "On Windows, always use tabs.", ".cursor/rules/a.mdc")
        self.write(self.head, header + "On Linux, never use tabs.", ".cursor/rules/b.mdc")
        self.assertEqual(analyze_cursor_scope(self.head, ["src/app.py"])["opposing_directives"], [])

    def test_comment_inside_inline_code_does_not_open_a_comment_block(self):
        self.write(self.head, "The comment syntax starts with `<!--`.\nAlways run tests.\nNever run tests.")
        self.assertEqual(len(self.conflicts()), 1)

    def test_dotted_names_and_long_bodies_do_not_share_a_truncated_key(self):
        for a, b in (("edit docs/api.md", "edit docs/api.txt"), ("use `v1.2`", "use `v1.3`"),
                     ("edit `a.py`", "edit `b.py`"), ("use `the`", "use `an`"),
                     ("check " * 21 + "server", "check " * 21 + "client")):
            with self.subTest(a=a, b=b):
                self.write(self.head, f"Always {a}.\nNever {b}.")
                self.assertEqual(self.conflicts(), [])
                self.write(self.base, f"Always {a}.")
                self.write(self.head, f"Never {b}.")
                self.assertEqual(compare(self.base, self.head).new_errors, [])

    def test_same_file_and_cross_tool_conflicts_supply_real_witnesses(self):
        self.write(self.base, "Always update docs/api.md.")
        self.write(self.head, "Intro\nAlways update docs/api.md.")
        self.write(self.head, "# Style\n\nNever update docs/api.md.", "docs with spaces/CLAUDE.md")
        report = compare(self.base, self.head)
        finding, = report.new_errors
        self.assertEqual(finding.file, "(repo)")
        self.assertIn("docs/api.md", finding.message)
        self.assertIn("AGENTS.md:2", markdown_report(report))
        self.assertIn("docs with spaces/CLAUDE.md:3", markdown_report(report))
        result, = [r for r in sarif_report(report.head)["runs"][0]["results"] if r["ruleId"] == "contradiction"]
        locations = result["locations"] + result["relatedLocations"]
        self.assertEqual([(loc["physicalLocation"]["artifactLocation"]["uri"],
                           loc["physicalLocation"]["region"]["startLine"]) for loc in locations],
                         [("AGENTS.md", 2), ("docs%20with%20spaces/CLAUDE.md", 3)])
        self.write(self.base, "Always update docs/api.md.\n")
        self.write(self.base, "Never update docs/api.md.", "docs with spaces/CLAUDE.md")
        shifted = compare(self.base, self.head)
        self.assertFalse(shifted.new_errors or shifted.resolved_findings)

    def test_real_witnesses_respect_agents_precedence_and_ignore_duplicates(self):
        self.write(self.head, "Always run tests.\n" * 12)
        self.write(self.head, "Never run tests.", "pkg/AGENTS.md")
        self.write(self.head, "Never run tests.", "CLAUDE.md")
        conflict, = self.conflicts()
        self.assertNotIn("pkg/AGENTS.md", conflict.message)
        self.assertEqual(len(conflict.to_dict()["locations"]), 2)
        self.write(self.head, "Always run tests.\nNever run tests.")
        self.assertEqual(len(self.conflicts()), 1)

    def test_credentials_inside_a_directive_never_reach_messages(self):
        token = "sk-" + "q" * 30
        self.write(self.base, f"Always use {token}.")
        self.write(self.head, f"Never use {token}.")
        for other in ("", f"\nAlways use {token}."):
            with self.subTest(conflict=bool(other)):
                self.write(self.head, f"Never use {token}." + other)
                report = compare(self.base, self.head)
                self.assertTrue(any(f.code == "openai-key" for f in report.head.findings))
                self.assertNotIn(token, json.dumps(report.to_dict()))
                self.assertNotIn(token, markdown_report(report))

    def test_cursor_and_scored_scan_agree_on_dotted_subjects_and_examples(self):
        header = "---\nalwaysApply: true\n---\n"
        self.write(self.head, header + "Always edit docs/api.md.", ".cursor/rules/a.mdc")
        self.write(self.head, header + "Example: `Never edit docs/api.md.`\nNever edit docs/api.txt.",
                   ".cursor/rules/b.mdc")
        self.assertEqual(analyze_cursor_scope(self.head, ["src/app.py"])["opposing_directives"], [])
        self.assertEqual(self.conflicts(), [])
