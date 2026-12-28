"""Deterministic query and session schedules shared by preparation and acquisition."""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
GENERATOR = HERE.parent / "generator"
STUDIES = ("first", "spelling")
APIS = ("ids", "http")
MODES = dict(N=None, F="forward", R="reverse", H="heuristic", B="independent",
             P="paired", M="meeting", S="saturated-meeting")
ARMS = {"first": "NPMS", "spelling": "NFRHBPMS"}
FORMS = {"first": "vti", "spelling": "vwtiuz"}
SALTS = {"first": "order-183", "spelling": "order-twin-184"}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(raw):
    return sha256(raw).hexdigest()


def sha(path):
    need(path.is_file() and not path.is_symlink(), "invalid input file " + path.name)
    with path.open("rb") as f:
        from hashlib import file_digest
        return file_digest(f, "sha256").hexdigest()


def encoded(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("ascii")


def save(path, obj):
    with path.open("x", encoding="ascii") as f:
        json.dump(obj, f, sort_keys=True, indent=2)
        f.write("\n")


def read(path):
    def unique(pairs):
        result = dict(pairs)
        need(len(result) == len(pairs), "duplicate JSON key")
        return result
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def sessions(study):
    labels = ARMS[study]
    first = study == "first"
    seed = "NPSM" if first else "NFSRMHPB"
    for block in range(8):
        shift = block if block < 4 else (7 if first else 11) - block
        row = "".join(labels[(labels.index(c) + shift) % len(labels)] for c in seed)
        for api in (APIS if block % 2 == 0 else APIS[::-1]):
            reverse = (api == "http") ^ (first and block >= 4)
            for position, mode in enumerate(row[::-1] if reverse else row):
                yield f"{block}-{api}-{mode}", block, api, position, mode


def order(study, block, keys):
    need(0 <= block < 8, "invalid block")
    prefix = f"{SALTS[study]}|{min(block, 7-block)}|"
    row = sorted(keys, key=lambda k: sha256((prefix + k).encode("ascii")).digest())
    return row if block < 4 else row[::-1]


def lines(items):
    return "".join(k + "\n" for k in items).encode("ascii")


def session_bytes(study):
    return lines(label for label, *_ in sessions(study))


def workload_facts(study, inputs):
    answers = read(inputs / "answers.json")
    need(len(answers) == 79 * len(FORMS[study]), "request count")
    names = {"work.nt", "answers.json"} | {"q/" + k + ".rq" for k in answers}
    if study == "spelling":
        names.update(("graph.nt", "requests.tsv"))
    files = list(inputs.rglob("*"))
    need({p.relative_to(inputs).as_posix() for p in files if p.is_file()} == names
         and not any(p.is_symlink() for p in files), "unexpected workload files")
    inventory = lines(f"{sha(inputs / name)}  {name}" for name in sorted(names))
    identity = lines(f"{key}\t{len(rows)}\t{digest(encoded(rows))}"
                     for key, rows in sorted(answers.items()))
    return dict(files=len(names), queries=len(answers), rows=sum(map(len, answers.values())),
                bytes_sha256=digest(inventory), typed_sha256=digest(identity),
                sessions_sha256=digest(session_bytes(study)),
                order_sha256=[digest(lines(order(study, b, answers))) for b in range(8)])


def pins():
    return read(HERE / "identity.json")


def check_workload(work, study):
    inputs = work / study / "inputs"
    need(workload_facts(study, inputs) == pins()[study], "workload or order mismatch")
    return read(inputs / "answers.json")


def check_store(work):
    store = work / "store"
    need(store.is_dir() and not store.is_symlink(), "missing store")
    need({f.name: sha(f) for f in store.iterdir()} == pins()["store"], "store bytes differ")


def binaries(folder):
    return {name: sha(folder / name) for name in ("triplelight", "embedded_bench")}
