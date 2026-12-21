"""Freeze one suite, boot and primary source protocol before either campaign."""

import argparse
import json
from pathlib import Path
import re
from uuid import UUID

import order_policy as plan
from resources import identity
from scale_policy import require


def registration(suite, driver, boot, primary):
    require(re.fullmatch("[0-9a-f]{40}", driver), "full driver revision required")
    require(str(UUID(boot)) == boot, "canonical Linux boot ID required")
    require(json.loads(primary.read_bytes())["boot"] == boot, "changed primary boot")
    return dict(
        driver=driver,
        boot=boot,
        design=plan.design(),
        tools=plan.tools(suite),
        primary=identity(primary),
        page=4096,
        platform="Linux x86_64",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("driver")
    parser.add_argument("boot")
    parser.add_argument("primary", type=Path, help="parent scale protocol.json")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    record = registration(args.suite, args.driver, args.boot, args.primary)
    with args.output.open("x") as out:
        json.dump(record, out, indent=2, sort_keys=True)
        print(file=out)


if __name__ == "__main__":
    main()
