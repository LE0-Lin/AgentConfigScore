"""A skill can explain a deletion without establishing persistent coverage."""
import json
import unittest
from unittest.mock import patch

import test_target_review as support
from agent_config_score.regression import compare, markdown_report

SKILL = ".agents/skills/build/SKILL.md"
HEADER = "---\nname: build\ndescription: Build packages\n---\n"
RULE = "Never publish `private.zip`.\n"
LINK = f"Read [build instructions]({SKILL}).\n"


class MigrationTests(unittest.TestCase):
    trees = support.TargetReviewTests.trees

    def view(self, before, after):
        report = compare(*self.trees(before, after), targets=["src/app.py"])
        return report.directive_review["views"][0]

    def test_added_skill_is_a_lead_not_persistent_coverage(self):
        roots = self.trees({"AGENTS.md": RULE}, {"AGENTS.md": LINK, SKILL: HEADER + RULE})
        report = compare(*roots, targets=["src/app.py"])
        view, = report.directive_review["views"]
        self.assertEqual(view["retained"], 0)
        change, = view["changes"]
        self.assertEqual((change["kind"], change["reason"]), ("review", "skill_only"))
        self.assertEqual(change["head"], {"file": SKILL, "line": 5})
        self.assertEqual(change["skill"]["reference"], {"file": "AGENTS.md", "line": 1})
        self.assertFalse(change["skill"]["matched_in_base"])
        self.assertIn(SKILL + ":5", markdown_report(report))
        self.assertNotIn("private.zip", json.dumps(report.directive_review))
        data = report.to_dict()
        del data["directive_review"]
        self.assertEqual(data, compare(*roots).to_dict())

    def test_last_agents_file_replaced_by_skill(self):
        for existing in (False, True):
            before = {"AGENTS.md": RULE}
            if existing:
                before[SKILL] = HEADER + RULE
            view = self.view(before, {SKILL: HEADER + RULE})
            change, = view["changes"]
            self.assertEqual(view["retained"], 0)
            self.assertEqual(change.get("reason"), "skill_only")
            self.assertEqual(change["head"], {"file": SKILL, "line": 5})
            self.assertEqual(change["skill"], {"reference": None, "matched_in_base": existing})

    def test_preexisting_copy_and_inactive_reference(self):
        before = {"AGENTS.md": RULE, SKILL: HEADER + RULE}
        after = {"AGENTS.md": "# Build", "lib/AGENTS.md": LINK, SKILL: HEADER + RULE}
        change, = self.view(before, after)["changes"]
        self.assertTrue(change["skill"]["matched_in_base"])
        self.assertIsNone(change["skill"]["reference"])

    def test_active_policy_wins(self):
        for replacement, expected in [(RULE, []), ("Always publish `private.zip`.", ["reversed"]),
                                      ("You should not publish `private.zip`.", ["weakened"])]:
            view = self.view({"AGENTS.md": RULE}, {"AGENTS.md": replacement, SKILL: HEADER + RULE})
            self.assertEqual([c["kind"] for c in view["changes"]], expected)

    def test_examples_weaker_rules_and_ignored_skills_do_not_match(self):
        for text in ["# Examples\n" + RULE, "> " + RULE, "If ready, " + RULE, "```\n" + RULE + "```",
                     RULE.replace("Never", "Always"), RULE.replace("Never", "You should not"),
                     RULE.replace("private", "public")]:
            change, = self.view({"AGENTS.md": RULE}, {"AGENTS.md": LINK, SKILL: HEADER + text})["changes"]
            self.assertNotIn("skill", change)
        change, = self.view({"AGENTS.md": RULE}, {"AGENTS.md": LINK, SKILL: HEADER + RULE,
                            ".agentconfigscoreignore": ".agents/**\n"})["changes"]
        self.assertNotIn("skill", change)

    def test_default_comparison_skips_skill_contents(self):
        roots = self.trees({"AGENTS.md": RULE}, {"AGENTS.md": LINK, SKILL: HEADER + RULE})
        from agent_config_score import scanner
        with patch.object(scanner, "_skill_index", side_effect=AssertionError):
            compare(*roots)

    def test_grouped_review_keeps_reference_and_destination(self):
        rules = "".join(f"Never remove artifact {i}.\n" for i in range(6))
        roots = self.trees({"AGENTS.md": rules}, {"AGENTS.md": LINK, SKILL: HEADER + rules})
        summary = markdown_report(compare(*roots, targets=["test.py"]))
        self.assertIn("6 directives", summary)
        self.assertIn(SKILL, summary)
        self.assertIn("referenced at AGENTS.md:1", summary)

    def test_conflicting_skill_does_not_supply_unambiguous_evidence(self):
        skill = HEADER + RULE + RULE.replace("Never", "Always")
        change, = self.view({"AGENTS.md": RULE}, {"AGENTS.md": LINK, SKILL: skill})["changes"]
        self.assertNotIn("skill", change)

    def test_skill_boundaries_and_ignore_policy(self):
        for files in [{SKILL: HEADER + RULE, ".agentconfigscoreignore": ".agents/\n"},
                      {"examples/" + SKILL: HEADER + RULE}, {SKILL: "x" * 262145 + "\n" + RULE}]:
            view = self.view({"AGENTS.md": RULE}, {"AGENTS.md": LINK, **files})
            self.assertNotIn("skill", view["changes"][0])

    def test_skill_alias_outside_tree_cannot_supply_evidence(self):
        base, head = self.trees({"AGENTS.md": RULE}, {"AGENTS.md": LINK})
        (head / SKILL).parent.mkdir(parents=True)
        try:
            (head / SKILL).symlink_to(base / "AGENTS.md")
        except OSError:
            self.skipTest("symlinks unavailable")
        review = compare(base, head, targets=["foo.py"]).directive_review
        self.assertNotIn("skill", review["views"][0]["changes"][0])

    def test_list_item_condition_must_be_prose_and_stand_alone(self):
        rest = "- Run checks.\n"
        for item in ["- See `deploy when ready`.\n", '- The example says "run if ready".\n',
                     "- Update docs when ready\n"]:
            suffix = "  and regenerate fixtures.\n" if item.endswith("ready\n") else ""
            self.assertEqual(self.view({"AGENTS.md": rest + item + suffix},
                                       {"AGENTS.md": rest + suffix})["changes"], [])

    def test_isolated_conditional_list_item_removal(self):
        item = "- Update API docs when endpoints change.\n"
        rest = "- Regenerate fixtures.\n"
        view = self.view({"AGENTS.md": item + rest}, {"AGENTS.md": rest})
        change, = view["changes"]
        self.assertEqual((change["kind"], change["reason"]), ("review", "removed_list_item"))
        self.assertEqual(change["base"]["line"], 1)
        for old, new in [(item + rest, rest + item), (item + rest, item.replace("API", "public") + rest),
                         (item * 2 + rest, item + rest), ("# Examples\n" + item + rest, "# Examples\n" + rest),
                         ("- Supported platforms\n" + rest, rest), ("- Versions\n" + rest, rest)]:
            self.assertEqual(self.view({"AGENTS.md": old}, {"AGENTS.md": new})["changes"], [])
