"""Replay historical file pairs and isolated edits using only local Git objects."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from replay import source
from agent_config_score.regression import compare

SNAPSHOTS = json.loads(Path(__file__).with_name("inputs.json").read_text(encoding="utf-8"))
UI = "airflow-core/src/airflow/ui/AGENTS.md"
FRONTEND = ".github/instructions/frontend-style-guide.instructions.md"
COPILOT = ".github/copilot-instructions.md"
DEFS = ".github/instructions/onnx-defs.instructions.md"
DURABLE = "microsoft/agent-framework-durable-extension"
# The newer version is the pinned manifest blob.
HISTORY = [
    ("apache/airflow", UI, "bec35efeaa5276c19dff335caeaf7063bfd70df4", "85945317757a09f2aef05cc297ca76a78ac7f1df"),
    ("apache/airflow", "providers/AGENTS.md", "bec35efeaa5276c19dff335caeaf7063bfd70df4",
     "fd2cadb9700200c037d826978d66e5c4494d2ed1"),
    ("microsoft/PowerToys", COPILOT, "fc1307418ee752f6037ba74f9bf656f8ea7e18a0",
     "bb24140592498d37529bc5285660672c5eec99b1"),
    (DURABLE, "docs/features/durable-agents/AGENTS.md", "f72a5b729383c00265a21702e2f1bc97853cc5b9",
     "5db05ca235d3d23e57cb0df4f9d061750e6b04ac"),
    (DURABLE, "python/packages/azurefunctions/AGENTS.md", "35b4b78e3b08dd8a7594d1a41c20dd11187f9fcb",
     "ae74befa9dfe68d20ce9d9bcaea80f820ab737e9"),
]


def cases(root):
    def repo(project):
        return root / project.split("/")[1]

    def read(project, path):
        snapshot = SNAPSHOTS[project]
        return source(repo(project), snapshot["commit"], path, snapshot["blobs"][path])

    for project, path, commit, oid in HISTORY:
        old = source(repo(project), commit, path, oid)
        target = "src/app.ts" if path == COPILOT else path.removesuffix("AGENTS.md") + "example.py"
        head = {path: read(project, path)}
        if path == COPILOT:
            head["AGENTS.md"] = read(project, "AGENTS.md")
        yield "history/" + path, {path: old}, head, [target]

    name = "AGENTS.md"
    original = read("apache/airflow", name)
    base = {name: original}
    rule = "Never push directly to `main`.\n"
    if original.count(rule) != 1:
        raise ValueError("Airflow anchor changed")
    targets = ["providers/task.py", "dev/task.py"]
    for case, replacement in [
        ("delete", ""), ("reformat", "**Do not** push directly to `main`!\n"),
        ("paraphrase", "Avoid direct pushes to `main`.\n"),
        ("reverse", "Always push directly to `main`.\n"),
        ("move", ""), ("change-tool", ""),
    ]:
        head = {name: original.replace(rule, replacement)}
        if case == "move":
            head["providers/AGENTS.md"] = rule
        if case == "change-tool":
            head["CLAUDE.md"] = rule
        yield "airflow/" + case, base, head, targets

    guide = read("microsoft/PyRIT", FRONTEND)
    for pattern in ("ts", "[tj]s"):
        yield "pyrit/" + pattern, {FRONTEND: guide}, {FRONTEND: guide.replace("{ts,tsx}", pattern)}, [
            "frontend/src/Button.ts", "frontend/src/Button.tsx", "tests/a.py"]

    files = {p: read("onnx/onnx", p) for p in (COPILOT, DEFS, "CLAUDE.md")}
    narrowed = files[DEFS].replace("onnx/defs/**", "onnx/defs/math/**", 1)
    yield "onnx/narrow", files, {**files, DEFS: narrowed}, ["onnx/defs/math/a.cc", "onnx/defs/nn/a.cc"]
    for case, replacement in [("reflow", "new label names."), ("operand", "new label\ncolors.")]:
        edited = files[COPILOT].replace("new label\nnames.", replacement)
        yield "onnx/" + case, files, {**files, COPILOT: edited}, ["onnx/defs/math/a.cc"]


def measure(before, after, targets, legacy):
    with tempfile.TemporaryDirectory() as tmp:
        base, head = Path(tmp) / "base", Path(tmp) / "head"
        for root, sources in [(base, before), (head, after)]:
            for name, text in sources.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        report = compare(base, head, **({} if legacy else {"targets": targets}))
        row = {"delta": report.delta, "new": [f.code for f in report.new_findings]}
        if not legacy:
            row["also_in"] = [location for v in report.directive_review["views"]
                              for c in v["changes"] for location in c["also_in"]]
            row["views"] = {
                v["tool"] + "/" + v["target"]: dict(Counter(c["kind"] for c in v["changes"]))
                for v in report.directive_review["views"]
            }
        return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Parent of locally available repositories named by project")
    parser.add_argument("--legacy", action="store_true", help="Run the original comparison without target review")
    args = parser.parse_args()
    print(json.dumps({case: measure(a, b, targets, args.legacy) for case, a, b, targets in cases(args.root)}, indent=2))
