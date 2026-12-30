"""Generate all-direction tables from the checked report."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def output(records):
    records.sort(key=lambda r:(r["outer"],r["inner"],r["target"]))
    print("# Per-direction results")
    print()
    print("Rows refer to physical outer PSO slots and inner POS degree weights. "
          "Percentages use answer mass, counting each inner ordinal separately. "
          "A difference in coverage is in percentage points. Exact integer counts "
          "are in [the census](evidence/census.tsv) and [checked report](evidence/report.json).")
    print()
    print("## Address coverage")
    print()
    print("Whole requires every cut in the block to be certain. Two cuts accepts a slot "
          "if the cuts immediately before and after it are certain. Address adds the "
          "guaranteed portion of a slot whose ending cut is uncertain. "
          "Key also requires a fixed outer object. Joint requires a common certain "
          "starting cut for both objectives, with an address in the named objective.")
    print()
    print("| Outer → inner | Target | Whole % | Two cuts % | Address % | Gain pp | Key % | Joint % | Additional ranks |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in records:
        c=row["coverage"]
        print(f'| {row["outer"]} → {row["inner"]} | {row["target"]} | {c["baseline"]:.6f} | '
              f'{c["before_entry"]:.6f} | {c["address"]:.6f} | {c["gain_pp"]:.6f} | '
              f'{c["key"]:.6f} | {c["joint_address"]:.6f} | {c["gain"]:,} |')
    print()
    print("## Where the additional ranks occur")
    print()
    print("Each row counts only blocks failing the whole-block test. First, later subject "
          "starts and noninitial subject slots partition the gain. Entry counts ranks "
          "before each first uncertain cut, overlapping the other columns. "
          "Block min applies the minimum weight of any block label at the first slot. "
          "The first-slot test uses the exact feasible support instead.")
    print()
    print("| Outer → inner | Target | Block min | First | Later starts | Noninitial | First share % | Entry | Entry at first |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in records:
        c=row["coverage"]
        print(f'| {row["outer"]} → {row["inner"]} | {row["target"]} | {c["first_min"]:,} | '
              f'{c["first"]:,} | {c["head"]:,} | {c["inside"]:,} | {c["first_share"]:.3f} | '
              f'{c["entry"]:,} | {c["first_entry"]:,} |')
    print()
    print("## Optional storage of minima and replay")
    print()
    print("The estimated bytes cover only the additional minima, assuming indices of "
          "unresolved blocks or ambiguity runs already exist. Dense and sparse options "
          "are costed separately per direction. The first-only and all-entry schemes "
          "are alternatives. Extra request hits are outside whole-certified blocks. "
          "Two out-of-range checks per cell are excluded from the request denominator.")
    print()
    print("| Outer → inner | Target | First-only B | Entry B | Whole hits | Extra hits | Address hits | Fixed key hits | Requests |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in records:
        q=row["requests"]
        size=sum(q.values())-q["end"]
        base=sum(v for k,v in q.items() if k.startswith("whole-"))
        fixed=sum(v for k,v in q.items() if k.endswith("-key"))
        total=size-q.get("ambiguous",0)
        print(f'| {row["outer"]} → {row["inner"]} | {row["target"]} | {row["price_first"]["best"]:,} | '
              f'{row["price_entries"]["best"]:,} | {base} | {total-base} | {total} | {fixed} | {size} |')


if __name__=="__main__":
    output(json.loads((ROOT/"evidence"/"report.json").read_text(encoding="ascii")))
