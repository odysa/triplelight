"""Deterministic independent pipe and file commitments. No source image or HDT."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "driver"))
from acquire import validate_kit
from proof import arm, digest, encode, executables, small

if __name__ == "__main__":
    folder = Path(sys.argv[1])
    kit = validate_kit()
    pin = digest(small(folder / "SHA256SUMS"))
    executables(folder, pin)
    records = {mode: arm(mode, pin) for mode in ("file", "pipe")}
    print(
        json.dumps(
            dict(
                binary_manifest=pin,
                driver_manifest=kit,
                stamps={k: digest(encode(v)) for k, v in records.items()},
                arms=records,
            ),
            indent=2,
            sort_keys=True,
        )
    )
