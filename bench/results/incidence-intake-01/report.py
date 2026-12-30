"""Human-readable and exact reports from accepted records only."""
from decimal import Decimal
from fractions import Fraction as Q

import effects as e
import facts as f

PHASE = "slot phase begin_ns elapsed_ns samples maximum_gap_ns min_free_B".split()
ACTOR = ("slot phase role observation exit done_ns user_s sys_s wait4_peak_rss_B "
         "sampled_peak_rss_B positive_samples").split()
STATUS = ("slot block writer transport status build_rc audit12_rc audit14_rc readback_rc "
          "attempt_sha256 record_sha256 clone_receipt_sha256 readback_sha256").split()
PAIRS = [
    ("pipe_minus_file_at_seg", "Pipe minus file, SEG"),
    ("pipe_minus_file_at_held", "Pipe minus file, HELD"),
    ("held_minus_seg_at_file", "HELD minus SEG, file"),
    ("held_minus_seg_at_pipe", "HELD minus SEG, pipe"),
    ("transport", "Pipe minus file, averaged over writers"),
    ("writer", "HELD minus SEG, averaged over transports"),
    ("interaction", "Transport difference in HELD minus transport difference in SEG"),
    ("held_pipe_minus_seg_file", "HELD pipe minus SEG file, both choices changed"),
]


def per_slot(bundle, results):
    status, observations, phases, actors, storage = [], [], [], [], []
    fields = list(next((r["metrics"] for r in results if r), dict(slot=0, block=0, writer="", transport="")))
    for i, (item, result) in enumerate(zip(bundle["slots"], results, strict=True)):
        prefix = [i, 1+i//4, *f.SCHEDULE[i]]
        files = item["files"]
        status.append(prefix+[item["status"], *(item["codes"][k] for k in f.DRIVERS),
                              *(files.get(k) for k in ("ATTEMPT", f.RECORD+"SEAL", "duplicates.json",
                                                       "check/verified.json"))])
        if result is None:
            observations.append(prefix+[None]*(len(fields)-4))
            continue
        values = result["metrics"]
        observations.append([values[k] for k in fields])
        for label, phase in result["phases"].items():
            peak = phase["peaks"]
            phases.append([i, label, *(phase[k] for k in PHASE[2:]), peak["rss_sum_B"]])
            roles = list(phase["usage"])
            if label == "build" and values["transport"] == "pipe":
                roles.append("importer")
            for role in roles:
                info = phase["usage"].get(role, {})
                actors.append([i, label, role, "wait4" if info else "producer_admission",
                               *(info.get(k) for k in ("exit", "done_ns", "user_s", "sys_s", "rss_B")),
                               peak[role+"_rss_B"], phase["positive"][role]])
            last = result["terminal"][label]
            for k in ("total", *f.KINDS, "scratch", "transient"):
                part = "" if k == "total" else k+"_"
                storage.append([i, label, k, *(row[part+unit] for row in (peak, last) for unit in f.UNITS)])
    return {
        "status.tsv": e.as_tsv(STATUS, status),
        "observations.tsv": e.as_tsv(fields, observations),
        "phases.tsv": e.as_tsv(PHASE+["peak_group_rss_B"], phases),
        "processes.tsv": e.as_tsv(ACTOR, actors),
        "storage.tsv": e.as_tsv(("slot phase component peak_logical_B peak_allocated_B "
                                 "end_logical_B end_allocated_B").split(), storage),
    }


def seconds(x):
    return "NA" if x is None else e.display(Q(x)/e.NS, 6)


def gib(x):
    return e.display(Q(x)/(1 << 30), 3)


def narrative(bundle, results):
    accepted = sum(r is not None for r in results)
    rows, components, detail, statements = [], [], [], []
    for i, item in enumerate(bundle["slots"]):
        w, t = f.SCHEDULE[i]
        values = ["NA"]*6
        timing = ["NA"]*7
        if results[i] is not None:
            m = results[i]["metrics"]
            values = [seconds(m["wall_ns"]), seconds(m["logged_cpu_ns"]),
                      format(Decimal(m["rows_per_s"])/10**6, ".6f"), gib(m["peak_group_rss_B"]),
                      gib(m["peak_logical_B"]), gib(m["peak_transient_logical_B"])]
            timing = [seconds(m["map_ns"]), seconds(m["build_ns"]),
                      e.display(Q(m["phase_gap_ns"], 10**6), 3), seconds(m["feeder_ns"]),
                      seconds(m["codes_ns"]), seconds(m["writer_ns"]), m["cpu_per_wall"]]
        components.append("| "+" | ".join([str(i), *timing])+" |")
        rows.append("| "+" | ".join([str(i), w.upper(), t, item["status"], *values])+" |")
    for name, label in PAIRS:
        a, b, avg = (e.difference(results, "wall_ns", name, side) for side in e.BLOCKS)
        detail.append("| "+" | ".join([label, *(seconds(x) for x in (a, b, avg))])+" |")
        if name in list(e.SIMPLE)[:4] and avg is not None and e.signed(a) != e.signed(b):
            statements.append(label.lower().replace("seg", "SEG").replace("held", "HELD"))
    if accepted != 8:
        note = ("Some planned observations did not pass every gate. Each affected contrast is marked NA. "
                "See [status.tsv](status.tsv) for the full roster.")
    elif statements:
        note = "The two blocks gave different signs or a tie for "+", ".join(statements)+"."
    else:
        note = "Each within-factor contrast had the same sign in both blocks. Two repetitions do not establish precision."
    snapshots = [(label, e.scenarios(results, name, "mean")) for name, label in PAIRS]
    sensitivity = [f"| {label} | {seconds(r[4])} | {seconds(r[5])} | {seconds(r[6])} |"
                   for label, r in snapshots]
    return f"""# Billion-triple intake on one Mac

**{accepted} of 8 scheduled builds passed the metadata and semantic checks.** Each build uses 1,253,567,798 triples from the same derived-55-v1 HDT interpretation, with one language tag and 54 IRI substitutions. The [source and registered protocol](../incidence-intake-source-01/README.md) fix the two writers and the choice between staging a code file and using a pipe. This report covers construction through the driver’s terminal sampling boundary. Independent verification and publication occur later.

## Observations in acquisition order

| Slot | Writer | Transport | Status | Wall s | Logged CPU s | M triples/s | Group RSS GiB | Work GiB | Transient GiB |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|
{chr(10).join(rows)}

Wall includes dictionary work on both routes. Throughput divides the same triple count by this full interval. The file route has a separate map phase. The pipe route does that work inside the producer. Comparing the two build phases alone would drop the file route’s map cost. CPU is the sum of user and system times reported by direct waits. The pipe importer has no independent CPU receipt. Concurrent phases and producer subclocks must not be added to wall.

| Slot | Map s | Build s | Driver gap ms | Feeder s | Code handling s | SEG writer s | CPU / wall |
|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(components)}

Map plus build plus the driver gap equals construction wall. Code handling is inside the feeder clock and can include waiting for the importer. The SEG writer clock includes time waiting for input. HELD logs counters without an equivalent internal duration. Its direct wait record is in [processes.tsv](processes.tsv). The CPU ratio uses logged child seconds only. It cannot distinguish scheduling delay, blocked I/O and resource overlap.

RSS, work and transient are sampled peaks. Work includes the dictionary, image being built or completed, code file if present, map metadata and any other named scratch at a given sample. Transient includes scratch and the staged image. See [storage.tsv](storage.tsv) for logical and allocated peak and terminal bytes. Sampling can miss short-lived files and processes.

## Paired wall differences in seconds

Positive means the first named choice took longer. Slots 0–3 form the first block. Slots 4–7 reverse the order. The mean weights both blocks equally. The interaction subtracts the SEG transport difference from the HELD transport difference.

| Contrast | First | Reverse | Mean |
|---|---:|---:|---:|
{chr(10).join(detail)}

{note} The reverse order balances a linear drift by slot position. Cache state, nonlinear drift and competing work remain uncontrolled. These are descriptive results on one host. No cache flush or device durability measurement was established.

## Background sensitivity

Small documentation and fixture checks were allowed during construction. A metadata check during slot 0 took 1.3 s. Documentation and checksum work during slot 5 took 0.6 s. A synthetic source check and directory listing during slot 6 took about 0.9 and 1.5 s. All four exceeded the preferred 0.5 s per command. The OS and interactive UI could also compete with the build.

No overlap penalty was measured. The first scenario subtracts 1.3 s from slot 0 alone. The next two columns vary every observed wall independently by up to ±0.5 s. A separate calculation uses the four reported durations together. If each delayed its slot by its full duration, the mean pipe contrast between HELD and SEG would move by (0.6 − 2.4) / 2 = −0.9 s. The file contrast would move by 1.3 / 2 = +0.65 s. The interaction would move by −1.55 s. These hypothetical changes illustrate sensitivity. All reported observations retain the recorded times. Actual interference is unknown in both blocks.

| Mean contrast | Slot 0 scenario s | Low s | High s |
|---|---:|---:|---:|
{chr(10).join(sensitivity)}

## Evidence

The expected paired payload is 11,090,626,964 logical bytes for SEG and 8,796,333,372 for HELD, including the same 3,086,177,252-byte dictionary. The file route additionally stages 2,918,431,112 code bytes outside the pair. Accepted builds agree with the reference PSO commitment. SEG uses whole-image byte equality under the historical reader. HELD additionally has a separate two-order readback receipt for 8,604 predicates. The receipts attest to the numeric relation and dictionary. They do not test arbitrary queries.

[Methods and replay](METHODS.md) describe the exact clocks and checks. [Observations](observations.tsv), [phase windows](phases.tsv), [processes](processes.tsv), [paired values](pairs.tsv), [all contrasts](effects.tsv), [reverse repeats](repeat.tsv) and [sensitivity](sensitivity.tsv) retain the raw signs and any losses. The [binding](binding.json) includes the acquisition commitments and the source packet pin.
""".encode("utf-8")


def render(bundle, records):
    return per_slot(bundle, records) | e.tables(records) | {"README.md": narrative(bundle, records)}
