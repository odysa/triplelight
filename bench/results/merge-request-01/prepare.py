"""Verify the registered diff in memory or prepare identities for a separate acquisition."""
import argparse
import gzip
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import verify
from verify import ACQUIRE, EVIDENCE, SOURCE, p, pins, check


def apply_hunks(raw, section):
    """Strict unified-diff subset for this registered text patch, without fuzzy matching."""
    src = raw.splitlines(keepends=True)
    out = []
    offset = 0
    hunks = list(re.finditer(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n", section, re.M))
    check(hunks, "missing hunk")
    for j, hunk in enumerate(hunks):
        start, removed, target, added = [int(n or 1) for n in hunk.groups()]
        index = start - int(removed > 0)
        check(offset <= index <= len(src), "hunk order")
        out.extend(src[offset:index])
        before = len(out)
        check(before == target - int(added > 0), "target line")
        offset = index
        stop = hunks[j+1].start() if j+1 < len(hunks) else len(section)
        for line in section[hunk.end():stop].splitlines(keepends=True):
            check(line[:1] in (b" ", b"+", b"-"), "unsupported patch record")
            if line[:1] != b"+":
                check(offset < len(src) and src[offset] == line[1:], "source context")
                offset += 1
            if line[:1] != b"-":
                out.append(line[1:])
        check(offset-index == removed and len(out)-before == added, "hunk width")
    out.extend(src[offset:])
    return b"".join(out)


def sources(stock, patch):
    old = pins.members(SOURCE/"before.sha256")
    new = pins.members(SOURCE/"after.sha256")
    found = {}
    for section in re.split(rb"(?m)(?=^diff --git )", patch):
        if not section:
            continue
        header = re.match(rb"diff --git a/(\S+) b/(\S+)\n", section)
        check(header, "patch header")
        a, b = (v.decode() for v in header.groups())
        check(b in new and b not in found and (stock / a).resolve().is_relative_to(stock), "patch member")
        if a in old:
            raw = (stock / a).read_bytes()
            check(p.sha(raw) == old[a], "stock source " + a)
        else:
            check(b"new file mode 100644\n" in section and not (stock/a).exists(), "expected new file")
            raw = b""
        found[b] = p.sha(apply_hunks(raw, section))
        check(found[b] == new[b], "patched source " + b)
    check(found == new, "patch inventory")
    design = p.read(EVIDENCE / "design.json")
    for role, group in design["builds"].items():
        expected = group["sources"].copy()
        if role == "candidate":
            expected.update(pins.members(ACQUIRE / "source.sha256"))
        for name, token in expected.items():
            got = found.get(name) if role == "candidate" else None
            check((got or p.file_hash(stock / name)) == token, "enrolled source " + name)
    print("Verified all 47 changed files and the enrolled stock and candidate source digests.")


def extract_driver(dest):
    """Write the byte-exact sanitized acquisition tree to a new directory."""
    check(not dest.resolve().is_relative_to(BASE), "write outside the packet")
    files = verify.restore_driver(verify.driver_files())
    dest.mkdir()
    for name, payload in files.items():
        path = dest / name
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as stream:
            stream.write(payload)
    check(verify.inventory(dest) == (dest / "SHA256SUMS").read_bytes() == files["SHA256SUMS"],
          "extraction mismatch")


def fresh(root):
    """Bind an independent, byte-matched fixture. Preserve the archived acquisition module bytes."""
    graph = p.decode((SOURCE / "graph.json").read_bytes())
    base = root / "sip203/base"
    meta = p.decode((ACQUIRE / "base.json").read_bytes())
    check(not root.is_relative_to(BASE) and not base.is_symlink(), "use separate scratch")
    check({f.name for f in base.iterdir()} == graph["files"].keys(), "unexpected snapshot files")
    for name, expected in graph["files"].items():
        f = base / name
        check(f.is_file() and not f.is_symlink(), "snapshot file")
        old = pins.stamp(f)
        check(old[2] == expected["bytes"] and p.file_hash(f) == expected["sha"]
              and pins.stamp(f) == old, "unmatched snapshot " + name)
        meta["stamps"][name] = old
    dest = root / "acquire"
    extract_driver(dest)
    (dest / "base.json").write_bytes(p.wire(meta))
    (dest / "SHA256SUMS").write_bytes(verify.inventory(dest))
    print("New acquisition kit SHA-256", p.file_hash(dest / "SHA256SUMS"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    src = actions.add_parser("check-source", help="apply the diff in memory to a pristine #795 tree")
    src.add_argument("stock", type=Path)
    src.add_argument("--patch", type=Path, help="also save the uncompressed patch to a new file")
    extract = actions.add_parser("extract-driver", help="restore the original sanitized kit to a new directory")
    extract.add_argument("destination", type=Path)
    bind = actions.add_parser("bind", help="check rebuilt snapshot bytes and stamp a new acquisition kit")
    bind.add_argument("root", type=Path)
    args = parser.parse_args()
    check(verify.inventory(BASE) == (BASE / "SHA256SUMS").read_bytes(), "packet inventory")
    verify.registration()
    if args.action == "extract-driver":
        extract_driver(args.destination)
        print("Recovered sanitized kit SHA-256", verify.RESTORED)
    elif args.action == "check-source":
        patch = gzip.decompress((SOURCE / "candidate.patch.gz").read_bytes())
        sources(args.stock.resolve(strict=True), patch)
        if args.patch:
            check(not args.patch.resolve().is_relative_to(BASE), "write outside the packet")
            with args.patch.open("xb") as f:
                f.write(patch)
    else:
        fresh(args.root.resolve(strict=True))


if __name__ == "__main__":
    main()
