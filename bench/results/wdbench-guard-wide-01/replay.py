"""Check the published margins only. This verifier needs no external records."""
from hashlib import sha256
from pathlib import Path
import sys

TABLE = "952a043657076b274916a1b17cec7d1f9b49df8d759602617ecbfb0b4972203e"
COLUMNS = "api policy assigned verified worker_timeout skipped_check verified_over_rows verified_over_bytes"
CELLS = (("ids", "N"), ("ids", "V"), ("http", "N"), ("http", "V"))


def require(ok):
    if not ok:
        raise ValueError("inconsistent diagnostic table")


def margins(raw):
    lines = raw.split(b"\n")
    require(len(lines) == 6 and not lines[-1] and lines[0] == COLUMNS.replace(" ", "\t").encode())
    rows = {}
    for pair, line in zip(CELLS, lines[1:-1], strict=True):
        fields = line.decode("ascii").split("\t")
        require(len(fields) == 8 and tuple(fields[:2]) == pair)
        require(all(x in ("0", "1", "2") for x in fields[2:]))
        assigned, matched, failed, skipped, rows_over, bytes_over = map(int, fields[2:])
        require(assigned == 2 and matched + failed == assigned and skipped == failed)
        require(matched == rows_over == bytes_over)
        rows[pair] = (assigned, matched, failed)
    require(sum(n for n, _, _ in rows.values()) == 8)
    return rows


def replay(raw):
    rows = margins(raw)
    require(sha256(raw).hexdigest() == TABLE)
    interfaces = {"ids": "Embedded Rust IDs", "http": "Loopback HTTP"}
    policies = {"N": "Stock N", "V": "Guard V"}
    return "\n".join(
        f"| {interfaces[api]} | {policies[arm]} | {n} | {ok} | {failed} |"
        for (api, arm), (n, ok, failed) in rows.items()
    )


if __name__ == "__main__":
    try:
        print(replay(Path(__file__).with_name("outcomes.tsv").read_bytes()))
    except (OSError, ValueError):
        sys.exit("Public aggregate check failed.")
