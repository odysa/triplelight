"""Check both packing variants and the later controls for the same ranked input words."""

from csv import DictReader
from hashlib import sha256
from pathlib import Path

from .directory_shifts import HEADER, PAGE, PATCH, WIDTH, Plan, packed_size
from .directory_shifts_check import CENTER_COUNTS, PROFILES, fixture
from .directory_specialized import INDEX, SPARSE, control, zero_bits


ROOT = Path(__file__).resolve().parents[2] / "bench/results/vldb-directory"
N = 2048


def require(ok, reason):
    if not ok:
        raise ArithmeticError(reason)


def read(name, inputs):
    rows = {}
    with (ROOT / (name + ".tsv")).open() as source:
        for raw in DictReader(source, delimiter="\t"):
            row = {k: v if k.endswith("sha256") or k in ("fixture", "layout") else int(v)
                   for k, v in raw.items()}
            key = row["C"], row["fixture"]
            _, b, t, digest, nonzero = inputs[key]
            label = row.get("layout", name)
            require((key, label) not in rows and row["blocks"] == N, "duplicate or missing blocks")
            require((row["b"], row["t"], row["input_sha256"]) == (b, t, digest), "fixture mismatch")
            require(len(bytes.fromhex(row["image_sha256"])) == 32, "bad image digest")
            require(row["header"] == HEADER.size, "header")
            if label != "bitmap":
                require(t <= row["minimum"] <= WIDTH and
                        N * row["minimum"] <= row["fast"] <= N * WIDTH, "hit counts")
            if label == "bitmap":
                h = ((key[0] - 2) >> b).bit_length()
                expected = HEADER.size + SPARSE.size * N + packed_size(nonzero * h) + packed_size(nonzero * b)
                require((row["nonzero"], row["index"], row["upper"], row["payload"]) ==
                        (nonzero, SPARSE.size * N, packed_size(nonzero * h), packed_size(nonzero * b)), label)
            elif label == "mixed":
                p = control(key[0], b, t)
                a, z, f = row["constant"], row["zero"], row["ordinary"]
                require(a + z + f == N and min(a, z, f) >= 0, "mode counts")
                d = packed_size(a * p.alphabet_bits + f * p.fixed_dir_bits)
                w = packed_size(z * zero_bits(p) + f * p.payload_bits)
                expected = HEADER.size + INDEX.size * (N // PAGE) + d + w
                require((row["pages"], row["directory"], row["payload"]) ==
                        (INDEX.size * (N // PAGE), d, w), label)
            else:
                k = int(label) if label.isdigit() else 0
                kind = "base" if label.isdigit() else label
                p = Plan(key[0], b, t, k, kind, name == "packed")
                selectors = N * (p.selector_bits if k else p.fixed_dir_bits) // 8
                pages = PATCH.size * (N // PAGE) if k else 0
                payload = N * p.payload_bits // 8
                expected = HEADER.size + p.centers_bytes + selectors + pages + row["corrections"] + payload
                require((row["public"], row["selectors"], row["pages"], row["payload"]) ==
                        (p.centers_bytes, selectors, pages, payload), label)
                if k:
                    require(N <= row["centers_tested"] <= N * k and
                            0 <= row["promoted"] <= N * t and row["corrections"] >= 0, "selector counts")
                elif kind == "rotate":
                    require(row["promoted"] == N * p.prefix and
                            N <= row["centers_tested"] <= N * p.c and row["corrections"] == 0, label)
                else:
                    require(row["fast"] == N * t and row["corrections"] == 0, label)
            require(expected == row["image"], "unreconciled image")
            rows[key, label] = row
    return rows


def summary():
    inputs = {}
    for c, b, t in PROFILES:
        for kind in ("uniform", "hot", "repeated"):
            image = b"".join(fixture(c, kind, N))
            inputs[c, kind] = c, b, t, sha256(image).hexdigest(), len(image) - image.count(0)
    aligned, packed, mixed, bitmap = [read(name, inputs) for name in ("aligned", "packed", "mixed", "bitmap")]
    require(aligned.keys() == packed.keys() and len(packed) == 96 and
            len(mixed) == len(bitmap) == len(inputs), "missing profiles")
    for key in packed:
        a, p = aligned[key], packed[key]
        for metric in ("centers_tested", "promoted", "fast", "minimum"):
            require(a[metric] == p[metric], ("packing changed policy", key, metric))
        require(a["image"] >= p["image"], "negative padding")
    for key, (c, b, _, _, _) in inputs.items():
        def size(label):
            return packed[key, label]["image"]

        promised = size("group") if c == (1 << b) + 1 else size("0")
        require(promised <= size("0"), "promised reference")
        yield [*key, promised, size("rotate"), *(size(str(k)) for k in CENTER_COUNTS if k),
               mixed[key, "mixed"]["image"], bitmap[key, "bitmap"]["image"]]


def audit():
    evidence = (Path(__file__).with_name("directory-shifts.md")).read_text()
    rows = list(summary())
    for row in rows:
        require("| " + " | ".join(f"{v:,}" if isinstance(v, int) else v for v in row) + " |" in evidence,
                ("table mismatch", row))
    print(f"shift receipts    {len(rows)} profiles, 222 complete images")


if __name__ == "__main__":
    for row in summary():
        print("| " + " | ".join(f"{v:,}" if isinstance(v, int) else v for v in row) + " |")
