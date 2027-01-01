"""Check refusal coverage without treating retries as new completions."""

from collections import Counter
import re
from crosscheck import rows
from verify_order import ROOT, require


def check(cap):
    original = rows(ROOT / f"repair/{cap}.tsv")
    audited = rows(ROOT / f"fit/{cap}.tsv")

    def counters(folder):
        text = (ROOT / f"{folder}/{cap}.err").read_text()
        records = re.findall(
            r"^account (\S+) refused=(\d+) refused_bytes=(\d+) ", text, re.M
        )
        require([k for k, _, _ in records] == [r["key"] for r in original], cap)
        return {k: (int(events), int(amount)) for k, events, amount in records}

    old = counters("repair")
    new = counters("fit")
    missed = 0
    for a, b in zip(original, audited, strict=True):
        k = b["key"]
        require((a["key"], a["path"], a["state"]) == (k, b["path"], b["state"]), k)
        require(0 <= int(b["peak"]) <= cap << 20, k)
        if b["state"] == "ok":
            require(int(b["ns"]) <= 2000000000, k)
            for field in ("rows", "sha256", "bag"):
                require(a[field] == b[field], (k, field))
        if b["state"] == "memory":
            require(min(new[k]) > 0, k)
            missed += int(old[k][0] == 0)
    print(
        cap,
        dict(sorted(Counter(r["state"] for r in audited).items())),
        "missing before",
        missed,
        "after",
        0,
    )


if __name__ == "__main__":
    for cap in (16, 64):
        check(cap)
