"""Preserve the incomplete attempt and enforce the second process's real heap budget."""
from collections import Counter

from . import volume_acquire, volume_heap, volume_io
from audit_pack import parse, require, same
from prepare import digest


def failed(folder):
    """Summarize statuses only. A truncated stream is never a reference."""
    data = (folder / "failed.partial").read_bytes()
    require(digest(data) == volume_heap.ORIGINAL, "changed failed path stream")
    lines = data.decode("ascii").splitlines()
    require(lines[-1] == "Terminating due to java.lang.OutOfMemoryError: Java heap space", "missing JVM exit")
    require(lines[0].startswith("H ") and not any(t.startswith("E ") for t in lines), "wrong completion state")
    counts, controls = Counter(), Counter()
    slots = len(volume_acquire.registration()["controls"])
    largest = 0
    for i, row in enumerate(lines[1:-1]):
        tag, position, stage, rank, status, _, *activity = row.split()
        require((tag, position, stage, rank) == ("V", str(i), "primary", str(i)), "incomplete attempt changed")
        metrics = volume_io.performance(activity, status)
        largest = max(largest, metrics["peak_live"])
        counts[status] += 1
        if i < slots:
            controls[status] += 1
    notes = (folder / "failed.jsonl").read_bytes()
    require(digest(notes) == "68164657e312b0a7cdac10abb676fb96141715e6aadc079deffdac2abc30a836",
            "changed status log")
    return dict(heap_mib=768, transcript_sha256=volume_heap.ORIGINAL, statuses=counts, controls=controls,
                last_complete=sum(counts.values()) - 1, peak_live_completed=largest, accepted=0, exit_code=3,
                private_stderr_sha256="5ba009bb89d4f6c133e296fd0953d552a92cfa502e3fd2fb4da69f5b249cc93d")


def diagnostic(folder, receipt):
    details = parse((folder / "heap.json").read_bytes())
    require(same(details, dict(format="wd-path-heap-v1", original_sha256=volume_heap.ORIGINAL,
                               registered_mib=768, diagnostic_mib=1280, capture_sha256=receipt)),
            "wrong diagnostic heap or receipt")
    return dict(incomplete=failed(folder), diagnostic=details)
