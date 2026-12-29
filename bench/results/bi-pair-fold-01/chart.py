"""Derive the complete tables and the first-six chart from verified sessions."""
from statistics import mean
import csv
from io import StringIO

ARMS = "SOJP"
SERIES = ("bsbm", "bi11")
LEVEL = dict(bsbm="1", bi11="11")
MEASURE = "first_q3_through6_ns"


def tabulate(rows):
    f = StringIO()
    writer = csv.writer(f, delimiter="\t", lineterminator="\n")
    for row in rows:
        writer.writerow("-" if v is None or v == "" else v for v in row)
    return f.getvalue().encode()


def calls(sessions):
    yield ("session", "ordinal", "turn", "step", "query", "status", "ns", "drop_ns", "http_status",
           "rows", "wire_sha256", "typed_sha256", "bag_sha256", "route", "pair", "iri_prefix")
    for sess in sessions:
        for r in sess["samples"]:
            trace = r["trace"] or {}
            pair = trace.get("pair") or [{}]
            yield (sess["job"]["name"], r["ordinal"], r["turn"], r["step"], r["key"], r["status"],
                   r["ns"], r.get("drop_ns"), r.get("http"), r["rows"], r["wire_sha256"], r["typed_sha256"],
                   r["bag_sha256"], trace.get("strategy") or " ".join(trace.get("strategies", [])),
                   pair[0].get("status"), trace.get("prefix"))


def workers(sessions):
    yield ("session", "scale", "api", "phase", "opening", "arm", "block", "position", "store",
           "start_ns", "exit_ns", "ready_ns", "engine_open_ns", "rss_bytes", "user_s", "system_s", "rc")
    for s in sessions:
        j, end = s["job"], s["end"]
        ready = end["ready_ns"] - end["start_ns"] if j["api"] == "http" else s["engine_open_ns"]
        yield (j["name"], LEVEL[j["suite"]], j["api"], j["phase"], j["opening"], j["arm"], j["block"],
               j["position"], j["store"], end["start_ns"], end["exit_ns"], ready, s["engine_open_ns"],
               end["rss_bytes"], end["user_seconds"], end["system_seconds"], end["rc"])


def comparisons(effects):
    yield ("panel", "measure", "control", "treatment", "block_a", "control_a", "treatment_a", "ratio_a",
           "block_b", "control_b", "treatment_b", "ratio_b", "geomean", "treatment_loss_blocks")
    for key, panel in sorted(effects.items()):
        for name, measures in sorted(panel["ratios"].items()):
            x, y = name.split("_over_")
            for field, v in sorted(measures.items()):
                row = [key, field, x, y]
                for (num, block), ratio in zip(panel["blocks"].items(), v["ratios"], strict=True):
                    row.extend([num, block[x][field], block[y][field], f"{ratio:.8f}"])
                yield [*row, f"{v['gm']:.8f}", ",".join(map(str, v["losses"])) or "-"]


def absolute(panel, arm, measure):
    return mean(block[arm][measure] for block in panel["blocks"].values())


def panels():
    for scale in SERIES:
        for api in ("ids", "http"):
            for opening in ("fresh", "reopen"):
                yield scale, api, opening, "-".join([scale, api, opening])


def results(effects):
    rows = ["# Paired Q3 results", "",
            "The first six Q3 calls include the initial fallback and construction where admitted. "
            "Each row averages two matched blocks for the elapsed columns. The ratios are geometric means "
            "of the two within-block ratios. Above one favors the denominator. Times are milliseconds.",
            "", "| Scale | API | Start | S | O | J | P | S/O | O/J | J/P | S/J | S/P |",
            "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for scale, api, opening, key in panels():
        data = effects[key]
        times = [f'{absolute(data, a, MEASURE)/1e6:,.2f}' for a in ARMS]
        ratios = [f'{data["ratios"][x+"_over_"+y][MEASURE]["gm"]:.3f}' for x, y in ("SO","OJ","JP","SJ","SP")]
        rows.append("| " + " | ".join([LEVEL[scale], api, opening, *times, *ratios]) + " |")
    rows += ["", "## First sweep, repeat and startup", "",
             "These are within-block ratios with the losing block numbers in parentheses. The warm statistic "
             "uses each process's median time for calls 3–6 in the first sweep. Repeat is the sum of the "
             "six Q3 calls after Q1 and Q4 in the same process. Ready plus six adds the respective startup "
             "clock. The complete [comparison table](effects.tsv) includes every other eligible contrast.",
             "", "| Scale | API | Start | Arms | First | Second | First two | First six | Warm | Repeat | Ready plus six |",
             "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for scale, api, opening, key in panels():
        for x, y in ("SO","OJ","JP","SP"):
            ratios = effects[key]["ratios"][x+"_over_"+y]
            row = [LEVEL[scale], api, opening, x+"/"+y]
            for stem in ("first_q3_1","first_q3_2","first_q3_through2","first_q3_through6",
                         "first_q3_median_3_6","repeat_q3_through6","first_q3_open_plus6"):
                v = ratios[stem + "_ns"]
                losses = ",".join(map(str, v["losses"]))
                row.append(f'{v["gm"]:.3f}' + (f" ({losses})" if losses else ""))
            rows.append("| " + " | ".join(row) + " |")
    rows += ["", "## Absolute process high-water marks", "",
             "Each cell gives both timed worker peaks in MiB, in block order. This includes startup, all queries, "
             "serialization and any wrong replies. Scale 11 has no valid whole-worker RSS ratios.",
             "", "| Scale | API | Start | Blocks | S | O | J | P |", "|---:|---|---|---|---:|---:|---:|---:|"]
    for scale, api, opening, key in panels():
        blocks = effects[key]["blocks"]
        peaks = [" / ".join(f'{b[a]["rss_bytes"]/2**20:,.2f}' for b in blocks.values()) for a in ARMS]
        rows.append("| " + " | ".join([LEVEL[scale], api, opening, ", ".join(map(str, blocks)), *peaks]) + " |")
    return ("\n".join(rows) + "\n").encode()


def figure(effects):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 980 578" role="img" aria-labelledby="title desc">',
           '<title id="title">Time for the first six repeated Q3 requests</title>',
           '<desc id="desc">Elapsed milliseconds by API and startup. Projection slows scale 1 and accelerates '
           'scale 11. Each scale has a separate zero-based axis.</desc>',
           '<rect width="980" height="578" fill="#ffffff"/>',
           '<g font-family="system-ui, sans-serif" fill="#172944">']
    colors = ("#52647e", "#8499ad", "#037d71", "#b55518")
    def label(x, y, s, size=14, weight=450):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}">{s}</text>')
    label(24, 32, "Repeated Q3   /   Time through six requests", 23, 700)
    label(24, 57, "Milliseconds, lower is better. Each bar averages two starts. The horizontal scale changes by row.", 15)
    for n, s in enumerate(["S   Stock", "O   Patch off", "J   Pair projection", "P   Pair + prefix option"]):
        x = (24, 185, 380, 625)[n]
        svg.append(f'<rect x="{x}" y="77" width="14" height="14" rx="2" fill="{colors[n]}"/>')
        label(x + 21, 89, s, 15, 600)
    for i, scale in enumerate(SERIES):
        y = 107 + i*215
        cap = (200, 9000)[i]
        svg.append(f'<rect x="15" y="{y}" width="950" height="204" rx="8" fill="#f3f6fa"/>')
        label(29, y+22, ("Scale 1    ·    9.2 million triples", "Scale 11    ·    101.3 million triples")[i], 16, 700)
        label(75, y+76, "Fresh", 14, 600)
        label(60, y+151, "Reopen", 14, 600)
        for col, api in enumerate(("ids", "http")):
            x = 145 + col * 415
            label(x, y+44, ("Embedded Rust IDs", "HTTP loopback")[col], 15, 600)
            label(x+195, y+44, f"0 to {cap:,} ms", 13)
            for r, opening in enumerate(("fresh", "reopen")):
                data = effects[f"{scale}-{api}-{opening}"]
                for a, arm in enumerate(ARMS):
                    v = absolute(data, arm, MEASURE)/1e6
                    w = 312 * v / cap
                    h = y + 52 + 75*r + 17*a
                    svg.append(f'<rect x="{x}" y="{h}" width="{w:.2f}" height="12" rx="1" fill="{colors[a]}"/>')
                    label(x-16, h+11, arm, 12)
                    label(f"{x+w+6:.2f}", h+11, f"{v:,.1f}", 12)
    label(24, 561, "Excludes startup and Q1/Q4. Scale-11 Q4 failed in every arm. These are separate query clocks.", 15)
    return ("\n".join([*svg, "</g>", "</svg>"]) + "\n").encode()


def outputs(sessions, effects):
    return {"calls.tsv": tabulate(calls(sessions)), "workers.tsv": tabulate(workers(sessions)),
            "effects.tsv": tabulate(comparisons(effects)), "RESULTS.md": results(effects),
            "scale.svg": figure(effects)}
