import sys, pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from study import prep, qual, order, proof, INPUT
import sys, itertools, tempfile, pathlib, hashlib, json

expected = prep()
import pso_merge

p = order()
assert len(p) == 108 and len(qual()) == 18
assert pso_merge.merge(p, [], expected)["analysis"] is None
for layout, api in itertools.product(["dense", "mixture", "skew"], ["ids", "http"]):
    sessions = [r for r in p if r["mode"] == api and r["layout"] == layout]
    assert len(sessions) == 18
    assert (
        len({tuple(r["arm"] for r in sessions if r["block"] == i) for i in range(6)})
        == 6
    )
from study import ROOT

with tempfile.TemporaryDirectory(dir=ROOT) as q:
    d = pathlib.Path(q)
    for r in qual()[::3]:
        calls = []
        for i, t in enumerate(r["phases"]):
            s = f"{r['layout']}-{t}.srj"
            f = f"{i:03d}.srj"
            content = (ROOT / "arq" / s).read_bytes()
            rq = (INPUT / f"q{t}.rq").read_bytes()
            (d / f).write_bytes(content)
            sha = lambda x: hashlib.sha256(x).hexdigest()
            calls.append(
                dict(
                    status="ok",
                    case=t,
                    file=f,
                    slot=i,
                    sha256=sha(content),
                    query_sha256=sha(rq[:-1]),
                    input_sha256=sha(rq),
                )
            )
        data = {"calls": calls}
        (d / "session.json").write_text(json.dumps(data))
        assert len(proof(d, r, data, expected)) == 4
        (d / f).write_bytes(content + b" ")
        try:
            proof(d, r, data, expected)
        except RuntimeError:
            pass
        else:
            raise ValueError("corruption accepted")
print("108 sessions, 864 assignments, 24 full positives, 6 negative controls")
