"""Close the intake source inventory and reconstruct the two historical drivers."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parent
PLAN = "47563ba280156ba850a4f25ea75f2abe97f3cbb205799365717f6bcdb9b1606f"
SEG = "880bcac88b7066cd579b5d3bf518e1197293dba2e73f72913fc931b685f551eb"
HELD = "094a2f6783e97b58de27663e451b717d671f37e499905b8a0146c4e282296e01"
WRITER = "f878e266c55779367a55d11bdb1633755a81e0f9219779750253bba45eb5b5fe"
REFERENCE = "ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b"
OBSERVATIONS = "64ada69c8d7e139288616d604aedd423947d5c62ee61bbf7d12b2580a7b6fd48"
PIPE = "4d4f8e48e9d0c34075fed43320f0022b935a513ba0004ed4ecac12b1f4da80a9"
DIRECT = "72ad1a0df174b3be72121fbf68cfbc4e61ee5b33d6c53075fa9468d3d3c96684"
CENSUS = "f3199f22bc9345622ff4f2ed500866986ea76d045b4a008e8d6b8a9cfefab44d"
SHARED = {"contract.py","launch.py","pins.json"}
PREVIOUS = (
    "check.stderr codes.json construction.json dictionary.stderr dictionary.stdout "
    "digest-POS.stderr digest-POS.stdout digest-PSO.stderr digest-PSO.stdout finish.json "
    "plan.json producer.stderr scan-POS.stderr scan-PSO.stderr writer.stderr writer.stdout"
).split()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def read(path, pin=None):
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_size <= 2 << 20 and path.resolve() == path,
         f"expected a small regular file at a physical path {path.name}")
    data = path.read_bytes()
    need(pin is None or digest(data) == pin, f"changed file {path.name}")
    return data


def listing(data):
    result = {}
    for line in data.decode("ascii").splitlines(keepends=True):
        match = re.fullmatch(r"([0-9a-f]{64})  ([-a-zA-Z0-9_./]+)\n", line)
        need(match,"invalid inventory row")
        pin, name = match.groups()
        need(name not in result and all(x not in ("",".","..") for x in name.split("/")),
             "duplicate or unsafe name")
        result[name] = pin
    need(result,"empty inventory")
    return result


def encoded(obj):
    return (json.dumps(obj,sort_keys=True,indent=2)+"\n").encode("ascii")


def checked(path, pin):
    index = listing(read(path/"SHA256SUMS",pin))

    def member(name):
        return read(path/name, index[name])

    return member


def verify(root, pin=None):
    roster = listing(read(root/"SHA256SUMS",pin))
    seen = set()
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        if stat.S_ISDIR(path.lstat().st_mode):
            need(any(key.startswith(name+"/") for key in roster), "extra directory "+name)
        elif name != "SHA256SUMS":
            need(name in roster, "extra file "+name)
            read(path, roster[name])
            seen.add(name)
    need(seen == roster.keys(),"missing distribution member")


def schedule(data):
    rows = []
    for i, line in enumerate(data.splitlines()):
        slot, writer, transport = line.decode("ascii").split(" ")
        need(slot == str(i), "slot")
        rows.append((writer,transport))
    cells = {(a,b) for a in ("seg","held") for b in ("file","pipe")}
    need(len(rows) == 8 and set(rows[:4]) == cells and rows[4:] == rows[:4][::-1], "design")
    return rows


def common(direct):
    files = {k:direct("source/seg-direct-02/"+k) for k in SHARED}
    files["reference.BUILD"] = direct("evidence/final-receipt.txt")
    need(digest(files["reference.BUILD"]) == REFERENCE,"historical SEG manifest")
    observations = direct("evidence/observations.json")
    need(digest(observations) == OBSERVATIONS,"historical observations")
    records = json.loads(observations)["second"]
    saved = listing(files["reference.BUILD"])
    for name in PREVIOUS:
        need(digest(records[name].encode("ascii")) == saved["record/"+name],
             "reference receipt "+name)
    files["reference.json"] = encoded({k:records[k] for k in PREVIOUS})
    return files


def restore_group(folder, pin, additions):
    raw = read(ROOT/folder/"SHA256SUMS",pin)
    result = {"SHA256SUMS":raw}
    roster = listing(raw)
    need(additions.keys() <= roster.keys(),"unexpected shared source")
    for name, mark in roster.items():
        if name in additions:
            data = additions[name]
        else:
            data = read(ROOT/folder/name)
        need(digest(data) == mark,"archived "+name)
        result[name] = data
    return result


def feeder(direct):
    initial = listing(direct("source/direct-tree.sha256"))
    before = read(ROOT/"feeder/base.sha256")
    after = read(ROOT/"feeder/trial.sha256")
    old = listing(before)
    updated = listing(after)
    need(len(initial) == 649 and len(old) == 3 and len(updated) == 4
         and old.items() <= initial.items() and old.keys() < updated.keys(),"feeder ancestry")
    initial.update(updated)
    need(len(initial) == 650,"expected one new source")
    manifest = "".join(f"{v}  {k}\n" for k,v in sorted(initial.items())).encode()
    # Blank diff context lines lost one space in the distribution.
    patch = read(ROOT/"feeder/pipeline.patch.in").replace(b"\n\n", b"\n \n")
    need(digest(patch) == PIPE,"unaltered feeder patch")
    return {"pipeline.patch":patch, "base.sha256":before, "trial.sha256":after,
            "complete.sha256":manifest}


def identity(seg, held, census):
    design = ROOT/"protocol"
    for filename, pin in listing(read(design/"PLAN",PLAN)).items():
        read(design/filename,pin)
    rows = schedule(read(design/"schedule.txt"))
    sp, hp, hdt = read(design/"pins.txt").decode("ascii").splitlines()
    programs = {}
    for arm, pin, writer in (("seg",sp,"rect"), ("held",hp,"held")):
        lookup = listing(read(ROOT/"manifests"/(arm+".txt"),pin))
        programs[arm] = {k:lookup[k] for k in ("triplelight-import-hdt","hdt-pso",writer)}
    for name in ("hdt-pso","triplelight-import-hdt"):
        need(programs["seg"][name] == programs["held"][name], "different front ends")
    meta = json.loads(seg["pins.json"])
    source = meta["input"]
    codes = json.loads(json.loads(seg["reference.json"])["codes.json"])
    full = meta["full"]
    prior = json.loads(census("evidence/audit/verified.json"))
    forecast = json.loads(held["driver/forecast.json"])
    need(source["hdt_sha256"] == hdt == codes["hdt_sha256"],"HDT")
    for key in ("codes","bytes","dictionary_bytes","dictionary_sha256","variant","sections"):
        need(source[key] == codes[key],"code map "+key)
    need(forecast["expected"]["rows"] == full["rows"] == 1_253_567_798,"triples")
    need(source["bytes"] == 8*source["codes"] and full["pso_bytes"] == 24*full["rows"],
         "numeric widths")
    orders = {"PSO":full["pso_sha256"], "POS":full["pos_sha256"]}
    need(orders == prior["orders"],"readback orders")
    need(digest(held["driver/SHA256SUMS"]) == HELD,"HELD driver inventory")
    for name, mark in listing(held["driver/SHA256SUMS"]).items():
        need(digest(held["driver/"+name]) == mark, "HELD driver "+name)
    readback = {name:prior["hashes"][name] for name in ("orders.json","streams.tsv","emit.err")}
    return dict(plan=PLAN, drivers=dict(seg=SEG,held=HELD), schedule=rows,
                binary_manifest=dict(seg=sp,held=hp), programs=programs,
                rows=full["rows"], variant=source["variant"],
                hdt=dict(bytes=source["hdt_bytes"],sha256=hdt),
                dictionary=dict(bytes=source["dictionary_bytes"],sha256=source["dictionary_sha256"]),
                codes=dict(bytes=source["bytes"],sha256=codes["codes_sha256"]),
                seg=dict(bytes=full["stock_seg_bytes"],sha256=full["stock_seg_sha256"]),
                held=dict(bytes=forecast["expected"]["bytes"],sha256=prior["archive"]),
                orders=orders, bytes_per_order=full["pso_bytes"], readback=readback)


def archives(results):
    direct = checked(results/"incidence-direct-01",DIRECT)
    census = checked(results/"incidence-reversible-01",CENSUS)
    shared = common(direct)
    seg = restore_group("seg",SEG,shared)
    held = restore_group("held",WRITER,{"driver/"+k:v for k,v in shared.items()})
    expected = identity(seg,held,census)
    need(encoded(expected) == read(ROOT/"manifests/identity.json"),"protocol commitments")
    return {"seg":seg,"held":held,"feeder":feeder(direct)}


def save(archives, destination):
    destination.mkdir(mode=0o700)
    for group, contents in archives.items():
        for name, data in contents.items():
            path = destination/group/name
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            need(read(path) == data, "write verification")
    for name, pin in (("seg",SEG),("held",WRITER),("held/driver",HELD)):
        verify(destination/name,pin)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results",type=Path,default=ROOT.parent)
    commands = parser.add_subparsers(dest="action",required=True)
    commands.add_parser("check")
    commands.add_parser("restore").add_argument("destination",type=Path)
    args = parser.parse_args()
    verify(ROOT)
    packages = archives(args.results)
    if args.action == "restore":
        out = args.destination
        need(out.resolve() == out and not out.is_relative_to(ROOT) and
             not out.is_relative_to(args.results), "external fresh physical directory required")
        save(packages,out)
    print("verified intake plan, source inventory, reference digests and driver archives")


if __name__ == "__main__":
    main()
