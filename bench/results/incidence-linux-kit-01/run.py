"""Reproduce the pinned construction, alignment and six-order experiments on one Linux boot."""

import argparse
import filecmp
import os
from pathlib import Path
import subprocess
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit
import report

BOOT = Path("/proc/sys/kernel/random/boot_id")


def deduplicate(out):
    """Only remove matching duplicate files created inside this new run."""
    layout = kit.read(out / "layout01/report.json")
    kit.ensure(layout["equal"] == [True] * 6 and len(layout["rows"]) == 12, "unequal build pair")
    matches = []
    for i, arm in enumerate(kit.ARMS):
        a, b = layout["rows"][i], layout["rows"][-1 - i]
        left = f"layout01/1-{i + 1}/index.bin"
        right = f"layout01/2-{6 - i}/index.bin"
        kit.ensure(a["status"] == b["status"] == "ok" and a["arm"] == b["arm"] == arm, "bad build")
        kit.ensure(a["image"] == b["image"] == kit.identity(out / left), "cold image changed")
        kit.ensure(filecmp.cmp(out / left, out / right, shallow=False), "warm image changed")
        matches.append(dict(arm=arm, keep=left, copy=right, identical=a["image"]))
    kit.save(out / "redundancy.json", matches)
    for match in matches:
        (out / match["copy"]).unlink()
    return matches[1]["identical"]["sha256"]


def launch(out, phase, env):
    print("starting", phase, flush=True)
    script = out / kit.PHASES[phase]
    log = out / (phase + (".log" if phase == "layout01" else ".out"))
    with log.open("xb") as stdout, (out / (phase + ".err")).open("xb") as stderr:
        task = subprocess.run(
            [sys.executable, "-IBS", "-Werror", str(script)],
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            cwd=out,
            env=env,
        )
    kit.save(out / (phase + ".rc"), task.returncode)
    print("finished", phase, task.returncode, flush=True)
    return task.returncode


def eligible(out):
    report_path = out / "order01/report.json"
    if not report_path.exists():
        return False
    results = kit.read(report_path)
    held = [t for t in results["rows"] if t["status"] != "ok"]
    return (
        results["verified"] == 34
        and [(t["arm"], t["order"]) for t in held] == [("A", "SOP"), ("A", "OPS")]
        and all(
            t["status"] == "unverified"
            and t.get("reason", "").endswith("ValueError: scan stderr\n")
            for t in held
        )
    )


def experiment(out, env):
    if launch(out, "layout01", env) != 0:
        return
    env["TARGET_HASH"] = deduplicate(out)
    if launch(out, "align01", env) != 0:
        return
    if launch(out, "order01", env) == 1 and eligible(out):
        # The original recheck also requires an exact warning match, five equal
        # peers per order, and the original stream and receipt fingerprints.
        launch(out, "held01", env)


def prepare(out, source, native, tools, record):
    kit.ensure(sys.platform == "linux", "measurement needs Linux")
    kit.ensure(
        source.is_file() and source.stat().st_size == record["source"]["bytes"], "wrong source size"
    )
    kit.ensure(kit.identity(source) == record["source"], "wrong projection digest")
    required = kit.restore(out) | kit.stage_tools(out, native, tools)
    boot = kit.sha(BOOT)
    kit.save(
        out / "job.json",
        dict(
            history=kit.HISTORY,
            boot=boot,
            source=record["source"],
            files=required,
            native_receipts={k: kit.sha(native / k / "built.json") for k in ("base", "scan")},
            tool_receipt=kit.sha(tools / "built.json"),
        ),
    )
    return dict(
        PATH=os.environ["PATH"],
        Z=str(out),
        S=str(out / "native/src"),
        I=str(source),
        boot=boot,
        SOURCE_HASH=record["source"]["sha256"],
    )


def finish(out, record):
    summary, producers, children = report.collect(out, record)
    report.write_csv(out / "producers.csv", producers)
    report.write_csv(out / "children.csv", children)
    kit.save(out / "summary.json", summary)
    print(
        "primary",
        summary["primary_matched"],
        "of 36, post hoc",
        summary["posthoc_matched"],
        flush=True,
    )
    if not summary["primary_passed"]:
        return 1
    if summary["historical_outputs_matched"] != summary["expected_outputs"]:
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="pinned 100M SPO projection")
    parser.add_argument(
        "--native", type=Path, required=True, help="incidence-native-01 reader build"
    )
    parser.add_argument("--tools", type=Path, required=True, help="output from compile.py")
    parser.add_argument("--out", type=Path, required=True, help="new private output directory")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(mode=0o700)
    record = kit.history()
    try:
        env = prepare(
            out, args.source.resolve(), args.native.resolve(), args.tools.resolve(), record
        )
        experiment(out, env)
        kit.ensure(kit.sha(BOOT) == env["boot"], "boot changed")
        for name, expected in kit.read(out / "job.json")["files"].items():
            kit.ensure(kit.sha(out / name) == expected, "tool changed: " + name)
    except BaseException:
        kit.save(out / "aborted.json", dict(trace=traceback.format_exc()))
        finish(out, record)
        raise
    return finish(out, record)


if __name__ == "__main__":
    raise SystemExit(main())
