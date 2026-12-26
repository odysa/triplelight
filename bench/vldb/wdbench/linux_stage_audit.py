"""Path-free Linux stage observations and replay of resource measurements."""
from hashlib import sha256
import re

from check_coded_spo import DISK, counts, require
from linux_stage import unlinked_summary


INTERVAL_NS = 250_000_000
USAGE = {"user_s", "system_s", "maxrss_bytes", "minflt", "majflt", "inblock", "oublock"}
CPU = {"usage_usec", "user_usec", "system_usec"}
CPU_EXTRA = {"core_sched.force_idle_usec", "nice_usec", "nr_periods", "nr_throttled",
             "throttled_usec", "nr_bursts", "burst_usec"}
EVENTS = {"low", "high", "max", "oom", "oom_kill"}
IO = {"rbytes", "wbytes", "rios", "wios"}
STAGE = {"stage", "revision", "sha256", "receipt_sha256", "log_sha256", "status", "boot_sha256",
         "kernel_sha256", "arch", "cpus", "rayon", "offset_ns", "wall_ns", "usage", "interval_ns",
         "samples", "unlinked", "cgroup_before", "cgroup_after"}


def digest(raw):
    return sha256(raw).hexdigest()


def hashed(value, digits=64):
    return isinstance(value, str) and re.fullmatch(f"[a-f0-9]{{{digits}}}", value)


def uint(value):
    return type(value) is int and 0 <= value < 1 << 64


def integer(text):
    require(isinstance(text, str) and re.fullmatch("[0-9]+", text), "unsigned decimal expected")
    return int(text)


def pairs(fields):
    table = {}
    for key, number in fields:
        require(key not in table, "duplicate cgroup counter")
        table[key] = integer(number)
    return table


def cgroup(raw):
    # io.stat may be absent. Store only the numeric rows, without device
    # identities. These can describe multiple layers of the same device.
    io = None
    if "io.stat" in raw:
        io = []
        devices = set()
        for line in raw["io.stat"].splitlines():
            device, *fields = line.split()
            require(re.fullmatch(r"[0-9]+:[0-9]+", device) and device not in devices, "invalid io.stat")
            devices.add(device)
            io.append(pairs(field.split("=") for field in fields))
        io.sort(key=lambda row: sorted(row.items()))
    return dict(limit=integer(raw["memory.max"]), peak=integer(raw["memory.peak"]),
                events=pairs(s.split() for s in raw["memory.events"].splitlines()),
                cpu=pairs(s.split() for s in raw["cpu.stat"].splitlines()), io=io)


def project(raw, proof, epoch):
    """Select only the command-independent metadata and the original samples."""
    require(raw["interval_s"] == INTERVAL_NS / 1e9, "unexpected sampling interval")
    require(uint(raw["started_ns"]) and raw["started_ns"] >= epoch, "bad stage start")
    return dict(
        stage=raw["stage"], status=raw["status"], revision=raw["revision"], sha256=raw["sha256"],
        receipt_sha256=proof["receipt_sha256"], log_sha256=proof["log_sha256"],
        kernel_sha256=digest(raw["kernel"].encode()), boot_sha256=raw["boot_sha256"],
        arch=raw["arch"], cpus=raw["cpus"], rayon=None if raw["rayon"] is None else integer(raw["rayon"]),
        offset_ns=raw["started_ns"] - epoch, wall_ns=raw["wall_ns"], interval_ns=INTERVAL_NS,
        usage={k: raw[k] for k in USAGE}, cgroup_before=cgroup(raw["cgroup_before"]),
        cgroup_after=cgroup(raw["cgroup_after"]), samples=raw["samples"],
        unlinked=raw["unlinked"]["samples"] if "unlinked" in raw else None,
    )


def table(data, required, optional):
    require(required <= counts(data, "cgroup counters").keys() <= required | optional, "cgroup fields")


def accounting(before, after):
    for record in (before, after):
        require(record.keys() == {"limit", "peak", "events", "cpu", "io"}, "cgroup record")
        require(uint(record["limit"]) and record["limit"] > 0 and uint(record["peak"]), "memory accounting")
        table(record["events"], EVENTS, {"oom_group_kill", "sock_throttled"})
        table(record["cpu"], CPU, CPU_EXTRA)
        if record["io"] is not None:
            require(isinstance(record["io"], list), "device rows")
            for row in record["io"]:
                table(row, IO, {"dbytes", "dios"})
    require(before["limit"] == after["limit"] and before["peak"] <= after["peak"], "changed memory scope")

    def delta(name):
        a, b = before[name], after[name]
        require(a.keys() == b.keys() and all(a[k] <= b[k] for k in a), "counter reset")
        return {k: b[k] - a[k] for k in a}

    return dict(memory_limit_bytes=after["limit"], initial_memory_peak_bytes=before["peak"],
                memory_peak_bytes=after["peak"],
                memory_events_delta=delta("events"), cpu_stat_delta=delta("cpu"),
                io_stat_available=before["io"] is not None and after["io"] is not None)


def storage(stage):
    samples, extra = stage["samples"], stage["unlinked"]
    require(isinstance(samples, list) and len(samples) >= 2, "missing stage samples")
    peaks = dict.fromkeys(DISK, 0)
    previous = -1
    for at, row in samples:
        require(uint(at) and previous <= at <= stage["wall_ns"], "sample times")
        previous = at
        require(counts(row, "sample values").keys() == DISK and row["temp"] <= row["logical"]
                and row["temp_allocated"] <= row["allocated"], "bad directory sample")
        require((row["files"] or not any(row.values())) and row["allocated"] % 512 == 0
                and row["temp_allocated"] % 512 == 0, "bad directory allocation")
        if stage["stage"] == "verify":
            require(row["temp"] == row["logical"] and row["temp_allocated"] == row["allocated"],
                    "non-scratch verification files")
        for key in DISK:
            peaks[key] = max(peaks[key], row[key])
    require(previous == stage["wall_ns"], "missing terminal sample")
    result = dict(sample_count=len(samples), sampled_named_peak=peaks, sampled_unlinked_peak=None,
                  sampled_joint_peak=None, unlinked_scans_missed=None)
    if extra is not None:
        zero = dict(files=0, logical=0, allocated=0)
        require(isinstance(extra, list) and len(extra) == len(samples) and extra[-1] == zero,
                "unlinked sample alignment")
        for row in extra:
            if row is not None:
                require(counts(row, "unlinked counters").keys() == zero.keys() and (row["files"] or row == zero)
                        and row["allocated"] % 512 == 0, "bad unlinked sample")
        observed = unlinked_summary(samples, extra)
        result.update(sampled_unlinked_peak=observed["peak"], sampled_joint_peak=observed["peak_with_named"],
                      unlinked_scans_missed=observed["missed"])
    return result


def replay(stage, kind, revision, binary):
    require(stage.keys() == STAGE and stage["stage"] == kind, "stage fields")
    require(uint(stage["status"]) and stage["status"] == 0, "unsuccessful stage")
    require(stage["revision"] == revision and stage["sha256"] == binary, "binary or revision mismatch")
    require(all(hashed(stage[k]) for k in ("receipt_sha256", "log_sha256", "boot_sha256", "kernel_sha256")),
            "stage commitment")
    require(stage["arch"] in ("x86_64", "aarch64") and uint(stage["cpus"]) and stage["cpus"] > 0
            and (stage["rayon"] is None or uint(stage["rayon"]) and stage["rayon"] > 0), "worker configuration")
    require(uint(stage["offset_ns"]) and uint(stage["wall_ns"]) and stage["wall_ns"] > 0 and
            type(stage["interval_ns"]) is int and stage["interval_ns"] == INTERVAL_NS, "stage duration")
    usage = stage["usage"]
    require(usage.keys() == USAGE and all(type(usage[k]) in (float, int) and 0 <= usage[k] < 1 << 64
            for k in ("user_s", "system_s")), "child CPU times")
    require(all(uint(usage[k]) for k in USAGE - {"user_s", "system_s"}) and usage["maxrss_bytes"] > 0,
            "child usage")
    return dict(wall_ns=stage["wall_ns"], child_cpu_s=usage["user_s"] + usage["system_s"],
                child_maxrss_bytes=usage["maxrss_bytes"], rusage_input_bytes=usage["inblock"] * 512,
                rusage_output_bytes=usage["oublock"] * 512,
                cgroup=accounting(stage["cgroup_before"], stage["cgroup_after"]), **storage(stage))


def same_scope(stages):
    """Check pairing, workload isolation, and relative time across all selected arms."""
    def identity(stage):
        keys = ("boot_sha256", "kernel_sha256", "arch", "cpus", "rayon")
        return tuple(stage[k] for k in keys) + (stage["cgroup_before"]["limit"],)

    require(len({s["receipt_sha256"] for s in stages}) == len(stages), "reused stage receipt")
    require(len({identity(s) for s in stages}) == 1, "different boot, host configuration or cgroup limit")
    ordered = sorted(stages, key=lambda s: s["offset_ns"])
    require(ordered[0]["offset_ns"] == 0 and
            all(a["offset_ns"] + a["wall_ns"] <= b["offset_ns"] for a, b in zip(ordered, ordered[1:])),
            "overlapping or non-relative stage timeline")
