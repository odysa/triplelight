"""Account for an application-level miss per complete POS frame."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from audit import event, finish, policy
from factorial import replay as check_factorial
from prepare import require
from verify_frames import BLOCK, DIRECTORY, HEADER


def cost(sizes, frames, donors, debit):
    ranks = [i for i, _, _ in donors]
    require(ranks == sorted(set(ranks)) and all(0 <= i < frames for i in ranks), "wrong reference rank")
    max_payload = 27 + BLOCK * 24
    require(all(27 <= a <= max_payload and (b == 0 or 27 <= b <= max_payload) for _, a, b in donors),
            "bad OSP size")
    extra = sum(a + b for _, a, b in donors)
    overhead = HEADER.size + DIRECTORY.size * frames + 32
    totals = {}
    for cell in ("off", "A", "AS"):
        pos = sizes[cell]["pos"] - overhead
        calls = frames + (len(donors) if cell == "AS" else 0)
        payload = pos + (extra if cell == "AS" else 0)
        totals[cell] = dict(pos_payload=pos, payload=payload, calls=calls, charged=payload + debit * calls)
    return dict(frames=frames, extra_calls=len(donors), two_donors=sum(b > 0 for _, _, b in donors),
                extra_bytes=extra, debit=debit, layout=totals)


def replay(root, source=None):
    check_factorial(root)
    path = root / "requests.jsonl.gz"
    out = root / "requests.json"
    data = gzip.compress(source.read_bytes(), mtime=0) if source else path.read_bytes()
    rows = iter(map(json.loads, gzip.decompress(data).splitlines()))
    probe = json.loads(gzip.decompress((root / "factorial.json.gz").read_bytes()))["pos"]
    event(rows, "graph", graph=probe[0]["graph"], boot=probe[0]["boot"])
    require(next(rows) == probe[1], "changed release")
    files = next(x["files"] for x in probe if x["event"] == "build" and x["cell"] == "AS")
    event(rows, "build", cell="AS", engine="system", files=files)
    event(rows, "verify", cell="AS", engine="system")
    donors = event(rows, "requests", cell="AS")["donors"]
    finish(rows)
    table = json.loads((root / "factorial.json").read_bytes())
    shared = table["decoded"]["AS"]
    require(shared["references"] == len(donors), "different reference count")
    result = cost(table["files"], shared["blocks"], donors, int(policy()["build"]["TL_POS_CALL_BYTES"]))
    result["sha256"] = sha256(data).hexdigest()
    text = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if source:
        require(not path.exists() and not out.exists(), "preserve existing donor receipts")
        path.write_bytes(data)
        out.write_text(text)
    require(out.read_text() == text, "stale donor accounting")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seal", type=Path)
    args = parser.parse_args()
    replay(args.root, args.seal)
