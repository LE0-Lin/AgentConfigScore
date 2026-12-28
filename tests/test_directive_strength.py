"""Pair changes in obligations without inferring the intent of a whole policy."""
import unittest

from agent_config_score.regression import compare, markdown_report
import test_target_review as support


class StrengthTests(unittest.TestCase):
    trees = support.TargetReviewTests.trees

    def report(self, old, new):
        roots = self.trees({"AGENTS.md": old}, {"AGENTS.md": new})
        return compare(*roots, targets=["src/a.py"])

    def changes(self, old, new):
        return self.report(old, new).directive_review["views"][0]["changes"]

    def test_modal_pairs_with_same_action_and_subject(self):
        for hard, soft in [("Always", "You should"), ("You must", "You should always"),
                           ("Never", "You should never"), ("Do not", "You should not")]:
            with self.subTest(hard=hard):
                report = self.report(hard + " run `deploy`.", "New section.\n" + soft + " run `deploy`.")
                change, = report.directive_review["views"][0]["changes"]
                self.assertEqual(change["kind"], "weakened")
                self.assertEqual(change["head"]["line"], 2)
                self.assertIn("weakened", markdown_report(report))
                self.assertEqual(report.new_findings, [])

    def test_rephrasing_and_condition_reordering(self):
        for old, new in [
            ("Always run tests.", "You must always run the tests."),
            ("When publishing, you must run `lint`.", "Always run `lint` when publishing."),
            ("Never push changes unless approved.", "Unless approved, do not push changes."),
            ("If publishing, always run tests.", "If publishing,\nalways run tests."),
        ]:
            with self.subTest(new=new):
                self.assertEqual(self.changes(old, new), [])

    def test_soft_wrap_after_operator_keeps_obligation_and_location(self):
        hard = "- You must\n  run tests."
        self.assertEqual(self.changes("Always run tests.", hard), [])
        change, = self.changes(hard, "You should\nrun tests.")
        self.assertEqual(change["kind"], "weakened")
        report = self.report(hard, "# Policy\nYou must\nnot run tests.")
        self.assertEqual([(f.code, f.line) for f in report.new_errors], [("directive-polarity-flip", 2)])
        self.assertEqual(report.directive_review["views"][0]["changes"][0]["kind"], "reversed")
        for boundary in ["\n", "- ", "> ", "## ", "```\n"]:
            with self.subTest(boundary=boundary):
                self.assertEqual(self.changes("You must\n" + boundary + "run tests.", "Never run tests."), [])

    def test_scored_flip_respects_wrapped_condition(self):
        head = "If publishing,\nnever run tests."
        self.assertEqual(self.report("Always run tests.", head).new_errors, [])
        report = self.report("If publishing, always run tests.", head)
        self.assertEqual([(f.code, f.line) for f in report.new_errors], [("directive-polarity-flip", 2)])
        self.assertEqual(self.report("Always run tests.", "Never run tests\nif publishing.").new_errors, [])
        self.assertEqual(self.changes("Always run tests", "Always run tests\nIf publishing,\nnever ship changes."), [])

    def test_condition_delta_is_direction_neutral(self):
        rule = "Always run tests."
        conditional = "If publishing, always run tests."
        for old, new, reason in [
            (rule, conditional, "condition_added"),
            (conditional, rule, "condition_removed"),
            (conditional, "Unless publishing, always run tests.", "condition_changed"),
            (rule, "If possible,\nalways run tests.", "condition_added"),
            ("Tests must pass.", "All platform checks must pass.", "subject_changed"),
        ]:
            with self.subTest(new=new):
                change, = self.changes(old, "Other edits.\n" + new)
                self.assertEqual(change["kind"], "review")
                self.assertEqual(change["reason"], reason)
                self.assertIsNotNone(change["head"])

    def test_exact_matches_win_and_old_rules_cannot_share_one_rewrite(self):
        old = "If publishing, always run tests.\nWhen merging, always run tests."
        change, = self.changes(old, "When merging, always run tests.")
        self.assertEqual(change["kind"], "missing")
        changes = self.changes(old, "When deploying, always run tests.")
        self.assertEqual(len(changes), 2)
        self.assertTrue(all(c["kind"] == "review" and c["head"] is None for c in changes))

    def test_targeted_pairs_survive_reordering_and_unrelated_edits(self):
        old = "Always run tests.\nNever push to `main`."
        new = "If approved, never push to `main`.\nA note.\nYou should run tests."
        changes = self.changes(old, new)
        self.assertEqual([(c["kind"], c["head"]["line"]) for c in changes],
                         [("weakened", 3), ("review", 1)])

    def test_weakening_requires_preserved_polarity_actor_condition_and_operand(self):
        for new in ["You should not run `CI`.", "You should run `ci`.", "Reviewers should run `CI`.",
                    "If ready, you should run `CI`.", "You should run `CI` when approved.",
                    "Use `should run CI`.", "> You should run `CI`."]:
            with self.subTest(new=new):
                change, = self.changes("Always run `CI`.", new)
                self.assertIn(change["kind"], {"review", "missing"})
        self.assertEqual(self.changes("Always run tests.", "Always run tests.\nYou should run tests."), [])

    def test_other_profile_or_inactive_recommendation_is_not_a_replacement(self):
        roots = self.trees({"AGENTS.md": "Always run tests."},
                           {"CLAUDE.md": "You should run tests.", "lib/AGENTS.md": "You should run tests."})
        view = compare(*roots, targets=["src/a.py"]).directive_review["views"][0]
        self.assertEqual(view["changes"][0]["kind"], "missing")

    def test_advice_cannot_swallow_a_separate_prohibition(self):
        old = "Components should handle failures — never expose raw errors."
        change, = self.changes(old, "Components should handle failures.")
        self.assertEqual(change["base"]["line"], 1)
        self.assertEqual(self.changes(old, "Components should handle failures. Never expose raw errors."), [])
        rule = "For `src/ui` — never add widgets here."
        change, = self.changes(rule, rule.replace("src/ui", "src/system"))
        self.assertEqual(change["reason"], "subject_changed")

    def test_multiple_unmatched_conditions_cannot_reuse_advice(self):
        old = "Always run tests.\nIf publishing, always run tests."
        new = "You should run tests.\nWhen merging, always run tests."
        changes = self.changes(old, new)
        self.assertEqual(changes[0]["kind"], "weakened")
        self.assertEqual(changes[1]["reason"], "condition_changed")

    def test_replacement_location_is_a_lead_only_between_stable_anchors(self):
        old = "Setup.\n\nOld policy.\nNever import `legacy`.\nBuild steps.\nAlways run tests.\n\nEnd."
        new = "Intro.\nSetup.\nNew policy.\nLint blocks legacy imports.\nBuild steps.\nRun checks.\n\nEnd."
        changes = self.changes(old, new)
        self.assertEqual([(c["kind"], c["head"]["line"]) for c in changes], [("review", 4), ("review", 6)])
        for edited in (new.replace("New policy.\n", ""), new + "\nSetup."):
            self.assertIsNone(self.changes(old, edited)[0]["head"])

    def test_following_exception_changes_an_otherwise_retained_obligation(self):
        rule = "- Never edit generated files."
        amended = rule + " The only exception is `schema.json`."
        for before, after, reason in [
            (rule, amended, "condition_added"),
            (amended, rule, "condition_removed"),
            (amended, amended.replace("schema", "other"), "condition_changed"),
            (rule, rule + "\n  Exception: local builds.", "condition_added"),
        ]:
            with self.subTest(reason=reason):
                change, = self.changes(before, after)
                self.assertEqual((change["kind"], change["reason"]), ("review", reason))
                self.assertEqual(change["head"]["line"], 1)
        for tail in [" See `Exception: local builds`.", " Exceptions are logged.",
                     "\n- Exception: another topic.", "\n\nException: another topic.",
                     " Log failures. The only exception is `other`."]:
            self.assertEqual(self.changes(rule, rule + tail), [])

    def test_exception_reflow_preserves_condition_and_operator_location(self):
        rule = "- Never edit fixtures."
        for tail in ("**Exception:** local builds.", "Exception: use `must run` as a marker.",
                     "The only exception is when you must regenerate fixtures."):
            with self.subTest(tail=tail):
                wrapped = rule + "\n  " + tail
                change, = self.changes(rule, wrapped)
                self.assertEqual(change["reason"], "condition_added")
                self.assertEqual(self.changes(rule + " " + tail, wrapped), [])
        old = rule + "\n  Exception: you must regenerate fixtures."
        changed = old.replace("must", "should")
        weaker, = [c for c in self.changes(old, changed) if c["kind"] == "weakened"]
        self.assertEqual((weaker["base"]["line"], weaker["head"]["line"]), (2, 2))

    def test_modal_rewrite_with_relocated_literals_is_only_a_review_lead(self):
        old = "`docs` and `test` PRs must include an issue: `fixes #123`."
        new = "You should include an issue for `docs` and `test` PRs: `fixes #123`."
        change, = self.changes(old, "Introduction.\n" + new)
        self.assertEqual((change["kind"], change["reason"]), ("review", "possible_weakening"))
        self.assertEqual(change["head"]["line"], 2)
        for other in [new.replace("docs", "app"), new.replace("include", "exclude"),
                      new.replace("should", "should not"), new + "\n" + new.replace("issue", "link")]:
            change, = self.changes(old, other)
            self.assertNotEqual(change.get("reason"), "possible_weakening")
        change, = self.changes(old + "\n" + new, new)
        self.assertEqual(change["kind"], "missing")
        change, = self.changes("Developers must sign `manifest`.", "Bots should sign `manifest`.")
        self.assertNotEqual(change.get("reason"), "possible_weakening")
