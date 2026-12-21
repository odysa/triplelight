"""Complete RDFDID04 verification against the byte-pinned lexical YAGO graph."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import struct

from retain import DUMPS, FROZEN, digest, registered, require, save
from packed_terms import term_block
from peers_store import tags
from positive_packets import MASK, code, load, rebuild


def reference(panel, scale, packets):
    manifest = load(packets, scale)[0]
    require(manifest["input_sha256"] == DUMPS[scale], "positive ID packet changed")
    return rebuild(panel / f"{scale}.nt", manifest, registered(scale)[0]["nt"])


def dictionary(raw, terms):
    """Directory checks, all compressed frames, all IDs, literal spellings and IRI lexical bytes."""
    counts = tags(raw)
    start = len(raw) - 40 - int.from_bytes(raw[-40:-32], "little")
    cursor, last, previous, proof = start + 4, 0, b"", sha256()
    bins = {"iri": Counter(), "literal": Counter()}
    for _ in range(counts["blocks"]):
        offset, size, _ = struct.unpack_from("<QII", raw, cursor)
        high, = struct.unpack_from(">Q", raw, cursor + 16)
        n, = struct.unpack_from("<I", raw, cursor + 24)
        fence = raw[cursor + 28:cursor + 28 + n]
        cursor += 28 + n + 32
        payload = raw[offset:offset + size]
        kind = high >> 60
        require(kind in (1, 3), "unexpected YAGO term kind")
        if kind != last >> 60:
            previous = b""
        block = term_block(payload, kind)
        for text, ident in block.items():
            i = ident & MASK
            require(ident > last and text > previous, "dictionary order")
            require(i < len(terms) and terms[i] == text and ident == code(i, text), "YAGO term ID differs")
            proof.update(struct.pack("<QI", ident, len(text)) + text)
            last, previous = ident, text
        require((last, previous) == (high, fence), "incorrect dictionary fence")
        summary = bins["iri" if kind == 1 else "literal"]
        summary["terms"] += len(block)
        summary["blocks"] += 1
        summary["zstd"] += payload[0]
        summary["bytes"] += size
    require(sum(x["terms"] for x in bins.values()) == len(terms), "incomplete term coverage")
    return dict(counts, kinds=bins, proof=proof.hexdigest(), identity=raw[-32:].hex(),
                bytes=len(raw), metadata=len(raw) - start + 8)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "packets", "root", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    answers = {}
    for scale in FROZEN:
        words = reference(args.panel, scale, args.packets)[0]
        path = args.root / scale / "terms" / "dictionary.unified"
        answers[scale] = dict(sha256=digest(path), **dictionary(path.read_bytes(), words))
        print(scale, answers[scale], flush=True)
    save(args.output, answers)


if __name__ == "__main__":
    main()
