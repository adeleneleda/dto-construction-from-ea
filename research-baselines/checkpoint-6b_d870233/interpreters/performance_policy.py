"""Performance policies: explicitly configured duration thresholds for process performance (Checkpoint 6B).

Three things are kept apart:
  purpose profile  what the DTO must represent (ProcessExecution, its attributes)
  lifecycle binding  how observations are associated with that representation
  performance policy  how established durations are assessed (this module)

Thresholds are never embedded in the interpreter. Precedence: a
process-specific threshold, else the policy's default, else none (threshold
assessment unavailable; nothing is substituted). Thresholds are non-negative,
finite numbers of seconds. Only the strictly-greater-than comparison is
supported: a duration equal to its threshold is not an exceedance.
"""

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

from fingerprint import content_fingerprint, sha256_of

POLICY_DIR = Path(__file__).resolve().parent.parent / "performance_policies"
DEFAULT_POLICY = POLICY_DIR / "process-performance-thresholds.yml"
UNIT = "seconds"
STRICTLY_GREATER_THAN = "strictly_greater_than"
PROCESS_SPECIFIC, DEFAULT, UNAVAILABLE = "process_specific", "default", "unavailable"


class PolicyValidationError(ValueError):
    """A performance policy is invalid, or does not apply to the DTO."""


@dataclass(frozen=True)
class PerformancePolicy:
    id: str
    version: str
    status: str | None
    purpose_profile_id: str
    purpose_profile_version: str
    unit: str
    comparison: str
    default_threshold_seconds: float | None
    process_thresholds: dict           # BusinessProcess EA id -> seconds
    file: str | None = None
    file_sha256: str | None = None
    fingerprint: str | None = None

    def threshold_for(self, ea_id):
        """(seconds, source); (None, UNAVAILABLE) when nothing is configured."""
        if ea_id in self.process_thresholds:
            return self.process_thresholds[ea_id], PROCESS_SPECIFIC
        if self.default_threshold_seconds is not None:
            return self.default_threshold_seconds, DEFAULT
        return None, UNAVAILABLE

    def reference(self):
        return {"policy_id": self.id, "policy_version": self.version,
                "policy_fingerprint": self.fingerprint, "policy_file": self.file,
                "policy_sha256": self.file_sha256}


def _seconds(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PolicyValidationError(f"{where}: threshold must be a number of seconds, not "
                                    f"{value!r}")
    if not math.isfinite(value) or value < 0:
        raise PolicyValidationError(f"{where}: threshold must be a finite, non-negative "
                                    f"duration, not {value!r}")
    return float(value)


def _require(mapping, key, where):
    if not isinstance(mapping, dict) or key not in mapping:
        raise PolicyValidationError(f"{where}: missing '{key}'")
    return mapping[key]


def parse_policy(raw, where="performance policy", file=None, file_sha256=None):
    profile = _require(raw, "purpose_profile", where)
    unit = _require(raw, "unit", where)
    if unit != UNIT:
        raise PolicyValidationError(f"{where}: unit must be '{UNIT}', not {unit!r}")
    comparison = _require(raw, "comparison", where)
    if comparison != STRICTLY_GREATER_THAN:
        raise PolicyValidationError(f"{where}: comparison must be '{STRICTLY_GREATER_THAN}', "
                                    f"not {comparison!r}")
    default = raw.get("default_threshold_seconds")
    thresholds = {}
    for item in raw.get("process_thresholds") or ():
        ea_id = _require(item, "ea_id", f"{where}: process_thresholds")
        if ea_id in thresholds:
            raise PolicyValidationError(f"{where}: duplicate threshold for {ea_id}")
        thresholds[ea_id] = _seconds(_require(item, "threshold_seconds",
                                              f"{where}: process_thresholds"),
                                     f"{where}: process_thresholds.{ea_id}")
    return PerformancePolicy(
        id=_require(raw, "id", where),
        version=str(_require(raw, "version", where)),
        status=raw.get("status"),
        purpose_profile_id=_require(profile, "id", f"{where}: purpose_profile"),
        purpose_profile_version=str(_require(profile, "version", f"{where}: purpose_profile")),
        unit=unit,
        comparison=comparison,
        default_threshold_seconds=None if default is None else _seconds(
            default, f"{where}: default_threshold_seconds"),
        process_thresholds=dict(sorted(thresholds.items())),
        file=file,
        file_sha256=file_sha256,
        fingerprint=content_fingerprint(raw),
    )


def load_policy(path=DEFAULT_POLICY):
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return parse_policy(raw, str(path), Path(path).name, sha256_of(path))


def check_policy_applies(policy, skeleton, operational_type="ProcessExecution"):
    """The policy is written for the skeleton's purpose profile, and every
    process-specific threshold names an applicable BusinessProcess."""
    profile = skeleton.get("purpose_profile", {})
    if (profile.get("id"), profile.get("version")) != (policy.purpose_profile_id,
                                                       policy.purpose_profile_version):
        raise PolicyValidationError(
            f"Policy {policy.id} applies to {policy.purpose_profile_id} "
            f"v{policy.purpose_profile_version}, not {profile.get('id')} v{profile.get('version')}")
    applicable = {r["ea_reference"]["concept_id"] for r in skeleton.get("operational_requirements", [])
                  if r["type"] == operational_type}
    unknown = sorted(set(policy.process_thresholds) - applicable)
    if unknown:
        raise PolicyValidationError(
            f"Policy {policy.id} sets thresholds for {unknown}, which have no "
            f"{operational_type} requirement in the DTO skeleton")
