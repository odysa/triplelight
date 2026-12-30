#!/usr/bin/env python3
"""Check the dictionary receipt and replace this process with hdt-pso."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time


HDT = "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f"
HDT_BYTES = 13_455_782_866
EXPECTED = {
    "version": "triplelight-codemap-01",
    "variant": "derived-55-v1",
    "sections": [33_580_954, 58_917_669, 8_604, 272_296_662],
    "codes": 364_803_889,
    "bytes": 2_918_431_112,
    "predicate_start": 92_498_623,
    "predicate_count": 8_604,
    "dictionary_sha256": "6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b",
    "dictionary_bytes": 3_086_177_252,
    "hdt_sha256": HDT,
}


def unique(pairs):
    values = dict(pairs)
    if len(pairs) != len(values):
        raise ValueError("duplicate receipt keys")
    return values


def reject_constant(token):
    raise ValueError("nonfinite number in receipt " + token)


def validate(raw):
    obj = json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    if type(obj) is not dict:
        raise ValueError("expected a codemap receipt object")
    for name, expected in EXPECTED.items():
        if json.dumps(obj.get(name)) != json.dumps(expected):
            raise ValueError("codemap receipt mismatch for " + name)
    offset = obj.get("triples_offset")
    if type(offset) is not int or not 0 < offset < HDT_BYTES:
        raise ValueError("invalid triples offset")
    code_sha = obj.get("codes_sha256")
    if type(code_sha) is not str or not re.fullmatch("[a-f0-9]{64}", code_sha):
        raise ValueError("invalid codes SHA-256")
    return str(offset), code_sha


def file(path, size=None):
    if not path.is_file() or (size is not None and path.stat().st_size != size):
        raise ValueError("wrong file or length " + str(path))
    return path


def check_map(directory):
    receipt = file(directory / "codes.json")
    if receipt.stat().st_size > 65536:
        raise ValueError("oversize receipt")
    raw = receipt.read_bytes()
    offset, sha = validate(raw)
    codes = file(directory / "codes.u64le", EXPECTED["bytes"])
    dictionary = file(directory / "dictionary.unified", EXPECTED["dictionary_bytes"])
    with dictionary.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != EXPECTED["dictionary_sha256"]:
            raise ValueError("unified dictionary SHA-256 mismatch")
    return codes, offset, sha, hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("hdt", type=Path)
    parser.add_argument("codemap", type=Path)
    parser.add_argument("--mib", type=int, default=8192)
    parser.add_argument("--prefix-bits", type=int, choices=range(11), default=9)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.mib <= 8192:
        parser.error("expected an admission limit of 1 through 8192 MiB")
    start = time.monotonic_ns()
    binary = file(args.binary).resolve(strict=True)
    hdt = file(args.hdt, HDT_BYTES)
    codes, offset, sha, receipt = check_map(args.codemap)
    argv = [
        str(binary), str(hdt), str(codes), offset, sha,
        str(args.mib), str(args.prefix_bits), "smoke" if args.smoke else "full",
    ]
    print(json.dumps({
        "receipt_sha256": receipt, "dictionary_sha256": EXPECTED["dictionary_sha256"],
        "preflight_ns": time.monotonic_ns() - start,
    }, sort_keys=True), file=sys.stderr, flush=True)
    os.execv(binary, argv)


if __name__ == "__main__":
    main()
