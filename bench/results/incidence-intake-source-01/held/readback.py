"""Optional fresh PSO and POS audit of a direct HELD image, outside construction."""
from hashlib import file_digest
from pathlib import Path
import sys


def sha(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def readback(ref, build, held, out):
    if not __debug__:
        raise RuntimeError("assertions required")
    assert sha(ref/"SHA256SUMS") == "f3199f22bc9345622ff4f2ed500866986ea76d045b4a008e8d6b8a9cfefab44d"
    for line in (ref/"SHA256SUMS").read_text().splitlines():
        digest, key = line.split("  ")
        assert sha(ref/key) == digest
    sys.path.insert(0, str(ref))
    import replay
    import audit
    audit.check()
    expected = audit.load(audit.EVIDENCE / "audit/verified.json")
    frames = replay.parse(audit.EVIDENCE / "frames.tsv", audit.MAX, audit.LIMIT)
    exe = build/"census"
    binary = sha(exe)
    assert (build/"readback.sha256").read_text() == f"{binary}  census\n"
    assert held.is_file() and not held.is_symlink() and held.stat().st_size == audit.SIZE
    assert sha(held) == audit.HELD == expected["archive"]
    out.mkdir(mode=0o700)
    replay.save(out/"input.json", dict(binary=binary, archive=audit.HELD, kit=sha(ref/"SHA256SUMS")))
    orders = replay.launch([exe,"emit",held,"both",str(audit.LIMIT)], out, "emit",
                           lambda pipe: replay.collect(pipe, out, frames, audit.SOURCE))
    assert orders == expected["orders"] and sha(held) == audit.HELD and sha(exe) == binary
    proofs = {name:sha(out/name) for name in ("orders.json","streams.tsv","emit.err")}
    assert all(h == expected["hashes"][name] for name,h in proofs.items())
    replay.save(out/"verified.json", dict(orders=orders, hashes=proofs, input=sha(out/"input.json"),
                                         receipt=sha(out/"emit.json")))
    print(sha(out/"verified.json"))


if __name__ == "__main__":
    readback(*(Path(x).resolve(strict=True) for x in sys.argv[1:4]), Path(sys.argv[4]))
