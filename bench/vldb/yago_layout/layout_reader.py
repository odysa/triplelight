"""Check each distinct index byte string and every six-file manifest in the grid."""

from contextlib import ExitStack
from hashlib import sha256

from terms import dictionary, require
from positive_packets import SPO, digest
from verify_frames import BLOCK, REFERENCE, Index


PERMS = ("spo", "pso", "pos", "osp")
ORDERED = ("dictionary.unified", *PERMS)


def manifest(files):
    identities = b"".join(bytes.fromhex(files[key]["identity"]) for key in ORDERED)
    return b"RDFSNAP6" + bytes([29, 0]) + identities


def index(path, osp):
    proof, refs, lengths = sha256(), {}, []
    gaps = codes = visits = 0
    with ExitStack() as stack:
        idx = Index(path, stack)
        require(not idx.filtered, "expected contiguous projection version")
        for i, offset in enumerate(idx.offsets):
            rows = idx.read(i)
            length = idx.entry(i)[4] & 0xffffffff
            lengths.append(length)
            if idx.projected and length == REFERENCE.size:
                address, skip, *_ = REFERENCE.unpack_from(idx.data, offset)
                refs[str(i)] = idx.source(address)[1] * BLOCK + skip
            elif idx.adaptive:
                flags = idx.data[offset + 24:offset + 27]
                gaps += sum(65 <= flag <= 127 for flag in flags)
                codes += flags.count(193)
            visits += len(rows)
            for row in rows:
                proof.update(SPO.pack(*row))
        require(visits == idx.count, "incomplete index")
        return dict(identity=idx.identity, encoded_sha256=proof.hexdigest(), rows=visits, blocks=idx.blocks,
                    lengths=lengths, references=refs, magic=idx.magic.decode("ascii"), bytes=len(idx.data),
                    osp=osp if idx.projected else None, gaps=gaps, codes=codes)


def inspect(root, snapshot, words, target, cache):
    observed = {}
    for name in ORDERED:
        value = snapshot[name]
        sha = value["sha256"]
        path = root / name
        require(digest(path) == sha and path.stat().st_size == value["bytes"], "different artifact")
        if sha not in cache:
            data = (dictionary(path.read_bytes(), words) if name == "dictionary.unified"
                    else index(path, snapshot["osp"]["sha256"]))
            cache[sha] = dict(file=name, **data)
        row = observed[name] = cache[sha]
        require(row["file"] == name and row["bytes"] == value["bytes"], "unexpected file identity")
        if name in PERMS:
            require(row["encoded_sha256"] == target["hashes"][name] and row["rows"] == target["rows"],
                    "decoded permutation disagrees with graph")
            require(row["osp"] is None or row["osp"] == snapshot["osp"]["sha256"], "donor mismatch")
    require(manifest(observed) == (root / "MANIFEST").read_bytes(), "manifest mismatch")
