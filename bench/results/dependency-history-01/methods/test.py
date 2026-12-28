"""Standard-library smoke and negative controls without subprocesses or clocks."""
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acquire
import audit
import design as d
import prepare
import session


def reject(f, *args):
    try:
        f(*args)
    except (ValueError, FileNotFoundError, AssertionError):
        return
    raise RuntimeError("a negative control was accepted")


def schedules(work, study, answers):
    rows = {"first": ["NPSM", "PMNS", "MSPN", "SNMP"],
            "spelling": ["NFSRMHPB", "FRNHSBMP", "RHFBNPSM", "HBRPFMNS",
                         "SNMFPRBH", "MSPNBFHR", "PMBSHNRF", "BPHMRSFN"]}[study]
    expected = []
    for b in range(8):
        row = rows[min(b, 7-b)] if study == "first" else rows[b]
        for a in range(2):
            api = ("ids", "http")[(b + a) % 2]
            reverse = (api == "http") ^ (study == "first" and b >= 4)
            for i, arm in enumerate(row[::-1] if reverse else row):
                expected.append((f"{b}-{api}-{arm}", b, api, i, arm))
        keys = d.order(study, b, answers)
        assert sorted(keys) == sorted(answers) and keys == d.order(study, 7-b, answers)[::-1]
    assert expected == list(d.sessions(study))
    assert len(expected) * 2 * len(answers) == {"first": 30336, "spelling": 121344}[study]
    inputs = work / study / "inputs"
    args = prepare.arq_args(study, "java", "jars", inputs, work / "reference", answers)
    if study == "first":
        assert args[-237:] == [inputs / "q" / (k + ".rq") for k in sorted(answers)]
    else:
        assert "-XX:ActiveProcessorCount=1" in args and args[-2] == inputs
    for label, _, _, _, mode in expected:
        cmd = acquire.command(work, work / "bin", study, work / "dest", label)
        assert cmd[1:4] == ["-IBS", "-Werror", d.HERE / "session.py"] and cmd[-1] == label
        env, diag = (session.settings(mode, work, flag) for flag in (False, True))
        assert env.get("TL_CRJ") == d.MODES[mode] and "TL_CRJ_LOG" not in env
        assert ("TL_CRJ_LOG" in diag) == (mode != "N")


def mock_observation(node, api, expected):
    # These are artificial counters and ordered RDF terms only.
    (node / "answers").mkdir(parents=True)
    key = "t-review-01-add"
    known = {key: expected}
    payload = d.encoded(dict(head={"vars": ["slot", "x", "y"]}, results={"bindings": expected}))
    (node / "schedule").write_bytes(d.lines([key]))
    records, native = [audit.tsv(audit.REVIEW.split())], []
    for s in range(2):
        (node / "answers" / f"0-{s}.json").write_bytes(payload)
        dt = 1 if api == "ids" else 0
        records.append(audit.tsv([s, 0, key, "ok", len(expected), 13, dt, d.digest(payload)]))
        native.append(f"0 {s} {len(expected)} 13 {dt}")
    if api == "ids":
        (node / "rows").write_bytes(d.lines(native))
    (node / "review.tsv").write_bytes(d.lines(records))
    d.save(node / "observed.json", dict(errors=[], api=api, mode="M", n=2, wall_ns=50, trace=None))
    args = (node, api, "M", [key], known, False)
    wall, calls = audit.observation(*args)
    assert wall == 50 and len(calls) == 2
    assert list(audit.calls_table("spelling", 0, api, 2, "M", calls))[0] == (
        f"{api}\t2\tM\t0\t{key}\t13")
    assert list(audit.calls_table("first", 0, api, 2, "M", calls))[1].startswith(
        f"0\t1\t0\t{key}\tok\t{len(expected)}\t13\t")
    reject(audit.observation, node, api, "M", [key], {key: expected[::-1]}, False)
    reject(audit.observation, node, api, "M", [key], {key: expected[1:]}, False)
    if api == "ids":
        (node / "rows").write_bytes(d.lines(native[:1]))
        reject(audit.observation, *args)
        (node / "rows").write_bytes(d.lines(native))
    (node / "trace.log").write_bytes(b"{}")
    reject(audit.observation, *args)
    (node / "trace.log").unlink()
    (node / "answers" / "0-1.json").write_bytes(payload + b" ")
    reject(audit.observation, *args)


def diagnostics():
    record = dict.fromkeys(audit.FIXED, 1)
    record.update(eligible=True, fallback=False, strategy="paired",
                  inverse=True, plus=True, predicate_known=True)
    info = {}
    for form in "wiz":
        audit.trace_record(info, "P", form + "-test", record)
    assert len(info) == 3
    for change in (dict(eligible=False), dict(fallback=True), dict(inverse=False),
                   dict(strategy="forward"), dict(rounds=2)):
        reject(audit.trace_record, info, "P", "w-test", record | change)
    launch = [" 1.00 real 0.80 user 0.02 sys"] + [" 1 counter"] * 17
    assert len(audit.launcher(0, launch).split("\t")) == len(audit.LAUNCHER.split())
    reject(audit.launcher, 0, launch[:-1])
    raw = audit.diagnostic_table(info)
    assert gzip.decompress(audit.compress(raw)) == raw


def main():
    if not __debug__:
        raise RuntimeError("tests need assertions")
    with TemporaryDirectory(dir=d.HERE) as folder:
        base = Path(folder)
        work = base / "work"
        prepare.generate(work)
        for study in d.STUDIES:
            answers = d.check_workload(work, study)
            schedules(work, study, answers)
        answers = d.check_workload(work, "spelling")
        for api in d.APIS:
            mock_observation(base / api, api, answers["t-review-01-add"])
        diagnostics()
        victim = work / "spelling" / "inputs" / "q" / "w-review-01-add.rq"
        victim.write_bytes(victim.read_bytes() + b"\n")
        reject(d.check_workload, work, "spelling")
    print("Both designs, both API fixtures, six forms and rejection controls passed")


if __name__ == "__main__":
    main()
