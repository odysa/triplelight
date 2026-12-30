"""Exercise restoration and the historical data contracts without native workers."""
import csv
from io import StringIO
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release as kit
from release import need, tsv


def refuse(f, *args):
    try:
        f(*args)
    except (OSError, ValueError):
        return
    raise ValueError(f"expected rejection from {f.__name__}")


def restore(tmp):
    source, pin = kit.checked()
    refuse(kit.checked, kit.HERE, "0" * 64)
    out = tmp / "originals"
    kit.store(out, source)
    need(kit.sources(out) == source, "restored files")
    refuse(kit.store, out, source)
    mirror = tmp / "mirror"
    kit.store(mirror, kit.packed(source) | {k: kit.read(kit.HERE / k) for k in kit.WRAPPERS | {kit.SEAL}})
    need(kit.checked(mirror, pin) == (source, pin), "mirror identity")
    extra = mirror / "extra"
    extra.mkdir()
    refuse(kit.checked, mirror)
    extra.rmdir()
    solver = mirror / "margin1261" / "solve.py"
    solver.write_bytes(b"# replaced\n")
    source["margin1261/solve.py"] = solver.read_bytes()
    # Refresh the outer table to ensure the original solver pin is enforced too.
    wrappers = {k: kit.read(mirror / k) for k in kit.WRAPPERS}
    (mirror / kit.SEAL).write_bytes(kit.inventory(kit.packed(source) | wrappers))
    refuse(kit.checked, mirror)
    solver.unlink()
    solver.symlink_to(out / "margin1261" / "solve.py")
    refuse(kit.checked, mirror)
    return out


def oracle(checks):
    # One 2x3 frame missing one edge, then disjoint edges crossing the stripe boundary.
    n = (24 << 20) + 1
    control = checks.encode_control([(0, 5, 2, 3, 0, 1, 3, 2, 13, 9, 23),
                                     (1, n, n, n, n, n, 1, 1, n, n, n)])
    roster = tsv("p", "n", "g") + tsv(9, 5, 3) + tsv(12, n, n)
    files = kit.reconstruct(control, roster)
    need(files["answers.tsv"] == b"predicate\tn\tg\tanswer\n9\t5\t3\t23\n" + tsv(12, n, n, n),
         "answer format")
    header = b"predicate\tsubjects\tsingle_in\tsingle_out\tmax_in\tmax_out\tsum_in_sq\tsum_out_sq\tstripes\n"
    need(files["audit.tsv"] == header + tsv(9, 2, 1, 0, 2, 3, 9, 13, 1)
         + tsv(12, n, n, n, 1, 1, n, n, 2), "oracle axes and stripe count")
    need(kit.ORACLE == {"answers.tsv": checks.ANS, "audit.tsv": checks.AUDIT}, "reference anchors")
    refuse(kit.recover, control, roster)
    refuse(kit.reconstruct, control, roster.replace(b"12\t", b"9\t"))
    refuse(kit.reconstruct, control, roster.replace(b"5\t3", b"5\t2"))
    refuse(kit.reconstruct, control.replace(b"\n0\t", b"\n00\t"), roster)
    refuse(kit.reconstruct, control[:-1], roster)
    refuse(kit.reconstruct, control, roster + tsv(13, n, n))


def graph(rows, cols, edges):
    from plan import Band
    from execute import evaluate

    def bands(lists):
        return [Band(len(v), len(v), len(v)) for v in lists]

    left = {s: i for i, s in enumerate(sorted({s for s, _ in edges}))}
    right = {o: j for j, o in enumerate(sorted({o for _, o in edges}))}
    outgoing = [[] for _ in range(rows)]
    incoming = [[] for _ in range(cols)]
    for s, o in edges:
        outgoing[left[s]].append(right[o])
        incoming[right[o]].append(left[s])
    return evaluate(bands(outgoing), bands(incoming), outgoing.__getitem__, incoming.__getitem__)


def neutral(out):
    sys.path[:0] = [str(out / d) for d in ("marginreal1264/hist", "margin1261", "supporttruth1179")]
    import checks
    import fixture
    import solve
    import tiny
    oracle(checks)
    need(list(fixture.source()) == list(tiny.source()), "neutral sources")
    refs, expected = checks.fixture()
    hist = bytearray(tsv(*checks.HIST.split()))
    for i, pair in enumerate(expected):
        for side, buckets in zip("RC", pair, strict=True):
            for degree, count in buckets.items():
                hist.extend(tsv(i, side, degree, count))
    _, costs, totals = solve.policies(bytes(hist), 77, 5804)
    prices = csv.DictReader(StringIO(costs.decode("ascii")), delimiter="\t")
    total = 0
    for row, price, (_, _, edges) in zip(refs, prices, tiny.source(), strict=True):
        answer, work = graph(row[2], row[3], set(edges))
        need((answer, work) == (row[-1], int(price["mixed"])), "uncompressed execution")
        total += work
    need(total == totals["mixed"], "total matched price")
    refuse(solve.policies, bytes(hist), 77, 5805)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        neutral(restore(Path(directory).resolve()))
    print("restoration, refusals, oracle inversion and 77 synthetic weighted counts passed")
