#!/usr/bin/env python3
"""Opt-in two-triple loopback check, outside the timed comparison."""

import argparse
import json
import os
from pathlib import Path
import tempfile
from urllib.request import ProxyHandler, build_opener

import clients
import http_virtuoso as v
from engines.measure import NoRedirect


def smoke(path, out):
    tools, identity = v.toolchain(path, 4, "smoke")
    print(json.dumps(identity), flush=True)
    source = out / "smoke.nt"
    source.write_text("<urn:s> <urn:p> <urn:a> .\n<urn:s> <urn:p> <urn:b> .\n")
    db = out / "db"
    result = v.supervised_load(tools, source, db, out, 240, 2)
    print(json.dumps(result), flush=True)
    if result["status"] != "ok":
        raise RuntimeError((out / "build.err").read_text() or "load failed")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with v.serve(tools, db, 180) as (url, _):
        query = "SELECT ?o WHERE { <urn:s> <urn:p> ?o } ORDER BY ?o"
        req = clients.sparql_request(url, query, identity["profile"]["accept"])
        with opener.open(req, timeout=10) as response:
            rows = json.load(response)["results"]["bindings"]
        if rows != [{"o": {"type": "uri", "value": "urn:" + k}} for k in ("a", "b")]:
            raise RuntimeError("unexpected response")
    print("Verified both IRIs and stopped the private server.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("binary", type=Path)
    args = cli.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="virtuoso-smoke-") as root:
        smoke(args.binary, Path(root))
