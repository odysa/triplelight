import struct
from pathlib import Path
ids=[line.split("\t")[1] for line in Path("0-matrix.tsv").read_text().splitlines()]
assert len(ids)==256 and len(set(ids))==256
with open("directed.bin","xb") as out:
    out.write(b"TLPAIR01"+b"9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557")
    for name in ids:
        iri=("<"+name+">").encode()
        assert len(iri)<=512
        out.write(struct.pack("<H",len(iri))+iri)
    out.write(Path("0-matrix.bin").read_bytes()[1024:])
