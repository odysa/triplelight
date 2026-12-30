"""Independent hand calculations, row-wise reduction and rejection checks."""
import csv
from decimal import Decimal
from fractions import Fraction
import io
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import effects
import facts as f
import meter
import records
import verify
from facts import need


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise ValueError("invalid control admitted")


def algebra():
    # Synthetic wall values only. The two blocks share treatment values
    # with added linear drift by position. Reversal must remove that drift.
    raw = [100, 65, 90, 70, 70, 90, 65, 100]
    fake = [dict(metrics=dict(wall_ns=(v+i)*10**9)) for i, v in enumerate(raw)]
    exact = dict(pipe_minus_file_at_seg=-10, pipe_minus_file_at_held=-5,
                 held_minus_seg_at_file=-30, held_minus_seg_at_pipe=-25,
                 held_pipe_minus_seg_file=-35, transport=-7.5, writer=-27.5, interaction=5)
    for label, expected in exact.items():
        got = effects.difference(fake, "wall_ns", label, "mean")
        need(got == expected*10**9, "linear drift cancellation")
    test = effects.scenarios(fake, "pipe_minus_file_at_seg", "mean")
    need(test[4:7] == [-9350000000, -11000000000, -9000000000], "sensitivity coefficient")
    fake[0] = None
    need(effects.difference(fake, "wall_ns", "interaction", "mean") is None, "missing-cell suppression")
    need(effects.difference(fake, "wall_ns", "interaction", "reverse") is not None, "reverse lost")
    need(effects.difference(fake, "wall_ns", "pipe_minus_file_at_held", "mean") is not None,
         "unaffected observations lost")
    objects = {}
    failed = records.add(0, {"build.rc": b"1\n", "build.err": b"private text\n"}, None, objects)
    need(failed["status"] == "failed" and not objects and b"private" not in f.encode(failed),
         "failure privacy")
    need(records.add(0, {}, None, {})["status"] == "unobserved", "missing record")


def independently(observed, raw):
    v = observed["metrics"]
    times, cpu, rss, transient, scratch, allocated = 0, Decimal(0), 0, 0, 0, 0
    phases = ("map", "build") if v["transport"] == "file" else ("build",)
    for name in phases:
        receipt = f.parse(raw[f.RECORD+name+".json"])
        times += receipt["elapsed_ns"]
        for role in receipt["usage"].values():
            cpu += Decimal(str(role["user_s"]))+Decimal(str(role["sys_s"]))
        rows = csv.DictReader(io.StringIO(raw[f.RECORD+name+".tsv"].decode()), delimiter="\t")
        for line in rows:
            row = {k: int(value) for k, value in line.items()}
            rss = max(rss, sum(value for key, value in row.items() if key.endswith("_rss_B")))
            kept = sum(row[k+"_logical_B"] for k in ("dictionary", "metadata", "image"))
            transient = max(transient, row["logical_B"]-kept)
            scratch = max(scratch, row["logical_B"]-kept-row["staged_logical_B"])
            allocated = max(allocated, row["allocated_B"]-sum(row[k+"_allocated_B"] for k in
                                                              ("dictionary", "metadata", "image")))
    need((rss, transient, scratch, allocated) == tuple(v[k] for k in
         ("peak_group_rss_B", "peak_transient_logical_B", "peak_scratch_logical_B",
          "peak_transient_allocated_B")), "independent trace reduction")
    need(abs(cpu*10**9-v["logged_cpu_ns"]) <= 3, "CPU reduction")
    wall = int(raw["build.log"].splitlines()[-1].split()[2])
    need(times+v["phase_gap_ns"] == wall == v["wall_ns"], "wall reconciliation")
    rate = Fraction(f.N*10**9, wall)
    need(abs(Fraction(v["rows_per_s"])-rate) <= Fraction(1, 2_000_000), "throughput denominator")
    # Direct component mutation tests bypass the outer digest check.
    writer, transport = v["writer"], v["transport"]
    meta = {k.removeprefix(f.RECORD): val for k, val in raw.items() if k.startswith(f.RECORD)}
    changed = meta | {"construction.json": f.encode(dict(wall_ns=1))}
    refused(meter.account, changed, writer, transport)
    lines = meta["build.tsv"].splitlines(keepends=True)
    first = lines[1].split(b"\t")
    first[1] = b"123"
    changed = b"".join([lines[0], b"\t".join(first), *lines[2:]])
    refused(meter.phase_samples, changed, writer, transport, "build", v["build_ns"])
    bad = meta["producer.stderr"].replace(f.ORDERS["PSO"].encode(), b"0"*64)
    refused(meter.producer, meta | {"producer.stderr": bad}, writer, transport)
    refused(audit.driver, raw["build.log"], transport, wall+1, observed["phases"], meta)


def run(pin):
    algebra()
    receipt, bundle, objects, observed = verify.verify(f.HOME, pin)
    for item, result in zip(bundle["slots"], observed, strict=True):
        if result is not None:
            raw = records.recover(item, objects)
            independently(result, raw)
            refused(audit.accepted, item["slot"], raw | {"audit12.log": b""}, item["files"])
    return receipt


if __name__ == "__main__":
    f.need(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site, "use -IBS")
    sys.stdout.buffer.write(f.encode(run(sys.argv[1])))
