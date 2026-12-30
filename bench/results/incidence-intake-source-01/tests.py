"""Small offline checks. Only source metadata is needed."""

from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import release as r


def reject(fn, data):
    try:
        fn(data)
    except ValueError:
        return
    raise AssertionError("invalid input accepted")


def main():
    results = Path(sys.argv[1]) if len(sys.argv) == 2 else r.ROOT.parent
    r.verify(r.ROOT)
    tree = r.archives(results)
    entries = r.listing(tree["feeder"]["complete.sha256"])
    r.need(len(entries)==650 and r.listing(tree["feeder"]["trial.sha256"]).items() <= entries.items(),
           "complete staged source")
    schedule = r.read(r.ROOT/"protocol/schedule.txt")
    rows = r.schedule(schedule)
    for cell in set(rows):
        slots = [i for i,v in enumerate(rows) if v == cell]
        r.need(len(slots) == 2 and sum(slots) == 7,"symmetric positions")
    for change in (schedule.replace(b"7 seg",b"7 held"), schedule.replace(b"0 ",b"1 "),
                   schedule.replace(b"2 seg",b"2 held"), schedule.split(b"\n6 ")[0]):
        reject(r.schedule,change)
    entry = b"a"*64 + b"  name\n"
    for change in (entry+entry, entry[:-1], entry.replace(b"name",b"../name"),
                   entry.replace(b"name",b"/name"), entry.replace(b"  ",b"\t")):
        reject(r.listing,change)
    for arm, path, pin in (("seg","SHA256SUMS",r.SEG),("held","driver/SHA256SUMS",r.HELD)):
        index = r.listing(tree[arm][path])
        r.need(r.digest(tree[arm][path]) == pin, "driver pin")
        for name in index:
            blob = tree[arm][str(Path(path).parent/name)]
            r.need(r.digest(blob) == index[name] != r.digest(blob+b"\n"),"member identity")
            if name.endswith(".py"):
                compile(blob,name,"exec")
    print("verified two historical inventories and eight slots, rejected nine malformed inputs")


if __name__ == "__main__":
    main()
