"""Reconcile the compact comparison with the two checked policy tables."""

from pathlib import Path


def rows(name, prefixes):
    text = Path(name).read_text(encoding="utf-8")
    return [
        [field.strip() for field in line.split("|")[1:-1]]
        for line in text.splitlines()
        if line.startswith(prefixes)
    ]


def column(records, number):
    if len(records) != 4:
        raise ValueError(records)
    return [record[number] for record in records]


safe = rows("observed/README.md", "| Legal |")
cross = rows("observed/README.md", "| Late |")
guard = rows("guarded/README.md", ("| HTTP ", "| Rust "))[:4]
order = ["Rust first", "Rust repeat", "HTTP first", "HTTP repeat"]
if not column(safe, 1) == column(cross, 1) == column(guard, 0) == order:
    raise ValueError("API or pass order mismatch")
expected = [
    column(safe, 2), column(safe, 3), column(cross, 3),
    column(guard, 1), column(guard, 3), column(guard, 2),
]
overview = rows("README.md", ("| Observed check /", "| Weighted /", "| Guarded recovery /"))
if [row[1:] for row in overview] != expected:
    raise ValueError("summary differs from component tables")
print("Matched 24 estimates to their study, API and pass.")
