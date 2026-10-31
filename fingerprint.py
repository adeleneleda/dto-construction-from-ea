"""Content fingerprints, recorded in generated files so their inputs can be traced."""

import hashlib
from pathlib import Path


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
