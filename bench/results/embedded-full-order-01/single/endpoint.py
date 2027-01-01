"""Fingerprint the sole zero-step binding expected for the absent endpoint."""

import hashlib
import sys

term = ("<" + sys.stdin.readline().strip() + ">").encode()
assert len(term) > 2
print(
    hashlib.sha256(
        (14 << 60).to_bytes(8, "little") + len(term).to_bytes(8, "little") + term
    ).hexdigest()
)
