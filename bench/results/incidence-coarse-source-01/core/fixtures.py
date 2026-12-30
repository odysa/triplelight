"""Independent uncompressed fixture oracle and malformed-image checks."""

import hashlib
import io
import struct
import sys
import subprocess
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from driver import META, collect, inventory, native, packed, save, sha

MAX = (1 << 64) - 1


def words(*v):
    return struct.pack(f"<{len(v)}Q", *v)


def fields(values, width):
    result = bytearray()
    word = bits = 0
    for value in values:
        word |= value << bits
        bits += width
        if bits >= 64:
            result.extend(words(word & MAX))
            word >>= 64
            bits -= 64
    if bits:
        result.extend(words(word))
    assert len(result) == packed(width * len(values))
    return result


def column(v, page=False):
    if not v:
        return bytes(24)
    if len(v) > 1 and all(x == v[0] + i for i, x in enumerate(v)):
        return words(len(v), v[0], 65)
    if page and len(v) > 64:
        desc = bytearray()
        payload = bytearray()
        for i in range(0, len(v), 64):
            part = v[i : i + 64]
            step = int(all(a < b for a, b in zip(part, part[1:])))
            delta = [x - j * step for j, x in enumerate(part)]
            base = min(delta)
            width = (max(delta) - base).bit_length()
            desc.extend(words(base, (len(payload) // 8 << 8) | (step << 7) | width))
            payload.extend(fields([x - base for x in delta], width))
        return words(len(v), len(payload) // 8, 134) + desc + payload
    base = min(v)
    width = (max(v) - base).bit_length()
    return words(len(v), base, width) + fields([x - base for x in v], width)


def encoded(d, t):
    if not t:
        return 0
    m, M = sorted((d, t))
    return min(m * (1 + shift) + (M >> shift) for shift in range(32))


def examples():
    return [
        (0, "F", 9, 64, [(0, 0)]),
        (1, "H", 9, 64, [(s, s % 4) for s in range(520)]),
        (4, "I", 9, 64, [(j // 3, MAX - (71 * j % 131)) for j in range(1023)]),
        (9, "F", 9, 64, [(j, (j * 7) % 883) for j in range(1731)]),
        (
            15,
            "H",
            9,
            64,
            [(j, j % 3 if j < 777 else (j * 43) % 137) for j in range(2107)],
        ),
        (27, "I", 10, 128, [(j, 0 if j < 1000 else j % 261) for j in range(3066)]),
        (31, "I", 9, 64, [(j, j // 512) for j in range(1545)]),
        (33, "I", 9, 64, [(j, 0 if j % 32 else j + 1) for j in range(35_971)]),
        (MAX - 1, "I", 9, 64, [(0, 0), (0, MAX), (MAX, 0)]),
        (MAX, "F", 9, 64, [(MAX, MAX)]),
    ]


def generate(out):
    directory = []
    plans = []
    proofs = []
    image = bytearray()
    framed = bytearray()
    for i, (p, mode, b, r, raw) in enumerate(examples()):
        rows = sorted(set(raw))
        freq = Counter(o for s, o in rows)
        objects = sorted(freq)
        ids = {o: k for k, o in enumerate(objects)}
        n, g = len(rows), len(objects)
        hot = sum(sorted(freq.values(), reverse=True)[:3])
        labels = [ids[o] for s, o in rows]
        order = sorted(range(n), key=labels.__getitem__)
        ends = [0] * g
        for j, k in enumerate(order):
            ends[labels[k]] = j + 1
        columns = [
            column([s for s, o in rows], True),
            column(labels),
            column(ends, True),
            column([] if order == list(range(n)) else order, True),
            column(objects, True),
            column(list(range(g))),
            column(list(range(1, g + 1))),
            bytes(24),
        ]
        src = b"TLRECT02" + words(1, n, p, n, g, 3) + b"".join(columns)
        axes = sum(len(columns[k]) for k in (0, 2, 4))
        assert len(src) <= 248 + 40 * n
        directory.append(words(p, n, len(image), len(src)))
        image.extend(src)
        q = 1 + ((n - 1) >> b)
        h = packed(sum(encoded(d, q - 1) for d in freq.values()))
        groups = (g - 1) // r
        sample = {"I": (b + 1) * q * groups, "F": 0, "H": 32 * (q - 1)}[mode]
        anchors = 8 * groups + packed(sample)
        residual = packed(n * {"I": b, "F": (g - 1).bit_length(), "H": 2}[mode])
        if mode == "H":
            residual += packed((n - hot) * (g - 4).bit_length())
        data = (
            i,
            p,
            n,
            g,
            len(src),
            axes,
            hot,
            mode,
            b,
            r,
            h,
            anchors,
            residual,
            192 + axes + h + anchors + residual,
        )
        plans.append(dict(zip(META, data, strict=True)))
        proof = {}
        for role, name, pairs in (
            (1, "POS", sorted((o, s) for s, o in rows)),
            (0, "PSO", rows),
        ):
            part = b"".join(words(p, s, o) for s, o in pairs)
            framed.extend(words(p, n, role) + part)
            proof[name] = hashlib.sha256(part).hexdigest()
        proofs.append(proof)
    footer = b"TLSEG001" + words(len(plans), sum(t["n"] for t in plans), len(image))
    (out / "input.seg").write_bytes(image + b"".join(directory) + footer)
    with (out / "plan.tsv").open("x") as f:
        f.write("\t".join(META) + "\n")
        for row in plans:
            f.write("\t".join(map(str, row.values())) + "\n")
    return plans, proofs, framed


def validate(exe, out):
    out.mkdir()
    plan, proof, framed = generate(out)
    source = out / "input.seg"
    spec = out / "plan.tsv"
    dest = out / "mini.coarse"
    native([exe, "pack", source, spec, dest], out, "pack")
    summary = inventory(out / "pack.tsv", plan, dest)
    got = native(
        [exe, "audit", dest], out, "audit", lambda pipe: pipe.read(len(framed) + 1)
    )
    assert got == framed
    digests = collect(io.BytesIO(got), out, plan, proof)
    original = dest.read_bytes()
    at = []
    cursor = 0
    for p in plan:
        at.append(cursor)
        cursor += p["frame_max"]
    assert cursor + 32 * (len(plan) + 1) == len(original)
    bad = out / "malformed.bin"
    refused = []

    def reject(name, *args):
        proc = subprocess.run(
            [exe, *args], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )
        assert proc.returncode != 0 and b"panic" not in proc.stderr, (name, proc.stderr)
        refused.append(
            dict(case=name, code=proc.returncode, message=proc.stderr.decode().strip())
        )

    reject("existing_output", "pack", source, spec, dest)
    assert dest.read_bytes() == original
    bad.write_bytes(source.read_bytes()[:-1])
    reject("truncated_input", "pack", bad, spec, out / "truncated.coarse")
    text = spec.read_text()
    for name, edited in [
        ("plan_header", "x" + text),
        ("short_plan", text.splitlines()[0] + "\n"),
        ("bad_geometry", text.replace("\tH\t9\t64\t", "\tH\t8\t64\t", 1)),
        ("budget", text.replace("\t264\n", "\t256\n", 1)),
    ]:
        assert text != edited
        bad.write_text(edited)
        reject(name, "pack", source, bad, out / (name + ".coarse"))

    def start(i):
        return at[i] + 192 + plan[i]["axes"]

    def samples(i):
        return start(i) + plan[i]["hist_max"] + 8 * ((plan[i]["g"] - 1) // plan[i]["R"])

    def main(i):
        return start(i) + plan[i]["hist_max"] + plan[i]["anchors"]

    for name, pos in (
        ("magic", 0),
        ("descriptor", at[2] + 56),
        ("mode", at[1] + 64),
        ("block", at[2] + 72),
        ("stride", at[4] + 80),
        ("leaders", at[1] + 88),
        ("hist_extent", at[5] + 112),
        ("singleton", start(3) - 1),
        ("directory", cursor),
        ("footer", len(original) - 32),
        ("cold_sample", samples(1)),
        ("block_sample", samples(2)),
        ("walk", start(2) + plan[2]["hist_max"]),
        ("histogram_padding", samples(1) - 1),
        ("main_padding", at[3] - 1),
        ("later_walk", start(7) + plan[7]["hist_max"]),
    ):
        data = bytearray(original)
        data[pos] ^= 128
        bad.write_bytes(data)
        reject(name, "audit", bad)
    # Force two positions to be equal within the first block of an I frame.
    data = bytearray(original)
    loc = main(2)
    value = int.from_bytes(data[loc : loc + 8], "little")
    value = (value & ~(511 << 9)) | ((value & 511) << 9)
    data[loc : loc + 8] = words(value)
    bad.write_bytes(data)
    reject("duplicate_local_slot", "audit", bad)
    for name, data in (("truncated", original[:-1]), ("extra", original + b"x")):
        bad.write_bytes(data)
        reject(name, "audit", bad)
    # This changes a valid one-row subject without breaking any physical invariant.
    # The independent ordered reference must be the mechanism that rejects it.
    data = bytearray(original)
    data[120 + 8] ^= 1
    bad.write_bytes(data)
    changed = subprocess.check_output([exe, "audit", bad])
    check = out / "reference-mismatch"
    check.mkdir()
    try:
        collect(io.BytesIO(changed), check, plan, proof)
    except AssertionError as exc:
        assert exc.args[0][0:2] == (0, "POS")
    else:
        raise AssertionError("altered subject matched")
    save(out / "refusals.json", refused)
    save(
        out / "passed.json",
        dict(
            summary=summary,
            orders=digests,
            negative_cases=len(refused) + 1,
            changed_subject_rejected=True,
            exe=sha(exe),
            image=sha(dest),
            source=sha(source),
        ),
    )


if __name__ == "__main__":
    validate(*map(Path, sys.argv[1:]))
