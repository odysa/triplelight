#!/usr/bin/env python3
"""Derive both bound-selection WD policies from one frozen, selector-free policy."""
import argparse
from pathlib import Path

from audit_pack import parse, require
from owned_releases import canonical, checksum, options


def derive(source, expected):
    settings = parse(source)
    query = options(settings)
    require(canonical(settings) == source and checksum(settings) == expected, "source policy identity")
    require("TL_CRJ_SELECT" not in query, "selector already present")
    full = dict(settings, query=dict(query, TL_CRJ_SELECT="bound"))
    return {"bound": full, "selection": dict(full, contrast="selection")}


def write(source, expected, folder):
    policies = derive(source.read_bytes(), expected)
    folder.mkdir(mode=0o700)
    for name, content in policies.items():
        path = folder / (name + ".json")
        path.write_bytes(canonical(content))
        print(checksum(content), path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.source, args.sha256, args.output)
