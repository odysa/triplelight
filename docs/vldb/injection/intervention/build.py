"""Compile the private instrumentation against the pinned HDT interpreter and library set."""
from pathlib import Path
import subprocess

from ..hydration import build
from ...cardinality import java, plan, volume_io, volume_plan
from audit_pack import require, same
from prepare import digest

SOURCE = volume_io.SOURCES.parent / "intervention"


def change(source, patch, output):
    original = digest(source.read_bytes())
    subprocess.run(["patch", "-s", "-f", "-o", output, source, patch], check=True, timeout=15)
    require(original == digest(source.read_bytes()), "patch wrote to a prior experiment")
    return output


def compile_counter(tool, directory, record):
    runtime, build_meta = build.compile_private(tool, directory, record, audit=True)
    changed = directory / "private"
    changed.mkdir()
    meter = volume_io.SOURCES / "VolumeMeter.java"
    both = directory / "HydratedCount.java"
    compiled = [change(meter, SOURCE / "CountChecks.patch", changed / meter.name),
                change(both, SOURCE / "OtherBranches.patch", changed / both.name),
                *sorted(SOURCE.glob("*.java"))]
    files = [*compiled, *sorted(SOURCE.glob("*.patch"))]
    java.execute(directory, "compile-counter",
                 ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "--release", "17",
                  "-cp", runtime[-1], "-d", directory / "classes", *compiled])
    require(runtime.count("-Xmx768m") == 1 and volume_io.commitments() == record["java_sha256"],
            "changed baseline")
    runtime[runtime.index("-Xmx768m")] = "-Xmx1280m"
    return runtime, build_meta, {p.name: digest(p.read_bytes()) for p in files}


def prepare(source: Path, tool: Path, directory: Path, record):
    cases = volume_plan.selected(source)
    full = plan.payload(cases, volume_plan.PATHS)
    payload = plan.payload(cases, record["roster"])
    require(digest(full) == record["all_input_sha256"]
            and digest(payload) == record["selected_input_sha256"], "changed query texts")
    runtime, base, generated = compile_counter(tool, directory, record)
    syntax = java.execute(directory, "syntax", [*runtime, "HdtVolume"], full)
    require(digest(syntax) == record["syntax_sha256"]
            and same(volume_io.shapes(syntax, volume_plan.PATHS), record["syntax"]), "changed syntax")
    raw = java.execute(directory, "outline", [*runtime, "SeedOutline"], payload)
    keys = java.execute(directory, "positions", [*runtime, "AnchorIndex"], payload)
    metadata = dict(build=base, input_sha256=digest(payload),
                    private_sha256=digest(raw), layout_sha256=digest(keys))
    return runtime, payload, (raw, keys), metadata, generated
