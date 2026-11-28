"""Evaluation environment, experiment reproduction, test execution and Archi verification (Checkpoint 5).

Every result here comes from executing the existing runners, the existing test
suite and (if available) Archi's command line in this environment. Nothing is
taken from previously reported numbers.
"""

import importlib.metadata
import json
import platform
import plistlib
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

from fingerprint import sha256_of

ROOT = Path(__file__).resolve().parent.parent

EXPERIMENTS = {
    "exp-01": {"runner": "run_experiment.py",
               "spec": "experiments/exp-01-removed-serving-relationship.yml",
               "committed": "output/experiments/exp-01-removed-serving-relationship",
               "evaluation": "baseline-comparison.json"},
    "exp-02": {"runner": "run_feedback_experiment.py",
               "spec": "experiments/exp-02-dependency-conformance.yml",
               "committed": "output/experiments/exp-02-dependency-conformance",
               "evaluation": "discrepancy-evaluation.json"},
    "exp-03": {"runner": "run_proposal_experiment.py",
               "spec": "experiments/exp-03-corrective-proposals.yml",
               "committed": "output/experiments/exp-03-corrective-proposals",
               "evaluation": "proposal-evaluation.json"},
    "exp-04": {"runner": "run_feedback_loop_experiment.py",
               "spec": "experiments/exp-04-architectural-feedback-loop.yml",
               "committed": "output/experiments/exp-04-architectural-feedback-loop",
               "evaluation": "feedback-loop-evaluation.json"},
}
# Written only when Archi is passed to the runner; verified separately.
OPTIONAL_OUTPUTS = {"exp-04": ["corrected/corrected-archi-verification.json"]}
ARCHI = Path("/Applications/Archi.app/Contents/MacOS/Archi")


def _run(command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, cwd=ROOT, **kwargs)


# --- Environment ------------------------------------------------------------------

def describe_implementation(impl):
    """One-line console description of evaluated_implementation()."""
    if impl["base_commit"] is None:
        return (f"implementation without git metadata ({impl['git_metadata']['reason']}; "
                "working-tree status unknown)")
    return (f"{impl['base_commit'][:12]} (+{len(impl['working_tree_changes'] or [])} "
            "working-tree change(s))")


def _archi_version():
    plist = ARCHI.parent.parent / "Info.plist"
    if not plist.exists():
        return None
    with open(plist, "rb") as f:
        return plistlib.load(f).get("CFBundleShortVersionString")


SOURCE_PATTERNS = ("*.py", "*.yml", "pyproject.toml", "uv.lock")
SOURCE_EXCLUDED_DIRS = {".git", ".venv", "output", "research-baselines", "__pycache__",
                        ".pytest_cache"}


def current_sources(root=ROOT):
    """sha256 of every current source and configuration file (outputs, the historical
    baselines and environments excluded). Identifies the evaluated implementation also when
    no git metadata is available."""
    root = Path(root)
    files = sorted({p for pattern in SOURCE_PATTERNS for p in root.rglob(pattern)
                    if p.is_file() and not SOURCE_EXCLUDED_DIRS & set(p.relative_to(root).parts)})
    digests = {str(p.relative_to(root)): sha256_of(p) for p in files}
    from fingerprint import content_fingerprint
    return {"files": len(digests), "fingerprint": content_fingerprint(digests),
            "sha256": digests}


def evaluated_implementation(root=ROOT):
    """Current checkout provenance. Without usable git metadata (source archive, or an
    enclosing repository that is not this artefact) every git field is null and marked
    unavailable; it is never reported as a clean working tree."""
    from evaluation.baselines import git_is_shallow, git_repository
    root = Path(root)
    available, reason = git_repository(root)
    note = ("The evaluated implementation is the base commit plus the working-tree "
            "changes listed (when the evaluation runs before they are committed). The "
            "commit containing this evaluation is reported separately, not here.")
    if not available:
        return {"base_commit": None, "base_commit_subject": None, "working_tree_changes": None,
                "git_metadata": {"available": False, "reason": reason, "shallow": None},
                "note": "Git metadata unavailable: base commit and working-tree status are "
                        "unknown (not clean). The implementation is identified by the sha256 "
                        "of its current sources (current_sources)."}

    def git(*args):
        process = subprocess.run(["git", *args], capture_output=True, text=True, cwd=root)
        return process.stdout.strip() if process.returncode == 0 else None
    # Not git(): stripping the whole output would drop the leading status column of the
    # first line (" M path") and shift its path by one character (fixed in Checkpoint 6C).
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                            capture_output=True, text=True, cwd=root)
    changed = [line[3:] for line in (status.stdout if status.returncode == 0 else "").splitlines()
               if line and not line.endswith(".DS_Store")
               and not line[3:].startswith("output/evaluation")]
    return {
        "base_commit": git("rev-parse", "HEAD"),
        "base_commit_subject": git("log", "-1", "--format=%s"),
        "working_tree_changes": None if status.returncode else [
            {"path": p, "sha256": sha256_of(root / p) if (root / p).is_file() else None}
            for p in sorted(changed)],
        "git_metadata": {"available": True, "reason": None, "shallow": git_is_shallow(root)},
        "note": note,
    }


def record_environment(paths, root=ROOT):
    """paths: name -> file, fingerprinted as inputs of the evaluation."""
    root = Path(root)
    uv = _run(["uv", "--version"]) if _which("uv") else None
    return {
        "evaluated_implementation": evaluated_implementation(root),
        "current_sources": current_sources(root),
        "python": {"version": platform.python_version(),
                   "implementation": platform.python_implementation(),
                   "executable": Path(sys.executable).name},
        "platform": {"system": platform.system(), "release": platform.release(),
                     "machine": platform.machine(), "mac_ver": platform.mac_ver()[0] or None},
        "uv": uv.stdout.strip() if uv and uv.returncode == 0 else None,
        "dependencies": {name: _version(name) for name in ("pyyaml", "pytest")},
        "lockfile": {"file": "uv.lock", "sha256": sha256_of(root / "uv.lock")},
        "archi": {"executable": str(ARCHI), "available": ARCHI.exists(),
                  "version": _archi_version()},
        "inputs": {name: {"file": str(p), "sha256": sha256_of(root / p)}
                   for name, p in sorted(paths.items())},
        "timestamps": _timestamps(),
    }


def _which(name):
    return _run(["which", name]).returncode == 0


def _version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _timestamps():
    spec = yaml.safe_load((ROOT / EXPERIMENTS["exp-04"]["spec"]).read_text(encoding="utf-8"))
    f = spec["feedback"]
    return {"analytical_replay_time": spec["shared"]["as_of"],
            "initial_validation_time": f["initial_validation_at"],
            "review_time": f["simulated_review"]["reviewed_at"],
            "application_time": f["applied_at"],
            "note": "Fixed in the experiment specifications; no wall-clock time enters any "
                    "experimental output."}


# --- Experiments ------------------------------------------------------------------

def run_experiment(name, out_dir):
    e = EXPERIMENTS[name]
    process = _run([sys.executable, e["runner"], e["spec"], "--output-dir", str(out_dir)],
                   timeout=1200)
    summary = next((line for line in process.stdout.splitlines()
                    if "expected outcome(s) met" in line), None)
    met = re.match(r"(\d+)/(\d+)", summary or "")
    return {"command": f"python {e['runner']} {e['spec']} --output-dir <scratch>",
            "exit_code": process.returncode,
            "checks_met": int(met.group(1)) if met else None,
            "checks_total": int(met.group(2)) if met else None,
            "stderr_tail": process.stderr.strip().splitlines()[-3:]}


def _files(directory):
    return {str(p.relative_to(directory)): p for p in sorted(Path(directory).rglob("*"))
            if p.is_file() and p.name != ".DS_Store"}


def _semantic(path):
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if path.suffix == ".archimate":
        return ET.canonicalize(from_file=str(path), strip_text=True)
    return path.read_bytes()


def compare_directories(a, b):
    """Byte-level and semantic (parsed JSON, canonical XML) comparison of two
    output directories."""
    fa, fb = _files(a), _files(b)
    common = sorted(set(fa) & set(fb))
    byte_diff = [n for n in common if fa[n].read_bytes() != fb[n].read_bytes()]
    semantic_diff = [n for n in byte_diff if _semantic(fa[n]) != _semantic(fb[n])]
    return {"files_compared": len(common),
            "only_in_first": sorted(set(fa) - set(fb)),
            "only_in_second": sorted(set(fb) - set(fa)),
            "byte_identical": len(common) - len(byte_diff),
            "byte_differences": byte_diff,
            "semantic_differences": semantic_diff}


def reproduce_experiments(scratch, runs=2):
    """Run every experiment `runs` times into scratch directories; compare the
    runs with each other and with the committed outputs."""
    results = {}
    for name, e in EXPERIMENTS.items():
        directories = [Path(scratch) / f"{name}-run{i + 1}" for i in range(runs)]
        executions = [run_experiment(name, d) for d in directories]
        committed = ROOT / e["committed"]
        optional = set(OPTIONAL_OUTPUTS.get(name, []))
        between = compare_directories(directories[0], directories[1])
        against = compare_directories(committed, directories[0])
        against["only_in_first"] = [n for n in against["only_in_first"] if n not in optional]
        results[name] = {
            "executions": executions,
            "runs_identical": not (between["byte_differences"] or between["only_in_first"]
                                   or between["only_in_second"]),
            "between_runs": between,
            "matches_committed": not (against["byte_differences"] or against["only_in_first"]
                                      or against["only_in_second"]),
            "against_committed": against,
            "not_regenerated": sorted(optional),
            "evaluation_file": e["evaluation"],
        }
    return results, {name: Path(scratch) / f"{name}-run1" for name in EXPERIMENTS}


ARTEFACT_TYPES = {
    "selected scope": r"selected-scope\.json$",
    "DTO skeleton": r"dto-skeleton\.json$",
    "evidence and evidence assessment": r"(evidence|evidence-assessment|evidence-assessments|"
                                        r"invocation-evidence)\.json$",
    "interpretations": r"interpretations\.json$",
    "proposals and eligibility": r"(proposals|eligibility)\.json$",
    "validation, review, application and change records":
        r"feedback/.*(validation|review-decision|result|change-record)\.json$",
    "corrected native model": r"corrected-ea-model\.archimate$",
    "evaluation conclusions": r"(evaluation|comparison)\.json$",
}


def repeatability_by_artefact(reproduction):
    """Per artefact type: how many files, and whether every one was identical
    across runs and with the committed outputs."""
    out = {}
    for label, pattern in ARTEFACT_TYPES.items():
        files, differing = 0, []
        for name, r in reproduction.items():
            between, against = r["between_runs"], r["against_committed"]
            for f in _files(ROOT / EXPERIMENTS[name]["committed"]):
                if re.search(pattern, f):
                    files += 1
                    if f in between["byte_differences"] or f in against["byte_differences"]:
                        differing.append(f"{name}/{f}")
        out[label] = {"files": files, "identical": not differing, "differing": differing}
    return out


# --- Tests ------------------------------------------------------------------------

def run_test_suite(scratch):
    report = Path(scratch) / "junit.xml"
    process = _run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                    f"--junitxml={report}"], timeout=1800)
    results = {}
    for case in ET.parse(report).getroot().iter("testcase"):
        module = case.get("classname", "").replace(".", "/") + ".py"
        node = f"{module}::{case.get('name')}"
        outcome = ("failed" if case.find("failure") is not None or case.find("error") is not None
                   else "skipped" if case.find("skipped") is not None else "passed")
        results[node] = outcome
    counts = {k: sum(1 for v in results.values() if v == k)
              for k in ("passed", "failed", "skipped")}
    return {"command": "python -m pytest -q", "exit_code": process.returncode,
            # From the counts, not pytest's summary line, which includes the wall-clock duration.
            "summary": ", ".join(f"{n} {k}" for k, n in counts.items() if n) or "no tests",
            "counts": counts, "results": results}


# --- Archi ------------------------------------------------------------------------

def verify_with_archi(model_path, change):
    if not ARCHI.exists():
        return {"performed": False, "reason": f"Archi not found at {ARCHI}"}
    from run_feedback_loop_experiment import archi_verification
    result = archi_verification(str(ARCHI), model_path, change)
    return {**result, "archi_version": _archi_version(),
            "interactive_gui_verification": "not performed"}


def scratch_directory():
    return tempfile.TemporaryDirectory(prefix="research-evaluation-")
