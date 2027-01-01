"""Review-only local/CI gate; no downloading, live API probes, encoders or publishing."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SCOPE = "tools/museum-audit/"
MIN_TESTS = 98
MAX_PACK_KIB = 32 * 1024


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def git_value(repo, *args):
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], env=env
    ).decode("utf-8").strip()


def verify_ci_checkout(repo, expected_sha):
    """Git metadata and materialized-file guards; never read unrelated file contents."""
    require(bool(expected_sha), "GITHUB_SHA required for CI checkout validation")
    require(git_value(repo, "rev-parse", "HEAD") == expected_sha,
            "Checkout does not match triggering commit")
    require(git_value(repo, "rev-list", "--count", "HEAD") == "1",
            "Expected shallow single-commit checkout")
    require(git_value(repo, "config", "--bool", "core.sparseCheckout") == "true",
            "Sparse checkout not enabled")
    patterns = git_value(repo, "sparse-checkout", "list").splitlines()
    require([p.strip() for p in patterns if p.strip()] == ["/" + SCOPE],
            "Sparse scope is not restricted to the audit tools")
    require(git_value(repo, "config", "--get", "remote.origin.partialclonefilter") == "blob:none",
            "Expected blob:none partial fetch")
    require(git_value(repo, "config", "--bool", "remote.origin.promisor") == "true",
            "Expected a promisor/partial repository")
    tracked = git_value(repo, "ls-files", "-t", "-z").split("\0")
    checked = [x[2:] for x in tracked if x and x[0] != "S"]
    require(bool(checked) and all(p.startswith(SCOPE) for p in checked),
            "Unexpected non-sparse tracked path")
    # Detect materialized unrelated files, without reading their content.
    for folder, dirs, files in os.walk(repo, followlinks=False):
        if Path(folder) == repo:
            dirs[:] = [name for name in dirs if name != ".git"]
        for name in dirs + files:
            child = Path(folder) / name
            require(not child.is_symlink(), "Unexpected symlink")
        for name in files:
            path = (Path(folder) / name).relative_to(repo).as_posix()
            require(path.startswith(SCOPE), "Materialized path outside audit tools")
    sizes = dict(x.split(": ", 1) for x in git_value(repo, "count-objects", "-v").splitlines()
                 if ": " in x)
    require(int(sizes["size"]) + int(sizes["size-pack"]) <= MAX_PACK_KIB,
            "Git objects exceed small checkout budget")
    print("Verified single-commit blob:none checkout and audit-only materialized paths")


def run_tests():
    suite = unittest.defaultTestLoader.discover(str(HERE), pattern="test_*.py")
    count = suite.countTestCases()
    require(count >= MIN_TESTS, "Missing expected offline test cases")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    require(result.wasSuccessful() and result.testsRun == count and not result.skipped,
            "Offline tests failed, were skipped, or did not all run")
    print(f"Offline gate accepted {result.testsRun} tests")


def verify_report(report):
    require(report["next_gate_counts"] ==
            {"hold_private_evidence": 2, "human_validation_only": 1},
            "Unexpected candidate intake distribution")
    by_id = {x["id"]: x for x in report["results"]}
    require(set(by_id) == {"withheld-generic", "original-online", "ready-for-a-person"}
            and len(report["results"]) == len(by_id), "Unexpected candidate set")
    expected = {"withheld-generic": "hold_private_evidence",
                "original-online": "hold_private_evidence",
                "ready-for-a-person": "human_validation_only"}
    for ident, gate in expected.items():
        row = by_id[ident]
        require(row["next_gate"] == gate, "Unexpected intake result")
        require(row["public_submit_authorized"] is False and row["media_fetched"] is False,
                "Audit must not grant publication or fetch media")
        require(row["input_errors"] == [], "Fixture schema regressed")
    require("not_an_internet_meme" in by_id["withheld-generic"]["museum_fit"]["reasons"],
            "Subject fit gate regressed")
    require("creator_original_available" in by_id["original-online"]["museum_fit"]["reasons"],
            "Creator/source gate regressed")
    require(report["snapshot"]["status"] == "claims_for_declared_date_only"
            and report["snapshot"]["live_repository_checked"] is False,
            "Snapshot scope regression")
    require(report["public_metadata_probes"] == [], "Unexpected external metadata probe")


def run_cli():
    with tempfile.TemporaryDirectory(prefix="museum-review-") as td:
        out = Path(td) / "report.json"
        # Fixed repository fixture only. No caller-supplied source or probe flag.
        subprocess.run([sys.executable, str(HERE / "sourcecheck.py"),
                        "--config", str(HERE / "examples/config.json"),
                        "--candidates", str(HERE / "examples/fit-candidates.json"),
                        "--output", str(out)], cwd=HERE, check=True)
        verify_report(json.loads(out.read_text("utf-8")))
        strict = Path(td) / "strict-report.json"
        subprocess.run([sys.executable, str(HERE / "sourcecheck.py"),
                        "--config", str(HERE / "examples/config.json"),
                        "--candidates", str(HERE / "examples/review-candidates.json"),
                        "--output", str(strict), "--review-queue"], cwd=HERE, check=True)
        q=json.loads(strict.read_text("utf8"))
        require(q["review_queue"]["counts"]=={"human_evidence_review_only":1,"declaration_conflict_review":1,
                                              "declared_outside_scope":1,"evidence_needed":1},
                "Strict queue classification drift")
        require(q["next_gate_counts"]=={"hold_private_evidence":3,"human_validation_only":1},
                "Strict queue cannot bypass intake")
        require(not q["public_metadata_probes"] and all(
            not x["public_submit_authorized"] and not x["media_fetched"] for x in q["results"]),
                "Strict queue must not access media or grant authorization")
    print("Offline CLI acceptance passed (0 authorizations, 0 media fetches, 0 probes)")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--verify-ci-checkout", action="store_true",
                      help="Require exact CI SHA, shallow partial fetch and sparse checkout")
    if args.parse_args().verify_ci_checkout:
        verify_ci_checkout(HERE.parent.parent, os.getenv("GITHUB_SHA"))
    run_tests()
    run_cli()


if __name__ == "__main__":
    main()
