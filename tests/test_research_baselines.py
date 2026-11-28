"""Tests for the historical research baselines (reproducibility infrastructure, Phase B2).

The evaluation compares the current implementation with three historical commits. These
tests check that the comparison works from verified git history and from the verified
snapshots in research-baselines/, that both give the same answers, and that missing or
inconsistent baseline information always fails explicitly. A failure must never turn
into "file added", "no differences" or a clean working tree.

Tests that need the original git history of this repository skip with a reason when it
is unavailable (for example in a source archive). Every other test builds its own small
git repository or works without git.
"""

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation import baselines
from evaluation import cross_purpose as cp
from evaluation.baselines import (
    AUTO, GIT, SNAPSHOT, BaselineError, BaselineIntegrityError, BaselineManifestError,
    BaselineStore, BaselineUnavailableError, build_manifest, git_has_commit, git_repository,
    validate_manifest, write_manifest,
)
from evaluation.reproducibility import evaluated_implementation, record_environment
from interpreters.process_performance import InterpretationError, interpret_performance
from runtime.orchestration import operationalise
from tests.test_process_performance_operationalisation import (
    BINDING, INVESTIGATE, ev, pp, policy,  # noqa: F401 (fixtures)
)

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "research-baselines/baseline-manifest.json").read_text())
COMMITS = {name: b["commit"] for name, b in MANIFEST["baselines"].items()}
CP5, CP6A, CP6B = COMMITS["checkpoint_5"], COMMITS["checkpoint_6a"], COMMITS["checkpoint_6b"]
HAS_GIT = shutil.which("git") is not None
HAS_HISTORY = HAS_GIT and git_repository(ROOT)[0] and all(
    git_has_commit(ROOT, c) for c in COMMITS.values())
needs_git = pytest.mark.skipif(not HAS_GIT, reason="git executable not available")
needs_history = pytest.mark.skipif(
    not HAS_HISTORY, reason="the original git history of this repository is unavailable "
                            "(e.g. source archive); snapshot-versus-git checks need it")
AVAILABLE_MODES = [SNAPSHOT] + ([GIT] if HAS_HISTORY else [])
COPY_IGNORE = shutil.ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache",
                                     ".DS_Store", ".claude")


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)


def _no_git_env(directory):
    """Environment in which git cannot discover any repository above `directory`."""
    env = os.environ.copy()
    env["GIT_CEILING_DIRECTORIES"] = str(Path(directory).resolve().parent)
    env[baselines.SOURCE_ENV] = AUTO
    return env


# --- A small synthetic repository ----------------------------------------------------------

@pytest.fixture()
def synthetic(tmp_path):
    """Two commits; baselines for both, snapshots and manifest under research-baselines/."""
    if not HAS_GIT:
        pytest.skip("git executable not available")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "test")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    (repo / "a.py").write_text("v1\n")
    (repo / "b.yml").write_text("b: 1\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "first")
    c1 = _git(repo, "rev-parse", "HEAD").stdout.strip()
    (repo / "a.py").write_text("v2\n")
    (repo / "c.py").write_text("new\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "second")
    c2 = _git(repo, "rev-parse", "HEAD").stdout.strip()
    paths = {p: ["test"] for p in ("a.py", "b.yml", "c.py")}
    req = {"commits": {"first": c1, "second": c2},
           "paths": {"first": paths, "second": paths},
           "diffs": [(c1, c2, "test")], "histories": [("a.py", "test")]}
    out = repo / "research-baselines"
    manifest = build_manifest(repo, req, "HEAD", out)
    write_manifest(manifest, out / "baseline-manifest.json")
    return {"repo": repo, "c1": c1, "c2": c2, "manifest": manifest, "out": out}


def _standalone(src, dst):
    shutil.copytree(src, dst, ignore=COPY_IGNORE)
    return dst


def _rewrite_manifest(directory, change):
    path = Path(directory) / "research-baselines/baseline-manifest.json"
    manifest = json.loads(path.read_text())
    change(manifest)
    path.write_text(json.dumps(manifest))
    return manifest


# 1. Retrieval from verified git history
def test_git_retrieval(synthetic):
    store = BaselineStore(synthetic["repo"], mode=GIT)
    assert store.read(synthetic["c1"], "a.py") == b"v1\n"
    assert store.read(synthetic["c2"], "a.py") == b"v2\n"
    assert store.source(synthetic["c1"]) == GIT
    assert store.status(synthetic["c1"], "c.py", b"new\n") == "added"
    assert store.status(synthetic["c1"], "a.py", b"v2\n") == "modified"
    assert store.status(synthetic["c1"], "b.yml", b"b: 1\n") == "unchanged"


# 2. Retrieval from a verified snapshot (no .git)
def test_snapshot_retrieval_without_git(synthetic, tmp_path, monkeypatch):
    copy_dir = _standalone(synthetic["repo"], tmp_path / "standalone")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    store = BaselineStore(copy_dir, mode=AUTO)
    assert store.read(synthetic["c1"], "a.py") == b"v1\n"
    assert store.source(synthetic["c1"]) == SNAPSHOT
    assert store.diff(synthetic["c1"], synthetic["c2"]) == ["M\ta.py", "A\tc.py"]
    assert store.history("a.py") == [synthetic["c2"], synthetic["c1"]]
    prov = store.provenance()
    assert prov["git_metadata_available"] is False and prov["git_shallow"] is None


# 3. Equality of the two sources
def test_git_and_snapshot_agree_synthetic(synthetic):
    g = BaselineStore(synthetic["repo"], mode=GIT)
    s = BaselineStore(synthetic["repo"], mode=SNAPSHOT)
    for commit in (synthetic["c1"], synthetic["c2"]):
        for path in synthetic["manifest"]["baselines"]["first" if commit == synthetic["c1"]
                                                        else "second"]["files"]:
            assert g.read(commit, path) == s.read(commit, path)
    assert g.diff(synthetic["c1"], synthetic["c2"]) == s.diff(synthetic["c1"], synthetic["c2"])
    assert g.history("a.py") == s.history("a.py")


@needs_history
def test_research_baselines_git_and_snapshot_agree():
    g, s = BaselineStore(ROOT, mode=GIT), BaselineStore(ROOT, mode=SNAPSHOT)
    for name, b in MANIFEST["baselines"].items():
        for path, f in b["files"].items():
            data = g.read(b["commit"], path)
            assert data == s.read(b["commit"], path), (name, path)
            assert hashlib.sha256(data).hexdigest() == f["sha256"]
        assert g.source(b["commit"]) == GIT and s.source(b["commit"]) == SNAPSHOT
    for key in MANIFEST["diffs"]:
        a, _, b = key.partition("..")
        assert g.diff(a, b) == s.diff(a, b)
    for path in MANIFEST["path_history"]:
        assert g.history(path) == s.history(path)


@needs_history
def test_extraction_reproduces_the_baselines_byte_for_byte():
    report = baselines.verify(ROOT, AUTO)
    assert report["re_extraction_identical"] is True
    assert set(report["sources"].values()) == {GIT}


def test_snapshots_match_the_manifest():
    report = baselines.verify(ROOT, SNAPSHOT)
    assert report["snapshots_verified"] == {n: len(b["files"])
                                            for n, b in MANIFEST["baselines"].items()}
    assert report["sources"] == {n: SNAPSHOT for n in MANIFEST["baselines"]}


# 4. Corrupted snapshot contents
def test_corrupted_snapshot_is_detected(synthetic, tmp_path, monkeypatch):
    copy_dir = _standalone(synthetic["repo"], tmp_path / "standalone")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    directory = synthetic["manifest"]["baselines"]["first"]["directory"]
    (copy_dir / "research-baselines" / directory / "a.py").write_text("tampered\n")
    for mode in (AUTO, SNAPSHOT):
        with pytest.raises(BaselineIntegrityError, match="snapshot of a.py"):
            BaselineStore(copy_dir, mode=mode).read(synthetic["c1"], "a.py")
    # the other baseline is unaffected
    assert BaselineStore(copy_dir, mode=SNAPSHOT).read(synthetic["c2"], "a.py") == b"v2\n"


def test_missing_snapshot_file_is_detected(synthetic):
    directory = synthetic["manifest"]["baselines"]["first"]["directory"]
    (synthetic["out"] / directory / "b.yml").unlink()
    with pytest.raises(BaselineUnavailableError, match="snapshot file b.yml is missing"):
        BaselineStore(synthetic["repo"], mode=SNAPSHOT).source(synthetic["c1"])


def test_snapshot_containing_an_absent_path_is_detected(synthetic):
    directory = synthetic["manifest"]["baselines"]["first"]["directory"]
    (synthetic["out"] / directory / "c.py").write_text("new\n")
    with pytest.raises(BaselineIntegrityError, match="records as absent"):
        BaselineStore(synthetic["repo"], mode=SNAPSHOT).source(synthetic["c1"])


def test_git_conflicting_with_the_manifest_fails_without_fallback(synthetic):
    """A consistently tampered baseline (manifest and snapshot agree, git disagrees): with git
    available the store must fail, not fall back to the snapshot."""
    directory = synthetic["manifest"]["baselines"]["first"]["directory"]
    (synthetic["out"] / directory / "a.py").write_text("forged\n")
    _rewrite_manifest(synthetic["repo"], lambda m: m["baselines"]["first"]["files"]["a.py"].update(
        sha256=hashlib.sha256(b"forged\n").hexdigest()))
    for mode in (AUTO, GIT):
        with pytest.raises(BaselineIntegrityError, match="git content of a.py"):
            BaselineStore(synthetic["repo"], mode=mode).source(synthetic["c1"])
    assert BaselineStore(synthetic["repo"], mode=SNAPSHOT).read(synthetic["c1"], "a.py") \
        == b"forged\n"   # only an explicit snapshot run uses it; see the verification procedure


def test_git_file_recorded_as_absent_fails(synthetic):
    def change(m):
        b = m["baselines"]["second"]
        del b["files"]["b.yml"]
        b["absent_paths"].append("b.yml")
    _rewrite_manifest(synthetic["repo"], change)
    with pytest.raises(BaselineIntegrityError, match="exists in git"):
        BaselineStore(synthetic["repo"], mode=GIT).source(synthetic["c2"])


def test_git_diff_conflicting_with_the_manifest_fails(synthetic):
    key = f"{synthetic['c1']}..{synthetic['c2']}"
    _rewrite_manifest(synthetic["repo"],
                      lambda m: m["diffs"][key].update(entries=["M\ta.py"]))
    with pytest.raises(BaselineIntegrityError, match="git diff"):
        BaselineStore(synthetic["repo"], mode=AUTO).diff(synthetic["c1"], synthetic["c2"])


# 5. Invalid manifest information
INVALID = {
    "schema": lambda m: m.update(schema_version="2.0"),
    "no baselines": lambda m: m.update(baselines={}),
    "short commit": lambda m: m["baselines"]["first"].update(commit="abc1234"),
    "duplicate commit": lambda m: m["baselines"]["second"].update(
        commit=m["baselines"]["first"]["commit"]),
    "bad sha256": lambda m: m["baselines"]["first"]["files"]["a.py"].update(sha256="xyz"),
    "missing blob": lambda m: m["baselines"]["first"]["files"]["a.py"].pop("git_blob"),
    "parent path": lambda m: m["baselines"]["first"]["files"].update(
        {"../a.py": m["baselines"]["first"]["files"]["a.py"]}),
    "absolute path": lambda m: m["baselines"]["first"]["absent_paths"].append("/etc/passwd"),
    "present and absent": lambda m: m["baselines"]["first"]["absent_paths"].append("a.py"),
    "unsafe directory": lambda m: m["baselines"]["first"].update(directory="../x"),
    "diff of unknown commit": lambda m: m["diffs"].update({"0" * 40 + ".." + "1" * 40:
                                                           {"entries": []}}),
    "malformed diff line": lambda m: next(iter(m["diffs"].values())).update(entries=["a.py"]),
    "bad history": lambda m: m["path_history"]["a.py"].update(commits=["nope"]),
}


@pytest.mark.parametrize("name", sorted(INVALID))
def test_invalid_manifest_is_rejected(synthetic, name):
    manifest = copy.deepcopy(synthetic["manifest"])
    INVALID[name](manifest)
    with pytest.raises(BaselineManifestError):
        validate_manifest(manifest)


def test_unreadable_manifest_is_rejected(synthetic):
    (synthetic["out"] / "baseline-manifest.json").write_text("{not json")
    with pytest.raises(BaselineManifestError, match="not valid JSON"):
        BaselineStore(synthetic["repo"], mode=AUTO)


def test_invalid_source_mode_is_rejected(monkeypatch):
    monkeypatch.setenv(baselines.SOURCE_ENV, "latest")
    with pytest.raises(BaselineError, match="expected one of"):
        baselines.requested_mode()


# 6. Neither source available
def test_neither_source_available(synthetic, tmp_path, monkeypatch):
    copy_dir = _standalone(synthetic["repo"], tmp_path / "standalone")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    directory = synthetic["manifest"]["baselines"]["first"]["directory"]
    shutil.rmtree(copy_dir / "research-baselines" / directory)
    with pytest.raises(BaselineUnavailableError, match="neither git history nor"):
        BaselineStore(copy_dir, mode=AUTO).source(synthetic["c1"])
    with pytest.raises(BaselineUnavailableError, match="git source requested"):
        BaselineStore(copy_dir, mode=GIT).source(synthetic["c2"])
    (copy_dir / "research-baselines/baseline-manifest.json").unlink()
    with pytest.raises(BaselineUnavailableError, match="manifest not found"):
        BaselineStore(copy_dir, mode=AUTO)


# 7. Shallow checkout
def test_shallow_checkout_uses_verified_snapshots_for_missing_commits(synthetic, tmp_path):
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{synthetic['repo']}",
                    str(shallow)], check=True, capture_output=True)
    shutil.copytree(synthetic["out"], shallow / "research-baselines")
    store = BaselineStore(shallow, mode=AUTO)
    assert store.read(synthetic["c1"], "a.py") == b"v1\n"
    assert store.source(synthetic["c1"]) == SNAPSHOT     # not in the shallow history
    assert store.source(synthetic["c2"]) == GIT          # the one commit it has
    assert store.provenance()["git_shallow"] is True
    with pytest.raises(BaselineUnavailableError, match="commit not present"):
        BaselineStore(shallow, mode=GIT).source(synthetic["c1"])


# 9. Provenance when git metadata is unavailable
def test_provenance_without_git_is_unavailable_not_clean(synthetic, tmp_path, monkeypatch):
    copy_dir = _standalone(synthetic["repo"], tmp_path / "standalone")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    impl = evaluated_implementation(copy_dir)
    assert impl["base_commit"] is None and impl["base_commit_subject"] is None
    assert impl["working_tree_changes"] is None            # unknown, not []
    assert impl["git_metadata"] == {"available": False, "shallow": None,
                                    "reason": "not a git work tree (no .git metadata)"}


def test_enclosing_repository_is_not_used_as_provenance(synthetic):
    nested = synthetic["repo"] / "extracted-artefact"
    nested.mkdir()
    assert git_repository(nested) == (False, "enclosing git repository is not this artefact")
    impl = evaluated_implementation(nested)
    assert impl["base_commit"] is None and impl["working_tree_changes"] is None


def test_provenance_with_git_lists_changes(synthetic):
    (synthetic["repo"] / "a.py").write_text("local change\n")
    impl = evaluated_implementation(synthetic["repo"])
    assert impl["base_commit"] == synthetic["c2"]
    assert impl["git_metadata"]["available"] is True
    changed = {c["path"] for c in impl["working_tree_changes"]}
    assert "a.py" in changed
    assert {p for p in changed if p.startswith("research-baselines/")}   # untracked, per file


def test_record_environment_identifies_sources_without_git(tmp_path, monkeypatch):
    copy_dir = tmp_path / "artefact"
    copy_dir.mkdir()
    for p in ("uv.lock", "pyproject.toml", "evaluation/baselines.py", "fingerprint.py",
              "experiments/exp-04-architectural-feedback-loop.yml"):
        (copy_dir / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / p, copy_dir / p)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    env = record_environment({}, root=copy_dir)
    assert env["evaluated_implementation"]["working_tree_changes"] is None
    sources = env["current_sources"]["sha256"]
    assert sources["evaluation/baselines.py"] == \
        hashlib.sha256((ROOT / "evaluation/baselines.py").read_bytes()).hexdigest()
    assert "uv.lock" in sources and "pyproject.toml" in sources


# 10. Preservation of the historical reuse classification
COMMITTED = ROOT / "output"


@pytest.mark.parametrize("mode", AVAILABLE_MODES)
def test_reuse_classification_matches_the_committed_6c_record(mode):
    store = BaselineStore(ROOT, mode=mode)
    reuse = json.loads((COMMITTED / "evaluation-cross-purpose/reuse-assessment.json").read_text())
    for name, comp in reuse["components"].items():
        for path, status in comp["status_since_checkpoint_5"].items():
            assert store.status(CP5, path, (ROOT / path).read_bytes()) == status, (name, path)
        for path, status in comp["status_since_6b"].items():
            assert store.status(CP6B, path, (ROOT / path).read_bytes()) == status, (name, path)
    # The committed extension effort groups exactly the diff lines ("<status> <path>") by category.
    assert sorted(line.replace("\t", " ", 1) for line in store.diff(CP5, CP6B)) == sorted(
        line for lines in reuse["extension_effort"].values() for line in lines)


@pytest.mark.parametrize("mode", AVAILABLE_MODES)
def test_runner_reuse_records_match_the_committed_experiment_records(mode):
    store = BaselineStore(ROOT, mode=mode)

    def runner_status(commit, path):
        s = store.status(commit, path, (ROOT / path).read_bytes())
        return "extended" if s == "modified" else s
    m06 = json.loads((COMMITTED / "experiments/exp-06-process-performance-operationalisation/"
                                  "experiment-manifest.json").read_text())
    for group, files in m06["reuse"]["groups"].items():
        for path, record in files.items():
            assert runner_status(CP6A, path) == record["status"], (group, path)
    c05 = json.loads((COMMITTED / "experiments/exp-05-process-performance-construction/"
                                  "cross-purpose-construction-comparison.json").read_text())
    for kind in ("mechanisms", "configurations"):
        for path, record in c05["reuse"][kind].items():
            assert runner_status(CP5, path) == record["status"], (kind, path)


# 11. Altered current implementation content is detected
def test_altered_current_content_changes_the_classification(tmp_path, monkeypatch):
    path = "selection/traversal.py"
    assert cp._file_status(path, CP5) == "unchanged"
    (tmp_path / "selection").mkdir()
    (tmp_path / path).write_bytes((ROOT / path).read_bytes() + b"\n# altered\n")
    monkeypatch.setattr(cp, "ROOT", tmp_path)
    assert cp._file_status(path, CP5) == "modified"
    assert cp.RULES["reused_unchanged"](["modified"]) is False


# 12. No vacuous results from missing information
def test_undeclared_or_absent_paths_are_never_classified_as_added():
    store = BaselineStore(ROOT, mode=SNAPSHOT)
    with pytest.raises(BaselineError, match="not declared"):
        store.status(CP5, "README.md", b"anything")
    with pytest.raises(BaselineError, match="absent at this commit"):
        store.read(CP5, "runtime/lifecycle.py")
    with pytest.raises(BaselineError, match="not a declared research baseline"):
        store.status("0" * 40, "runtime/evidence.py", b"")
    import run_process_performance_experiment as r06
    with pytest.raises(BaselineError, match="not declared"):
        r06._baseline_status("README.md", CP6A)


@pytest.mark.parametrize("missing", ["diffs", "path_history"])
def test_missing_recorded_metadata_fails_instead_of_passing(tmp_path, monkeypatch, missing):
    shutil.copytree(ROOT / "research-baselines", tmp_path / "research-baselines")
    manifest_path = tmp_path / "research-baselines/baseline-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    del manifest[missing]
    manifest_path.write_text(json.dumps(manifest))
    store = BaselineStore(ROOT, manifest_path=manifest_path, mode=SNAPSHOT)
    monkeypatch.setattr(baselines, "_DEFAULT", store)
    spec = cp.load_yaml(cp.SPEC)
    if missing == "diffs":
        # Before Phase B2 an unavailable diff was an empty list, so
        # reuse.extension.no_new_feedback_operation_or_semantic_rule passed vacuously.
        with pytest.raises(BaselineError, match="no recorded diff"):
            cp.reuse(spec, {cp.SE: [], cp.PP: []})
    else:
        with pytest.raises(BaselineError, match="no recorded history"):
            store.history(cp.EXPERIMENTS["exp-06"]["spec"])


# 14. Historical interpreter comparison semantics
@pytest.mark.parametrize("mode", AVAILABLE_MODES)
def test_historical_6b_interpreter_semantics(mode, monkeypatch, pp, policy):  # noqa: F811
    monkeypatch.setattr(baselines, "_DEFAULT", BaselineStore(ROOT, mode=mode))
    old = cp._load_historical_interpreter(CP6B)
    assert baselines.default_store().source(CP6B) == mode
    scope, skeleton, graph = pp
    events = [ev("e1", "started", "investigate", "x-1", "10:00:00"),
              ev("e2", "completed", "investigate", "x-1", "11:30:00"),
              ev("e3", "started", "investigate", "x-2", "09:00:00"),
              ev("e4", "completed", "investigate", "x-2", "09:30:00")]
    at_noon = operationalise(scope, skeleton, BINDING, events).establish(
        "2026-10-30T12:00:00Z")["process_executions"]
    with pytest.raises(InterpretationError):          # the 6C safeguard
        interpret_performance(skeleton, graph, at_noon, policy, "2026-10-30T11:00:00Z")
    result = old.interpret_performance(skeleton, graph, at_noon, policy, "2026-10-30T11:00:00Z")
    summary = next(s for s in result[1] if s.process_ea_id == INVESTIGATE)
    assert summary.executions["complete"] == 2       # 6B: completion known only at 11:30 used


# 8 and 13. Execution without .git: exp-06 and the version-aware exp-05
@pytest.fixture(scope="module")
def standalone_artefact(tmp_path_factory):
    base = tmp_path_factory.mktemp("standalone")
    directory = _standalone(ROOT, base / "artefact")
    assert not (directory / ".git").exists()
    env = _no_git_env(directory)
    probe = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=directory, env=env,
                           capture_output=True, text=True) if HAS_GIT else None
    assert probe is None or probe.returncode != 0, "the copy must not see any git repository"
    return directory, env


def _run_runner(standalone_artefact, runner, spec, out):
    directory, env = standalone_artefact
    return subprocess.run([sys.executable, runner, spec, "--output-dir", str(out)],
                          cwd=directory, env=env, capture_output=True, text=True)


def test_exp06_runs_without_git(standalone_artefact, tmp_path):
    process = _run_runner(standalone_artefact, "run_process_performance_experiment.py",
                          "experiments/exp-06-process-performance-operationalisation.yml",
                          tmp_path)
    assert process.returncode == 0, process.stderr
    assert "58/58 expected outcome(s) met" in process.stdout
    committed = COMMITTED / "experiments/exp-06-process-performance-operationalisation"
    for name in sorted(p.name for p in committed.iterdir()):
        if name != "experiment-manifest.json":
            assert (tmp_path / name).read_bytes() == (committed / name).read_bytes(), name
    new = json.loads((tmp_path / "experiment-manifest.json").read_text())
    old = json.loads((committed / "experiment-manifest.json").read_text())
    assert {g: {p: r["status"] for p, r in f.items()} for g, f in new["reuse"]["groups"].items()} \
        == {g: {p: r["status"] for p, r in f.items()} for g, f in old["reuse"]["groups"].items()}
    impl = new["construction_implementation"]
    assert impl["git_commit"] is None and impl["construction_sources_modified_since_commit"] is None


def test_exp05_version_aware_behaviour_without_git(standalone_artefact, tmp_path):
    process = _run_runner(standalone_artefact, "run_process_construction_experiment.py",
                          "experiments/exp-05-process-performance-construction.yml", tmp_path)
    assert "27/28 expected outcome(s) met" in process.stdout
    assert process.returncode == 1
    assert process.stderr.strip() == \
        "error: expected outcomes not met: process-performance: dispatch status"
    committed = COMMITTED / "experiments/exp-05-process-performance-construction"
    changed = {"construction-evaluation.json", "cross-purpose-construction-comparison.json",
               "cross-purpose-construction-comparison.md"}
    for name in sorted(p.name for p in committed.iterdir()):
        if name not in changed:
            assert (tmp_path / name).read_bytes() == (committed / name).read_bytes(), name
    new = json.loads((tmp_path / "cross-purpose-construction-comparison.json").read_text())
    old = json.loads((committed / "cross-purpose-construction-comparison.json").read_text())
    for kind in ("mechanisms", "configurations"):
        assert {p: r["status"] for p, r in new["reuse"][kind].items()} == \
            {p: r["status"] for p, r in old["reuse"][kind].items()}
    assert old["dispatch"]["process-performance"]["status"] == "not_implemented"   # 6A record
    assert new["dispatch"]["process-performance"]["status"] == "missing_runtime_input"


def test_baseline_verification_cli_without_git(standalone_artefact):
    directory, env = standalone_artefact
    process = subprocess.run([sys.executable, "-m", "evaluation.baselines", "verify"],
                             cwd=directory, env=env, capture_output=True, text=True)
    assert process.returncode == 0, process.stderr
    report = json.loads(process.stdout.rsplit("baselines verified", 1)[0])
    assert report["git_metadata_available"] is False
    assert set(report["sources"].values()) == {SNAPSHOT}
    assert report["re_extraction_identical"] is None
