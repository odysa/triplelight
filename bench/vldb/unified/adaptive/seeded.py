"""Stream a strict synthetic SPO set as headerless little-endian u64 triples."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys

SEED = 0x17A2B3C4D5E6F709
MASK = (1 << 64)-1
STRIDE = 20
BLOCK = struct.Struct("<" + "Q" * (3*STRIDE))
VERSION = "tl-split-skew-1"


def mix(x):
    z = (x + 0x9e3779b97f4a7c15) & MASK
    z = ((z ^ (z >> 30)) * 0xbf58476d1ce4e5b9) & MASK
    z = ((z ^ (z >> 27)) * 0x94d049bb133111eb) & MASK
    return z ^ (z >> 31)


def subjects(rows):
    if rows < STRIDE**2 or rows % STRIDE**2 or rows > MASK:
        raise ValueError("expected a positive multiple of 400 rows fitting u64")
    return rows//STRIDE


def group(s,n,seed):
    """Zero-based source ordinal s. All emitted identifiers start at one."""
    buckets = n//STRIDE
    hubs = max(1,buckets//64)
    rare = 5 if 2*s < n else 125
    block = []
    for j in range(STRIDE):
        p = (0 if j < 8 else 1 if j < 12 else 2 if j < 15
             else 3+(seed + 5*s + j-15) % rare)
        bucket = s//STRIDE if j < 4 else mix(seed ^ (STRIDE*s+j)) % (hubs if j < 8 else buckets)
        block.append((s+1,n+1+p,STRIDE*bucket+j+1))
    return sorted(block)


def generate(out,rows,seed=SEED,guard=None):
    n = subjects(rows)
    if not 0 <= seed <= MASK:
        raise ValueError("seed must be a u64")
    digest = hashlib.sha256()
    for s in range(n):
        if guard and not s % 2048:
            guard()
        data = BLOCK.pack(*(x for row in group(s,n,seed) for x in row))
        digest.update(data)
        if out.write(data) != len(data):
            raise IOError("incomplete SPO group")
    out.flush()
    if guard:
        guard()
    return dict(format=VERSION,rows=rows,seed=hex(seed),subjects=n,encoding="u64le[3]",
                order="SPO",bytes=24*rows,dump_sha256=digest.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",help="new path or - for stdout")
    parser.add_argument("--rows",type=int,required=True)
    parser.add_argument("--seed",type=lambda v:int(v,0),default=SEED)
    parser.add_argument("--reserve-gib",type=int,default=0)
    args = parser.parse_args()
    subjects(args.rows)
    if args.reserve_gib < 0:
        parser.error("negative reserve")
    if args.output == "-":
        receipt = generate(sys.stdout.buffer,args.rows,args.seed)
        log = sys.stderr
    else:
        path = Path(args.output)
        floor = args.reserve_gib << 30
        def guard(remaining=0):
            if shutil.disk_usage(path.parent).free < floor + remaining:
                raise OSError("insufficient free space for reserved margin")
        guard(24*args.rows)
        with path.open("xb",buffering=1<<20) as file:
            receipt = generate(file,args.rows,args.seed,guard)
        path.chmod(0o444)
        log = sys.stdout
    receipt["generator_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    print(json.dumps(receipt,sort_keys=True),file=log)


if __name__ == "__main__":
    main()
