"""Content fingerprints, recorded in generated files so their inputs can be traced.

Two kinds are used:
- sha256_of(path): the sha256 of a file's bytes (EA models, traversal rules,
  purpose profiles, experiment inputs).
- content_fingerprint(value): the sha256 of a JSON-compatible value in a
  canonical serialisation (canonical_json: keys sorted, no insignificant
  whitespace, UTF-8, non-ASCII kept). It is used for parsed configuration
  (feedback configuration, semantic rule, observation binding, proposal
  policy), in-memory artefacts (selected scope, DTO skeleton) and analytical
  records. It is insensitive to YAML comments, key order and formatting, and
  sensitive to any change of content, whatever its declared version.

A fingerprint establishes content identity, which supports reproducibility
and consistency checks. It says nothing about whether the content is correct.
"""

import hashlib
import json
from pathlib import Path


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_fingerprint(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
