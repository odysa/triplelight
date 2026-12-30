"""Independent arithmetic and rejection cases. No native input or fixture graph."""
from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit as a

TINY = "c693d1c2b5ef624cf2e8d8f04fe91837b32f5867c506686198fe11d307cbee1b"


def invalid(proof,pin):
    try:
        a.audit(proof,pin)
    except ValueError:
        return
    raise AssertionError("invalid proof accepted")


def check():
    proof = a.read_json(a.HERE/"tiny.json")
    _,sizes = a.audit(proof,TINY)
    assert sum(sizes.values())==10694 and sum(sizes[k] for k in a.OLD)==6202
    assert sum(sizes[k] for k in a.PREDICATE)==1710<4192
    assert a.width(218)==a.width(256)==92 and a.width(257)==128
    invalid(proof,"0"*64)
    # Rehash the public envelope deliberately. Arithmetic and historical
    # commitments must still catch errors inside a self-consistent envelope.
    mutations = (
        lambda reg,s,f,h: reg.update(plan="bridge"),
        lambda reg,s,f,h: reg.update(plan="all"),
        lambda reg,s,f,h: reg.update(dictionary_identity="0"*64),
        lambda reg,s,f,h: reg.update(raw_path="hidden"),
        lambda reg,s,f,h: reg.update(tool="a"*64),
        lambda reg,s,f,h: s.update(six_index_extent_sum=10694+552),
        lambda reg,s,f,h: s.update(retained_directory_mirror_bytes=0),
        lambda reg,s,f,h: s.update(saved_numeric_bytes=10694-4192+1528),
        lambda reg,s,f,h: s.update(six_index_bytes_per_triple=10694/(6*218)),
        lambda reg,s,f,h: s.update(simultaneous_snapshot=False),
        lambda reg,s,f,h: s.update(simultaneous_snapshot=1),
        lambda reg,s,f,h: s["orders"]["sop"].update(source="prior-physical-anchor"),
        lambda reg,s,f,h: s["orders"]["ops"].update(size=92),
        lambda reg,s,f,h: s["orders"]["pso"].update(sha256="0"*64),
        lambda reg,s,f,h: s["orders"]["sop"].update(last_key=[1,2,3]),
        lambda reg,s,f,h: f.pop("ops"),
        lambda reg,s,f,h: f.update(ops=f["sop"]),
        lambda reg,s,f,h: h.pop("sop.meta"),
        lambda reg,s,f,h: h.update(MANIFEST="0"*64),
        lambda reg,s,f,h: h.update({"pos.stderr":"a"*64}),
        lambda reg,s,f,h: h.update({"pso.stdout":h["pos.stdout"]}),
        lambda reg,s,f,h: h.update({"verify.stdout":"a"*64}),
    )
    for change in mutations:
        p = deepcopy(proof)
        change(p["registration"],p["summary"],p["footers"],p["seal"])
        for k in ("registration","summary"):
            p["seal"][k+".json"] = a.hexdigest(a.encoded(p[k]))
        invalid(p,a.hexdigest(a.encoded(p["seal"])))
    ref = a.anchors()["whole"]
    x2,x4 = (sum(ref["files"][k]["size"] for k in orders) for orders in (a.PREDICATE,a.OLD))
    g = ref["source"]["graph.seg"]["size"]
    assert (x2,x4,g)==(10418465663,23365420672,8004449712)
    assert (x2-g,x4-x2,x4-g)==(2414015951,12946955009,15360970960)
    n = ref["rows"]
    assert (6*n,144*n,6*a.width(n))==(7521406788,180513762912,1057698336)
    assert x4-4*a.width(n)-g==14655838736
    print(f"Tiny native receipt, historical margins and {len(mutations)+1} negative checks passed.")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("tests require assertions")
    check()
