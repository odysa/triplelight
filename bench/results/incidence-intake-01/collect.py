"""Use only after the experiment closes. Reads exactly the enumerated metadata files."""
import hashlib
import os
from pathlib import Path
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import facts as f
import records
from facts import need


def directory(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    need(stat.S_ISDIR(info.st_mode), "metadata directory")
    return True


def stream_digest(path):
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_size <= 2 << 20, "stream ledger extent")
    with path.open("rb") as source:
        mark = hashlib.file_digest(source, "sha256").hexdigest()
    end = path.lstat()
    need((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns) ==
         (end.st_dev, end.st_ino, end.st_size, end.st_mtime_ns, end.st_ctime_ns), "ledger changed")
    return mark


def read_slot(root, slot):
    writer, transport = f.SCHEDULE[slot]
    folder = root/f"{slot}-{writer}-{transport}"
    # Never enumerate the acquisition root or any native data folder. Do
    # not follow a path supplied by a mutable manifest or receipt.
    if not directory(folder):
        return {}, None
    if directory(folder/"native"):
        directory(folder/"native/record")
    directory(folder/"check")
    blobs, streams = {}, None
    for key in sorted(f.KNOWN):
        try:
            if key == records.OMIT:
                streams = stream_digest(folder/key)
            else:
                blobs[key] = f.small(folder/key)
        except FileNotFoundError:
            continue
    return blobs, streams


def capture(root, source_pin):
    need(directory(root), "input root")
    objects, slots = {}, []
    for i in range(8):
        raw, streams = read_slot(root, i)
        slots.append(records.add(i, raw, streams, objects))
    return dict(version=1, plan=f.PLAN, source=source_pin, slots=slots), objects


def write(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def status(bundle):
    return [item["status"] for item in bundle["slots"]]


def bind(root, source, source_pin, out):
    f.sibling(source, source_pin)
    bundle, _ = capture(root, source_pin)
    raw = f.encode(bundle)
    write(out, raw)
    return dict(binding=f.sha(raw), status=status(bundle))


def publish(root, source, binding, binding_pin, out):
    import report
    import verify
    raw = f.small(binding)
    need(f.sha(raw) == binding_pin, "binding pin")
    enrolled = f.parse(raw)
    f.sibling(source, enrolled["source"])
    for i, expected in f.SEEN.items():
        need(enrolled["slots"][i]["files"].get("ATTEMPT") == expected, "wrong or altered acquisition root")
    fresh, objects = capture(root, enrolled["source"])
    need(f.encode(fresh) == raw, "acquisitions changed since binding")
    observed = records.validate(fresh, objects)
    products = report.render(fresh, observed)
    out.mkdir(mode=0o700)
    for name in verify.CODE:
        write(out/name, f.small(f.HOME/name))
    write(out/"binding.json", raw)
    write(out/"receipts.json.gz", records.pack(objects))
    for name, data in products.items():
        write(out/name, data)
    index = verify.inventory(out)
    write(out/"SHA256SUMS", index)
    return dict(binding=binding_pin, status=status(fresh), evidence=f.sha(index))


if __name__ == "__main__":
    os.umask(0o077)
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site, "use -IBS")
    mode, *args = sys.argv[1:]
    if mode == "bind":
        root, source, source_pin, out = args
        result = bind(Path(root), Path(source), source_pin, Path(out))
    elif mode == "publish":
        root, source, binding, pin, out = args
        result = publish(Path(root), Path(source), Path(binding), pin, Path(out))
    else:
        raise ValueError("bind or publish")
    sys.stdout.buffer.write(f.encode(result))
