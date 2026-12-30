"""Render the census tables with exact totals and rounded percentages."""
import csv
from pathlib import Path

source=Path(__file__).resolve().parent / "evidence" / "summary.tsv"
with source.open(encoding="ascii") as stream:
    rows=list(csv.DictReader(stream,delimiter="\t"))


def table(header):
    print("\n| "+" | ".join(header)+" |")
    print("| --- |"+" ---: |"*(len(header)-1))


def add(*values):
    def fmt(x):
        if isinstance(x,int):
            return f"{x:,}"
        if isinstance(x,float):
            return f"{x:.3f}"
        return x
    print("| "+" | ".join(map(fmt,values))+" |")


print("# Ordered weight coverage")
print("\n## Single inner predicates")
print("\nPercentages use separate denominators for all blocks, all slots, positive slots and answer mass. "
      "An entire block must pass every prefix check.")
table(["Outer → inner", "Target", "Blocks %", "Slots %", "Positive slots %", "Mass %"])
for p,q in [("106","106"),("106","279"),("279","106"),("279","279")]:
    for r in rows:
        if (r["outer"],r["profile"])==(p,q):
            add(f"{p} → {q}", int(r["target"]),
                *(float(r[k]) for k in ("pct_blocks","pct_slots","pct_positive"+q,"pct_mass"+q)))

joint=[r for r in rows if r["profile"]=="both"]
print("\n## Both inner degrees simultaneously")
print("\nThe two mass columns refer to the same certified blocks, evaluated against each workload separately.")
table(["Outer", "Target","Certified blocks / all","Certified slots","Slots %","P106 mass %","P279 mass %"])
for r in joint:
    add(r["outer"],int(r["target"]),f"{int(r['exact_blocks']):,} / {int(r['blocks']):,}",
        int(r["exact_slots"]),*(float(r[k]) for k in ("pct_slots","pct_mass106","pct_mass279")))

print("\n## Source of joint certification")
print("\nThe first three slot columns partition certified slots. The final column is a disjoint rejection class "
      "where row totals are fixed and the sorted sequence can change.")
table(["Outer","Target","Uniform slots","Mixed, unique slots","Mixed, mobile, exact slots","Displaced slots"])
for r in joint:
    add(r["outer"],*(int(r[k]) for k in ("target","uniform_slots","mixed_unique_slots",
                                          "extra_slots","displaced_slots")))

print("\n## Margins and exceptions")
print("\nByte totals combine both predicates. The last column adds the common numeric axes and headers "
      "to the lossless ID model. The model has no accelerated inverse index.")
table(["Target","Margins, B","Margins + exact IDs, B","Margins + joint weights, B","Image with IDs, B/triple"])
for target in (4,16,64,256,1024):
    keys=["margins_B","ids_B","weights_B"]
    prices=[sum(int(r[k]) for r in joint if int(r["target"])==target) for k in keys]
    add(target,*prices,(prices[1]+13_979_016)/11_659_405)
