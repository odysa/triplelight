"""Offline replay of synthetic HTTP and embedded owned-result evidence."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence as e
from evidence import p, check, wire, pin, digest


def marker(event):
    if not event:
        return b""
    keys = ["mode", "status", *p.accounting.CORE, *p.accounting.EXTRA]
    return ("DIAGONAL342 " + " ".join(f"{k}={event[k]}" for k in keys) + "\n").encode()


def graph_failure(model, body):
    try:
        p.graph_check(model["graph"], body)
    except ValueError as err:
        check(str(err) == "named triples or blank count", "unexpected graph failure")
    else:
        raise ValueError("pilot graph now passes")
    labels = {
        term["value"]
        for row in p.parse(body)["results"]["bindings"]
        for term in row.values()
        if term["type"] == "bnode"
    }
    check(len(labels) == 6, "pilot blank labels")


def http_frame(frame, body, files, position, previous, expected):
    phase, index, name = expected
    stem = f"{position:02d}"
    check(
        files[stem + ".body"] == pin(body) and files[stem + ".frame"] == pin(wire(frame)), "HTTP frame seal"
    )
    check((frame["name"], frame["phase"], frame["index"]) == (name, phase, index), "HTTP assignment")
    check(
        0 < previous <= frame["begin"] < frame["end"]
        and frame["code"] == 200
        and frame["media"] in ("application/sparql-results+json", "application/json"),
        "HTTP clock or response",
    )
    check(pin(body) == [frame["bytes"], frame["sha256"]], "HTTP response digest")


class Answers:
    def __init__(self, models):
        self.models = models
        self.bodies = {k: v.encode() for k, v in e.load("bodies").items()}
        check(all(digest(v) == k and len(v) <= 32 * p.MIB for k, v in self.bodies.items()), "body pool")
        self.used = set()
        self.grades = {}

    def fetch(self, code):
        check(code in self.bodies, "missing body")
        self.used.add(code)
        return self.bodies[code]

    def rejected(self, attempt, entry):
        r = entry["receipt"]
        frames = entry["frames"]
        check(not r["ok"] and not r["rows"], "failed worker published rows")
        if attempt == "01":
            check(
                not frames
                and "ready" not in entry
                and r["error"] == "ValueError: unexpected listener"
                and r["proc"]["code"] == -9,
                "listener failure",
            )
            return 0
        check(
            attempt == "02"
            and r["job"]["arm"] == "O"
            and len(frames) == 56
            and r["error"] == "ValueError: named triples or blank count",
            "quarantined worker",
        )
        prev = entry["ready"]
        for i, (assignment, frame) in enumerate(zip(p.calls(r["job"]), frames, strict=True)):
            body = self.fetch(frame["sha256"])
            http_frame(frame, body, r["records"], i, prev, assignment)
            prev = frame["end"]
            if frame["name"] == "graph":
                graph_failure(self.models["small"], body)
        check(prev <= r["proc"]["done"], "pilot deadline")
        return len(frames)

    def grade(self, job, row, body, trace):
        key = (
            job["profile"],
            job["api"],
            job["arm"],
            bool(job["block"]),
            row["name"],
            row["sha256"],
            trace,
        )
        if key not in self.grades:
            grade = p.grade(self.models[job["profile"]], job, row["name"], body, trace)
            check(grade["status"] in ("gate", "match") and grade["rows"] <= 100000, "incorrect response")
            if row["name"] not in p.GATES and not grade["arq_exact"]:
                check(
                    row["name"] in p.model.SLICES and not job["block"] and grade["semantic"], "ARQ mismatch"
                )
            self.grades[key] = grade
        return self.grades[key]

    def check_worker(self, entry, counts):
        record = entry["receipt"]
        files = record["records"]
        job = record["job"]
        http = job["api"] == "http"
        prev = entry["ready"] if http else 0
        last = 0
        if http:
            check(len(entry["frames"]) == len(record["rows"]), "HTTP coverage")
        else:
            prefix = "Oxigraph read-only open in " if job["arm"] == "O" else "open and statistics in "
            log = sha256((prefix + entry["open"] + "\n").encode())
        for pos, (assigned, row) in enumerate(zip(p.calls(job), record["rows"], strict=True)):
            phase, index, name = assigned
            check(
                (row["name"], row["phase"]) == (name, phase) and row["native_ns"] > 0,
                "query order or duration",
            )
            code = row["sha256"]
            body = self.fetch(code)
            trace = marker(row.get("trace"))
            grade = self.grade(job, row, body, trace)
            fields = dict(
                grade, name=name, phase=phase, native_ns=row["native_ns"], begin_ns=row["begin_ns"]
            )
            if http:
                frame = entry["frames"][pos]
                http_frame(frame, body, files, pos, prev, assigned)
                check(
                    frame["begin"] == row["begin_ns"] and frame["end"] - frame["begin"] == row["native_ns"],
                    "HTTP interval",
                )
                check(
                    last <= frame["offset"] and frame["last"] - frame["offset"] == len(trace),
                    "HTTP marker length",
                )
                fields.update(code=frame["code"], media=frame["media"])
                last, prev = frame["last"], frame["end"]
            else:
                check(row["begin_ns"] >= prev and row["drop_ns"] >= 0, "owned interval")
                fields["drop_ns"] = row["drop_ns"]
                log.update(trace + f"BODY {len(body)}\n".encode())
                log.update(body)
                log.update(
                    f"{index} {int(phase == 'repeat')} {row['rows']} {row['native_ns']} {row['drop_ns']} {row['begin_ns']}\n".encode()
                )
                prev = row["begin_ns"] + row["native_ns"] + row["drop_ns"]
            check(wire(fields) == wire(row), "answer or original clock fields")
            if name in p.GATES:
                counts["gates"] += 1
            else:
                counts["match"] += 1
                counts["arq_exact"] += int(row["arq_exact"])
                if trace:
                    check(
                        not job["block"] and job["arm"] == "A" and row["trace"]["status"] == "accepted",
                        "activation",
                    )
                    counts["markers"] += 1
        if http:
            check(last <= files["worker.log"][0] and prev <= record["proc"]["done"], "HTTP termination")
        else:
            check(log.hexdigest() == files["worker.log"][1], "owned timing and answer seal")
            check(prev <= record["proc"]["done"] - entry["launch"]["enter"], "owned termination")


def validate(campaigns, models, plan):
    answers = Answers(models)
    rows = []
    for attempt, c in zip(e.RUNS, campaigns, strict=True):
        reg = c["registration"]
        check(reg["binaries"] == campaigns[-1]["registration"]["binaries"], "executable identities")
        e.registration(reg, models, plan)
        stores, clock = e.setup(attempt, c, models)
        prior = None
        for stage, phase, seal in zip(
            e.STAGES[: len(e.PHASES[attempt])], c["phases"], e.PHASES[attempt], strict=True
        ):
            f = phase["final"]
            e.phase_start(attempt, stage, f, c["prepared"], clock, seal, prior)
            counts = Counter()
            jobs = e.jobs(plan, stage)
            n = len(phase["workers"])
            check(
                f["assigned"] == sum(2 * len(j["order"]) for j in jobs)
                and f["blocked"] == sum(2 * len(j["order"]) for j in jobs[n:]),
                "job coverage",
            )
            prior = seal
            clock = f["start"]
            quarantine = unissued = 0
            for job, entry, (uid, code) in zip(jobs[:n], phase["workers"], f["receipts"], strict=True):
                clock = e.worker_start(entry, job, stage, stores, clock)
                record = entry["receipt"]
                check(job["id"] == uid, "job ID")
                if record["ok"]:
                    check(digest(wire(record)) == code, "receipt seal")
                    answers.check_worker(entry, counts)
                else:
                    quarantine = answers.rejected(attempt, entry)
                    unissued = 2 * len(job["order"]) - quarantine
            check(
                clock <= f["end"]
                and counts["match"] + counts["gates"] == f["verified"]
                and f["assigned"] == f["verified"] + f["blocked"] + unissued + quarantine,
                "stage totals",
            )
            if f["complete"]:
                check(phase["audit"] == dict(counts=dict(counts), pin=seal, stage=stage), "private audit")
            rows.append(
                (
                    attempt,
                    stage,
                    n,
                    f["assigned"],
                    f["verified"],
                    counts["gates"],
                    counts["match"],
                    counts["arq_exact"],
                    counts["match"] - counts["arq_exact"],
                    counts["markers"],
                    quarantine,
                    unissued,
                    f["blocked"],
                )
            )
            clock = f["end"]
    check(answers.used == answers.bodies.keys(), "orphan body")
    return rows


def replay():
    models, plan = e.verify_inputs()
    campaigns = [e.load("run" + k) for k in e.RUNS]
    coverage = validate(campaigns, models, plan)
    import figures
    import summary

    tables, panels = summary.rebuild(campaigns, coverage, e.load("reference"))
    tables["throughput.svg"] = figures.throughput(panels)
    tables["increment.svg"] = figures.increment(panels)
    return tables


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, help="write rebuilt tables and charts to a new directory")
    cli.add_argument(
        "--queries", type=Path, help="write the registered graphs and SPARQL to a new directory"
    )
    args = cli.parse_args()
    results = replay()
    for name, content in results.items():
        check(content.encode() == (e.HERE / name).read_bytes(), "stale " + name)
    if args.output:
        args.output.mkdir()
        for name, content in results.items():
            (args.output / name).write_bytes(content.encode())
    if args.queries:
        args.queries.mkdir()
        for name, content in e.fixture_files(*e.verify_inputs()).items():
            path = args.queries / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
    print(
        "Verified two stopped pilots, 448 smoke calls, 896 diagnostics and 4,608 main calls including 4,224 timed answers."
    )


if __name__ == "__main__":
    main()
