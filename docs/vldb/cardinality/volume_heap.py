"""A separate follow-up after the incomplete 768 MiB acquisition."""
import argparse
from pathlib import Path

from . import volume_acquire
from .capture import canonical
from audit_pack import require
from prepare import digest

ORIGINAL = "72ba0ade89a0cf89f8ec8197ea2bcb751b58d8d06c7a28c34322231ab20842b3"


def larger(setup):
    def change(*args):
        command, payload = setup(*args)
        require(command.count("-Xmx768m") == 1, "unexpected original heap")
        command[command.index("-Xmx768m")] = "-Xmx1280m"
        return command, payload
    return change


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "store", "index", "output", "previous"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    require(digest(args.previous.read_bytes()) == ORIGINAL, "changed incomplete capture")
    # Override exactly one flag on the mapped process, after the original syntax check.
    old = volume_acquire.setup
    volume_acquire.setup = larger(old)
    try:
        volume_acquire.run(args)
    finally:
        volume_acquire.setup = old
    receipt = args.output / "capture.json"
    note = dict(format="wd-path-heap-v1", original_sha256=ORIGINAL,
                registered_mib=768, diagnostic_mib=1280, capture_sha256=digest(receipt.read_bytes()))
    with (args.output / "heap.json").open("xb") as f:
        f.write(canonical(note))


if __name__ == "__main__":
    main()
