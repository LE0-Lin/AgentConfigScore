"""Compare locally available history and matched edits without checking out source."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from replay import SENTENCE, source
from agent_config_score.provenance import capture_tool_identity
from agent_config_score.regression import compare


def observe(path, old, new):
    with tempfile.TemporaryDirectory() as tmp:
        roots = Path(tmp) / "before", Path(tmp) / "after"
        for root, text in zip(roots, (old, new)):
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8")
        target = path.removesuffix("AGENTS.md") + "example.py" if path.endswith("AGENTS.md") else "src/main.py"
        if "frontend-" in path:
            target = "frontend/src/example.test.tsx"
        view, = compare(*roots, targets=[target]).directive_review["views"]
        return view


def mutations(text, match):
    positive = match["verb"].lower() == "always"
    body = match["body"]
    strong = "You must" if positive else "You must not"
    weak = "You should" if positive else "You should not"
    for case, replacement in [
        ("reword", f"{strong} {body}"),
        ("soften", f"{weak} {body}"),
        ("condition", f"If publishing, {strong.lower()} {body}"),
        ("operand", f"{weak} {body} in a different workspace"),
    ]:
        line = text.count("\n", 0, match.start()) + 1
        edited = text[:match.start()] + match["prefix"] + replacement + "." + text[match.end():]
        yield case, line, edited


def run(root, overrides):
    manifest = json.loads(Path(__file__).with_name("history.json").read_text(encoding="utf-8"))
    history, probes = [], []
    for repo, files in manifest.items():
        directory = overrides.get(repo, root / repo)
        for path, versions in files.items():
            if path.startswith("/") or ".." in path.split("/") or ":" in path or "\\" in path:
                raise ValueError("Expected a relative path")
            texts = [source(directory, v["commit"], path, v["blob"]) for v in versions]
            for index, (old, new) in enumerate(zip(texts, texts[1:])):
                view = observe(path, old, new)
                history.append({"repo": repo, "file": path, "pair": index, **view})
    inputs = json.loads(Path(__file__).with_name("inputs.json").read_text(encoding="utf-8"))
    for project, snapshot in inputs.items():
        repo = project.split("/")[1]
        if repo not in {"airflow", "PyRIT"}:
            continue
        for path, blob in snapshot["blobs"].items():
            text = source(overrides.get(repo, root / repo), snapshot["commit"], path, blob)
            for match in SENTENCE.finditer(text):
                for case, line, edited in mutations(text, match):
                    view = observe(path, text, edited)
                    hits = [c.get("reason", c["kind"]) for c in view["changes"] if c["base"]["line"] == line]
                    probes.append({"repo": repo, "file": path, "line": line, "case": case, "hits": hits})
    return {"source": capture_tool_identity().source_sha256, "history": history, "probes": probes,
            "history_counts": dict(Counter(c.get("reason", c["kind"]) for v in history for c in v["changes"])),
            "probe_counts": dict(Counter(p["case"] + "/" + ",".join(p["hits"]) for p in probes))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--checkout", action="append", default=[], help="Override a checkout with name=directory")
    args = parser.parse_args()
    print(json.dumps(run(args.root, dict(item.split("=", 1) for item in args.checkout)), indent=2))
