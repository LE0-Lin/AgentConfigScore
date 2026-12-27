"""Measure directive changes on pinned files from local Git object stores."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

from agent_config_score.provenance import capture_tool_identity
from agent_config_score.regression import compare
from agent_config_score.scanner import analyze

# Selection is independent of the scanner. Keep complete, short sentences only.
SENTENCE = re.compile(
    r"^(?P<prefix>(?:[-*] |\d+\. )?)(?P<verb>Always|Never|Do not) (?P<body>[A-Za-z][^.!?\n]{5,110})\.$",
    re.I | re.M,
)
POSITIVE = "## Packaging policy\n\nAlways run packaging checks.\n"
NEGATIVE = "Never run packaging checks.\n"


def source(repo, commit, path, oid):
    # Never fetch missing objects from a partial clone or check out third-party files.
    data = subprocess.check_output(
        ["git", "-C", str(repo), "cat-file", "blob", f"{commit}:{path}"],
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""},
    )
    if hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() != oid:
        raise ValueError(f"Unexpected Git blob for {path}")
    return data.decode("utf-8").replace("\r\n", "\n")


def observe(root, name, text):
    base, head = root / "base", root / "head"
    for side in (base, head):
        (side / name).parent.mkdir(parents=True, exist_ok=True)

    def changes(before, after, code="contradiction"):
        (base / name).write_text(before, encoding="utf-8")
        (head / name).write_text(after, encoding="utf-8")
        return [f.line for f in compare(base, head).new_findings if f.code == code]

    (base / name).write_text(text, encoding="utf-8")
    original = sum(f.code == "contradiction" for f in analyze(base).findings)
    result = {"original_conflicts": original, "source_edits": []}
    for match in SENTENCE.finditer(text):
        verb = "Never" if match["verb"].lower() == "always" else "Always"
        replacement = match["prefix"] + "**" + verb + "** " + match["body"] + "."
        changed = text[:match.start()] + replacement + text[match.end():]
        line = text.count("\n", 0, match.start()) + 1
        hits = changes(text, changed, "directive-polarity-flip")
        result["source_edits"].append({"line": line, "reported": hits})

    header = re.match(r"\A\ufeff?---\n.*?\n---\n", text, re.S)
    start = header.end() if header else 0
    for position in ("end", "start"):
        def place(section, position=position):
            if position == "end":
                return text.rstrip() + "\n\n" + section
            return text[:start] + section + "\n" + text[start:]

        before = place(POSITIVE)
        after = POSITIVE.replace("Always", "Never")
        result[position] = {
            "fenced": bool(changes(before, place(POSITIVE + "\n```md\n" + NEGATIVE + "```\n"))),
            "quoted": bool(changes(before, place(POSITIVE + "\n> " + NEGATIVE))),
            "active": bool(changes(before, place(POSITIVE + "\n" + NEGATIVE))),
            "flip": changes(before, place(after), "directive-polarity-flip"),
            "bold_flip": changes(before, place(after.replace("Never", "**Never**")), "directive-polarity-flip"),
        }
    return result


def replay(checkouts):
    inputs = json.loads(Path(__file__).with_name("inputs.json").read_text(encoding="utf-8"))
    rows = []
    for project, snapshot in inputs.items():
        repo = checkouts[project.split("/")[1]]
        for name, oid in snapshot["blobs"].items():
            if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts or ":" in name or "\\" in name:
                raise ValueError("Expected a repository-relative path")
            text = source(repo, snapshot["commit"], name, oid)
            with tempfile.TemporaryDirectory() as folder:
                row = observe(Path(folder), name, text)
                rows.append({"project": project, "file": name, **row})
    edits = [edit for row in rows for edit in row["source_edits"]]
    summary = {
        "documents": len(rows),
        "original_conflicts": sum(row["original_conflicts"] for row in rows),
        "source_edits": len(edits),
        "source_edits_located": sum(edit["line"] in edit["reported"] for edit in edits),
    }
    for position in ("start", "end"):
        summary[position] = {
            probe: sum(bool(row[position][probe]) for row in rows)
            for probe in ("fenced", "quoted", "active", "flip", "bold_flip")
        }
    return {"tool": capture_tool_identity().to_dict(), "summary": summary, "cases": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Parent of local repositories named by project, e.g. root/airflow")
    parser.add_argument("--checkout", action="append", default=[], help="Local directory override, e.g. airflow=/src/af")
    args = parser.parse_args()
    paths = {child.name: child for child in args.root.iterdir() if child.is_dir()}
    for value in args.checkout:
        project, directory = value.split("=", 1)
        paths[project] = Path(directory)
    print(json.dumps(replay(paths), indent=2))
