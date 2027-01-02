"""Block dispatch crossover on frozen images. Run with old and new binary and image directory."""

from pathlib import Path
import sys
import os
import hashlib
import subprocess
import json
import gzip
import statistics

old, new, root = map(lambda x: Path(x).resolve(), sys.argv[1:4])
os.environ["RAYON_NUM_THREADS"] = "1"
data = {}
for scale in ("100m",) if "--wide" in sys.argv else ("1m", "100m"):
    results = data[scale] = {}
    arms = ["D-lists", "D-nibble"]
    for arm in arms:
        image = root / (scale + "-" + arm + ".img")
        with image.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        results[arm] = dict(sha=digest, proof=[], passes=[])
    for i, order in enumerate(
        [[0, 1], [0, 1], [1, 0], [1, 0], [0, 1], [1, 0], [0, 1], [0, 1], [1, 0]]
    ):
        for j in order:
            for arm in arms[:: 1 - 2 * (i % 2)]:
                image = root / (scale + "-" + arm + ".img")
                packet = subprocess.check_output(
                    [
                        [old, new][j],
                        arm,
                        "time" if i else "proof",
                        image,
                        root / (scale + ".json"),
                    ]
                )
                rows = [json.loads(line) for line in packet.splitlines()]
                results[arm]["passes" if i else "proof"].append([j, rows])
    for arm in arms:
        for j in [0, 1]:
            samples = [
                sum(r["ns"] for r in rows[1:]) / 1e6
                for version, rows in results[arm]["passes"]
                if j == version
            ]
            print(scale, arm, j, statistics.median(samples), flush=True)
    Path(scale + ".json.gz").write_bytes(
        gzip.compress(json.dumps(results).encode(), mtime=0)
    )
