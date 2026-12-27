"""Time complete warm scans on generated trees. No timing thresholds."""
import json
import platform
import statistics
import tempfile
import time
from pathlib import Path

from agent_config_score.provenance import capture_tool_identity
from agent_config_score.scanner import analyze


def measure(root, text):
    (root / "AGENTS.md").write_text(text, encoding="utf-8")
    report = analyze(root)
    samples = []
    for _ in range(5):
        start = time.perf_counter()
        repeated = analyze(root)
        samples.append(round(1000 * (time.perf_counter() - start), 2))
        if repeated.findings != report.findings:
            raise ValueError("Findings changed on an unchanged fixture")
    return {"findings": len(report.findings), "ms": samples, "median_ms": statistics.median(samples)}


def main():
    result = {"tool": capture_tool_identity().source_sha256,
              "python": platform.python_version(), "os": platform.system()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for n in (100, 300, 600):
            result[f"pairs_{n}"] = measure(root, "Always run release tests.\nNever run release tests.\n" * n)
        for i in range(100):
            package = root / "pkg" / str(i)
            package.mkdir(parents=True)
            for j in range(100):
                (package / f"f{j}.py").touch()
        for n in (0, 300):
            text = "Run tests.\n" + "".join(f"Read `docs/m{i}.md`.\n" for i in range(n))
            result[f"missing_{n}"] = measure(root, text)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
