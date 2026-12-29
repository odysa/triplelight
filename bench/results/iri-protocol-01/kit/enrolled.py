"""Independent immutable references, outside the operator's locally bound inputs."""

import pins
import protocol as p

PIN = "19b8ba9187ec3ded823fd953690e54b18541795cec3461f9a64dde6ea4dad2dc"
FIELDS = ("jobs", "blocks", "panel", "policies", "env", "limits", "disk", "queries",
          "jena_capture", "session_s")


def fixed(name, digest):
    raw = (p.HERE / name).read_bytes()
    p.check(p.sha(raw) == digest, "changed reference " + name)
    return p.decode(raw)


REF = fixed("contract.json", PIN)
GRAPH = fixed("graph.json", REF["graph_sha256"])


def assignments(reg):
    expected = REF["panels"][reg["panel"]]
    digest = p.sha(p.wire({key: reg[key] for key in FIELDS}))
    p.check(digest == expected["contract"] and len(reg["jobs"]) == expected["workers"],
            "panel differs from registered post-repair assignments")


def release(role, hashes):
    spec = REF["sources"][role]
    files = {"source.json": p.sha(p.wire(spec)), "tree": p.sha((spec["tree"]+"\n").encode()),
             "workers.rc": p.sha(b"0\n"), "server.rc": p.sha(b"0\n")}
    for mode, binary in pins.PROGRAM.items():
        files["target/release/" + binary] = hashes[mode]
    return "".join(f"{digest}  {key}\n" for key, digest in sorted(files.items()))


def admit(reg):
    assignments(reg)
    snap = reg["snapshot"]
    p.check(snap.get("enrollment") == "bi11-full-image-v1"
            and snap["files"] == GRAPH["files"] and snap["manifest"] == REF["manifest"]
            and snap["sample_sha256"] == REF["sample_sha256"], "unbound or different content")
    p.check(set(snap["stamps"]) == set(GRAPH["files"])
            and all(len(s) == 5 and s[2] == GRAPH["files"][f]["bytes"]
                    for f, s in snap["stamps"].items()), "image roster")
    roles = {"candidate", "stock"} if reg["panel"] == "A" else {"candidate"}
    p.check(set(reg["builds"]) == roles and set(snap["releases"]) == set(REF["sources"]),
            "wrong enrollment")
    for role, info in reg["builds"].items():
        p.check(snap["releases"][role] == info["pin"]
                and info["entries"] == release(role, pins.expected_hashes(info)), "release drift")
