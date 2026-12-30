"""Check small synthetic projections and cost models without a compiler or graph."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release import ROOT, digest, package, parse, require


def integrity():
    for bad in ("/escape", "../escape", "a//b", "./f", "f/.", "f/../g", "f\tg", "f\\x"):
        try:
            parse(("0"*64+"  "+bad+"\n").encode("ascii"))
        except ValueError:
            continue
        raise ValueError("unsafe manifest entry accepted")
    print("manifest path checks passed")


def projections(files):
    import audit
    import fixture
    import wire
    import projections as six

    generated, meta = fixture.fixture()
    committed = json.loads(files['oracle/expected.json'])
    require(meta == committed, "synthetic fixture metadata")
    require(set(generated) == set(committed['sha256']), "fixture roster")
    for name, raw in generated.items():
        require(digest(raw) == committed['sha256'][name], "fixture "+name)
    streams = {k: generated[k+".bin"] for k in wire.MODES}
    facts, _ = wire.tiny_truth(streams)
    require((facts["predicates"], facts["triples"]) == (77, 5804), "miniature scope")
    source = [(s, p, o) for p, _, edges in fixture.source() for s, o in edges]
    require(audit.wire(source) == streams['dual'], "independent degree stream")
    seen = list(struct.iter_unpack('<QQII', streams['dual']))
    require(len(seen) == 4509 and len(source) == facts['triples']+1, "duplicate semantics")
    for i, role in enumerate(('s', 'o'), 2):
        pairs = [(r[0], r[1]) for r in seen if r[i]]
        require(pairs == list(struct.iter_unpack('<QQ', streams[role])), "dual projection")
    six.main()
    print("77 predicates, 5804 triples, 4509 distinct key and predicate pairs")


def layouts(files):
    scripts = (("audit.py", "tiny1.json"), ("seek.py", "seek.tsv"), ("stars.py", "stars.tsv"))
    for program, expected in scripts:
        output = StringIO()
        saved = sys.argv
        try:
            sys.argv = [program]
            with redirect_stdout(output):
                runpy.run_path(str(ROOT/"census"/program), run_name="__main__")
        finally:
            sys.argv = saved
        require(output.getvalue().encode("ascii") == files["census/"+expected], program)
    print("layout, seek and degree checks passed")


def main():
    files = package()
    sys.path[:0] = [str(ROOT/p) for p in ("census", "oracle", "study")]
    integrity()
    if sys.argv[1:] == ['fixture']:
        projections(files)
    elif sys.argv[1:] == ['layouts']:
        layouts(files)
    else:
        sys.exit("usage: smoke.py fixture | layouts")


if __name__ == "__main__":
    main()
