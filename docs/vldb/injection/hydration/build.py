"""Prepare the pin in a private directory. Never patch a registered source in place."""
from pathlib import Path
import subprocess

from ...cardinality import java, volume_acquire, volume_io
from audit_pack import require
from prepare import digest

SOURCE = volume_io.SOURCES.parent / "hydration"
SIG = "1 << 21"


def compile_private(tool: Path, folder: Path, record, *, narrow=False, audit=False):
    require(record["java_sha256"] == volume_io.commitments() and volume_io.version() == record["jdk"],
            "changed path reader")
    folder.mkdir()
    runtime = volume_io.compile_volume(tool, folder)
    volume = volume_io.SOURCES / "VolumeCount.java"
    patch = SOURCE / "HydratedCount.patch"
    candidate = folder / "HydratedCount.java"
    subprocess.run(["patch", "-s", "-f", "-o", candidate, volume, patch], check=True, timeout=15)
    require(record["java_sha256"] == volume_io.commitments(), "source touched by patch")
    files = [SOURCE / "SeedOutline.java", SOURCE / "TraceCheck.java", candidate]
    if audit:
        files.append(SOURCE / "AnchorIndex.java")
    if narrow:
        # Deliberate collision stress only. Replace the capacity on both sides.
        for path in (volume, candidate):
            text = path.read_text()
            require(text.count(SIG) == 1, "capacity")
            (folder / path.name).write_text(text.replace(SIG, "1"))
        files.append(folder / volume.name)
    java.execute(folder, "delta", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                   "--release", "17", "-cp", runtime[-1], "-d", folder / "classes", *files])
    hashes = {p.name: digest(p.read_bytes()) for p in [*files, patch]}
    return runtime, dict(java=hashes, release=record["jdk"], registration=volume_acquire.PIN)
