"""Reduce the two sealed Mac runs to non-identifying receipts. No engines or data files."""
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parent
SRC, E = ROOT / "source", ROOT / "evidence"
KIT = SRC / "seg-direct-02"
sys.path.insert(0, str(KIT))
import contract as c
from contract import digest, encode, need, parse

FIRST = "b18b81ba2868e6ccad358a5a981e9f156fc6aab05d48e648bfb6d54dd4f3ae05"
FINAL = "ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b"
PROGRAMS = "5597a15176891cd09086f4acfc2a3bd4049c728f77c91ca65dc07f11efc9e8df"
INPUTS = "77de92e9983a49e4c3ca39bec628452805e267e7f5d62be373b03e1e88336cf7"
EARLY_INPUTS = "381ee888a995e0ba26a2068b5883c3c63ba3ab61456ce747f3d9535b6d92c835"
DIRECTORY = ("rows","subject_memberships","object_memberships","subject_bytes","object_bytes",
             "subject_navigation","object_navigation","offset","length")
MASK = {"check.stdout","predicates.json"}
PHASES = ("map","build","inspect","PSO","POS")


def small(path):
    return c.small(path, 2_000_000)


def manifest(raw):
    rows = [line.split("  ") for line in raw.decode().splitlines()]
    need(all(len(x)==2 and re.fullmatch("[0-9a-f]{64}",x[0]) for x in rows),"manifest")
    sizes = {name:h for h,name in rows}
    need(len(sizes)==len(rows),"duplicate entry")
    return sizes


def normalized(rows):
    # No term IDs are included in this cross-run directory commitment.
    h = sha256()
    for row in rows:
        h.update(encode(row))
    return h.hexdigest()


def projected(report, ids, groups):
    need(encode(c.parts(report, ids))==groups, "directory partition")
    return normalized([[r[k] for k in DIRECTORY] for r in map(parse, report.splitlines())])


def export(first, final):
    records = {}
    for tag,path,receipt,pin in (("first",first,"FIRST",FIRST),("second",final,"BUILD",FINAL)):
        source = c.pinned(path/receipt,pin)
        need(source==small(E/("first-receipt.txt" if tag=="first" else "final-receipt.txt")), tag)
        files = manifest(source)
        entries = {}
        for key,h in files.items():
            if key.startswith("work/"):
                continue  # First manifest retains three tool hashes, never the generated data.
            raw = small(path/key)
            need(digest(raw)==h, "capture "+key)
            if not key.startswith("record/"):
                continue
            name = key.removeprefix("record/")
            if name not in MASK:
                entries[name] = raw.decode("ascii")
        records[tag] = entries
    base = final/"record"
    shape = projected(small(base/"check.stdout"),parse(small(base/"predicates.json")),small(base/"groups.json"))
    need(small(first/"build.rc")==b"1\n" and small(first/"build.log").endswith(b"ValueError: dictionary files\n"),
         "failure history")
    records["first_error"] = "ValueError: dictionary files"
    records["ordinal_directory_sha256"] = shape
    return records


def split(records, tag):
    return {k:v.encode("ascii") for k,v in records[tag].items()}


def sources(archive):
    # The archive contains complete small records, including exact stderr line endings.
    failed = manifest(c.pinned(E/"first-receipt.txt", FIRST))
    final = manifest(c.pinned(E/"final-receipt.txt", FINAL))
    for tag,files,driver,rc in (("first",failed,"first.py",b"1\n"),("second",final,"acquire.py",b"0\n")):
        c.pinned(SRC/driver,files["acquire.py"])
        need(digest(rc)==files["build.rc"],"outer status")
        saved = split(archive,tag)
        wanted = {k.removeprefix("record/"):h for k,h in files.items() if k.startswith("record/")}
        need(set(saved)==set(wanted)-MASK,"coverage")
        need(all(digest(data)==wanted[k] for k,data in saved.items()), "raw receipt")
    c.pinned(E/"build-summary.txt",final["build.log"])
    need(final["record/check.stdout"]==c.PARTS and
         archive["first_error"]=="ValueError: dictionary files", "directory and first failure")
    need(failed["work/map/codes.json"]==final["record/codes.json"]==c.CODES_RECEIPT, "same map")
    for key,value in parse(split(archive,"second")["construction.json"])["artifacts"].items():
        if key!="image.seg":
            need(failed["work/map/"+key]==value["sha256"], "same translation")
    inventory = manifest(c.pinned(KIT/"SHA256SUMS",INPUTS))
    for name,h in inventory.items():
        c.pinned(KIT/name,h)
    programs = manifest(c.pinned(E/"programs.txt",PROGRAMS))
    tools = c.pinned(E/"toolchain.txt",programs["logs/platform"])
    platform = manifest(tools.split(b"27.0.0 arm64\n")[1])
    for key in ("direct-tree","seg-tree","direct-revision","seg-revision"):
        c.pinned(SRC/(key+(".sha256" if key.endswith("tree") else "")),platform[key])
    direct = manifest(small(SRC/"direct-tree.sha256"))
    need(all(direct[k]==platform[k] for k in ("Cargo.lock","bench/vldb/hdt/Cargo.lock","bench/vldb/hdt/Cargo.toml")),
         "build inputs")
    seg = manifest(small(SRC/"seg-tree.sha256"))
    rect = manifest(c.pinned(SRC/"rect.sha256",seg["./rect/SHA256SUMS"]))
    need(all(seg["./rect/"+k]==v for k,v in rect.items()),"writer source")
    patch = c.pinned(SRC/"combined.diff",c.PATCH)
    targets = re.findall(r"^diff --git a/.* b/(.+)$",patch.decode(),flags=re.M)
    need(len(set(targets))==14 and set(targets)<=set(direct),"patched sources")
    for tag,seal in (("first",EARLY_INPUTS),("second",INPUTS)):
        plan = parse(split(archive,tag)["plan.json"])
        expected = {k:programs[k] for k in ("rect","triplelight-import-hdt","hdt-pso")}
        expected["SHA256SUMS"] = PROGRAMS
        need(plan["programs"]==expected and plan["inputs"]==seal and
             plan["program"]==(failed if tag=="first" else final)["acquire.py"],"plan binding")


if __name__=="__main__":
    archived = export(*map(Path,sys.argv[1:]))
    sources(archived)
    print(json.dumps(archived,sort_keys=True,indent=2))
