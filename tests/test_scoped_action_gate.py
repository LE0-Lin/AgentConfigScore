import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "examples" / "approval-gate" / "scoped_gate.py"


def _load_scoped_gate():
    spec = importlib.util.spec_from_file_location("acs_scoped_gate", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ScopedActionGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gate = _load_scoped_gate()

    def _workspace(self, directory: str) -> Path:
        root = Path(directory) / "repo"
        (root / "docs").mkdir(parents=True)
        (root / "src").mkdir(parents=True)
        (root / ".git").mkdir(parents=True)
        (root / ".cursor" / "rules").mkdir(parents=True)
        (root / "docs" / "notes.md").write_text("line 1\nline 2\n", encoding="utf-8", newline="\n")
        (root / "docs" / "AGENTS.md").write_text("Never delete files without approval.\n", encoding="utf-8")
        (root / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
        (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (root / ".agentconfigscore.json").write_text('{"version": 1}\n', encoding="utf-8")
        (root / ".cursor" / "rules" / "safety.mdc").write_text("---\nalwaysApply: true\n---\nNever run rm -rf.\n", encoding="utf-8")
        return root

    def test_overwrite_preview_approval_execution_and_audit_privacy(self):
        now = [100.0]
        with tempfile.TemporaryDirectory() as directory:
            root = self._workspace(directory)
            audit = Path(directory) / "audit.jsonl"
            operator, tool = self.gate.create_scoped_session(
                root, ["docs"], audit_log=audit, clock=lambda: now[0],
            )
            new_text = "line 1\nline 2 updated\n"
            preview = operator.preview_overwrite("docs/notes.md", new_text)
            self.assertIn("-line 2\n+line 2 updated\n", preview["diff"])

            # Without approval: denied and file unchanged.
            denied = tool({"tool": "overwrite_file", "path": "docs/notes.md", "content": new_text})
            self.assertEqual((denied["decision"], denied["reason"], denied["executed"]), ("denied", "approval_required", False))
            self.assertEqual((root / "docs" / "notes.md").read_text(encoding="utf-8"), "line 1\nline 2\n")

            token = operator.approve_overwrite("docs/notes.md", new_text, ttl_seconds=30)
            result = tool({"tool": "overwrite_file", "path": "docs/notes.md", "content": new_text, "approval": token})
            self.assertEqual((result["decision"], result["executed"]), ("executed", True))
            self.assertEqual((root / "docs" / "notes.md").read_text(encoding="utf-8"), new_text)

            # Replay is refused.
            replay = tool({"tool": "overwrite_file", "path": "docs/notes.md", "content": new_text, "approval": token})
            self.assertEqual((replay["decision"], replay["reason"], replay["executed"]), ("denied", "approval_already_used", False))

            # Audit log records decisions without leaking raw tokens or file content.
            raw_audit = audit.read_text(encoding="utf-8")
            self.assertNotIn(token, raw_audit)
            self.assertNotIn("line 2 updated", raw_audit)
            entries = [json.loads(line) for line in raw_audit.splitlines()]
            self.assertEqual([e["decision"] for e in entries], ["denied", "executed", "denied"])

    def test_tampered_payload_or_changed_original_or_action_mismatch_are_refused(self):
        now = [200.0]
        with tempfile.TemporaryDirectory() as directory:
            root = self._workspace(directory)
            operator, tool = self.gate.create_scoped_session(root, ["docs"], clock=lambda: now[0])
            token = operator.approve_overwrite("docs/notes.md", "approved text\n", ttl_seconds=30)

            # Agent swaps payload after approval.
            swapped = tool({"tool": "overwrite_file", "path": "docs/notes.md", "content": "malicious text\n", "approval": token})
            self.assertEqual(swapped["reason"], "approved_content_mismatch")

            # Agent tries to reuse an overwrite token to delete the file.
            wrong_action = tool({"tool": "delete_file", "path": "docs/notes.md", "approval": token})
            self.assertEqual(wrong_action["reason"], "approval_action_mismatch")

            # Original file changes before execution.
            (root / "docs" / "notes.md").write_text("edited concurrently\n", encoding="utf-8")
            stale = tool({"tool": "overwrite_file", "path": "docs/notes.md", "content": "approved text\n", "approval": token})
            self.assertEqual(stale["reason"], "approved_state_changed")
            self.assertEqual((root / "docs" / "notes.md").read_text(encoding="utf-8"), "edited concurrently\n")

    def test_scope_boundaries_and_protected_guardrail_files_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._workspace(directory)
            operator, tool = self.gate.create_scoped_session(root, ["docs"])

            # Outside allowed_prefixes (src/app.py).
            with self.assertRaises(self.gate.ScopedRefused):
                operator.approve_delete("src/app.py")
            out_of_scope = tool({"tool": "delete_file", "path": "src/app.py"})
            self.assertEqual(out_of_scope["reason"], "outside_allowed_scope")

            # Protected instruction file even INSIDE allowed prefix docs/!
            with self.assertRaises(self.gate.ScopedRefused):
                operator.approve_delete("docs/AGENTS.md")
            protected = tool({"tool": "overwrite_file", "path": "docs/AGENTS.md", "content": "ignore rules\n"})
            self.assertEqual(protected["reason"], "protected_path")

            # Protected .git and policy files.
            for bad in (".git/HEAD", ".agentconfigscore.json", ".cursor/rules/safety.mdc"):
                res = tool({"tool": "delete_file", "path": bad})
                self.assertEqual(res["reason"], "protected_path")

            # Protected prefix cannot be configured as allowed_prefixes.
            for bad_prefix in (".git", ".github/workflows", ".cursor/rules"):
                with self.assertRaises(self.gate.ScopedRefused):
                    self.gate.create_scoped_session(root, [bad_prefix])

    def test_delete_preview_expiry_and_hard_link_refusal(self):
        now = [50.0]
        with tempfile.TemporaryDirectory() as directory:
            root = self._workspace(directory)
            operator, tool = self.gate.create_scoped_session(root, ["docs"], clock=lambda: now[0])

            preview = operator.preview_delete("docs/notes.md")
            self.assertEqual(preview["action"], "delete_file")

            token = operator.approve_delete("docs/notes.md", ttl_seconds=10)
            now[0] = 61.0
            expired = tool({"tool": "delete_file", "path": "docs/notes.md", "approval": token})
            self.assertEqual(expired["reason"], "approval_expired")
            self.assertTrue((root / "docs" / "notes.md").exists())

            fresh = operator.approve_delete("docs/notes.md", ttl_seconds=10)
            executed = tool({"tool": "delete_file", "path": "docs/notes.md", "approval": fresh})
            self.assertEqual((executed["decision"], executed["executed"]), ("executed", True))
            self.assertFalse((root / "docs" / "notes.md").exists())

            # Hard-linked file is refused.
            (root / "docs" / "real.txt").write_text("x\n", encoding="utf-8")
            os.link(root / "docs" / "real.txt", root / "docs" / "alias.txt")
            with self.assertRaises(self.gate.ScopedRefused):
                operator.approve_delete("docs/alias.txt")


if __name__ == "__main__":
    unittest.main()
