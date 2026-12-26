#!/usr/bin/env python3
"""Trace the separate and composed empty proofs on the reference-limits panel."""

import paired_subset as subset
from paired_trace import STAR_LOOP


def main(argv=None):
    cli = subset.parser(__doc__, (*subset.DISJOINT_POLICIES, STAR_LOOP))
    cli.allow_abbrev = False
    cli.add_argument("--trace-plan", action="store_true", required=True)
    args = cli.parse_args(argv)
    if args.timing or args.crj_tape or args.case_list != "reference-limits":
        cli.error("only reference-limits diagnostics without timings or private tapes are supported")
    if not args.reference or args.blank_node_check != subset.run.ISOLATED_BNODES:
        cli.error("supply the isolated V3 --reference and --isolated-bnodes")
    args.collector_format = "wdbench-guards-v1"
    return subset.execute(cli, args)


if __name__ == "__main__":
    raise SystemExit(main())
