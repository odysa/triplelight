#!/usr/bin/env python3
"""Stream a derived-55-v1 snapshot, recreating historical V5 file digests in memory."""

import argparse
from hashlib import sha256, file_digest
import json
import os
from pathlib import Path
import stat
import struct

# bench/vldb/hdt_layout.py SOURCE and bench/results/vldb-wave48/import.json
PINS = {
    "MANIFEST": "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202",
    "dictionary.unified": "6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b",
    "spo": "1036247d079fa818b128cc45df0f753b096a3927790d35acd4428f385b41ffe1",
    "pos": "9273b825aad517ac5a0a81d9a6d2d7c41f305d1ec2f0d27ad802a14117fce476",
    "pso": "b6c0e858f4df29fcf4a2f0e84b11cc853936e1ad10a2f449a261de5fcbd4de95",
    "osp": "fce6e216f16ec708d72de68d4411ee4aef69851e62a4b54a51d245cd0a9fd721",
}
SIZES = {
    "MANIFEST": 170,
    "dictionary.unified": 3086177252,
    "spo": 7716328826,
    "pso": 5695211725,
    "pos": 4723253938,
    "osp": 5230626183,
}
ROWS = 1_253_567_798
MODES = ("stock", "unset", "literal", "repeat", "offsets")
ORDERS = ("spo", "pso", "pos", "osp")
STOCK = b"RDFIDX05"
LITERAL = b"TLSDIR01"
REPEAT = b"TLSDIR02"
OFFSETS = b"TLSDIR03"
HEADER = struct.Struct("<8sQQ")
V5 = struct.Struct("<QQQIQ")
BASE = struct.Struct("<BII")
PAIR = struct.Struct("<II")
SHORT = struct.Struct("<H")
BLOCK = 256
CHUNK = 1 << 20


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def members(path):
    if not path.exists():
        return {}
    check(stat.S_ISDIR(path.lstat().st_mode), "snapshot root is not a real directory")
    result = {}
    for item in path.iterdir():
        s = item.lstat()
        if stat.S_ISREG(s.st_mode):
            result[item.name] = dict(
                logical_B=s.st_size,
                allocated_B=512 * s.st_blocks,
                mtime_ns=s.st_mtime_ns,
            )
    return result


def snapshot(path, mode):
    """Small bounded reads before/after each phase, excluding payload and directory scans."""
    files = members(path)
    check(mode in MODES, "unknown writer mode")
    check(
        set(files) == set(PINS) == {f.name for f in path.iterdir()},
        "wrong snapshot files",
    )
    for name in ("MANIFEST", "dictionary.unified"):
        check(files[name]["logical_B"] == SIZES[name], f"wrong {name} size")
    manifest = (path / "MANIFEST").read_bytes()
    check(manifest[:10] == b"RDFSNAP6\x1d\0", "expected four-order default graph")
    frames = (ROWS + BLOCK - 1) // BLOCK
    for i, name in enumerate(("dictionary.unified", *ORDERS)):
        with (path / name).open("rb") as stream:
            header = stream.read(HEADER.size)
            stream.seek(-32, 2)
            footer = stream.read(32)
        check(
            len(footer) == 32 and footer == manifest[10 + i * 32 : 42 + i * 32],
            f"{name} manifest link",
        )
        files[name].update(identity=footer.hex(), magic=header[:8].decode("ascii"))
        if name in ORDERS:
            magic, n, field = HEADER.unpack(header)
            expected = STOCK if mode in ("stock", "unset") else LITERAL
            if name == "pos" and mode in ("repeat", "offsets"):
                expected = REPEAT if mode == "repeat" else OFFSETS
            check(magic == expected and n == ROWS, f"wrong mode or row count in {name}")
            if magic == STOCK:
                check(field == BLOCK, "not a 256-row V5 image")
                directory = V5.size * frames
            else:
                directory = field
                saved = 17 * frames + 2 * bool(n % BLOCK) - directory
                if magic == LITERAL:
                    valid = saved == 0
                elif magic == REPEAT:
                    valid = 0 <= saved <= 8 * (frames - 1) and saved % 8 == 0
                else:
                    valid = (
                        saved == 0
                        or 6 <= saved <= 8 * (frames - 1) - 2
                        and saved % 2 == 0
                    )
                check(valid, f"{name} directory length")
            payload = files[name]["logical_B"] - 56 - directory
            check(
                payload == SIZES[name] - 56 - V5.size * frames,
                f"changed {name} payload length",
            )
            files[name].update(frames=frames, directory_B=directory, payload_B=payload)
    logical = sum(v["logical_B"] for v in files.values())
    allocated = sum(v["allocated_B"] for v in files.values())
    return dict(
        files=files,
        triples=ROWS,
        manifest_sha256=sha256(manifest).hexdigest(),
        logical_B=logical,
        allocated_B=allocated,
        bytes_per_triple=logical / ROWS,
        allocated_bytes_per_triple=allocated / ROWS,
        logical_saved_B=sum(SIZES.values()) - logical,
    )


def signature(info):
    return {
        name: (file["logical_B"], file["mtime_ns"], file.get("identity"))
        for name, file in info["files"].items()
    } | {"manifest": info["manifest_sha256"]}


def unpack_id(packed):
    tag = packed >> 29
    check(1 <= tag <= 4, "invalid compact tag")
    return (tag << 60) | (packed & 0x1FFFFFFF)


def endpoint(fd, frame, key, claimed, suffix):
    """Check the exact transition at an offset without decoding the subject lane."""
    pos, length, n = frame
    check(0 < claimed <= n if suffix else 0 <= claimed < n, "counter outside frame")
    data = os.pread(fd, length, pos)
    check(len(data) == length and length >= 27, "truncated endpoint")
    p0, o0 = struct.unpack_from("<QQ", data)
    wp, fo = data[24:26]
    wo = fo & 127
    check(wp <= 64 and wo <= 64, "unexpected lane encoding")
    split = 27 + (n * wp + 7) // 8
    stop = split + (n * wo + 7) // 8
    check(stop <= length, "truncated packed lanes")
    gap = int.from_bytes(data[27:split], "little")
    offset = int.from_bytes(data[split:stop], "little")

    def at(i):
        p = p0
        if wp:
            mask = (1 << wp) - 1
            p += sum((gap >> shift) & mask for shift in range(0, (i + 1) * wp, wp))
        o = o0 + ((offset >> (wo * i)) & ((1 << wo) - 1))
        if fo & 128:
            o = (o >> 4) | ((o & 15) << 60)
        return p, o

    if suffix:
        j = n - claimed
        check(at(j) == key and (j == 0 or at(j - 1) < key), "wrong endpoint suffix")
    else:
        check(
            at(claimed) > key and (claimed == 0 or at(claimed - 1) == key),
            "wrong endpoint head",
        )


def index(stream, info):
    """Rehydrate the old header, every 36-byte fence and the old directory digest."""
    header = stream.read(HEADER.size)
    magic, rows, _ = HEADER.unpack(header)
    if magic == STOCK:
        stream.seek(0)
        h = file_digest(stream, "sha256").hexdigest()
        return dict(sha256=h, recovered_sha256=h, recovered_identity=info["identity"])
    old_header = HEADER.pack(STOCK, rows, BLOCK)
    old_hash = sha256(old_header)
    current_hash = sha256(header)
    old_id = sha256(old_header)
    current_id = sha256(header)
    remaining = info["payload_B"]
    while remaining:
        payload = stream.read(min(CHUNK, remaining))
        check(payload, "truncated payload")
        current_hash.update(payload)
        old_hash.update(payload)
        remaining -= len(payload)
    end = stream.tell()
    previous = None
    prior_frame = None
    repeated = False
    head = None
    repeats = runs = checks = 0
    covered = 0
    smallest = largest = left = None

    def close_run(right):
        nonlocal covered, smallest, largest
        count = right - left
        check(count > 0 and covered + count <= rows, "invalid recovered posting length")
        covered += count
        smallest = count if smallest is None else min(count, smallest)
        largest = count if largest is None else max(count, largest)

    cursor = HEADER.size
    old_directory = bytearray()
    remaining = info["directory_B"]
    buf = b""
    at = 0
    for i in range(info["frames"]):
        if at + 21 > len(buf) and remaining:
            chunk = stream.read(min(CHUNK, remaining))
            check(chunk, "truncated directory")
            current_hash.update(chunk)
            current_id.update(chunk)
            remaining -= len(chunk)
            buf = buf[at:] + chunk
            at = 0
        code, crc, c = BASE.unpack_from(buf, at)
        at += BASE.size
        repeat = magic != LITERAL and code >= 128
        width = code - 128 * repeat
        if repeat:
            check(previous is not None, "first entry cannot repeat")
            key = previous
        else:
            a, b = PAIR.unpack_from(buf, at)
            at += PAIR.size
            key = unpack_id(a), unpack_id(b)
            check(magic == LITERAL or key != previous, "noncanonical repeat encoding")
        n = min(BLOCK, rows - i * BLOCK)
        if repeat:
            repeats += 1
            if not repeated:
                runs += 1
                if magic == OFFSETS:
                    tail, head = buf[at : at + 2]
                    at += 2
                    endpoint(stream.fileno(), prior_frame, key, tail + 1, True)
                    left = i * BLOCK - (tail + 1)
                    checks += 1
        if n < BLOCK:
            check(width == 0, "nonzero partial frame width")
            size = SHORT.unpack_from(buf, at)[0]
            at += 2
            check(27 <= size <= 27 + 24 * n, "invalid partial length")
        else:
            check(1 <= width <= (192 if magic == LITERAL else 95), "invalid width")
            size = 27 + 32 * width
        frame = cursor, size, n
        if not repeat and head is not None:
            endpoint(stream.fileno(), frame, previous, head, False)
            close_run(i * BLOCK + head)
            checks += 1
            head = None
        old_directory.extend(V5.pack(*key, unpack_id(c), crc, size))
        if len(old_directory) >= CHUNK:
            old_hash.update(old_directory)
            old_id.update(old_directory)
            old_directory.clear()
        cursor += size
        previous, prior_frame, repeated = key, frame, repeat
    check(head in (None, 0), "nonzero head at EOF")
    if head is not None:
        close_run(rows)
    check(
        not remaining and at == len(buf) and cursor == end,
        "unconsumed directory or payload",
    )
    old_hash.update(old_directory)
    old_id.update(old_directory)
    old_hash.update(old_id.digest())
    footer = stream.read(32)
    check(
        footer == current_id.digest() and not stream.read(1),
        "directory identity mismatch",
    )
    current_hash.update(footer)
    return dict(
        sha256=current_hash.hexdigest(),
        recovered_sha256=old_hash.hexdigest(),
        recovered_identity=old_id.hexdigest(),
        repeats=repeats,
        runs=runs,
        endpoint_checks=checks,
        witnessed_rows=covered if magic == OFFSETS else None,
        min_witnessed_posting=smallest,
        max_witnessed_posting=largest,
    )


def directory_account(mode, files):
    frames = (ROWS + BLOCK - 1) // BLOCK
    repeats = files["pos"].get("repeats", 0)
    runs = files["pos"].get("runs", 0)
    check(0 <= runs <= repeats < frames, "invalid run counts")
    literal = (
        0 if mode in ("stock", "unset") else 4 * (19 * frames - 2 * bool(ROWS % BLOCK))
    )
    discount = 8 * repeats
    counters = 2 * runs if mode == "offsets" else 0
    return dict(
        literal_saved_B=literal,
        repeat_saved_B=discount,
        offset_cost_B=counters,
        net_saved_B=literal + discount - counters,
    )


def recover(path, mode):
    info = snapshot(path, mode)
    manifest = (path / "MANIFEST").read_bytes()
    recovered = bytearray(manifest[:42])
    files = {}
    d = digest(path / "dictionary.unified")
    files["dictionary.unified"] = dict(sha256=d, recovered_sha256=d)
    for name in ORDERS:
        with (path / name).open("rb") as stream:
            row = index(stream, info["files"][name])
        files[name] = row
        recovered.extend(bytes.fromhex(row["recovered_identity"]))
    files["MANIFEST"] = dict(
        sha256=sha256(manifest).hexdigest(),
        recovered_sha256=sha256(recovered).hexdigest(),
    )
    check(
        signature(info) == signature(snapshot(path, mode)),
        "snapshot changed during recovery",
    )
    bad = [k for k, v in files.items() if v["recovered_sha256"] != PINS[k]]
    account = directory_account(mode, files)
    check(
        account["net_saved_B"] == info["logical_saved_B"],
        "directory savings do not reconcile",
    )
    return dict(
        mode=mode,
        ok=not bad,
        mismatches=bad,
        snapshot=info,
        files=files,
        directory=account,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--mode", choices=MODES, required=True)
    args = parser.parse_args()
    try:
        result = recover(args.snapshot, args.mode)
    except Exception as exc:
        result = dict(ok=False, error=repr(exc))
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
