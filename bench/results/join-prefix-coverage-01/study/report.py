"""Check all class partitions and emit exact additive counts. No graph is needed."""
from collections import defaultdict
import argparse
import csv
from pathlib import Path
import sys

COLUMNS = ("outer target profile kind blocks rows slots labels bands mobile_bands mobile_rows "
           "mobile_slots bridges positive106 positive279 both mass106 mass279 positive_blocks106 "
           "positive_blocks279 both_blocks either_blocks marginal_bits id_bits weight_bits "
           "over_blocks single_blocks max_slots").split()
KINDS = ["uniform_unique","uniform_mobile","mixed_unique","mixed_mobile_exact",
         "mixed_mobile_displaced","mixed_mobile_different","all"]
ORDERS = ["106", "279", "both"]
TARGETS = [4, 16, 64, 256, 1024]
MARGINS = {"106": (8_531_447, 6_468_378, 3_798_059_560_441, 368_869_491),
           "279": (3_127_958, 2_528_793, 368_869_491, 1_682_487_280_540)}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    data = defaultdict(dict)
    with path.open(encoding="ascii") as source:
        parser = csv.DictReader(source, delimiter="\t")
        need(parser.fieldnames == COLUMNS, "census header")
        for row in parser:
            key = (row["outer"], int(row["target"]), row["profile"])
            name = row["kind"]
            need(None not in row and name not in data[key] and name in KINDS, "duplicate or invalid class")
            item = {k:int(row[k]) for k in COLUMNS[4:]}
            need(min(item.values())>=0, "negative counts")
            b, r, n = (item[k] for k in ("blocks","rows","slots"))
            need(b <= r <= n and b <= item["labels"] <= n, "block shape")
            need(item["mobile_rows"] <= r and item["mobile_slots"] <= n, "mobile count")
            need(item["weight_bits"] <= item["id_bits"], "exception size")
            need(item["mass106"] >= item["positive106"] and item["mass279"] >= item["positive279"], "mass")
            if name != "all" and b:
                need((KINDS.index(name)<4) == (item["weight_bits"]==0), "classification")
                need((name.endswith("unique")) == (item["id_bits"]==0), "uniqueness")
            data[key][name] = item
    need(len(data) == 30, "wrong sweep")
    return data


def summarize(path):
    data = read(path)
    records = []
    for outer in ORDERS[:2]:
        for t in TARGETS:
            all_rows = []
            for mode in ORDERS:
                d = data[outer,t,mode]
                need(list(d) == KINDS, "incomplete census")
                totals = d["all"]
                for name in COLUMNS[4:]:
                    values = [d[k][name] for k in KINDS[:-1]]
                    need(totals[name] == (max(values) if name == "max_slots" else sum(values)), "class accounting")
                expected = MARGINS[outer]
                need(tuple(totals[k] for k in ("slots","rows","mass106","mass279")) == expected, "source mismatch")
                if all_rows:
                    need(all(totals[k] == all_rows[0][k] for k in totals if k!="weight_bits"), "inconsistent margins")
                all_rows.append(totals)
                def exact(field):
                    return sum(d[name][field] for name in KINDS[:4])
                def part(field):
                    return round(100*exact(field)/totals[field], 6)
                prefix = dict(outer=outer,target=t,profile=mode,blocks=totals["blocks"],slots=totals["slots"],
                              exact_blocks=exact("blocks"),exact_slots=exact("slots"),
                              pct_blocks=part("blocks"),pct_slots=part("slots"))
                for dim in ("106","279"):
                    for field in ("positive_blocks","positive","mass"):
                        key=field+dim
                        prefix[key]=totals[key]
                        prefix["exact_"+key]=exact(key)
                        prefix["pct_"+key]=part(key)
                uniform, mobile, unique, forced, displaced = (d[k] for k in KINDS[:5])
                prefix.update(uniform_slots=uniform["slots"]+mobile["slots"],
                              unique_slots=unique["slots"]+uniform["slots"],
                              mixed_unique_slots=unique["slots"],
                              extra_blocks=forced["blocks"],extra_slots=forced["slots"],
                              extra_mass106=forced["mass106"],extra_mass279=forced["mass279"],
                              displaced_blocks=displaced["blocks"],displaced_slots=displaced["slots"],
                              displaced_mass106=displaced["mass106"],displaced_mass279=displaced["mass279"])
                # Each model is a separate stream. Bit packing crosses block
                # boundaries. No lossless stream is presumed by the weight mode.
                directory=12*((totals["blocks"]-1)//32)
                def wire(tail=0):
                    return 64+directory+(totals["marginal_bits"]+tail+7)//8
                prefix.update(margin_bits=totals["marginal_bits"],directory_bytes=directory,
                              id_bits=totals["id_bits"],weight_bits=totals["weight_bits"],
                              margins_B=wire(),ids_B=wire(totals["id_bits"]),weights_B=wire(totals["weight_bits"]))
                records.append(prefix)
            a,b,both=records[-3:]
            for name in ("blocks","slots","positive106","positive279","mass106","mass279"):
                key="exact_"+name
                need(max(0,a[key]+b[key]-a[name])<=both[key]<=min(a[key],b[key]), "intersection bounds")
    return records


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("census", type=Path)
    rows=summarize(ap.parse_args().census)
    writer=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),delimiter="\t",lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
