"""Read-only verification and optional extraction of admitted native records."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import facts as f
from facts import need
import records
import report

CODE = ("audit.py", "collect.py", "effects.py", "facts.py", "meter.py",
        "records.py", "report.py", "verify.py", "tests.py", "METHODS.md")


def inventory(root):
    entries = []
    for path in sorted(root.iterdir()):
        if path.name != "SHA256SUMS":
            entries.append(f"{f.sha(f.small(path, 16 << 20))}  {path.name}\n")
    return "".join(entries).encode("ascii")


def verify(root, pin, sibling=None):
    raw = f.small(root/"SHA256SUMS")
    need(f.sha(raw) == pin and raw == inventory(root), "packet digest")
    binding = f.small(root/"binding.json")
    bundle = f.parse(binding)
    need(f.encode(bundle) == binding, "binding encoding")
    objects = records.unpack(f.small(root/"receipts.json.gz", 16 << 20))
    observations = records.validate(bundle, objects)
    if sibling is not None:
        f.sibling(sibling, bundle["source"])
    tables = report.render(bundle, observations)
    expected = set(CODE) | set(tables) | {"binding.json", "receipts.json.gz"}
    need(set(f.manifest(raw)) == expected, "package files")
    for name, raw_table in tables.items():
        need(f.small(root/name) == raw_table, "replay "+name)
    receipt = dict(evidence=pin, binding=f.sha(binding), source=bundle["source"],
                   status=[s["status"] for s in bundle["slots"]])
    return receipt, bundle, objects, observations


def restore(bundle, objects, out):
    out.mkdir(mode=0o700)
    seals = []
    for item in bundle["slots"]:
        slot, state = item["slot"], item["status"]
        if state != "accepted":
            continue
        folder = out/str(slot)
        folder.mkdir(mode=0o700)
        for name, raw in records.recover(item, objects).items():
            if name.startswith(f.RECORD):
                with (folder/name.removeprefix(f.RECORD)).open("xb") as stream:
                    stream.write(raw)
        writer = f.SCHEDULE[slot][0]
        driver = "seg" if writer == "seg" else "held/driver"
        seals.append(f"{slot}\t{driver}\t{item['files'][f.RECORD+'SEAL']}\n")
    with (out/"seals.tsv").open("xb") as file:
        file.write("".join(seals).encode("ascii"))


if __name__ == "__main__":
    os.umask(0o077)
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site, "use -IBS")
    mode, pin, *args = sys.argv[1:]
    if mode == "check" and len(args) <= 1:
        receipt = verify(f.HOME, pin, Path(args[0]) if args else None)[0]
    elif mode == "restore" and len(args) == 1:
        receipt, bundle, objects, _ = verify(f.HOME, pin)
        restore(bundle, objects, Path(args[0]))
    else:
        raise ValueError("check PIN [SIBLING] or restore PIN DEST")
    sys.stdout.buffer.write(f.encode(receipt))
