"""Build a review candidate from an existing Cargo JSON log. Never run the artifact."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__" and not __package__:
    package = Path(__file__).resolve().parent
    sys.path.insert(0, str(package.parent))
    __package__ = package.name

from .projection import Invalid, check
from .release import _TEST, build_identity, canonical
from .verify import decode

_CRATE = "crates/triplelight-exec"


def _compiler(text):
    fields = {}
    for line in text.splitlines():
        key, sep, value = line.partition(": ")
        if sep and key in {"host", "commit-hash", "release"}:
            check(key not in fields, "duplicate compiler metadata")
            fields[key] = value
    check(fields.keys() == {"host", "commit-hash", "release"}, "compiler metadata")
    check(re.fullmatch(r"[a-z0-9_]+(?:-[a-z0-9_]+){2,4}", fields["host"]), "compiler target")
    return fields


def _artifact(lines, source, release):
    binary = None
    done = False
    for line in lines:
        check(not done, "records after build completion")
        item = decode(line)
        if item.get("reason") == "build-finished":
            check(item.get("success") is True, "failed build")
            done = True
            continue
        if item.get("reason") != "compiler-artifact" or not item.get("executable"):
            continue
        if item["target"]["name"] != "triplelight_exec" or not item["profile"]["test"]:
            continue
        check(binary is None and "lib" in item["target"]["kind"], "ambiguous test")
        check(item["profile"]["test"] is True and item["profile"]["opt_level"] in {"1", "2", "3", "s", "z"},
              "expected optimized test")
        manifest = (source / _CRATE / "Cargo.toml").resolve(strict=True)
        check(Path(item["manifest_path"]).resolve(strict=True) == manifest, "different crate")
        path = Path(item["executable"])
        check(not path.is_symlink() and path.is_file(), "missing test executable")
        binary = path.resolve(strict=True)
        check(binary.is_relative_to(release.resolve(strict=True)), "outside release target")
    check(done and binary is not None, "missing test artifact or build completion")
    return binary


def _hash(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def prepare(args):
    fields = _compiler(args.compiler.read_text(encoding="utf-8"))
    source = args.source.resolve(strict=True)
    target = args.target_dir / fields["host"] / "release"
    with args.messages.open("rb") as stream:
        binary = _artifact(stream, source, target)
    driver = source / _CRATE / "src/path/crj/tests/composite_oracle.rs"
    identity = {
        "commit": args.revision, "tree": args.tree,
        "binary_sha256": _hash(binary), "lock_sha256": _hash(source / "Cargo.lock"),
        "driver_sha256": _hash(driver), "profile": "release", "test": _TEST,
        "toolchain": fields["release"], "rustc_commit": fields["commit-hash"],
        "target": fields["host"],
    }
    encoded = canonical(identity)
    pin = hashlib.sha256(encoded).hexdigest()
    build_identity(identity, args.revision, pin)
    args.out.mkdir()
    (args.out / "build.json").write_bytes(encoded)
    (args.out / "build.sha256").write_text(pin + "\n", encoding="ascii")
    (args.out / "binary-path").write_text(str(binary) + "\n", encoding="utf-8")
    return {"status": "build-candidate-awaiting-review", "build_sha256": pin, **identity}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "target-dir", "messages", "compiler", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--tree", required=True)
    args = parser.parse_args()
    try:
        result = prepare(args)
    except Invalid as exc:
        print(json.dumps({"status": "rejected", "error": str(exc)}))
        return 1
    except (KeyError, TypeError, OSError, ValueError):
        print(json.dumps({"status": "rejected", "error": "incomplete build inputs"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
