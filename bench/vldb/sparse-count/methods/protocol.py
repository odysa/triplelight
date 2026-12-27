"""Registration-independent constants, answer grading and reductions."""
import hashlib
import json
import math
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
LOOPBACK = "127.0.0.1"
N = 53375
COUNT = "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }"
XSD = "http://www.w3.org/2001/XMLSchema#integer"
BODY = 16 * 1024
MIB = 1024**2
START_FREE = 1536 * MIB
STOP_FREE = 768 * MIB
VOLUME_LOSS = 512 * MIB
DEADLINE = 120
THREADS = 2


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def canonical(data):
    return (json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def unique(entries):
    out = {}
    for k, v in entries:
        require(k not in out, "duplicate JSON field")
        out[k] = v
    return out


def decode(body):
    return json.loads(body.decode("utf-8"), object_pairs_hook=unique)


def exact(body, value):
    require(0 < len(body) <= BODY, "body limit")
    term = dict(type="literal", datatype=XSD, value=str(value))
    expect = {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": term}]}}
    require(decode(body) == expect, "typed COUNT mismatch")


def schedule(order):
    roster = []
    for block,(a,back) in enumerate(((True,False),(False,False),(False,True),(True,True))):
        for arm in (("TL","OX") if a else ("OX","TL")):
            roster.append(dict(block=block,arm=arm,labels=order[::-1] if back else order))
    return roster


def summary(samples):
    # Caller admits only a fully replayed 8-start panel.
    def one(block, phase):
        tl,ox = [samples[block,arm,phase] for arm in ("TL","OX")]
        require(len(tl)==len(ox)==15 and all(type(n) is int and n>0 for n in tl+ox), "query clocks")
        pairs = list(zip(tl,ox))
        return dict(tl_ns=sum(tl), ox_ns=sum(ox), ratio_of_sums=sum(ox)/sum(tl),
                    tl_lower=sum(x<y for x,y in pairs), ties=sum(x==y for x,y in pairs),
                    geo=math.exp(math.fsum(math.log(y/x) for x,y in pairs)/15))
    output=[]
    for p in (0,1):
        blocks=[one(i,p) for i in range(4)]
        g = [r["geo"] for r in blocks]
        output.append(dict(sample=p, blocks=blocks, median_geo=median(g), geo_range=[min(g),max(g)],
                           tl_first_geo=[g[0],g[3]], ox_first_geo=[g[1],g[2]],
                           forward_geo=g[:2],reverse_geo=g[2:],
                           median_sum_ratio=median(r["ratio_of_sums"] for r in blocks)))
    return output


def configure(paths):
    """Bind reviewer-local files in a fresh process, outside all query clocks."""
    global FIX, SOURCE, PY, PACKAGES, TL, OX
    FIX = Path(paths["input"])
    SOURCE = FIX / "graph.nt"
    PY = Path(paths["python"])
    PACKAGES = Path(paths["packages"]) if "packages" in paths else None
    TL = Path(paths["TL"]) if "TL" in paths else None
    OX = Path(paths["OX"]) if "OX" in paths else None
