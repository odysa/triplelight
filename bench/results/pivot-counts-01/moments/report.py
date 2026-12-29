"""Deterministic arithmetic for RESULTS.md. Read by verify.py."""


def table(labels, rows):
    def line(items):
        return "| " + " | ".join(f"{x:,}" if type(x) is int else x for x in items) + " |"
    return "\n".join([line(labels),line(["---"]*len(labels)),*map(line,rows)])


def render(d, sizes, histogram):
    a, g, s = (d[k] for k in ("acquisition","graph","screen"))
    n, eligible, hits, whole = s["totals"]
    checks, threshold = s["checks"]
    pairs = s["pairs"]
    build, query = a["build"], a["query"]
    samples = a["snapshots"]
    v = d["exploration"]["subsets"]
    rows = d["layers"]
    full = v[-1]
    small, over, point, _ = rows[-1]["whole"]
    resolved = full[2]+full[3]
    decisions = [x[2]+x[3] for x in v]
    contrasts = [decisions[m|a|b]-decisions[m|b]-decisions[m|a]+decisions[m]
                 for m in range(len(v)) for j in range(6) for k in range(j)
                 for a,b in [(1<<j,1<<k)] if m & (a|b) == 0]
    sections = ["# Can a small pivot summary settle a row limit?",
        f"The six-flag summary settled **{resolved} of {pairs}** distinct pair decisions at "
        f"{s['cap']:,} rows. It settled **{small+over} of {whole}** whole queries. "
        f"The two populations use different units. {full[4]} pair intervals were points. "
        f"Among {checks} externally counted whole queries, {point} were points.",
        "## Post-build cost",
        f"The completed attempt examined {g['examined_predicates']:,} predicates and retained "
        f"{g['retained']:,} under a cap of {g['cap']:,}. It visited {g['pivots']:,} pivots. "
        f"The SPO and OSP streams each contributed {g['triples']:,} triples. "
        f"At most {g['peak_touched_features']} directional features were touched at one pivot.",
        f"The incremental file took **{g['file_bytes']:,} bytes** ({g['file_bytes']/g['triples']:.6f} bytes per triple). "
        f"The dense moment slots took **{g['matrix_bytes']:,} bytes** "
        f"({g['matrix_bytes']/g['triples']:.4f} bytes per triple). These describe separate storage costs.",
        table(["Stage","Supervisor s","Child user s","Child system s","Child RSS KiB","Input blocks","Output blocks"],
              [[name,f"{r['wall_ns']/1e9:.6f}",f"{r['user_us']/1e6:.6f}",f"{r['system_us']/1e6:.6f}",
                r["rss_kib"],*r["blocks"]] for name,r in (("Build",build),("Screen",query))])]
    trace = []
    for name,r,labels in (("Build",build,["Open","Census","Moments","Publish","Report and flush"]),
                          ("Screen",query,["Open","Load","All pairs, manifest recheck and flush"])):
        before = 0
        for end,label in zip(r["trace_ns"],labels,strict=True):
            trace.append([name,label,end-before])
            before = end
        trace.append([name,"Supervisor time outside trace",r["wall_ns"]-before])
    sections += [table(["Stage","Trace interval","Duration ns"],trace),
        "Each child trace starts before cache setup and opening. The supervisor includes process launch, "
        "teardown and polling. The final screen interval includes request parsing and output. "
        "Dividing it by the pair count would give a batch average with no latency distribution.",
        table(["Cgroup observation","Cumulative peak bytes","Cumulative max events","New max events","Cumulative CPU µs"],
              [[name,h["peak"],h["events"][2],h["events"][2]-samples[max(i-1,0)]["events"][2],h["cpu_us"]]
               for i,(name,h) in enumerate(zip(("Initial","After build","After screen","Final"),samples,strict=True))]),
        table(["Stage","Samples","At least 99%","At limit","Sampled peak bytes","Largest gap ms",
               "Sampled directory peak bytes","Receipt bytes"],
              [[name,r["samples"],r["near_max"],r["at_max"],r["current_max"],f"{r['max_gap_ns']/1e6:.3f}",
                r["sampled_directory_max"],r["receipt_bytes"]] for name,r in (("Build",build),("Screen",query))]),
        f"The cgroup reached **{samples[-1]['peak']/2**30:.0f} GiB** during the build. Its peak persisted into the "
        f"screen. Build and screen child RSS peaks were {build['rss_kib']/2**20:.3f} and "
        f"{query['rss_kib']/2**20:.3f} GiB. Subtracting RSS from the group peak cannot isolate file cache. "
        "The max counter records pressure at the hard limit. "
        "The differences span supervisor checkpoints, so they include other activity in the group. "
        "Swap peak, low, high, OOM, OOM-kill, group-kill and CPU-throttled time stayed zero. "
        "Sample counts are observations and provide no continuous duration at the limit.",
        "The directory sums logical sizes including logs. The build samples missed even the full published file. "
        "Receipts include subsequent evidence files. The temporary-space high-water mark is unknown.",
        "## WDBench scope",
        table(["Family","Requests","Contain pair","Occurrences","Whole"],
              [[name,*r] for name,r in zip(("Single BGP","Multiple BGP","OPTIONAL","Path","Conjunctive path","Total"),
                                            [*s["families"],s["totals"]],strict=True)]),
        f"{eligible} of {n:,} requests ({100*eligible/n:.1f}%) contain an eligible free pair. "
        f"{whole} ({100*whole/n:.1f}%) qualify in full. The {hits} occurrences split into "
        f"{s['directions'][0]} outgoing stars, {s['directions'][1]} chains and {s['directions'][2]} incoming stars. "
        f"The panel covers {s['predicates']} distinct predicates. {s['repeated_occurrences']} occurrences and "
        f"{s['repeated_pairs']} distinct pairs repeat the same directional arm. Both predicates were retained "
        f"for {rows[-1]['tracked']} pairs.",
        f"The private screen accepted {checks} exact count checks and {threshold} threshold-only checks. "
        f"Of {s['over']} known above the cap, {over} were certified. Of {whole-s['over']} within it, "
        f"{small} were certified. The other {whole-small-over} intervals straddled the cap. "
        "A compatible upper endpoint on a threshold-only case leaves its exact length unknown.",
        "## Mask prefixes",
        "Only the last row was built. Earlier rows fold the same directional moments. Cells count occupied roles "
        "and flag combinations. Entries count nonempty directional moments. Narrower counts pairs improved "
        "over the preceding row. Whole counts certified decisions. Reference width sums widths for the "
        "externally counted whole queries.",
        table(["Bits","Cells","Entries","Slot bytes","File bytes","Narrower","Within","Above","Open zero","Shifted",
               "Width sum","Whole","Reference width"],
              [[b,*x[:2],*sizes(g["retained"],b,x[1]),row["narrowed"],*x[2:4],*x[5:8],
                sum(row["whole"][:2]),row["whole"][3]]
               for b,row in enumerate(rows) for x in (v[(1<<b)-1],)]),
        f"All prefixes produced {full[4]} points. The fourth flag improved no pair. The last flag narrowed "
        f"{rows[-1]['narrowed']} pairs and settled {resolved-sum(v[31][2:4])} more pair decisions, "
        "with no additional whole decision. The total width fell "
        f"{100*(v[0][7]-full[7])/v[0][7]:.2f}% from role-only to six flags. A width sum weights the widest intervals heavily.",
        "## Exploratory flag selection",
        "Each row ranges over every subset of the six available flags at that budget. The prefix uses the original "
        "feature order. Decisions sum the within and above columns.",
        table(["Bits","Choices","Prefix decisions","Fewest","Most","Match all decisions","Minimum width sum"],
              [[b,len(q),sum(v[(1<<b)-1][2:4]),min(scores),max(scores),scores.count(resolved),min(x[7] for x in q)]
               for b in range(7) for q in ([x for m,x in enumerate(v) if m.bit_count()==b],)
               for scores in ([sum(x[2:4]) for x in q],)]),
        f"Exactly {sum(x[2:4]==full[2:4] for x in v)} subsets match all {resolved} decisions. "
        "All and only those retaining the final two outbound flags do so. Each refined interval lies inside "
        "its parent. A resolved category therefore persists, so equal decision counts here imply the same "
        "resolved pairs and sides. This also preserves the whole decisions.",
        f"Retaining only those flags projects to **{sizes(g['retained'],2,v[48][1])[0]:,} slot bytes** "
        f"(1/{g['matrix_bytes']//sizes(g['retained'],2,v[48][1])[0]} of the full allocation) and "
        f"{sizes(g['retained'],2,v[48][1])[1]:,} file bytes under the same record arithmetic. "
        f"{v[48][8]} intervals widen. Summed width across the panel increases by "
        f"{100*(v[48][7]-full[7])/full[7]:.3f}% over six flags. Dropping only the fourth flag preserves "
        "every interval. Both findings use this panel for selection and evaluation. A nonprefix build "
        "would need a way to communicate the flag set.",
        f"Certified decision count is monotone here, yet {sum(x>0 for x in contrasts)} of "
        f"{len(contrasts)} elementary comparisons violate diminishing returns. Adding the second flag to the "
        f"first changes the count from {decisions[1]} to {decisions[3]}. If the sixth flag is also present, "
        f"adding the second changes it from {decisions[33]} to {decisions[35]}. This rules out a general "
        "submodularity guarantee for this objective. It leaves the performance of greedy selection open.",
        "## Exploratory bound composition",
        "All alternatives use the same six-flag moments and keep the repeated-arm and absence rules. "
        "Narrower counts pairs strictly improved by the per-cell intersection relative to the named alternative."]
    methods = []
    for name,key in (("Packing","packed"),("Centered","centered"),("Intersect after summation","after_sum")):
        z = d["ablation"][key]
        methods.append([name,*histogram(z,pairs),z["narrowed"]])
    methods.append(["Intersect per cell",*full[2:8],0])
    sections += [table(["Method","Within","Above","Points","Open zero","Shifted","Width sum","Narrower"],methods),
        f"Intersecting per cell settles {resolved} decisions, compared with {sum(methods[-2][1:3])} after summation. "
        "The aggregate width and decision metrics rank the two individual bounds differently.",
        "## Synthetic control"]
    c = d["synthetic"]
    _, variants, requests, repeated, points = map(sum,zip(*c["by_mask"]))
    sections += [f"Across {c['graphs']} generated graphs, all {variants} sidecars matched the independent expected bytes. "
        f"All {requests:,} interval rows matched their model endpoints and contained the independent count. "
        f"{repeated} rows repeated an arm and {points:,} were points. The fold replay checked "
        f"{c['projection_checks']:,} projected rows over {c['projections']} depth/configuration combinations, "
        "including each original depth. These checks reuse the same fixtures.",
        f"The {c['events']} commands include {sum(c['successful'])} successes and {sum(c['refused'])} expected refusals. "
        "Refusals covered two publication attempts, two oversized configurations, four malformed requests, "
        "four damaged files and one snapshot substitution. No unexpected synthetic failure was recorded."]
    return "\n\n".join(sections)+"\n"
