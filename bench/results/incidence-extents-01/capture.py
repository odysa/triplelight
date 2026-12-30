"""Export only small commitments after the independent acquisition replay succeeds."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit import (ORDERS, audit, encoded, hexdigest, need, read_json, small,
                   valid, width)


def release(root, pin, worker, replay):
    need(valid(worker) and valid(pin), "external pins required")
    seal = read_json(root/"seal.json")
    need(hexdigest(encoded(seal))==pin, "wrong acquisition seal")
    need({f.name for f in root.iterdir()}==set(seal)|{"seal.json"}, "unexpected private file")

    def authenticated(name):
        data = small(root/name)
        need(hexdigest(data)==seal[name], "changed private receipt "+name)
        return data

    def extent(name,n):
        p = root/name
        need(not p.is_symlink() and p.is_file() and p.stat().st_size==n, "unexpected extent "+name)

    reg = json.loads(authenticated("registration.json"))
    summary = json.loads(authenticated("summary.json"))
    need(reg["worker"]==worker, "worker identity")
    need(reg["plan"] in ("tiny","all"), "requires six measured files")
    need(small(replay)==(json.dumps(summary,sort_keys=True)+"\n").encode(), "prior replay transcript")
    authenticated("MANIFEST")
    if reg["plan"]=="tiny":
        extent("dictionary.unified",summary["dictionary_bytes"])
    footers = {}
    for k in (*ORDERS, *(("verify",) if reg["plan"]=="tiny" else ())):
        row = authenticated(k+".stdout")
        need(not authenticated(k+".stderr"), "child diagnostics")
        usage = json.loads(authenticated(k+".usage"))
        need(type(usage["status"]) is int and usage["status"]==0 and usage["timeout"] is False
             and usage["wall_ns"]>0, "failed child")
        if k=="verify":
            continue
        item = json.loads(authenticated(k+".json"))
        metadata = item["metadata"]
        order, count, length, stream, readback, footer = row.decode("ascii").rstrip("\n").split("\t")
        n = summary["rows"]
        blocks = (n+255)//256
        need(order==k and count==str(n) and item["stream_sha256"]==stream==readback and
             footer==item["identity"] and int(length)==item["file"]["size"], "order agreement")
        extent(k+".meta",width(n))
        if reg["plan"]=="tiny":
            extent(k,int(length))
        need(item["meta_sha256"]==seal[k+".meta"] and metadata["blocks"]==blocks
             and (metadata["header_bytes"],metadata["directory_bytes"],metadata["footer_bytes"])==
                 (24,36*blocks,32) and metadata["metadata_bytes"]==width(n)
             and metadata["payload_bytes"]+width(n)==int(length), "detached metadata accounting")
        need(summary["orders"][k]==dict(source="native-persisted-readback",**item["file"]),
             "private file and public total disagree")
        footers[k] = footer
    proof = dict(summary=summary,registration=reg,seal=seal,footers=footers)
    audit(proof,pin)
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("seal")
    parser.add_argument("worker")
    parser.add_argument("replay",type=Path,help="stdout from a successful controller replay")
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    proof = release(args.directory,args.seal,args.worker,args.replay)
    with args.output.open("xb") as out:
        out.write(encoded(proof))


if __name__=="__main__":
    main()
