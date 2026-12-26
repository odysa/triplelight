"""Recreate the public projections if both pinned private inventories are available."""
import argparse
from gzip import GzipFile, decompress
from hashlib import file_digest, sha256
from pathlib import Path
import re
import sys
from uuid import UUID
import zlib

if __package__:
    from . import bundle as b
else:
    import bundle as b

receipt = b.receipt
CONTEXT = b"triplelight.lifecycle.boot.v1\0"


def boot_tag(*boots):
    """Require exact agreement first. Encode 122 digest bits as custom UUIDv8."""
    receipt.require(len(boots) == 4 and len(set(boots)) == 1, "mixed original boots")
    boot = UUID(boots[0])
    b.same(str(boot), boots[0].lower(), "boot syntax")
    value = bytearray(sha256(CONTEXT + boot.bytes).digest()[:16])
    value[6] = (value[6] & 0x0F) | 0x80
    value[8] = (value[8] & 0x3F) | 0x80
    return str(UUID(bytes=bytes(value)))


def inventory(folder, name):
    index = receipt.parse(b.checked(folder / "index.json", b.INDEX[name]))
    entries = list(folder.iterdir())
    receipt.require(all(f.is_file() and not f.is_symlink() for f in entries), "unexpected entry")
    b.same(sorted(f.name for f in entries), sorted(["index.json", *index["files"]]), "inventory")
    for filename, pin in index["files"].items():
        with (folder / filename).open("rb") as stream:
            b.same(file_digest(stream, "sha256").hexdigest(), pin, "sealed file changed")
    return index


def provenance(before, tag):
    # Only explicitly selected fields are portable. Keep ordered JAR basenames and pins.
    for jar in before["jars"]:
        receipt.keys(jar, "name sha256")
        receipt.require(re.fullmatch(r"[A-Za-z0-9_.+-]+\.jar", jar["name"]), "JAR basename")
        receipt.digest_field(jar["sha256"])
    version = before["python"].split()[0]
    receipt.require(re.fullmatch(r"\d+\.\d+\.\d+", version), "Python version")
    fields = ("programs", "tools", "wrapper", "java_sha256", "jdk_release", "cp", "jars")
    return dict(boot=tag, python_version=version, **{key: before[key] for key in fields})


def project(folder, name):
    index = inventory(folder, name)

    def read(filename):
        return b.checked(folder / filename, index["files"][filename])

    plan = receipt.parse(read("plan.json"))
    schedule = receipt.parse(read("schedule.json"))
    b.same(plan["design"], schedule, "plan")
    before = plan["before"]
    after = receipt.parse(read("after.json"))
    b.same(before, after, "before/after provenance")
    execution = receipt.parse(read("execution.json"))
    receipt.keys(execution, "boot rc elapsed_ns watchdog")
    payload = decompress(read("receipt.json.gz"))
    report = receipt.parse(payload)
    receipt.require(payload == receipt.encoded(report), "original canonical JSON")
    old = report["boot"]
    tag = boot_tag(old, before["boot"], after["boot"], execution["boot"])
    receipt.require(payload.count(old.encode()) == 1, "unexpected boot occurrences")
    receipt.require(re.fullmatch(r"macOS-[0-9.]+-arm64-arm-64bit-Mach-O", report["platform"]),
                    "unexpected platform string")
    report["boot"] = tag
    public = receipt.encoded(report)
    receipt.require(public == payload.replace(old.encode(), tag.encode()), "non-boot edit")
    meta = dict(index=index, schedule=schedule, before=provenance(before, tag),
                execution={**execution, "boot": tag}, payload_sha256=b.digest(public))
    b.bind(name, meta, report)
    receipt.require(old.encode() not in b.pretty(meta), "original boot retained")
    return meta, public


def export(paths, out):
    out.mkdir()
    manifest = dict(schema=b.SCHEMA, runs={})
    for name in b.INDEX:
        meta, payload = project(paths[name], name)
        manifest["runs"][name] = meta
        archive = out / f"{name}.json.gz"
        with archive.open("xb") as stream, GzipFile(filename="", mode="wb", fileobj=stream,
                                                    compresslevel=9, mtime=0) as gz:
            gz.write(payload)
        packed = archive.read_bytes()
        b.same(b.digest(decompress(packed)), meta["payload_sha256"], "payload")
        match = "matches" if b.digest(packed) == b.PUBLIC[name] else "differs"
        print(f"{name} payload {meta['payload_sha256']} gzip {b.digest(packed)} ({match})")
    data = b.pretty(manifest)
    b.same(b.digest(data), b.PUBLIC["manifest"], "public projection mismatch")
    with (out / "manifest.json").open("xb") as dest:
        dest.write(data)
    print(f"manifest {b.digest(data)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in b.INDEX:
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    args = parser.parse_args()
    paths = {name: getattr(args, name).resolve() for name in b.INDEX}
    out = args.out.resolve()
    try:
        receipt.require(all(not out.is_relative_to(source) for source in paths.values()),
                        "output inside input inventory")
        export(paths, out)
        return 0
    except (ValueError, OSError, KeyError, TypeError, EOFError, zlib.error) as exc:
        print(f"Unverified export ({type(exc).__name__}). Discard partial output.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
