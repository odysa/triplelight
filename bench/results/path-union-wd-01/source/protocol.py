"""Replay the work assignment, thresholded outcomes, program selection and public acquisition join."""

from collections import Counter

from answers import HERE, ROWS, digest, need, parse, pinned
from history import encode, table

REGISTRATION = "7f72cdac10d249f2cedb1c45c4d903a15298b207e1c66debf2a33a7515abb2db"
OBSERVATIONS = "7248f8a98b6401fb74382cb5b0b4f789aebdf42e6f6de8dcb2d05da8bce7c0cb"
PHASES = ("pilot", "diagnostic", "timed")
ORDER = ("SUCP", "UPSC", "PCUS", "CSPU")
POLICY = {"S": None, "U": None, "P": "packed", "C": "compact"}
LIMITS = dict(bytes=33554432, cache_mib=6144, cgroup_bytes=12884901888, cpu_count=8,
              grace=2, memory_mib=1024, rayon=4, rows=100000, startup=300,
              swap=0, timeout=60, unit_seconds=520)
API = {"http": "target/release/triplelight", "ids": "target/release/wdbench-ids"}
CALLS = "phase\tunit\tblock\tcase\tapi\tarm\tsample\tstatus\trows\tbytes\thttp_failure\tnative_ns\twall_ns\n"
COMMANDS = "phase\tunit\tsupervisor_sha256\tservice_sha256\n"


def schedule(phase):
    need(phase in PHASES, "phase")
    index = 0
    for block in (range(1, 5) if phase == "timed" else (0,)):
        if block:
            arms = ORDER[block - 1]
            cases = [dict(zip(POLICY, ROWS, strict=True))[arm] for arm in arms]
        elif phase == "pilot":
            arms, cases = "C", "T"
        else:
            arms, cases = "PCSU", "TABD"
        for position, case in enumerate(cases):
            for api in (("ids", "http") if (position + block) % 2 else ("http", "ids")):
                for arm in arms if api == "ids" else reversed(arms):
                    index += 1
                    yield phase, index, block, case, api, arm


def expected(job):
    phase, _, _, case, api, arm = job
    failed = case == "T" and arm in ("S", "U")
    for sample in ("cold", "repeat") if phase == "timed" else ("trace",):
        yield (*job, sample, "memory_limit" if failed else "match", "-" if failed else ROWS[case],
               503 if failed and api == "http" else "-")


def command_table(raw):
    lines = raw.decode("ascii").splitlines(keepends=True)
    need(lines.pop(0) == COMMANDS, "command header")
    result = {}
    jobs = (job for phase in PHASES for job in schedule(phase))
    for line, (phase, index, *_) in zip(lines, jobs, strict=True):
        label, ordinal, first, second = line.rstrip("\n").split("\t")
        need((phase, str(index)) == (label, ordinal), "service order")
        result[phase, index] = table([("launch.json", first), ("service/launch.json", second)])
    need(len({h for job in result.values() for h in job.values()}) == 324, "launch receipt coverage")
    return result


def phase_fields(report):
    return {k: v for k, v in report.items() if k != "statistics"}


def verify_phase(phase, report):
    services = list(schedule(phase))
    results = Counter(row[7] for service in services for row in expected(service))
    accepted = {"pilot": 2, "diagnostic": 4, "timed": 0}[phase]
    need(report["target_trace"] == ({"accepted": accepted} if accepted else {}), "diagnostic coverage")
    need(report["pin"] == REGISTRATION and report["phase"] == phase and report["complete"] is True and
         report["issues"] == {} and report["services"] == len(services) and report["assigned"] == results.total()
         and report["outcomes"] == results and report["audit_exit"] == (3 if results["memory_limit"] else 0),
         "phase qualification")


def protocol(meta):
    compiled = meta["compiled"]
    source = table(compiled["files"])
    zero = digest(b"0\n")
    need(digest(encode(compiled["files"])) == compiled["sources"] and
         source["KIT"] == meta["inputs"]["kit"] and source["check/kit.rc"] == zero, "build registration")
    for binary in ("stock", "patch"):
        entries = compiled["receipts"][binary]
        files = table(entries)
        need(digest(encode(entries)) == source[binary + "/COMPILED"], "build receipt")
        need(files["ids.rc"] == files["server.rc"] == files["tests.rc"] == zero, "build exit")
        need(compiled["builds"][binary] == {k: files[v] for k, v in API.items()}, "executable digest")
    need(len({h for pair in compiled["builds"].values() for h in pair.values()}) == 4, "executables")
    trial = meta["trial"]
    need(trial["plan"] == REGISTRATION and trial["policy"] == POLICY and trial["limits"] == LIMITS
         and trial["version"] == "diagonal-real-346-v1", "trial registration")
    for phase in PHASES:
        verify_phase(phase, meta["phases"][phase])
    return command_table(pinned(HERE / "commands.tsv", meta["commands"]))


def validate_calls(raw):
    lines = raw.decode("ascii").splitlines(keepends=True)
    need(lines.pop(0) == CALLS, "call header")
    design = (row for phase in PHASES for job in schedule(phase) for row in expected(job))
    for line, assignment in zip(lines, design, strict=True):
        fields = line.rstrip("\n").split("\t")
        need(len(fields) == 13 and fields[:9] + [fields[10]] == list(map(str, assignment)), "call assignment")
        success = assignment[7] == "match"
        need((fields[9].isdigit() and 0 < int(fields[9]) <= LIMITS["bytes"]) if success else fields[9] == "-",
             "response size")
        need(0 < int(fields[11]) <= int(fields[12]), "clock nesting")


def acquisition(folder, meta):
    validate_calls(pinned(folder / "data/calls.tsv", meta["calls"]))
    reports = parse((folder / "data/reports.json").read_bytes())
    need(set(reports) == set(PHASES), "phase coverage")
    for phase in PHASES:
        fields = {k: v for k, v in meta["phases"][phase].items() if k not in ("report", "audit_exit")}
        need(phase_fields(reports[phase]) == fields, "acquisition report")
