"""Stock Oxigraph CLI. No translation, embedded fallback or alternative HTTP front end."""
import re
import subprocess

from inputs import sha
from process import run, usage

VERSION = "oxigraph 0.5.14"


def toolchain(path):
    exe = path.resolve(strict=True)
    with exe.open("rb") as stream:
        if stream.read(2) == b"#!":
            raise ValueError("point --oxigraph directly at the native executable")
    version = subprocess.check_output([exe, "--version"], text=True, timeout=15).strip()
    if version != VERSION:
        raise ValueError(f"expected {VERSION}, got {version}")
    return exe, dict(version=version, binary_sha256=sha(exe), loader="load",
                     optimization="optimize", server="serve-read-only")


def load(exe, source, db, out, timeout):
    # Complete both writers before opening the read-only server. Keep failed
    # stages in the receipt and include compaction in the total build cost.
    stages = {}
    for action, args in [("load", ["--file", source]), ("optimize", [])]:
        cmd = [exe, action, "--location", db, *args]
        last = stages[action] = run(cmd, out / action, timeout, watch=db)
        if last["status"] != "ok":
            break
    result = dict(stages=stages, status=last["status"], rc=last["rc"], bytes=usage(db)[0],
                  ns=sum(r["ns"] for r in stages.values()), peak_rss=max(r["peak_rss"] for r in stages.values()))
    if result["status"] == "ok":
        current = db / "CURRENT"
        manifest = current.read_text(errors="replace").strip() if current.is_file() else ""
        if re.fullmatch(r"MANIFEST-[0-9]+", manifest) and (db / manifest).is_file():
            result["manifest"] = sha(db / manifest)
        else:
            result["status"] = "format_error"
    return result


def server(exe, db, port, timeout_s):
    return [exe, "serve-read-only", "--location", db, "--bind", f"127.0.0.1:{port}",
            "--timeout-s", str(timeout_s)], "/query"
