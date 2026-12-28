"""Replay first-parent edits from local Git repositories or verified raw Git blobs."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import tempfile

from agent_config_score.provenance import capture_tool_identity
from agent_config_score.regression import compare
from replay import source

HERE = Path(__file__).parent


def screen():
    with (HERE / "screen.tsv").open(encoding="utf-8") as data:
        for row in csv.DictReader(data, delimiter="\t"):
            name = row["file"]
            yield {"repo": row["project"], "targets": ["README.md"], "versions": [
                {"commit": row["parent"], "blobs": {name: row["before_blob"]}},
                {"commit": row["commit"], "blobs": {} if row["after_blob"] == "-" else {name: row["after_blob"]}},
            ]}


def read(root, repo, commit, file, oid, cache):
    if (not re.fullmatch(r"[0-9a-f]{40}", oid) or not re.fullmatch(r"[0-9a-f]{40}", commit)
            or not re.fullmatch(r"[\w./-]+", file) or file.startswith("/") or ".." in file.split("/")):
        raise ValueError("Invalid snapshot entry")
    if not cache:
        return source(root / repo.split("/")[1], commit, file, oid)
    raw = (root / oid).read_bytes()
    if hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != oid:
        raise ValueError(f"Unexpected blob for {file}")
    return raw.decode("utf-8").replace("\r\n", "\n")


def observe(case, root, cache):
    repo = case["repo"]
    with tempfile.TemporaryDirectory() as tmp:
        trees = [Path(tmp) / side for side in ("base", "head")]
        for tree, version in zip(trees, case["versions"]):
            tree.mkdir()
            for name, oid in version["blobs"].items():
                text = read(root, repo, version["commit"], name, oid, cache)
                destination = tree / name
                destination.parent.mkdir(exist_ok=True, parents=True)
                destination.write_text(text, encoding="utf-8")
        views = compare(*trees, targets=case["targets"]).directive_review["views"]
        result = {"repo": repo, "commit": version["commit"], "views": views}

        # Count copied lines separately. A skill is not a persistent AGENTS source.
        for name, oid in version.get("references", {}).items():
            skill = read(root, repo, version["commit"], name, oid, cache)
            old, new = [(tree / "AGENTS.md").read_text(encoding="utf-8") for tree in trees]
            removed = {s.strip() for s in old.splitlines() if len(s.strip()) >= 40 and s.strip() not in new}
            result.setdefault("copied_lines", {})[name] = sum(s in skill for s in removed)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Directory of project checkouts named by repository")
    parser.add_argument("--cache", action="store_true", help="Read raw files named by blob ID under root")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--screen", action="store_true", help="Run the broader root-file screen")
    selection.add_argument("--skills", action="store_true", help="Include repository skills on both sides")
    args = parser.parse_args()
    manifest = "skills.json" if args.skills else "transitions.json"
    cases = screen() if args.screen else json.loads((HERE / manifest).read_text(encoding="utf-8"))
    results = [observe(case, args.root, args.cache) for case in cases]
    counts = Counter(c.get("reason", c["kind"]) for r in results for v in r["views"] for c in v["changes"])
    print(json.dumps({"source": capture_tool_identity().source_sha256, "counts": counts, "results": results}, indent=2))
