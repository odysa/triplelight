"""Public test inventory and optional validation against contemporaneous private streams."""

import re
from source import HERE, require, read, sha

RUNS = {
    "focused01": "b5cb0c9eebc9dab395e13e99649eede737feeba1bbec855ce8ae3f33ad4d7b41",
    "focused02": "af654d0879b4e15ea1c6be67388a9eaf64236bc95f637c9c640dd6da0931d327",
}
COUNTS = {"agg": (5, 809), "core": (4, 36), "fold": (1, 419),
          "order": (6, 808), "reader": (14, 406), "smoke": (2, 418)}
SMOKE = {"disk_snapshot::columns::tests::adaptive_pair_" + t
         for t in ("waits_out_an_ordinary_epoch_boundary", "survives_a_real_column_capacity_miss")}


def manifest(run):
    lines = read(HERE / (run + ".sha256"), RUNS[run]).decode().splitlines()
    files = {name: pin for pin, name in (line.split("  ") for line in lines)}
    suites = set(COUNTS) | {"deslop", "lint"}
    require(len(lines) == len(files) and
            files.keys() == {s + ext for s in suites for ext in (".log", ".rc")}, "run inventory")
    require(all(files[s + ".rc"] == sha(b"0\n") for s in suites), "nonzero return code")
    require(files["deslop.log"] == sha(b"deslop: ok (1 known findings left)\n"), "deslop")
    return files


def roster(names):
    for suite, tests in names.items():
        require(len(tests) == len(set(tests)) == COUNTS[suite][0], "test count " + suite)
    require(set(names["smoke"]) == SMOKE <= set(names["reader"]), "smoke overlap")
    inventory = [(suite, test) for suite in sorted(names) if suite != "smoke" for test in sorted(names[suite])]
    require(len(inventory) == len({t for _, t in inventory}) == 30, "distinct tests")
    rows = ["suite\ttest\talso_smoke\tresult"]
    rows.extend(f"{s}\t{t}\t{int(t in SMOKE)}\tok" for s, t in inventory)
    return ("\n".join(rows) + "\n").encode()


def original(folder, run):
    files = manifest(run)
    read(folder / run / "SHA256SUMS", RUNS[run])
    texts = {k: read(folder / run / k, v).decode() for k, v in files.items()}
    require("Finished " in texts["lint.log"] and "error:" not in texts["lint.log"], "lint")
    names = {}
    for suite, (n, skipped) in COUNTS.items():
        text = texts[suite + ".log"]
        prefix = f"test result: ok. {n} passed; 0 failed; 0 ignored; 0 measured; {skipped} filtered out;"
        require(text.count("test result:") == 1 and prefix in text, "test summary")
        names[suite] = re.findall(r"^test ([a-zA-Z0-9_:]+) \.\.\. ok$", text, flags=re.M)
    return roster(names)


def verify(folder):
    table = read(HERE / "tests.tsv",
                 "946c975b24fff2433cac14c66c0a05c9ba323cd400cfd9da7de1ad631c32e6ec")
    names = {s: [] for s in COUNTS}
    for line in table.decode().splitlines()[1:]:
        suite, name, again, outcome = line.split("\t")
        require(outcome == "ok" and again in ("0", "1"), "test record")
        names[suite].append(name)
        if again == "1":
            names["smoke"].append(name)
    require(table == roster(names), "inventory mismatch")
    for run in RUNS:
        manifest(run)
        if folder:
            require(table == original(folder, run), "original test roster")
