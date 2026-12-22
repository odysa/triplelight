"""Optional two-release deployment for the frozen three-interface WDBench design."""
import json
import os
from pathlib import Path
import re

import owned_lexical as lex
from audit_pack import parse, require, sha
from owned_protocol import ARMS, BINARY, revision
from prepare import digest

FORMAT = "wdbench-releases-v1"
BUILD = {"TL_ADAPTIVE", "TL_SHARED_POS", "TL_TERM_PACK", "TL_PACK_FENCES", "TL_POS_CALL_BYTES",
         "TL_BUILD_RUNS", "TL_BUILD_CODES", "TL_BUILD_TERMS"}
QUERY = {
    "TL_CRJ", "TL_CRJ_SELECT", "TL_CRJ_FRAME", "TL_CRJ_FRAME_ORDER", "TL_CRJ_SWEEP", "TL_CRJ_FACTOR", "TL_CRJ_SUPPORT",
    "TL_CRJ_DOMAIN", "TL_CRJ_CLOSED", "TL_CRJ_OPEN", "TL_CRJ_BRIDGE", "TL_CRJ_DIAGONAL", "TL_CRJ_DISJOINT",
    "TL_CRJ_DEGREE", "TL_CRJ_STRIP", "TL_CRJ_STRIP_RETIRE", "TL_FACTOR_COUNT", "TL_FACTOR_ROOTS",
    "TL_REPR_INTERSECT", "TL_FAST_V5", "TL_PACKED_BGP", "TL_PACKED_BORROW", "TL_PACKED_FETCH",
    "TL_PACKED_FILTER", "TL_PACKED_GAPS", "TL_PACKED_LAYOUT", "TL_PACKED_MIN_ROWS", "TL_PACKED_MULTI",
    "TL_PACKED_ORDER", "TL_PACKED_SEARCH", "TL_PACKED_SOURCE", "TL_PACKED_TAIL",
}


def canonical(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def options(data):
    require(isinstance(data, dict) and data.keys() in ({"build", "query"}, {"build", "query", "contrast"}),
            "separate builder and reader settings")
    for key, names in (("build", BUILD), ("query", QUERY)):
        flags = data[key]
        require(isinstance(flags, dict) and flags.keys() <= names
                and all(isinstance(v, str) and re.fullmatch("[A-Za-z0-9_-]{1,40}", v) for v in flags.values()),
                "unregistered release option")
    query = data["query"]
    if "TL_CRJ_SELECT" in query:
        require(query["TL_CRJ_SELECT"] == "bound", "unknown bound selector")
    if data.get("contrast") == "lexical":
        require(checksum(data) == lex.SETTINGS, "lexical release policy drift")
    elif "contrast" in data:
        require(data["contrast"] == "selection" and "TL_CRJ_SELECT" in query, "invalid selection contrast")
    if "TL_PACKED_MIN_ROWS" in query:
        floor = query["TL_PACKED_MIN_ROWS"]
        require(floor.isdecimal() and 32 <= int(floor) <= 512, "packed posting floor")
    if "TL_CRJ_STRIP" in query:
        width = query["TL_CRJ_STRIP"]
        require(width.isdecimal() and 2 <= int(width) < 1 << 64, "strip width")
    return query


def releases(data):
    require(isinstance(data, dict) and data.keys() == ARMS.keys(), "missing deployment")
    for arm, artifact in data.items():
        labels = {"sysref1", "fresh1", "sys1", lex.LABEL} if arm == "base" else {"sys1", lex.LABEL}
        require(artifact.keys() == {"label", "revision", "workers"} and artifact["label"] in labels
                and revision(artifact["revision"]) and artifact["workers"].keys() == BINARY.keys(),
                "release identity")
        for row in artifact["workers"].values():
            require(row.keys() == {"archive_sha256", "binary_sha256"} and all(sha(v) for v in row.values()),
                    "artifact identity")
    if any(r["label"] == lex.LABEL for r in data.values()):
        require(data["base"] == data["integrated"] and data["base"]["revision"] == lex.REVISION
                and len({w["archive_sha256"] for w in data["base"]["workers"].values()}) == 1,
                "lexical release drift")
    elif data["base"]["label"] == "sys1":
        require(data["base"] == data["integrated"], "same-binary baseline drift")


def checksum(settings):
    return digest(canonical(settings))


def selector_key(binary):
    """Reject predating releases early. A matching string alone cannot prove execution."""
    require(b"TL_CRJ_SELECT" in binary, "worker lacks selector key")


def startup_binary(panel, arm, mode):
    """The selector experiment additionally hashes the running executable after each exec."""
    if "TL_CRJ_SELECT" in panel["settings"]["query"]:
        return panel["releases"][arm]["workers"][mode]["binary_sha256"]
    return None


def child_hash(pid, binary, expected, binary_sha256=None, *, scratch):
    """Check the actual Linux process on every start. Save no unrelated environment data."""
    root = Path("/proc") / str(pid)
    require((root / "exe").samefile(binary), "worker executable changed")
    if binary_sha256 is not None:
        require(digest((root / "exe").read_bytes()) == binary_sha256, "running executable digest changed")
    fields = (root / "environ").read_bytes().split(b"\0")
    # Worker.start always pins loopback and a private directory. In a
    # delegated group each restart has a new child spill directory.
    actual = [x for x in fields if x.startswith((b"TL_", b"TRIPLELIGHT_", b"RAYON_NUM_THREADS="))]
    wanted = [f"{k}={v}".encode("ascii") for k, v in expected.items()]
    wanted.extend((b"TRIPLELIGHT_HOST=127.0.0.1", b"TRIPLELIGHT_SCRATCH_DIR=" + os.fsencode(scratch),
                   b"RAYON_NUM_THREADS=4"))
    require(sorted(actual) == sorted(wanted), "worker received different controls")
    return checksum(expected)


def environment(settings):
    inputs = {k: v for k, v in os.environ.items() if not k.startswith(("TRIPLELIGHT_", "TL_"))}
    return dict(inputs, **settings)


def bind(standard, panel):
    """Same assignment, budgets, answer references and order. Only the worker selection changes."""
    require(panel.keys() == {"releases", "releases_sha256", "settings", "settings_sha256"}, "release declaration")
    for name in ("releases", "settings"):
        require(checksum(panel[name]) == panel[name + "_sha256"], name + " identity")
    releases(panel["releases"])
    query = options(panel["settings"])
    lexical = panel["releases"]["integrated"]["label"] == lex.LABEL
    require(lexical == (panel["settings"].get("contrast") == "lexical"), "different release policy")
    require(lexical or standard.get("suite") != lex.SUITE, "warm study needs lexical release")
    base = {}
    if panel["settings"].get("contrast") == "selection":
        require(panel["releases"]["base"]["label"] == "sys1", "selection contrast needs identical binaries")
        base = {k: v for k, v in query.items() if k != "TL_CRJ_SELECT"}
    per_arm = {"base": base, "integrated": query}
    return dict(standard, format=FORMAT, panel=panel,
                settings={a: per_arm[a] for a in dict.fromkeys(standard["schedule"])})


def deployment(args):
    before = (args.revision, args.binary, args.binary_sha256)
    files = (args.releases, args.releases_sha256, args.settings, args.settings_sha256)
    if not any(x is not None for x in files):
        require(all(before), "expected a pinned binary or two release files")
        return None
    require(not any(x is not None for x in before) and all(files), "mixed or incomplete deployment arguments")
    return Deployment(args)


class Deployment:
    """Resolve workers relative to a checksummed release map with one subdirectory per build."""

    def __init__(self, args):
        self.root = args.releases.resolve(strict=True).parent
        self.inputs = {"releases": args.releases, "settings": args.settings}
        self.panel = {name: parse(path.read_bytes()) for name, path in self.inputs.items()}
        self.panel.update(releases_sha256=args.releases_sha256, settings_sha256=args.settings_sha256)

    def binary(self, arm, mode):
        return self.root / self.panel["releases"][arm]["label"] / BINARY[mode]

    def verify(self):
        for name, path in self.inputs.items():
            require(path.read_bytes() == canonical(self.panel[name]), "changed " + name)
        for arm, record in self.panel["releases"].items():
            for mode, receipt in record["workers"].items():
                path = self.binary(arm, mode)
                require(path.is_file(), "missing worker")
                binary = path.read_bytes()
                require(digest(binary) == receipt["binary_sha256"], "changed worker")
                if arm == "integrated" and startup_binary(self.panel, arm, mode) is not None:
                    selector_key(binary)
