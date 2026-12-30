"""Optional holder replay. No collector import, engine, network or untrusted paths."""
from base64 import b64decode
import json
import zlib

from receipt import LABEL, RES, WORK, check, read, sha

SEAL = "d1edc3007818b5ce42a0de15200df6e49007106ae3f9280763a3bc203d539fab"
CLOSURE = "b924be763a0abceb8ad98f310a386b7eb97af4216bc34cd68411f4e43ca63016"
PAGES = "52c1315bac2e1d923e3838b2a53eba557ae19ce1f1739b8633b0875d2de5ac00"
INVENTORY = "d6c806bbf8a7e37218270b827522335ae7946f16811a65bcb9fc1258a04496fd"
TRIPLES = 1_253_567_798
COUNT = b"SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o } LIMIT 1"


def wire(x):
    return (json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def unique(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), "duplicate key")
    return d


def load(blob):
    return json.loads(blob, object_pairs_hook=unique)


def un64(s):
    return b64decode(s, validate=True)


def verify_pages(root, roster):
    pages = load(read(root / "pages.json", PAGES))
    refs = []
    for c, page in zip(roster, pages, strict=True):
        q = read(root / "requests" / f"{c['case']:04d}.rq", c["request_sha256"], 4096)
        check(all(c[k] == page[k] for k in ("id", "limit", "total", "offset")), "oracle identity")
        check([p["page_first"] for p in page["pages"]] == [0, 1] and
              all(len(p["rows"]) == c["rows"] for p in page["pages"]), "oracle roles")
        rows = page["pages"][c["orientation"]]["rows"]
        check(sha(wire(rows)) == c["order_sha256"] and
              sha(wire(sorted(rows))) == c["bag_sha256"], "oracle order and bag")
        refs.append((q, page["pages"]))
    return refs


def check_body(body, c, pages):
    doc = load(body)
    fields = ["x1", "x2", "x3"]
    check(set(doc) == {"head", "results"} and doc["head"] == {"vars": fields}
          and set(doc["results"]) == {"bindings"}, "columns")
    rows = []
    for binding in doc["results"]["bindings"]:
        check(set(binding) == set(fields) and all(
            set(term) == {"type", "value"} and term["type"] == "uri" and type(term["value"]) is str
            for term in binding.values()), "URI bindings")
        rows.append([binding[f]["value"] for f in fields])
    exact = [i for i, p in enumerate(pages) if p["rows"] == rows]
    bags = [i for i, p in enumerate(pages) if sorted(p["rows"]) == sorted(rows)]
    check(c["orientation"] in exact and c["orientation"] in bags and len(rows) == c["rows"]
          and sha(wire(rows)) == c["order_sha256"] and sha(wire(sorted(rows))) == c["bag_sha256"],
          "result terms, multiplicity and order")
    check(sha(body) == c["body_sha256"], "response bytes")
    return exact, bags


def http_request(parts, port, data):
    header, query = map(un64, parts)
    lines = header.decode("ascii").split("\r\n")
    check(lines[0] == "POST /sparql HTTP/1.1" and lines[-2:] == ["", ""] and query == data, "HTTP request")
    headers = unique([line.split(": ", 1) for line in lines[1:-2]])
    check(headers == {"Host": f"127.0.0.1:{port}", "Accept-Encoding": "identity",
                      "Content-Length": str(len(data)), "Accept": "application/sparql-results+json",
                      "Content-Type": "application/sparql-query", "Connection": "close"}, "headers")


def launch(r, j, plan):
    api = j["api"]
    seg = j["arm"].startswith("inc_")
    p = plan["builds"]["candidate"][api]
    check(p["sha"] == r["exe"] == plan["deployment"]["binaries"][api], "executable")
    port = r["launch"]["port"]
    store = plan["stores"]["seg" if seg else "v5"]
    switches = {"RAYON_NUM_THREADS": "1", "TL_FACTOR_PAGE": j["arm"].removeprefix("inc_")}
    if seg:
        switches["TL_SEGMENT_STORE"] = "1"
    if j["arm"] == "weighted":
        switches["TL_V5_WEIGHTED"] = "1"
    if not j["block"]:
        switches["TRIPLELIGHT_TRACE_PLAN"] = "1"
    env = r["launch"]["env"]
    check(set(env) == set(switches) | {"LANG", "LC_ALL", "TZ", "PATH", "TMPDIR", "TRIPLELIGHT_HOST",
                                         "TRIPLELIGHT_SCRATCH_DIR"} and
          all(env[k] == v for k, v in switches.items()), "launch switches")
    ready = un64(r["ready"])
    if api == "http":
        http_request(r["initial"], port, COUNT)
        term = {"type": "literal", "value": str(TRIPLES), "datatype": "http://www.w3.org/2001/XMLSchema#integer"}
        check(r["count"]["status"] == "ok" and load(ready) ==
              {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": term}]}}, "HTTP count")
        args = ["serve", store, str(port), "--disk", "--no-stats", "--cache-mb=1024",
                "--query-memory-mb=1024", "--query-timeout=30"]
    else:
        check(not r["initial"] and port is None and ready == f"ready {TRIPLES}\n".encode(), "native count")
        args = (["owned-v1"] if api == "owned" else []) + [store, "1024", "30", "1024", "128", "65536"]
    check(r["launch"]["argv"] == [p["path"], *args] and r["starts"] == 1, "arguments")


def frame(call, query, r, j, c, size):
    result = call["result"]
    api = j["api"]
    ns = result[api + "_ns"]
    check(result["status"] == "ok" and result["start"] == 1 and not result.get("aborted")
          and call["sent"] == j["sent"] == c["request_sha256"], "exchange identity")
    if api == "http":
        http_request(call["request"], r["launch"]["port"], query)
        check(not un64(call["header"]) and result.get("http_status", 200) == 200, "HTTP success")
    else:
        check([un64(x) for x in call["request"]] == [query + b"\n"] and
              result["id_rows" if api == "ids" else "owned_rows"] == c["rows"] and
              un64(call["header"]) == f"ok {ns} {c['rows']} {size}\n".encode(), "native frame")
    return ns, result["wall_ns"]


def work(log, detail, w):
    lines = [line for line in log.decode("ascii").splitlines()
             if line.startswith("plan_trace strategy=factor-page ")]
    check(len(lines) == 1, "diagnostic strategy")
    info = unique([token.split("=", 1) for token in lines[0].split(" | ")[0].split()[1:]])
    t = {k: int(v) if v.isdigit() else v for k, v in info.items()}
    check(t.pop("strategy") == "factor-page" and t.pop("fused") == "slice-project-bgp" and
          t.pop("cardinality") == "page", "page strategy")
    t["active"] = True
    check(t == w["trace"] and all(detail["trace"][k] == v for k, v in t.items())
          and detail["route"] == w["route"] and t["patterns"] == 2 and t["in"] == 1 and
          t["out"] == detail["rows"] and t["page_mode"] == w["arm"].removeprefix("inc_"), "trace binding")
    if t["page_mode"] == "weighted":
        check(t["page_weighted"] == "used", "weighted fallback")
    return {k: t.get("page_" + k, 0) for k in WORK}


def clocks(r, w, j, plan):
    u, h = w["resources"], r["hooks"]["before"]
    check(r["scratch_empty"] and not r["exceptions"] and not r.get("monitor_error")
          and r["exit"] == (-15 if j["api"] == "http" else 0) and r["samples"] > 0, "worker status")
    check(r["begin"] <= r["start"] < r["ready_ns"] <= r["end"] <= r["done"]
          and 0 < h["dt"] == w["prep_ns"] <= r["start"] - r["begin"], "preparation")
    check(h["slot"] == j["slot"] and h["cache"] == j["cache"] and h["cap"] == [12 << 30] * 2
          and h["free"] >= 4 << 30 and h["pagesize"] == 4096, "host guards")
    expected = {store + "/" + name: 0 for store in ("v5", "seg") for name in plan["inventory"][store]["bytes"]}
    check(h["passes"] == w["resident_pages"] == ([expected] if j["block"] else []), "cache snapshot")
    durations = dict(startup_ns=r["ready_ns"] - r["start"], worker_ns=r["end"] - r["start"],
                     elapsed_ns=r["done"] - r["begin"], call_span_ns=r["calls"][-1]["end"] - r["calls"][0]["begin"])
    check(all(v == (durations[k] if k in durations else r[k]) for k, v in u.items()), "usage")
    if not j["block"]:
        return {}
    return dict(passes=len(h["passes"]), files=len(expected), resident=sum(h["passes"][0].values()),
                prep_ns=h["dt"], **{k: u[k] for k in RES})


def worker(folder, entry, w, j, c, ref, plan):
    query, pages = ref
    r = load(read(folder / "worker.json", entry["receipt"], 131072))
    review = load(read(folder / "review.json", entry["review"], 65536))
    log = read(folder / "stderr", r["log_sha"], 16384)
    check(r["slot"] == j["slot"] == review["slot"] and review["job"] == j and
          all(w[k] == j[k] for k in ("slot", "block", "api", "arm", "phase", "cache", "case")),
          "worker enrollment")
    check(review["ok"] and w["ok"] and not any((review["errors"], w["blocked"], w["errors"]))
          and all(review[k] == v for k, v in w["resources"].items()), "worker review")
    launch(r, j, plan)
    row = dict(slot=w["slot"], block=w["block"], api=w["api"], arm=LABEL[w["arm"]], case=w["case"],
               matches=0, rows=c["rows"], **clocks(r, w, j, plan))
    check(set(r["zlib_bodies"]) == {c["body_sha256"]}, "response pool")
    dec = zlib.decompressobj()
    body = dec.decompress(un64(r["zlib_bodies"][c["body_sha256"]]), 65537)
    check(dec.eof and len(body) <= 65536 and not dec.unused_data and not dec.unconsumed_tail, "body extent")
    exact, bags = check_body(body, c, pages)
    prev, logpos = r["ready_ns"], r["ready_end"]
    for i, (call, d, obs) in enumerate(zip(r["calls"], review["details"], w["calls"], strict=True)):
        api, wall = frame(call, query, r, j, c, len(body))
        elapsed, gap = call["end"] - call["begin"], call["begin"] - prev
        check(0 < api <= wall <= min(elapsed, 34_000_000_000) and gap >= 0 and call["end"] <= r["end"],
              "call boundaries")
        for detail in (d, obs):
            check(detail["index"] == i and detail["valid"] and detail["status"] == "ok" and
                  detail["rows"] == c["rows"] and detail["api_ns"] == api and detail["wall_ns"] == wall and
                  detail["exchange_ns"] == elapsed and detail["gap_ns"] == gap, "call review")
        check(d["order"] == c["order_sha256"] and d["bag"] == c["bag_sha256"] and
              d["roles"] == exact and d["bag_roles"] == bags and d["bytes"] == len(body) and
              d["body"] == call["body_sha"] == c["body_sha256"] and d["reference_match"] and
              obs["reference"] and obs["body_matches_previous"] and not d["warmup"], "comparison")
        row["matches"] += 1
        if j["block"]:
            check(d["same_order"] and d["same_body"] and d["same_bag"] and logpos == call["stderr_end"]
                  and not w["trace"] and w["route"] is None, "untraced repeat")
            row[f"api{i+1}_ns"], row[f"wall{i+1}_ns"], row[f"step{i+1}_ns"] = api, wall, elapsed + gap
        else:
            row.update(route=w["route"], **work(log[logpos:call["stderr_end"]], d, w))
        prev, logpos = call["end"], call["stderr_end"]
    check(logpos == len(log) and row["matches"] == j["calls"], "exchange coverage")
    return row


def extract(root, roster):
    review = root / "review"
    data = root / "round"
    seal = read(review / "SHA256SUMS", SEAL).decode("ascii")
    pins = {name: digest for digest, name in (line.split() for line in seal.splitlines())}
    a = load(read(review / "anchors.json", pins["anchors.json"]))
    saved = load(read(review / "summary.json", pins["summary.json"]))
    obs = read(review / "workers.jsonl", pins["workers.jsonl"]).splitlines()
    check(saved["complete"] and saved["trusted"] and saved["weighted_work_matches"] and
          saved["design"] == "latin" and not saved["switch_off"] and a["closure"] == CLOSURE, "review")
    final = load(read(data / "final.json", CLOSURE))
    plan = load(read(data / "plan.json", a["plan"]))
    batch = load(read(data / "batch.json", a["batch"]))
    deployment = load(read(root / "deployment.json", a["deployment"]))
    ledger = read(data / "ledger.jsonl", a["ledger"]).splitlines(keepends=True)
    check(not final["drift"] and plan["boot"] == final["boot"] and a["plan"] == final["plan"] and
          a["ledger"] == final["ledger"] and final["slots"] == final["successful"] == len(ledger) == 780,
          "closure")
    check(plan["kit"] == a["kit"] and plan["deployment"] == deployment and plan["pages"] == PAGES and
          sha(wire(plan["inventory"])) == INVENTORY and plan["batch"] == a["batch"] and
          sha(wire(plan["limits"])) == "8d50a7bb5ecb15ec026704178671e68317ffbc4d21209fac4d5d6c9a10ff3d17",
          "plan references")
    refs = verify_pages(data, roster)
    prior = a["plan"]
    diagnostics, rows = {}, []
    stream = zip(ledger, obs, batch["slots"], plan["jobs"], strict=True)
    for i, (line, observed, slot, job) in enumerate(stream):
        entry = load(line)
        check(entry["slot"] == i == job["slot"] and entry["ok"] and entry["previous"] == prior, "ledger")
        prior = sha(line)
        key = job["api"], job["arm"], job["case"]
        c = roster[job["case"]]
        check(all(job[k] == v for k, v in slot.items()) and not job["warmup"] and
              job["diagnostic"] == diagnostics.setdefault(key, i) and
              job["cache"] == ("cold" if job["block"] else "natural") and
              all(c[k] == v for k, v in batch["cases"][job["case"]].items()), "plan slot")
        rows.append(worker(data / "workers" / f"{i:06d}", entry, load(observed), job, c, refs[c["case"]], plan))
    return rows[:156], rows[156:], saved
