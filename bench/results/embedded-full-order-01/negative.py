"""Sanity-check that damaged saved data fails verification."""

from tempfile import TemporaryDirectory
from pathlib import Path
import verify_order as v
import crosscheck as c


def fails(action):
    try:
        action()
    except ValueError:
        return
    raise AssertionError("accepted damaged receipt")


def main():
    arms, _ = v.read()
    ref = c.counts()
    audited = c.prior()
    base = arms["both"]
    k = next(r["key"] for r in base if r["key"] in ref and r["state"] == "ok")
    fails(lambda: c.matches(base, {**ref, k: ref[k] + 1}, audited))
    k = next(r["key"] for r in base if r["key"] in audited and r["state"] == "ok")
    fails(lambda: c.matches(base, {}, {k: {**audited[k], "sha256": "0" * 64}}))
    root = v.ROOT
    with TemporaryDirectory() as tmp:
        v.ROOT = Path(tmp)
        lines = (root / "full.tsv").read_text().splitlines(keepends=True)
        file = v.ROOT / "full.tsv"
        for rows in (lines[:-1], [lines[0], lines[2], lines[1], *lines[3:]]):
            file.write_text("".join(rows))
            fails(v.read)
        file.write_text("".join(lines))
        for mode in v.MODES:
            name = f"full-{mode}.err"
            data = (root / name).read_text()
            (v.ROOT / name).write_text(data.replace("request ", "omitted ", 1))
        fails(v.read)
    v.ROOT = root


if __name__ == "__main__":
    main()
