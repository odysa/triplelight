"""Small independent stream fixtures. This script materializes both orders.
Do not use it to produce input or report resource cost at scale.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import threading

ROW = struct.Struct("<QQQ")
S = 92_498_623
LIMIT = 22_528


def preflight(stream):
    cases = []
    for n, grant, admitted in [(100_000_000, LIMIT, True), (1_253_567_798, LIMIT, True),
                               (1_253_567_798, 16_384, False)]:
        proc = subprocess.run([stream, "preflight", str(n), str(S), str(grant)],
                              capture_output=True, text=True, timeout=30, check=False)
        data = json.loads(proc.stdout)
        assert data["eligible"] == admitted == (proc.returncode == 0)
        assert data["grant"] == grant << 20
        vector = 8*((n+63)//64 + (n+511)//512)
        assert data["array_bytes"] == [value+(8 << 20) for value in
                                       [14*n + 8*S + 5*vector, 12*n + 16*vector,
                                        8*n + 38*vector]]
        cases.append(dict(n=n, subjects=S, exit=proc.returncode,
                          diagnostic=proc.stderr.strip(), **data))
    return cases


def send(fifo, binary, complete):
    # Break both within and across u64 fields and 24-byte records.
    with fifo.open("wb", buffering=0) as pipe:
        at = 0
        view = memoryview(binary)
        for step in (1, 2, 7, 8, 23, 24, 25, 1307, 12799):
            if at < len(view):
                at += pipe.write(view[at:at+step])
        while at < len(view):
            at += pipe.write(view[at:at+65537])
    complete.append(at)


def fifos(stream, dimensions, pos, spo, image, root, env):
    first, second = root/"pos", root/"spo"
    os.mkfifo(first)
    os.mkfifo(second)
    sent = []

    def produce():
        # Do not acquire the second path until the first is closed.
        send(first, pos, sent)
        send(second, spo, sent)

    writer = threading.Thread(target=produce, daemon=True)
    writer.start()
    result = subprocess.run([stream, "build", *dimensions, first, second, image],
                            check=True, capture_output=True, timeout=180, env=env)
    writer.join(timeout=5)
    assert sent == [len(pos), len(spo)]
    return json.loads(result.stdout)


def check(builder, stream, path, root, cuts='off'):
    spo = path.read_bytes()
    rows = list(ROW.iter_unpack(spo))
    if not 0 < len(rows) <= 1_000_000:
        raise ValueError("expected a small nonempty control")
    assert all(a < b for a, b in zip(rows, rows[1:]))
    pos_rows = sorted((p, o, s) for s, p, o in rows)
    pos = b"".join(ROW.pack(*triple) for triple in pos_rows)
    expected = [len({r[i] for r in rows}) for i in range(3)]
    groups = len({(s, p) for s, p, _ in rows})
    n = len(rows)
    dimensions = [str(n), str(expected[0]), str(LIMIT)]
    original, target = root/"resident", root/"stream"
    env = {k: v for k, v in os.environ.items() if not k.startswith("TL_SUCCINCT_")}
    env.update(TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_ASSEMBLY="emit", TL_SUCCINCT_CUTS=cuts,
               TL_SUCCINCT_AXIS="ternary-price")
    subprocess.run([builder, "@"+str(path), str(n), "1", "build", original],
                   env=env, stdout=subprocess.DEVNULL, check=True, timeout=180)
    receipt = fifos(stream, dimensions, pos, spo, target, root, env)
    assert receipt["distinct"] == receipt["pos_records"] == receipt["spo_records"] == n
    assert receipt["groups"] == groups and receipt["alphabet"] == expected
    reference = original.read_bytes()
    assert target.read_bytes() == reference
    assert receipt["total"] == len(reference)
    assert sum(receipt[k] for k in ("navigation", "payload", "framing", "replicas")) == len(reference)
    converted = b"".join(ROW.pack(s, p, o) for p, o, s in pos_rows)
    result = subprocess.run([stream, "compare", *dimensions, "-", path, original,
                             "--canonical-pos"], input=converted,
                            capture_output=True, check=True, timeout=180, env=env)
    assert json.loads(result.stdout) == {**receipt, "action": "compare"}
    return dict(spo_sha256=sha256(spo).hexdigest(), pos_sha256=sha256(pos).hexdigest(),
                image_sha256=sha256(reference).hexdigest(), canonical_sha256=sha256(converted).hexdigest(),
                fifo_pair=True, canonical_stdin=True, equal_bytes=True, **receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stream", type=Path, required=True)
    parser.add_argument("--verify", action="store_true", help="exercise bounded reopen too")
    parser.add_argument("--builder", type=Path, required=True)
    parser.add_argument("--rows", type=Path, required=True)
    parser.add_argument("--cuts", choices=("off", "span"), default="off")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        result = check(args.builder.resolve(), args.stream.resolve(), args.rows, Path(work), args.cuts)
        if args.verify:
            image = Path(work)/"stream"
            checks = []
            mib = 1 + (result["total"] + (1 << 20) - 1)//(1 << 20)
            for grant, admitted in [(mib, True), (mib-1, False)]:
                proc = subprocess.run([args.stream.resolve(), "verify", image, str(grant)],
                                      capture_output=True, text=True, timeout=30, check=False)
                assert admitted == (proc.returncode == 0)
                if admitted:
                    info = json.loads(proc.stdout)
                    assert info == dict(action="verify", distinct=result["distinct"],
                                        grant=grant << 20, total=result["total"])
                else:
                    assert "OutOfMemory" in proc.stderr and not proc.stdout
                checks.append(dict(mib=grant, exit=proc.returncode, granted=admitted,
                                   diagnostic=proc.stderr.strip()))
            result["reader"] = checks
    print(json.dumps(dict(preflight=preflight(args.stream.resolve()), pilot=result),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
