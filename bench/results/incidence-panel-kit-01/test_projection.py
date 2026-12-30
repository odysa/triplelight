"""Optional integration test against the separate public CSV sanitizer."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tests
from reference import need

DEPS = {
    "sanitize.py": "e9435ec0f01a0917c704894854817449596ea02fb348cd9d8478ee03259683a7",
    "evidence.py": "01a942213058accdf87fdce46a1754a75597adb440b415a750f830a422652110",
    "columns.json": "1f4f9e9ed4eb52c40a351a78b02cf8ca183ff6716e51a1db47150b6094b0e325",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path, help="trusted directory containing sanitize.py")
    audit = parser.parse_args().audit.resolve(strict=True)
    for name, pinned in DEPS.items():
        need(sha256((audit/name).read_bytes()).hexdigest() == pinned, f"dependency changed: {name}")
    sys.path.insert(0, str(audit))
    import sanitize

    fixture = tests.Checks("test_two_panel_schemas")
    try:
        fixture.setUp()
        fixture.test_two_panel_schemas()
        for version in ("04", "10"):
            extract, = (fixture.root/version).glob("extract-*")
            dest = fixture.root/("projected-"+version)
            boot, public = sanitize.panel(extract, dest)
            need(boot == "fixed" and "boot" not in public and "os" not in public, "host metadata")
            need(public["rect_version"] == version and len(public["jobs"]) == 50, "plan mismatch")
            receipts = sanitize.read_csv(dest/"receipts.csv")
            need(len(receipts) == 50 and sum(int(r["fresh"]) for r in receipts) == 10,
                 "certificate coverage")
            need(all(str(fixture.root) not in f.read_text() for f in dest.rglob("*") if f.is_file()),
                 "fixture path leaked")
    finally:
        fixture.doCleanups()
    print("Both simulated five-arm panels passed projection and receipt checks.")


if __name__ == "__main__":
    main()
