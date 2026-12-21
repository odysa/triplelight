"""Generate synthetic arrivals, reopen every image, and check every returned symbol."""

from argparse import ArgumentParser
from dataclasses import replace
from hashlib import sha256
from random import Random

from . import directory_specialized as specialized
from .directory_shifts import PAGE, WIDTH, Plan, Reader, build, public_centers


PROFILES = ((3, 1, 32), (5, 2, 48), (8, 2, 48), (16, 3, 32), (256, 7, 63))
CENTER_COUNTS = (0, 1, 4, 64, 256)


def fixture(c, kind, blocks):
    rng = Random(7463 + c)
    for _ in range(blocks):
        if kind == "uniform":
            yield bytes(rng.randrange(c) for _ in range(WIDTH))
        elif kind == "hot":
            yield bytes(0 if rng.randrange(10) else rng.randrange(c) for _ in range(WIDTH))
        elif kind == "repeated":
            yield bytes([rng.randrange(c)]) * WIDTH
        else:
            raise ValueError("unknown fixture")


def direct_promotions(plan, word):
    """Slow alignment check, independent of broadword masks and binary search."""
    q = WIDTH - plan.t
    best = plan.t + 1
    for k, offset in enumerate(public_centers(plan)):
        misses = [j for j, (x, a) in enumerate(zip(word, offset, strict=True))
                  if (x - a) % plan.c >= (1 << plan.b) - 1]
        p = 0 if len(misses) <= q else misses[-q - 1] + 1
        if p < best:
            best, chosen = p, k
    return best, chosen


def check(plan, words):
    image, tested, promoted = build(plan, words)
    reader = Reader(image)
    if reader.plan != plan or reader.blocks != len(words) or sum(reader.charges()) != len(image):
        raise ArithmeticError("header or byte accounting")
    minimum = WIDTH
    total = 0
    for i, word in enumerate(words):
        if i < 4 and plan.k:
            p, center = direct_promotions(plan, word)
            a = PAGE * (i // PAGE)
            first = reader.start + a * plan.selector_bits // 8
            page = int.from_bytes(image[first:first + PAGE * plan.selector_bits // 8], "little")
            selector = (page >> ((i - a) * plan.selector_bits)) % plan.k
            if reader._promotion(i)[0] != p or selector != center:
                raise ArithmeticError("wrong center or promotion")
        hits = 0
        for j, x in enumerate(word):
            value, fast = reader.answer(i, j)
            if value != x:
                raise ArithmeticError(("answer", plan, i, j))
            hits += fast
        if hits < plan.t:
            raise ArithmeticError(("hit guarantee", plan, i))
        minimum = min(minimum, hits)
        total += hits
    return (*reader.charges(), len(image), tested, promoted, total, minimum, sha256(image).hexdigest())


def check_specialized(plan, words):
    image, counts = specialized.build(plan, words)
    reader = specialized.Reader(image)
    if reader.plan != plan or reader.blocks != len(words) or sum(reader.sizes()) != len(image):
        raise ArithmeticError("specialized header or byte accounting")
    minimum = WIDTH
    total = 0
    for i, word in enumerate(words):
        hits = 0
        for j, x in enumerate(word):
            value, fast = reader.answer(i, j)
            if value != x:
                raise ArithmeticError(("specialization", plan, i, j))
            hits += fast
        if hits < plan.t:
            raise ArithmeticError(("specialized hit guarantee", plan, i))
        minimum = min(minimum, hits)
        total += hits
    return (*counts, *reader.sizes(), len(image), total, minimum, sha256(image).hexdigest())


def check_sparse(plan, words):
    image = specialized.sparse(plan, words)
    reader = specialized.SparseReader(image)
    if reader.plan != plan or reader.blocks != len(words) or sum(reader.sizes()) != len(image):
        raise ArithmeticError("unexpected sparse bitmap accounting")
    n = 0
    for i, word in enumerate(words):
        for j, x in enumerate(word):
            if reader.answer(i, j) != x:
                raise ArithmeticError(("sparse", plan, i, j))
            n += int(bool(x))
    if n != reader.count:
        raise ArithmeticError("wrong nonzero count")
    return (n, *reader.sizes(), len(image), sha256(image).hexdigest())


def balanced_suffixes():
    """Construct an obstruction to every smaller prefix for constant cyclic offsets."""
    cases = positive = 0
    for c in (3, 4, 5, 7, 8, 9, 16, 17, 32, 33, 64, 65, 128, 129, 255, 256):
        for b in range(1, (c - 1).bit_length()):
            size = c - (1 << b) + 1
            for t in range(1, WIDTH):
                cases += 1
                plan = Plan(c, b, t, 0, "rotate")
                n = WIDTH - plan.prefix
                q = WIDTH - t
                if n * size // c > q:
                    raise ArithmeticError("suffix average")
                if n == WIDTH:
                    continue
                positive += 1
                counts = [j * (n + 1) // c for j in range(2 * c + 1)]
                misses = min(counts[j + size] - counts[j] for j in range(c))
                if counts[c] != n + 1 or misses != q + 1:
                    raise ArithmeticError("a rotation admits a longer suffix")
    print(f"constant shifts   {cases:,} suffix bounds, {positive:,} positive-prefix obstructions")


def audit():
    """Exercise extreme symbols, page boundaries and truncation on a small panel."""
    balanced_suffixes()
    trials = 0
    for c, b, t in ((3, 1, 1), (3, 1, 63), (5, 2, 47), (8, 2, 48), (256, 7, 63)):
        data = list(fixture(c, "uniform", PAGE * 2))
        for j in (0, 1, PAGE - 1, PAGE, 2 * PAGE - 1):
            data[j] = bytes([0, c - 1]) * (WIDTH // 2)
        data[2] = bytes([c - 1]) * WIDTH
        data[3] = bytes([0]) * (WIDTH - 1) + bytes([1])
        data[PAGE + 1] = bytes([1, c - 1]) * (WIDTH // 2)
        special = check_specialized(specialized.control(c, b, t), data)
        check_sparse(specialized.control(c, b, t), data)
        if min(special[:3]) == 0:
            raise ArithmeticError("untested special control")
        variants = [Plan(c, b, t, k) for k in (0, 1, 16)]
        variants.append(Plan(c, b, t, 0, "rotate"))
        if c == (1 << b) + 1:
            variants.append(Plan(c, b, t, 0, "group"))
        for plan in variants + [replace(p, packed=True) for p in variants]:
            trials += 1
            check(plan, data)
            image = build(plan, data)[0]
            for broken in (image[:-1], image + b"0", b"BAD!" + image[4:]):
                try:
                    Reader(broken)
                except ValueError:
                    continue
                raise ArithmeticError("bad image boundary accepted")
    print(f"directory shifts  {trials} layouts, {trials * WIDTH * PAGE * 2:,} reverse lists, "
          f"{3 * trials} malformed boundaries rejected")
    print("specialized       5 mixed and 5 bitmap layouts with 81,920 reverse lists")


def compare_specialized(blocks, bitmap):
    if bitmap:
        print("C\tb\tt\tfixture\tblocks\tnonzero\theader\tindex\tupper\tpayload\timage\t"
              "image_sha256\tinput_sha256")
    else:
        print("C\tb\tt\tfixture\tblocks\tconstant\tzero\tordinary\theader\tpages\tdirectory\tpayload\t"
              "image\tfast\tminimum\timage_sha256\tinput_sha256")
    for c, b, t in PROFILES:
        for kind in ("uniform", "hot", "repeated"):
            words = list(fixture(c, kind, blocks))
            verify = check_sparse if bitmap else check_specialized
            row = verify(specialized.control(c, b, t), words)
            print(c, b, t, kind, blocks, *row, sha256(b"".join(words)).hexdigest(), sep="\t", flush=True)


def run(blocks, packed):
    print("C\tb\tt\tfixture\tblocks\tlayout\theader\tpublic\tselectors\tpages\tcorrections\tpayload\timage\t"
          "centers_tested\tpromoted\tfast\tminimum\timage_sha256\tinput_sha256")
    for c, b, t in PROFILES:
        for kind in ("uniform", "hot", "repeated"):
            words = list(fixture(c, kind, blocks))
            digest = sha256(b"".join(words)).hexdigest()
            variants = [Plan(c, b, t, k, packed=packed) for k in CENTER_COUNTS]
            if c == (1 << b) + 1:
                variants.append(Plan(c, b, t, 0, "group", packed))
            variants.append(Plan(c, b, t, 0, "rotate", packed))
            for plan in variants:
                label = plan.k if plan.kind == "base" else plan.kind
                print(c, b, t, kind, blocks, label, *check(plan, words), digest, sep="\t", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--blocks", type=int)
    parser.add_argument("--packed", action="store_true")
    parser.add_argument("--specialized", choices=("mixed", "bitmap"))
    args = parser.parse_args()
    if args.blocks and args.specialized:
        compare_specialized(args.blocks, args.specialized == "bitmap")
    elif args.blocks:
        run(args.blocks, args.packed)
    else:
        audit()
