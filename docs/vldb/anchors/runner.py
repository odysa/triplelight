"""Compile the pinned Java adapter and verify original projection scope before opening a graph."""

from ..cardinality import java, volume_io
from audit_pack import require
from prepare import digest
from . import packet

SOURCES = java.SOURCES.parent / "anchors"
OUTPUT = java.RESULTS / "wd-anchors"


def files():
    base = volume_io.SOURCES
    return [base / f"{f}.java" for f in ("PathBlock", "VolumeGraph", "VolumeReach", "VolumeMeter")] + [
        SOURCES / "AnchorPlan.java", SOURCES / "HdtBindings.java"]


def compile_runner(tool, folder):
    runtime = java.compile_java(tool, folder)
    java.execute(folder, "compile_bindings",
                 ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "--release", "17",
                  "-cp", runtime[-1], "-d", folder / "classes", *files()])
    return ["-Xmx1280m" if arg == "-Xmx768m" else arg for arg in runtime]


def syntax(folder, runtime, jobs):
    raw = java.execute(folder, "syntax", [*runtime, "HdtBindings"], packet.packet(jobs))
    lines = raw.decode("ascii").splitlines()
    require(lines.pop() == f"E {len(jobs)}", "missing syntax terminator")
    for entry, job in zip(lines, jobs.values(), strict=True):
        tag, count, width, capacity = entry.split()
        require(tag == "S" and 0 < java.numeric(count) <= 64
                and java.numeric(capacity) >= java.numeric(width) == len(job.variables),
                "inconsistent projection")
    return digest(raw)
