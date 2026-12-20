"""Generate one synthetic capture and measure its untimed verifier in a fresh process."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import resource
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fast_select
import run_queries
import verify_select

PREFIX = b"https://e.test/department/00017/university/003/undergraduate/"


def generate(path, n, layout, ordered):
    """The numeric suffix has fixed width, so lexical order is known independently."""
    typed = hashlib.sha256(b'["x"]')
    wire = hashlib.sha256()
    with path.open("xb") as out:
        def emit(data):
            wire.update(data)
            out.write(data)

        emit(b'{"head":{"vars":["x"]},"results":{"bindings":[')
        for i in range(n):
            if layout == "mixed":
                rank = 65537 * i % n
            elif layout == "descending":
                rank = n - 1 - i
            else:
                rank = i // 500
            want = rank if ordered or layout == "repeated" else i
            emit((b"," if i else b"") + b'{"x":{"type":"uri","value":"' + PREFIX + b'%08d"}}' % rank)
            typed.update(b'\n[{"type":"uri","value":"' + PREFIX + b'%08d"}]' % want)
        emit(b"]}}")
    return [n, typed.hexdigest()], wire.hexdigest()


def usage():
    own = resource.getrusage(resource.RUSAGE_SELF)
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    seconds = sum(x.ru_utime + x.ru_stime for x in (own, child))
    unit = (1 << 20) if sys.platform == "darwin" else 1024
    return seconds, own.ru_maxrss / unit, child.ru_maxrss / unit


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("engine", choices=("rust", "bounded", "canonical"))
    p.add_argument("--binary", type=Path)
    p.add_argument("--rows", type=int, default=100_000)
    p.add_argument("--layout", choices=("mixed", "descending", "repeated"), default="mixed")
    p.add_argument("--ordered", action="store_true")
    p.add_argument("--as-bytes", action="store_true", help="start the Rust wrapper with a resident HTTP body")
    a = p.parse_args()
    if (a.engine == "rust") != bool(a.binary) or (a.as_bytes and a.engine != "rust"):
        p.error("provide --binary and optionally --as-bytes for the rust verifier only")
    if not 1 <= a.rows <= 16_000_000 or (a.layout == "mixed" and math.gcd(a.rows, 65537) != 1):
        p.error("use 1 to 16M rows, coprime to 65537 for mixed input")
    if a.engine == "canonical" and a.rows > 250_000:
        p.error("use at most 250K rows for this in-memory control")
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "result.json"
        expected, wire = generate(path, a.rows, a.layout, a.ordered)
        size = path.stat().st_size
        data = path.read_bytes() if a.as_bytes or a.engine == "canonical" else path
        initial, _, _ = usage()
        start = time.monotonic()
        if a.engine == "rust":
            answer = fast_select.verify(data, a.ordered, binary=a.binary)
        elif a.engine == "bounded":
            with path.open("rb") as source:
                answer = verify_select.verify(source, ordered=a.ordered, max_rows=16_000_000,
                                              max_bytes=4 << 30, scratch_bytes=2 << 30)
        else:
            answer = dict(typed=run_queries.canonical(data, a.ordered))
        wall = time.monotonic() - start
        final, driver, worker = usage()
        if answer["typed"] != expected or (a.engine != "canonical" and
               (answer["bytes"] != size or answer["wire_sha256"] != wire)):
            raise RuntimeError("synthetic verification mismatch")
        if a.engine == "rust" and answer["backend"] != "iri-verify-v1":
            raise RuntimeError("unexpected fallback")
        report = dict(engine=a.engine, layout=a.layout, ordered=a.ordered, input_bytes=isinstance(data, bytes),
                      platform=platform.system(), arch=platform.machine(), python=platform.python_version(),
                      cpu_s=round(final - initial, 4), wall_s=round(wall, 4), driver_peak_mib=round(driver, 2),
                      helper_peak_mib=round(worker, 2), typed=expected, bytes=size, wire_sha256=wire,
                      spill_bytes_peak=answer.get("spill_bytes_peak"))
        if a.binary:
            report["binary_sha256"] = hashlib.sha256(a.binary.read_bytes()).hexdigest()
        print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    main()
