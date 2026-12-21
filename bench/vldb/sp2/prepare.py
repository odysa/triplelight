"""Materialize a private, digest-pinned SP²Bench distribution and graph."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess
import tarfile


URL = "https://dbis.informatik.uni-freiburg.de/content/projects/SP2B/docs/sp2b-v1_01-full.tar.gz"
ARCHIVE = "6640506cf2e2d142ea3435b1b8cc3999879349ebcd1a3cdc601db831f5cb3d73"
OX = "0.5.13"
QUERY_HASH = "ed83076ce24e3b18bb71e73f9b82c3482caca52c73063cf1c5f0e8cbc4637d1c"
SIZES = (10_000, 100_000, 1_000_000)
CASES = tuple("q" + n for n in "1 2 3a 3b 3c 4 5a 5b 6 7 8 9 10 11 12a 12b 12c".split())
PAGE = b"LIMIT 10\nOFFSET 50"
CHECK = "q11full"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        value = sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            value.update(block)
        return value.hexdigest()


def check_queries(manifest):
    body = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    require(sha256(body).hexdigest() == QUERY_HASH, "changed upstream query or framing")


def queries(root):
    """Flatten line breaks for the SELECT workers. Preserve all other bytes."""
    folder = root / "sp2b/queries"
    require({p.stem for p in folder.glob("*.sparql")} == set(CASES), "query list changed")
    manifest = {}
    wire = {}
    for q in CASES:
        raw = (folder / (q + ".sparql")).read_bytes()
        # All 17 files are pinned by the archive. No comments or multiline strings.
        require(not any(line.lstrip().startswith(b"#") for line in raw.splitlines())
                and b'"""' not in raw and b"'''" not in raw, "cannot flatten safely")
        body = b" ".join(raw.rstrip(b"\r\n").splitlines())
        manifest[q] = dict(source=sha256(raw).hexdigest(), request=sha256(body).hexdigest())
        wire[q] = body
        if q == "q11":
            require(raw.rstrip().endswith(PAGE), "unexpected page")
            wire[CHECK] = b" ".join(raw.rstrip()[:-len(PAGE)].rstrip().splitlines())
    manifest[CHECK] = dict(request=sha256(wire[CHECK]).hexdigest())
    check_queries(manifest)
    return manifest, wire


def prepare(archive, root):
    require(digest(archive) == ARCHIVE, "wrong upstream package")
    root.mkdir()
    with tarfile.open(archive, "r:gz") as package:
        keep = [m for m in package if m.name.startswith(("sp2b/src/", "sp2b/queries/"))
                or m.name in ("sp2b/README", "sp2b/COPYING", "sp2b/bin/README")]
        package.extractall(root, members=keep, filter="data")
    src = root / "sp2b/src"
    compiler = ["c++", "-std=c++98", "-O2", "-ffp-contract=off"]
    if platform.system() == "Darwin":
        compiler += ["-Dfopen64=fopen"]
    subprocess.run(["make", "-j1", "CPP=" + " ".join(compiler)], cwd=src, check=True)
    return dict(source=URL, sha256=ARCHIVE, license=digest(root / "sp2b/COPYING"),
                random_state="mt_buffer[i] = i, 0 <= i < 624",
                compiler=subprocess.check_output(["c++", "--version"], text=True).splitlines()[0],
                flags=compiler, binary=digest(src / "sp2b_gen"), queries=queries(root)[0])


def generate(root, target, upstream):
    import pyoxigraph as ox
    require(ox.__version__ == OX, "wrong parser")
    scale = root / str(target)
    scale.mkdir()
    src = root / "sp2b/src"
    turtle = scale / "graph.ttl"
    triples = scale / "graph.nt"
    require(not (src / "graph.ttl").exists(), "generator output exists")
    subprocess.run(["./sp2b_gen", "-t", str(target), "graph.ttl"], cwd=src, check=True)
    (src / "graph.ttl").rename(turtle)
    # Despite the old README the first nine lines contain Turtle @prefix declarations.
    ox.serialize(ox.parse(path=turtle, format=ox.RdfFormat.TURTLE, rename_blank_nodes=False),
                 output=triples, format=ox.RdfFormat.N_TRIPLES)
    with triples.open("rb") as stream:
        lines = sum(1 for _ in stream)
    require(lines >= target, "short graph")
    graph = ox.Store()
    graph.load(path=triples, format=ox.RdfFormat.N_TRIPLES)
    meta = dict(upstream=upstream, scale=target, emitted=lines, triples=len(graph),
                ttl=dict(sha256=digest(turtle), bytes=turtle.stat().st_size),
                nt=dict(sha256=digest(triples), bytes=triples.stat().st_size, parser="pyoxigraph " + OX))
    (scale / "manifest.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("scales", type=int, choices=SIZES, nargs="+")
    args = parser.parse_args()
    data = prepare(args.archive, args.work)
    for size in args.scales:
        generate(args.work, size, data)
