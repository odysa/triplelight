"""Normalize the frozen short success rows. Preserve the original plan verbatim."""
from .guarded import HEADER, forecast


def complete():
    # The pre-registration printed only three zeros between spill and
    # selected on a success, omitting the always-zero unwind field.
    for row in forecast():
        if row[3] == "ok" and len(row) == len(HEADER)-1:
            i = HEADER.index("unwound")
            row = (*row[:i], 0, *row[i:])
        if len(row) != len(HEADER):
            raise ValueError(f"unexpected plan width for {row[:3]}")
        yield row


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for sample in complete():
        print(*sample, sep="\t")
