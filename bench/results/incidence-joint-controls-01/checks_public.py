"""All examples here are invented. The checks open no benchmark or campaign files."""
from census import FILES, REVISION, summarize
from fixtures import controls
import exchanges
import population
from records import FAILURE, canonical, digest, require


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise ValueError("accepted altered metadata")


def invented():
    index = 0
    for suite, (count, _) in FILES.items():
        for line in range(1, count+1):
            index += 1
            body = b"?s <urn:j:p> ?o"
            if index <= 64:
                pass
            elif index <= 66:
                body += b" . ?s <urn:j:p> ?u"
            elif index == 67:
                body += b" . ?s <urn:j:p> ?u . ?v <urn:j:p> ?o . ?u <urn:j:q> ?w"
            elif index <= 930:
                body = b"?s <urn:j:p> <urn:j:o>"
            else:
                body += b" OPTIONAL { ?o <urn:j:q> ?z }"
            yield suite, suite+"/"+str(line), body


def sample_census():
    report, files = summarize(invented())
    report.update(revision=REVISION, files=FILES, artifacts={n: digest(b) for n, b in files.items()})
    files["summary.json"] = canonical(report)
    return files


def sample_api():
    responses, positions = {}, []
    for mode in ("ids", "http"):
        responses[mode] = {}
        for i, (key, scope, text, expected) in enumerate(controls(), 1):
            body = exchanges.body(str(expected), "r2sn" if mode == "ids" else "h0cn")
            responses[mode][key+".srj"] = body
            positions.append(dict(mode=mode, position=str(i), key=key, scope=scope,
                                  query=digest(text.encode()), expected=str(expected), value=str(expected),
                                  status="ok", rows="1", http_code="200", grade="match",
                                  reason="-", attempted="1", sent="1", bytes=str(len(body)),
                                  body_sha256=digest(body), receipt=digest((mode+key).encode()),
                                  strategies="greedy=1,unknown-example=2", bgp_out_sum="7", invalid_lines="0"))
    return exchanges.project(positions, responses)


def run():
    try:
        dict(manifest="example", files=5, **{"files": {}})
    except TypeError as error:
        require("TypeError: "+str(error) == FAILURE, "failure normalization")
    else:
        raise ValueError("expected duplicate keyword failure")
    cases = sample_census()
    census = population.census_tables(cases)
    require(len(census["frontier.tsv"].splitlines()) == 68, "eligibility ledger")
    changed = dict(cases)
    changed["cases.tsv"] = cases["cases.tsv"].replace(b"\tcount_edge\t", b"\tcount_star\t", 1)
    reject(lambda: population.census_tables(changed))
    series = sample_api()
    tables = exchanges.checks(series)
    require(len(tables["agreement.tsv"].splitlines()) == 160 and b"unknown-example" not in series
            and b"other=2" in series, "mechanism projection")
    reject(lambda: exchanges.checks(series.replace(b"\tmatch\t", b"\tmismatch\t", 1)))
    reject(lambda: exchanges.checks(series.replace(b"\tr2sn\t", b"\th0cn\t", 1)))
    print("Synthetic checks passed on all scope buckets and both API ledgers.")
