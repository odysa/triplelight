"""Offline replay of the archived Jena comparison and engine projection."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import ARCHIVES, audit
from proof import HERE, PAGES, digest, need, prepare, validate


def verify_seal():
    files = set()
    for line in (HERE/"SHA256SUMS").read_text().splitlines():
        pin,name = line.split("  ")
        path = HERE / name
        need(Path(name).name==name and name not in files and not path.is_symlink(), "unsafe entry")
        need(digest(path.read_bytes()) == pin, name)
        files.add(name)
    need(files == set(("README.md JenaPages.java arq.py proof.py ledger.py verify.py verify.sh "
           "hdt.json table.json v5.json audit.json summary.json jars.sha256 edges.tsv schedule.tsv "
           "runs.tsv jena.tsv jobs.tsv bodies.tsv").split()), "inventory")
    for name,pin in [
        ("hdt.json","bc384b99b26ab7df893a2fe70308f79a54afeb95f1216e81f14faff9b160e336"),
        ("table.json","c37b3c03b0e90ee236f6c033f792cc83245b86d95da78b6f9d07bed68da9bb3a"),
        ("v5.json","938d567b2b4db155a057bfb89dd2ca0bce64126a1754d47c75a55ceca8cc96bf"),
        ("jena.tsv","1ef5dd16c137f2a5a6f41d92ea052ee99881fe035e21b0fe10f131de03eefcc4"),
        ("jars.sha256","17eb44a08caf7b73e4c3ae041613e21ead7c7e894d07d5e1b68b6d7add33ed4d"),
    ]:
        need(digest((HERE/name).read_bytes()) == pin, "historical input "+name)


def rejects(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("accepted mutation in "+fn.__name__)


def negative(pages, files, claims, schedule):
    rows = pages[0]["pages"][0]["rows"]
    body = files["0-0.srj"]
    edits = [
        (b'"type":"uri"',b'"type":"literal"'),
        (b'"type":"uri"',b'"type":"bnode"'),
        (b'"type":"uri"',b'"datatype":"http://www.w3.org/2001/XMLSchema#string","type":"uri"'),
        (b'"type":"uri"',b'"type":"uri","xml:lang":"en"'),
        (b'"type":"uri"',b'"type":"uri","type":"uri"'),
        (b'"vars":["x1","x2","x3"]', b'"vars":["x2","x1","x3"]'),
        (b'entity/Q',b'entity/q'),
    ]
    for a,b in edits:
        rejects(validate,body.replace(a,b,1),rows)
    rejects(validate,body,rows[:-1])
    rejects(validate,body,rows[::-1])
    rejects(validate,body,[rows[0]]+rows[:-1])
    rejects(audit,pages,claims.replace(claims.split("\t")[1],"0"*64,1),schedule)
    rejects(audit,pages,claims,schedule.split("\n",1)[1])
    rejects(audit,pages,claims,schedule+"bad\n")
    return len(edits)+6


def main():
    verify_seal()
    pages,files,result = prepare()
    need(result == (HERE/"jena.tsv").read_bytes(), "ARQ comparison")
    v5 = json.loads((HERE/"v5.json").read_bytes())
    need(v5["ok"] is True and not v5["exit"] and v5["files"]["pages.json"]==PAGES,"V5 result")
    claims = (HERE/"bodies.tsv").read_text()
    schedule = (HERE/"jobs.tsv").read_text()
    summary = audit(pages,claims,schedule)
    need(summary == json.loads((HERE/"summary.json").read_text()), "summary")
    checks = json.loads((HERE/"audit.json").read_text())
    for tag,panel in summary.items():
        record = checks[tag]
        qa = record["qa"]
        need(record["arc"]==ARCHIVES[tag] and record["checked"]==qa["calls"]==panel["calls"], "ledger")
        need(qa["trusted"] and not qa["complete"] and qa["assigned"]==panel["workers"], "status")
        need(qa["valid"]==panel["ok"] and all(panel[k]==n for k,n in qa["statuses"].items()), "coverage")
    count = negative(pages,files,claims,schedule)
    print("26 reduced ARQ slices, 1827 matching successful calls, 96 memory limits, "
          f"624 unissued, {count} rejected mutations")


if __name__=="__main__":
    main()
