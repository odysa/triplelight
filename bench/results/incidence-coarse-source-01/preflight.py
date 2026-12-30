"""Exercise the frozen source, synthetic controls and references without a graph."""

import argparse
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release

CORE = release.CORE
TINY = CORE / "tiny"
PY = [sys.executable, "-IBS", "-Werror"]
ORIGINAL = "279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d"


def tiny(out):
    """Generate the reference streams by sorting literal edges, independently of Rust."""
    import driver
    import fixtures
    import receipt

    receipt.tiny()
    expected = json.loads(release.checked(TINY / "passed.json"))
    rows, proof, framed = fixtures.generate(out)
    assert driver.sha(out / "input.seg") == expected["source"]
    assert (out / "plan.tsv").read_bytes() == (TINY / "plan.tsv").read_bytes()
    assert driver.collect(io.BytesIO(framed), out, rows, proof) == expected["orders"]
    assert (out / "streams.tsv").read_bytes() == (TINY / "streams.tsv").read_bytes()
    altered = bytearray(framed)
    altered[40] ^= 1
    for name, data in (
        ("wrong-subject", altered),
        ("short", framed[:-1]),
        ("tail", framed + b"x"),
    ):
        folder = out / name
        folder.mkdir()
        try:
            driver.collect(io.BytesIO(data), folder, rows, proof)
        except AssertionError as error:
            if name == "wrong-subject":
                assert error.args[0][:2] == (0, "POS")
        else:
            raise ValueError("accepted " + name)
    refusals = json.loads(release.checked(TINY / "refusals.json"))
    assert len({x["case"] for x in refusals}) == len(refusals) == 25
    assert all(x["code"] != 0 and "panic" not in x["message"] for x in refusals)
    assert expected["negative_cases"] == 26 and expected["changed_subject_rejected"]


def native_fixture(folder):
    """Check outputs from an existing native test run. Never execute the binary."""
    expected = json.loads(release.checked(TINY / "passed.json"))
    actual = json.loads(release.checked(folder / "passed.json", 65536))
    for result in (expected, actual):
        assert len(bytes.fromhex(result.pop("exe"))) == 32
    assert actual == expected
    release.checked(folder / "input.seg", 97296, actual["source"])
    release.checked(folder / "mini.coarse", 63040, actual["image"])
    for name in ("pack.tsv", "streams.tsv", "plan.tsv"):
        assert release.checked(folder / name, 65536) == release.checked(TINY / name)
    old = json.loads(release.checked(TINY / "refusals.json"))
    fresh = json.loads(release.checked(folder / "refusals.json", 65536))
    assert [r["case"] for r in old] == [r["case"] for r in fresh]
    assert all(r["code"] != 0 and "panic" not in r["message"] for r in fresh)
    probe = subprocess.check_output(
        PY + [CORE / "access/fixture_access.py", folder / "mini.coarse"]
    )
    assert probe == release.checked(TINY / "access.json")


def check_result(public, result, seal):
    """Compare metadata for a successful native run, without opening its image."""
    import receipt

    stats = receipt.check(public, result, seal)
    proof = json.loads(release.checked(result / "verified.json", 65536, seal))
    assert stats["bytes"] == 4_814_939_928
    assert (
        proof["image_sha256"]
        == "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
    )
    if seal == ORIGINAL:
        note = release.manifest(TINY / "NOTE")
        reg = json.loads(release.checked(result / "registration.json", 65536))
        assert reg["binary_tests"] == note["tests/passed.json"]
        assert (
            reg["exe"] == note["coarse"] and reg["toolchain"] == note["toolchain.txt"]
        )
    print("Recorded image digest, size, ordered references and byte accounting match.")


def run(args):
    files = release.verify()
    note = release.manifest(TINY / "NOTE")
    release.checked(TINY / "passed.json", 65536, note["tests/passed.json"])
    assert note["source/base.rs"] == release.STAGED
    for name in ("axes.rs", "main.rs", "pack.rs", "audit.rs"):
        release.checked(CORE / "native" / name, pin=note["source/" + name])
    public = args.public.resolve()
    release.checked(public / "src/base.rs", 30000, release.BASE)
    sys.path.insert(0, str(CORE))
    import driver

    driver.reference(public)
    if args.plan:
        from plan import geometry

        assert geometry(public) == files["plan.tsv"]
        print(
            "All 8,604 layout choices, byte ceiling and price certificate reproduced."
        )
    with TemporaryDirectory() as temp:
        out = Path(temp)
        # This Python script copies and specializes source text. No compiler invocation.
        subprocess.run(PY + [CORE / "prepare.py", public, out / "source"], check=True)
        release.checked(out / "source/base.rs", 30000, release.STAGED)
        for name, data in files.items():
            if name.startswith("native/"):
                assert release.checked(out / "source" / Path(name).name) == data
        tiny(out)
    subprocess.run(PY + [CORE / "access/tests.py"], check=True)
    print(
        "Source pins, frame references, fixture arithmetic, both orders and eight mutations passed."
    )
    if args.fixture:
        native_fixture(args.fixture)
        print("Native fixture, refusal roster and independent position probes match.")
    if args.result:
        check_result(public, args.result, args.seal)
    if args.stage:
        release.stage(args.stage, files)
        print("Acquisition manifest SHA-256", release.ACQUISITION)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public",
        type=Path,
        default=release.ROOT.parent / "incidence-reversible-01",
        help="sibling reversible release",
    )
    parser.add_argument(
        "--plan", action="store_true", help="regenerate the entire geometry table"
    )
    parser.add_argument(
        "--fixture", type=Path, help="existing native build's tests directory"
    )
    parser.add_argument(
        "--stage", type=Path, help="restore historical core in a fresh directory"
    )
    parser.add_argument(
        "--result", type=Path, help="historical or rerun metadata directory"
    )
    parser.add_argument("--seal", help="separately recorded SHA-256 of verified.json")
    args = parser.parse_args()
    if (args.result is None) != (args.seal is None):
        parser.error("use --result and --seal together")
    run(args)


if __name__ == "__main__":
    main()
