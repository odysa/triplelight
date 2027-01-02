"""Replay N/1000 admission from a fresh directory with pinned input files."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from panel import requests

base = Path(__file__).resolve().parent.parent / "reverse-cap-01"
sys.path.insert(0, str(base))
from oracle import reference  # noqa: E402

binary = Path(sys.argv[1]).resolve()
os.environ["RAYON_NUM_THREADS"] = "1"
records = {}
for line, budget in zip(
    (base / "data.sha256").read_text().splitlines(), [275803, 23671089], strict=True
):
    digest, name = line.split()
    src = Path(name)
    with src.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == digest
    count = src.stat().st_size // 24
    truth = reference(src, count, 1000)
    query = Path(src.stem + ".expanded.json")
    query.write_text(json.dumps([q for q, _, _ in requests(truth)]))
    packet = records[src.stem] = dict(oracle=truth)
    for arm in ["D-lists", "D-nibble"]:
        image = Path(src.stem + "-" + arm + ".expanded.img")
        assert not image.exists()
        result = subprocess.run(
            [binary, arm, "certify", src, image, str(count // 1000), str(budget)],
            capture_output=True,
            text=True,
        )
        if result.returncode:
            assert not image.exists() and "3/2 cap requires" in result.stderr, (
                result.stderr
            )
            packet[arm] = dict(error=result.stderr.strip())
            continue
        proof = subprocess.check_output([binary, arm, "proof", image, query], text=True)
        packet[arm] = dict(
            cert=json.loads(result.stderr),
            build=json.loads(result.stdout),
            proof=[json.loads(line) for line in proof.splitlines()],
        )
Path("expanded.json.gz").write_bytes(
    gzip.compress(json.dumps(records).encode(), mtime=0)
)
