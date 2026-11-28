"""Verified access to the historical research baselines (reproducibility infrastructure).

The evaluation compares the current implementation with three historical
commits: Checkpoint 5 (d191105), Checkpoint 6A (c57f423) and Checkpoint 6B
(d870233). It reads historical file contents, asks whether a current file is
unchanged, modified or absent relative to a commit, lists the files changed
between two commits and lists the commits that touched one file.

This module answers those questions from one of two sources:

- git:      the original commits, when this directory is the top level of a git
            work tree that contains them;
- snapshot: research-baselines/, the historical files extracted from those
            commits, with research-baselines/baseline-manifest.json.

Either way, the manifest is the reference. Git contents are checked against
it before git is used, and snapshot contents are checked before a snapshot is
used. Integrity failures raise errors; they never trigger a fallback. Missing
information also raises an error: it is never treated as "file added" or as
"no differences".

Source selection: the environment variable DTO_BASELINE_SOURCE, or the
`mode` argument, is one of
    auto      git if the required commit is available, otherwise the snapshot;
    git       git only (error if the commit is unavailable);
    snapshot  snapshot only (git is never consulted for baselines).

This module changes no research functionality. It replaces `git show`,
`git diff` and `git log` calls in the evaluation and the `_baseline_status`
provenance helpers of the exp-05 and exp-06 runners.

Command line:
    python -m evaluation.baselines verify [--source auto|git|snapshot]
    python -m evaluation.baselines extract --as-of <commit> --output <dir>
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
BASELINE_DIR_NAME = "research-baselines"
MANIFEST_NAME = "baseline-manifest.json"
SOURCE_ENV = "DTO_BASELINE_SOURCE"
AUTO, GIT, SNAPSHOT = "auto", "git", "snapshot"
MODES = (AUTO, GIT, SNAPSHOT)
SCHEMA_VERSION = "1.0"

_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_DIR = re.compile(r"^[A-Za-z0-9._-]+$")
_DIFF_LINE = re.compile(r"^[ACDMRTUXB][0-9]*\t\S.*$")


class BaselineError(RuntimeError):
    """A historical baseline question cannot be answered."""


class BaselineManifestError(BaselineError):
    """The baseline manifest is malformed or inconsistent."""


class BaselineIntegrityError(BaselineError):
    """A baseline source (git or snapshot) disagrees with the manifest."""


class BaselineUnavailableError(BaselineError):
    """No permitted source for a baseline is available."""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def git_blob_id(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def requested_mode(environ=None):
    value = ((environ if environ is not None else os.environ).get(SOURCE_ENV) or AUTO).strip()
    if value not in MODES:
        raise BaselineError(f"{SOURCE_ENV}={value!r}: expected one of {', '.join(MODES)}")
    return value


# --- Git --------------------------------------------------------------------------------

def _git(root, *args, text=True):
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=text)
    except OSError:
        return None


def git_repository(root=ROOT):
    """(available, reason): git metadata is usable only if `root` itself is the top
    level of a git work tree. An enclosing repository (for example when a source
    archive is extracted inside another checkout) is not this artefact's history."""
    process = _git(root, "rev-parse", "--show-toplevel")
    if process is None:
        return False, "git executable not available"
    if process.returncode != 0:
        return False, "not a git work tree (no .git metadata)"
    if Path(process.stdout.strip()).resolve() != Path(root).resolve():
        return False, "enclosing git repository is not this artefact"
    return True, None


def git_is_shallow(root=ROOT):
    process = _git(root, "rev-parse", "--is-shallow-repository")
    return None if process is None or process.returncode else process.stdout.strip() == "true"


def git_has_commit(root, commit):
    process = _git(root, "cat-file", "-e", f"{commit}^{{commit}}")
    return process is not None and process.returncode == 0


def git_file(root, commit, path):
    """File bytes at commit, or None if the path does not exist there."""
    process = _git(root, "show", f"{commit}:{path}", text=False)
    if process is None:
        raise BaselineUnavailableError("git executable not available")
    return process.stdout if process.returncode == 0 else None


# --- Manifest ---------------------------------------------------------------------------

def _safe_path(path, where):
    p = PurePosixPath(path) if isinstance(path, str) else None
    if (p is None or not path or p.is_absolute() or ".." in p.parts or "\\" in path
            or str(p) != path):
        raise BaselineManifestError(f"{where}: unsafe or non-normalised path {path!r}")


def validate_manifest(manifest):
    """Raise BaselineManifestError unless the manifest is well formed and consistent."""
    if not isinstance(manifest, dict):
        raise BaselineManifestError("manifest is not a JSON object")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise BaselineManifestError(f"schema_version must be {SCHEMA_VERSION!r}")
    baselines = manifest.get("baselines")
    if not isinstance(baselines, dict) or not baselines:
        raise BaselineManifestError("baselines must be a non-empty object")
    commits, directories = set(), set()
    for name, b in baselines.items():
        where = f"baselines.{name}"
        if not isinstance(b, dict):
            raise BaselineManifestError(f"{where} is not an object")
        if not _HEX40.match(str(b.get("commit", ""))):
            raise BaselineManifestError(f"{where}.commit must be a full 40-hex commit id")
        if b["commit"] in commits:
            raise BaselineManifestError(f"{where}.commit is declared twice")
        commits.add(b["commit"])
        if not _DIR.match(str(b.get("directory", ""))) or b["directory"] in directories:
            raise BaselineManifestError(f"{where}.directory must be a unique plain name")
        directories.add(b["directory"])
        files, absent = b.get("files"), b.get("absent_paths")
        if not isinstance(files, dict) or not isinstance(absent, list):
            raise BaselineManifestError(f"{where} needs files (object) and absent_paths (list)")
        for path, f in files.items():
            _safe_path(path, f"{where}.files")
            if not isinstance(f, dict) or not _HEX64.match(str(f.get("sha256", ""))) \
                    or not _HEX40.match(str(f.get("git_blob", ""))) \
                    or not isinstance(f.get("size"), int) or f["size"] < 0:
                raise BaselineManifestError(f"{where}.files[{path!r}] needs sha256, git_blob, size")
        for path in absent:
            _safe_path(path, f"{where}.absent_paths")
        overlap = set(files) & set(absent)
        if overlap or len(set(absent)) != len(absent):
            raise BaselineManifestError(f"{where}: paths both present and absent, or duplicated: "
                                        f"{sorted(overlap)}")
    for key, d in (manifest.get("diffs") or {}).items():
        a, _, b = key.partition("..")
        if a not in commits or b not in commits or not isinstance(d, dict) \
                or not isinstance(d.get("entries"), list) \
                or not all(isinstance(x, str) and _DIFF_LINE.match(x) for x in d["entries"]):
            raise BaselineManifestError(f"diffs[{key!r}] must relate two declared baselines and "
                                        "list name-status lines")
    for path, h in (manifest.get("path_history") or {}).items():
        _safe_path(path, "path_history")
        if not isinstance(h, dict) or not _HEX40.match(str(h.get("as_of_commit", ""))) \
                or not isinstance(h.get("commits"), list) \
                or not all(_HEX40.match(str(c)) for c in h["commits"]):
            raise BaselineManifestError(f"path_history[{path!r}] needs as_of_commit and commits")
    return manifest


def load_manifest(path):
    path = Path(path)
    if not path.is_file():
        raise BaselineUnavailableError(f"baseline manifest not found: {path.name}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise BaselineManifestError(f"baseline manifest is not valid JSON: {e}") from None
    return validate_manifest(manifest)


# --- Store ------------------------------------------------------------------------------

class BaselineStore:
    """Answers historical baseline questions from verified git history or verified snapshots."""

    def __init__(self, root=ROOT, manifest_path=None, mode=None):
        self.root = Path(root)
        self.manifest_path = Path(manifest_path) if manifest_path else \
            self.root / BASELINE_DIR_NAME / MANIFEST_NAME
        self.mode = mode if mode is not None else requested_mode()
        if self.mode not in MODES:
            raise BaselineError(f"unknown baseline source mode {self.mode!r}")
        self.manifest = load_manifest(self.manifest_path)
        self.snapshot_root = self.manifest_path.parent
        self._by_commit = {b["commit"]: (name, b) for name, b in self.manifest["baselines"].items()}
        self._sources = {}
        self._git_state = None

    # -- source selection ------------------------------------------------------------

    def _git(self):
        if self._git_state is None:
            self._git_state = git_repository(self.root)
        return self._git_state

    def baseline(self, commit):
        if commit not in self._by_commit:
            raise BaselineError(f"{commit} is not a declared research baseline "
                                f"(declared: {', '.join(sorted(self._by_commit))})")
        return self._by_commit[commit]

    def source(self, commit):
        """The verified source used for this baseline: 'git' or 'snapshot'."""
        if commit in self._sources:
            return self._sources[commit]
        name, b = self.baseline(commit)
        chosen, reason = None, None
        if self.mode in (AUTO, GIT):
            available, reason = self._git()
            if available and not git_has_commit(self.root, commit):
                available, reason = False, ("commit not present in this git history "
                                            f"(shallow: {git_is_shallow(self.root)})")
            if available:
                self._verify_git(name, b)
                chosen = GIT
            elif self.mode == GIT:
                raise BaselineUnavailableError(f"{name} ({commit[:7]}): git source requested but "
                                               f"{reason}")
        if chosen is None:
            self._verify_snapshot(name, b)
            chosen = SNAPSHOT
        self._sources[commit] = chosen
        return chosen

    def _verify_git(self, name, b):
        for path, f in sorted(b["files"].items()):
            data = git_file(self.root, b["commit"], path)
            if data is None or sha256_bytes(data) != f["sha256"]:
                raise BaselineIntegrityError(
                    f"{name} ({b['commit'][:7]}): git content of {path} does not match the "
                    "baseline manifest" + (" (missing in git)" if data is None else ""))
        for path in b["absent_paths"]:
            if git_file(self.root, b["commit"], path) is not None:
                raise BaselineIntegrityError(f"{name} ({b['commit'][:7]}): {path} exists in git "
                                             "but the manifest records it as absent")

    def _snapshot_file(self, b, path):
        return self.snapshot_root / b["directory"] / path

    def _verify_snapshot(self, name, b):
        directory = self.snapshot_root / b["directory"]
        if not directory.is_dir():
            raise BaselineUnavailableError(f"{name} ({b['commit'][:7]}): neither git history nor "
                                           f"the snapshot directory {b['directory']} is available")
        for path, f in sorted(b["files"].items()):
            p = self._snapshot_file(b, path)
            if not p.is_file():
                raise BaselineUnavailableError(f"{name}: snapshot file {path} is missing")
            if sha256_bytes(p.read_bytes()) != f["sha256"]:
                raise BaselineIntegrityError(f"{name} ({b['commit'][:7]}): snapshot of {path} "
                                             "does not match the baseline manifest")
        for path in b["absent_paths"]:
            if self._snapshot_file(b, path).exists():
                raise BaselineIntegrityError(f"{name}: snapshot contains {path}, which the "
                                             "manifest records as absent")

    # -- questions -------------------------------------------------------------------

    def read(self, commit, path):
        """Historical bytes of `path` at `commit`."""
        name, b = self.baseline(commit)
        if path not in b["files"]:
            raise BaselineError(f"{name}: {path} is "
                                + ("absent at this commit" if path in b["absent_paths"]
                                   else "not declared in the baseline manifest"))
        source = self.source(commit)
        data = (git_file(self.root, commit, path) if source == GIT
                else self._snapshot_file(b, path).read_bytes())
        if data is None or sha256_bytes(data) != b["files"][path]["sha256"]:
            raise BaselineIntegrityError(f"{name}: {source} content of {path} changed after "
                                         "verification")
        return data

    def status(self, commit, path, current):
        """'unchanged', 'modified' or 'added': the current bytes relative to the baseline.
        Only declared paths can be classified; an undeclared path is an error."""
        name, b = self.baseline(commit)
        self.source(commit)   # the baseline must be available and verified
        if path in b["files"]:
            return "unchanged" if sha256_bytes(current) == b["files"][path]["sha256"] else "modified"
        if path in b["absent_paths"]:
            return "added"
        raise BaselineError(f"{name}: {path} is not declared in the baseline manifest; its "
                            "status cannot be established")

    def diff(self, a, b):
        """`git diff --name-status a b` lines, verified against git when git is the source."""
        key = f"{a}..{b}"
        entry = (self.manifest.get("diffs") or {}).get(key)
        if entry is None:
            raise BaselineError(f"no recorded diff {a[:7]}..{b[:7]} in the baseline manifest")
        sources = (self.source(a), self.source(b))   # both must be available and verified
        if sources == (GIT, GIT):
            process = _git(self.root, "diff", "--name-status", a, b)
            live = process.stdout.splitlines() if process and process.returncode == 0 else None
            if live != entry["entries"]:
                raise BaselineIntegrityError(f"git diff {a[:7]}..{b[:7]} does not match the "
                                             "baseline manifest")
        self._sources[key] = GIT if sources == (GIT, GIT) else SNAPSHOT
        return list(entry["entries"])

    def history(self, path):
        """Commits that touched `path` (git log order). With git, the live history, which
        must contain the recorded commits; otherwise the history recorded at extraction."""
        entry = (self.manifest.get("path_history") or {}).get(path)
        if entry is None:
            raise BaselineError(f"no recorded history for {path} in the baseline manifest")
        key = f"history:{path}"
        use_git = False
        if self.mode in (AUTO, GIT):
            available, reason = self._git()
            available = available and all(git_has_commit(self.root, c)
                                          for c in entry["commits"] + [entry["as_of_commit"]])
            if available:
                use_git = True
            elif self.mode == GIT:
                raise BaselineUnavailableError(f"history of {path}: git source requested but "
                                               f"{reason or 'recorded commits are not present'}")
        if use_git:
            process = _git(self.root, "log", "--format=%H", "--", path)
            live = process.stdout.split() if process and process.returncode == 0 else []
            recorded = _git(self.root, "log", "--format=%H", entry["as_of_commit"], "--", path)
            if recorded is None or recorded.stdout.split() != entry["commits"] \
                    or not set(entry["commits"]) <= set(live):
                raise BaselineIntegrityError(f"git history of {path} does not match the baseline "
                                             "manifest")
            self._sources[key] = GIT
            return live
        self._sources[key] = SNAPSHOT
        return list(entry["commits"])

    # -- provenance ------------------------------------------------------------------

    def provenance(self, resolve_all=False):
        """Execution-specific record of the baseline access (not a scientific result)."""
        if resolve_all:
            for commit in self._by_commit:
                self.source(commit)
        available, reason = self._git()
        try:
            manifest_file = str(self.manifest_path.resolve().relative_to(self.root.resolve()))
        except ValueError:
            manifest_file = self.manifest_path.name
        return {
            "requested_mode": self.mode,
            "manifest": {"file": manifest_file,
                         "sha256": sha256_bytes(self.manifest_path.read_bytes())},
            "git_metadata_available": available,
            "git_unavailable_reason": reason,
            "git_shallow": git_is_shallow(self.root) if available else None,
            "baselines": {name: {"commit": b["commit"],
                                 "source": self._sources.get(b["commit"]),
                                 "verified_files": len(b["files"]) if b["commit"] in self._sources
                                 else 0,
                                 "absent_paths_verified": len(b["absent_paths"])
                                 if b["commit"] in self._sources else 0}
                          for name, b in self.manifest["baselines"].items()},
            "other_sources_used": {k: v for k, v in sorted(self._sources.items())
                                   if k not in self._by_commit},
            "note": "Which source answered each historical baseline question. git: the original "
                    "commits, verified against the manifest; snapshot: research-baselines/, "
                    "verified against the manifest. Execution-specific provenance; scientific "
                    "results do not depend on it.",
        }


_DEFAULT = None


def default_store():
    """The process-wide store for this artefact (mode from DTO_BASELINE_SOURCE)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = BaselineStore()
    return _DEFAULT


# --- Extraction -------------------------------------------------------------------------

PURPOSES = {
    "checkpoint_5": (
        "Checkpoint 5 research evaluation. Reference for the reuse classification of the "
        "current implementation (cross-purpose evaluation reuse.component.*), for the exp-05 "
        "reuse record (status relative to the Checkpoint 5 commit), for the extension-effort "
        "diff to Checkpoint 6B, and for the absence of the process lifecycle contract in the "
        "Checkpoint 5 evidence store (reuse.extension.*)."),
    "checkpoint_6a": (
        "Checkpoint 6A process performance construction. Reference for the exp-06 reuse record "
        "(status of each operationalisation mechanism relative to Checkpoint 6A)."),
    "checkpoint_6b": (
        "Checkpoint 6B process performance operationalisation, the base commit of the "
        "Checkpoint 6C evaluated implementation. Reference for status_since_6b in the reuse "
        "assessment and source of the historical 6B process performance interpreter, which "
        "safeguards.* executes to show what the 6C safeguards change."),
}


def research_requirements(root=ROOT):
    """Which historical paths the evaluation queries, per baseline, and why. Derived from the
    evaluation specification, the exp-05/exp-06 specifications and the runners' MECHANISMS."""
    import importlib
    import yaml
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    def load(p):
        return yaml.safe_load((Path(root) / p).read_text(encoding="utf-8"))

    spec = load("evaluation/cross-purpose-evaluation.yml")
    s05 = load("experiments/exp-05-process-performance-construction.yml")
    s06 = load("experiments/exp-06-process-performance-operationalisation.yml")
    m05 = importlib.import_module("run_process_construction_experiment").MECHANISMS
    m06 = importlib.import_module("run_process_performance_experiment").MECHANISMS
    commits = spec["baselines"]
    if s05["baseline_commit"] != commits["checkpoint_5"] or \
            s06["baseline_commit"] != commits["checkpoint_6a"]:
        raise BaselineError("experiment baseline commits disagree with the evaluation specification")
    req = {name: {} for name in commits}

    def need(name, path, consumer):
        req[name].setdefault(path, set()).add(consumer)

    for comp in spec["reuse"]["components"].values():
        for f in comp["files"]:
            need("checkpoint_5", f, "evaluation/cross_purpose.py reuse(): status_since_checkpoint_5")
            need("checkpoint_6b", f, "evaluation/cross_purpose.py reuse(): status_since_6b")
    need("checkpoint_5", "runtime/evidence.py",
         "evaluation/cross_purpose.py reuse(): content read (lifecycle contract absent)")
    need("checkpoint_6b", "interpreters/process_performance.py",
         "evaluation/cross_purpose.py safeguards(): historical 6B interpreter executed")
    for p in m05:
        need("checkpoint_5", p, "run_process_construction_experiment.py reuse_record(): mechanisms")
    for c in s05["constructions"].values():
        for k in ("purpose_profile", "traversal_rules"):
            need("checkpoint_5", c[k],
                 "run_process_construction_experiment.py reuse_record(): configurations")
    for files in m06.values():
        for p in files:
            need("checkpoint_6a", p, "run_process_performance_experiment.py reuse_record(): groups")
    return {"commits": commits,
            "paths": {n: {p: sorted(c) for p, c in sorted(r.items())} for n, r in req.items()},
            "diffs": [(commits["checkpoint_5"], commits["checkpoint_6b"],
                       "evaluation/cross_purpose.py reuse(): extension effort and "
                       "reuse.extension.no_new_feedback_operation_or_semantic_rule")],
            "histories": [("experiments/exp-06-process-performance-operationalisation.yml",
                           "evaluation/cross_purpose.py regression(): exp06_count_correction."
                           "spec_commits")]}


def build_manifest(root, requirements, as_of, out_dir, purposes=None, labels=None):
    """Extract the required historical files from git into out_dir and return the manifest.
    Everything recorded under 'facts' comes from git; 'derived' records how the extraction
    decided what to extract."""
    root, out_dir = Path(root), Path(out_dir)
    as_of_full = _git(root, "rev-parse", f"{as_of}^{{commit}}")
    if as_of_full is None or as_of_full.returncode:
        raise BaselineUnavailableError(f"cannot resolve {as_of} in git")
    as_of_full = as_of_full.stdout.strip()
    purposes, labels = purposes or {}, labels or {}
    baselines = {}
    for name, commit in requirements["commits"].items():
        if not git_has_commit(root, commit):
            raise BaselineUnavailableError(f"{name}: commit {commit} not in git history")
        subject = _git(root, "log", "-1", "--format=%s", commit).stdout.strip()
        directory = f"{name.replace('_', '-')}_{commit[:7]}"
        files, absent = {}, []
        for path in requirements["paths"][name]:
            data = git_file(root, commit, path)
            if data is None:
                absent.append(path)
                continue
            target = out_dir / directory / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            blob = _git(root, "rev-parse", f"{commit}:{path}").stdout.strip()
            if blob != git_blob_id(data):
                raise BaselineIntegrityError(f"{path}: git blob id mismatch during extraction")
            files[path] = {"sha256": sha256_bytes(data), "git_blob": blob, "size": len(data)}
        baselines[name] = {
            "commit": commit,
            "label": labels.get(name, name),
            "commit_subject": subject,
            "directory": directory,
            "purpose": purposes.get(name, ""),
            "files": files,
            "absent_paths": sorted(absent),
            "required_by": requirements["paths"][name],
        }
    diffs = {}
    for a, b, consumer in requirements["diffs"]:
        p = _git(root, "diff", "--name-status", a, b)
        diffs[f"{a}..{b}"] = {"command": f"git diff --name-status {a} {b}",
                              "entries": p.stdout.splitlines(), "required_by": [consumer]}
    histories = {}
    for path, consumer in requirements["histories"]:
        p = _git(root, "log", "--format=%H", as_of_full, "--", path)
        histories[path] = {"command": f"git log --format=%H {as_of_full} -- {path}",
                           "as_of_commit": as_of_full, "commits": p.stdout.split(),
                           "required_by": [consumer]}
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "description": "Historical research baselines used by the cross-purpose evaluation and "
                       "by the exp-05/exp-06 reuse records. Each listed file is a byte-exact "
                       "copy of the original file at the named commit.",
        "facts_and_derived_metadata": {
            "facts": "Per baseline: commit, commit_subject, files (sha256, git_blob, size, and "
                     "the snapshot contents), absent_paths; diffs; path_history. All read "
                     "directly from git.",
            "derived": "label, directory, purpose, required_by and the selection of paths: "
                       "decided during baseline preparation from the evaluation and experiment "
                       "specifications and the runners' MECHANISMS (research_requirements in "
                       "evaluation/baselines.py).",
        },
        "extraction": {"command": f"python -m evaluation.baselines extract --as-of {as_of_full} "
                                  f"--output {BASELINE_DIR_NAME}",
                       "as_of_commit": as_of_full,
                       "note": "Re-running this command reproduces research-baselines/ byte for "
                               "byte (verified by `python -m evaluation.baselines verify`)."},
        "baselines": baselines,
        "diffs": diffs,
        "path_history": histories,
    }
    validate_manifest(manifest)
    return manifest


def write_manifest(manifest, path):
    Path(path).write_text(json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False)
                          + "\n", encoding="utf-8")


def extract(root=ROOT, as_of="HEAD", out_dir=None):
    out_dir = Path(out_dir or Path(root) / BASELINE_DIR_NAME)
    req = research_requirements(root)
    labels = {"checkpoint_5": "Checkpoint 5", "checkpoint_6a": "Checkpoint 6A",
              "checkpoint_6b": "Checkpoint 6B"}
    manifest = build_manifest(root, req, as_of, out_dir, PURPOSES, labels)
    write_manifest(manifest, out_dir / MANIFEST_NAME)
    return manifest


def _tree(directory):
    directory = Path(directory)
    return {str(p.relative_to(directory)): p.read_bytes()
            for p in sorted(directory.rglob("*")) if p.is_file() and p.name != "README.md"}


def verify(root=ROOT, mode=AUTO):
    """Check the manifest, every snapshot, and, when git history is available, the snapshots
    against git, the recorded diff and history, and that extraction reproduces the snapshot
    directory byte for byte. Returns a report; raises on any failure."""
    report = {"mode": mode}
    snap = BaselineStore(root, mode=SNAPSHOT)
    for commit in snap._by_commit:
        snap.source(commit)
    report["snapshots_verified"] = {n: len(b["files"]) for n, b in snap.manifest["baselines"].items()}
    available, reason = git_repository(root)
    report["git_metadata_available"], report["git_unavailable_reason"] = available, reason
    if mode in MODES:
        store = BaselineStore(root, mode=mode)
        report["sources"] = {n: store.source(b["commit"])
                             for n, b in store.manifest["baselines"].items()}
        for key in store.manifest.get("diffs") or {}:
            a, _, b = key.partition("..")
            store.diff(a, b)
        for path in store.manifest.get("path_history") or {}:
            store.history(path)
        report["diff_and_history_sources"] = {k: v for k, v in store._sources.items()
                                              if k not in store._by_commit}
        if all(v == GIT for v in report["sources"].values()):
            with tempfile.TemporaryDirectory() as tmp:
                as_of = snap.manifest["extraction"]["as_of_commit"]
                extract(root, as_of, tmp)
                same = _tree(tmp) == _tree(Path(root) / BASELINE_DIR_NAME)
            if not same:
                raise BaselineIntegrityError("re-extraction from git does not reproduce "
                                             f"{BASELINE_DIR_NAME}/ byte for byte")
            report["re_extraction_identical"] = True
        else:
            report["re_extraction_identical"] = None
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    v = sub.add_parser("verify", help="verify the manifest, snapshots and (if available) git")
    v.add_argument("--source", choices=MODES, default=None,
                   help=f"baseline source (default: {SOURCE_ENV} or auto)")
    e = sub.add_parser("extract", help="extract the baselines from git (maintainers only)")
    e.add_argument("--as-of", required=True, help="commit whose history fixes path_history")
    e.add_argument("--output", default=BASELINE_DIR_NAME)
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            report = verify(ROOT, args.source or requested_mode())
            print(json.dumps(report, indent=2))
            print("baselines verified")
        else:
            out = Path(args.output)
            if out.exists() and any(out.iterdir()):
                parser.exit(1, f"error: {out} is not empty; extract into an empty directory\n")
            manifest = extract(ROOT, args.as_of, out)
            print(f"extracted {sum(len(b['files']) for b in manifest['baselines'].values())} "
                  f"file(s) into {out}")
    except BaselineError as err:
        parser.exit(1, f"error: {type(err).__name__}: {err}\n")


if __name__ == "__main__":
    main()
