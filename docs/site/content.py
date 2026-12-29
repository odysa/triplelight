"""Documentation pages and navigation for the pinned TripleLight source revision."""

from html import escape
from textwrap import dedent

REVISION = "14a9c5d43ea55853ea120a7c9111e54dafabeedf"
EXPLORE_REVISION = "b034a321791328c1872c5d1307038f3c7e1ab5b2"

GROUPS = [
    ("Get started", ["", "quickstart", "clients"]),
    ("Build with TripleLight", ["sparql", "server", "storage"]),
    ("Reference", ["benchmarks"]),
]


def code(language, sample):
    sample = escape(dedent(sample).strip())
    return f'''<div class="code-block">
  <div class="code-header"><span>{escape(language)}</span><button type="button" class="copy-button" hidden>Copy</button></div>
  <pre tabindex="0"><code>{sample}</code></pre>
</div>'''


def source(path, label, revision=REVISION):
    url = f"https://github.com/odysa/triplelight/blob/{revision}/{path}"
    return f'<a href="{url}">{escape(label)} <span aria-hidden="true">↗</span></a>'


def card(href, title, description):
    return f'''<a class="guide-card" href="{href}"><strong>{escape(title)} <span aria-hidden="true">↗</span></strong>
    <span>{escape(description)}</span></a>'''


QUERY = "ASK { <urn:alice> <urn:knows> <urn:bob> }"

DOCS = {
    "": {
        "nav": "Overview",
        "title": "TripleLight Documentation",
        "description": "Get started with TripleLight, an embedded RDF database for analytical SPARQL.",
        "intro": f'''<div class="hero">
  <p class="eyebrow">0.1 DEVELOPMENT</p>
  <h1>Analytical<br>SPARQL</h1>
  <p class="lede">TripleLight is an embedded RDF database for analytical SPARQL. Run queries in your application or expose a local graph over HTTP.</p>
  <div class="hero-actions"><a class="primary" href="quickstart.html">Start with a query <span aria-hidden="true">→</span></a>
  <a href="clients.html">Explore client APIs <span aria-hidden="true">↗</span></a></div>
</div>
<div class="example">
  <div class="example-caption"><span>YOUR FIRST QUERY</span><span>SPARQL</span></div>
  <pre><code><span class="code-keyword">ASK</span> {{ <span class="code-term">&lt;urn:alice&gt;</span> <span class="code-term">&lt;urn:knows&gt;</span> <span class="code-term">&lt;urn:bob&gt;</span> }}</code></pre>
  <p><span aria-hidden="true">↳</span> Result <code>true</code></p>
</div>
<section class="home-guides"><h2>Explore the docs</h2><div class="guide-grid">
  {card("quickstart.html", "Quickstart", "Build the CLI, load one triple, and run your first query.")}
  {card("clients.html", "Client APIs", "Embed a graph in Rust, Python, Node.js, and other applications.")}
  {card("sparql.html", "SPARQL guide", "Write graph patterns, grouped counts, and updates.")}
  {card("server.html", "HTTP server", "Serve SPARQL queries and configure authenticated updates.")}
  {card("storage.html", "Storage", "Open snapshots, manage durable stores, and build indexes.")}
  {card("benchmarks.html", "Benchmarks", "Compare embedded and HTTP results. Explore WDBench and grouped counts.")}
</div></section>''',
    },
    "quickstart": {
        "nav": "Quickstart",
        "title": "Run your first query",
        "description": "Build TripleLight from source and query one N-Triples statement.",
        "sections": [
            ("install", "Build from source", """<p>Use Linux or macOS with Git and Rust installed. The repository pins Rust 1.100.0. TripleLight is in early development, and its APIs and store formats may change.</p>""" + code("Shell", f"""
                git clone https://github.com/odysa/triplelight.git
                cd triplelight
                git checkout {REVISION}
            """)),
            ("query", "Create and query a graph", "<p>Create a file with one N-Triples statement. The terms are IRIs that identify two resources and their relationship.</p>" + code("Shell", f"""
                printf '%s\\n' '<urn:alice> <urn:knows> <urn:bob> .' > example.nt
                cargo run --release -- query example.nt '{QUERY}'
            """) + '<p>The response is <code>{"head":{},"boolean":true}</code>.</p>'),
            ("shell", "Open the interactive shell", "<p>Use a new or empty directory for a durable store. A top-level semicolon ends a SPARQL statement in the shell.</p>" + code("Shell", """
                ./target/release/triplelight my-store
            """) + code("TripleLight shell", """
                .import example.nt
                SELECT ?person WHERE { ?person <urn:knows> <urn:bob> };
                .quit
            """) + '<p>Continue with the <a href="sparql.html">SPARQL guide</a> or <a href="clients.html">client APIs</a>.</p>'),
        ],
    },
    "clients": {
        "nav": "Client APIs",
        "title": "Client APIs",
        "description": "Open an in-process graph and run SPARQL from your application.",
        "sections": [
            ("python", "Python", "<p>Build the embedded binding from the repository root in a virtual environment with Python 3.9 or later.</p>" + code("Shell", """
                python3 -m venv .venv
                source .venv/bin/activate
                python -m pip install 'maturin>=1.8,<2'
                (cd bindings/python && maturin develop --release)
            """) + code("Python", """
                from triplelight import Database

                db = Database.in_memory()
                db.update("INSERT DATA { <urn:alice> <urn:knows> <urn:bob> }")
                for row in db.query("SELECT ?person WHERE { ?person <urn:knows> <urn:bob> }"):
                    print(row["person"])
            """) + '<p>Use <code>Database("example.db")</code> for a durable store and <code>db.read()</code> for a consistent read snapshot.</p>'),
            ("rust", "Rust", "<p>Pin the Git dependency in <code>Cargo.toml</code>.</p>" + code("TOML", f"""
                [dependencies]
                triplelight = {{ git = "https://github.com/odysa/triplelight.git", rev = "{REVISION}" }}
            """) + code("Rust", f"""
                use triplelight::embedded::Database;
                use triplelight::exec::QueryResult;

                fn main() -> Result<(), Box<dyn std::error::Error>> {{
                    let db = Database::in_memory();
                    db.update("INSERT DATA {{ <urn:alice> <urn:knows> <urn:bob> }}")?;
                    let result = db.read().query("{QUERY}")?;
                    assert!(matches!(result, QueryResult::Boolean(true)));
                    Ok(())
                }}
            """) + f'<p>{source("docs/embedded/README.md", "Embedded Rust API and async feature")}</p>'),
            ("node", "Node.js", "<p>Use Node.js 18 or later. From the repository root, run <code>(cd bindings/node &amp;&amp; npm run build)</code>, then run the following example from the repository root.</p>" + code("JavaScript", """
                const { Database } = require("./bindings/node");

                async function main() {
                  const db = await Database.open("./example.db");
                  try {
                    await db.update("INSERT DATA { <urn:alice> <urn:knows> <urn:bob> }");
                    const result = await db.query("SELECT ?person WHERE { ?person <urn:knows> <urn:bob> }");
                    for (const row of result.bindings) console.log(row.person.value);
                  } finally {
                    db.close();
                  }
                }

                main().catch(console.error);
            """) + f'<p>{source("bindings/node/README.md", "Install and use the Node.js binding")}</p>'),
            ("other", "Other bindings", "<ul class='reference-list'>" + "".join(
                f"<li>{source(f'bindings/{path}/README.md', label)}</li>"
                for path, label in [("c", "C ABI"), ("go", "Go"), ("java", "Java"), ("wasm", "WebAssembly")]
            ) + "</ul>"),
        ],
    },
    "sparql": {
        "nav": "SPARQL guide",
        "title": "Query with SPARQL",
        "description": "Write graph patterns, count matches, and work with named graphs.",
        "sections": [
            ("patterns", "Match a graph pattern", """<p>Variables begin with <code>?</code>. This pattern searches the default graph. With the <a href="quickstart.html#query">quickstart data</a>, it binds <code>?person</code> to <code>&lt;urn:alice&gt;</code>.</p>""" + code("SPARQL", """
                SELECT ?person WHERE {
                  ?person <urn:knows> <urn:bob> .
                }
            """)),
            ("aggregate", "Group and count matches", "<p>Group solutions by person and count the people each one knows. The secondary sort makes ties deterministic for this example.</p>" + code("SPARQL", """
                SELECT ?person (COUNT(DISTINCT ?friend) AS ?friends) WHERE {
                  ?person <urn:knows> ?friend .
                }
                GROUP BY ?person
                ORDER BY DESC(?friends) ?person
            """)),
            ("graphs", "Update and query a named graph", """<p>Run these requests in order on the same <a href="clients.html">embedded database</a> or in one <a href="quickstart.html#shell">shell session</a>. In the shell, end each request with a semicolon.</p>
                <p>Use <code>GRAPH</code> to insert a statement into <code>&lt;urn:people&gt;</code>.</p>""" + code("SPARQL Update", """
                INSERT DATA {
                  GRAPH <urn:people> { <urn:carol> <urn:knows> <urn:bob> . }
                }
            """) + "<p>Query that graph explicitly. If you use read snapshots, take a new one after the update.</p>" + code("SPARQL", """
                SELECT ?person WHERE {
                  GRAPH <urn:people> { ?person <urn:knows> <urn:bob> . }
                }
            """) + """<p>With the quickstart data, this query returns <code>&lt;urn:carol&gt;</code>. The original default graph query still returns <code>&lt;urn:alice&gt;</code>.</p>
                <p>The <a href="server.html#scope">HTTP query endpoint</a> reads only the default graph, even when updates are enabled.</p>"""),
            ("support", "Supported features and limits", f"""<p>TripleLight supports SELECT, ASK, CONSTRUCT, DESCRIBE, property paths, joins, OPTIONAL, UNION, FILTER, GROUP BY and common updates. Federated <code>SERVICE</code> is unsupported.</p>
                <p>SPARQL <code>LOAD</code> requires a source resolver supplied through Rust’s <code>Database::update_with_loader</code>. The optional <code>rdf-12</code> build feature tracks specific RDF and SPARQL 1.2 drafts.</p>
                <p>{source("docs/embedded/README.md", "Loading data in Rust")} · {source("ci/w3c_floor.json", "Required SPARQL 1.1 query tests")}</p>"""),
        ],
    },
    "server": {
        "nav": "HTTP server",
        "title": "Serve a SPARQL endpoint",
        "description": "Query the default graph over HTTP and configure updates for a durable store.",
        "sections": [
            ("serve", "Serve an RDF file", '<p>Run from the repository root with <code>example.nt</code> from the <a href="quickstart.html#query">quickstart</a>. This endpoint is read-only and listens on loopback by default.</p>' + code("Shell", """
                cargo build --release --features server
                ./target/release/triplelight serve example.nt 7878
            """) + "<p>In a second terminal, post a form-encoded SPARQL query.</p>" + code("Shell", f"""
                curl -sS http://127.0.0.1:7878/sparql --data-urlencode 'query={QUERY}'
            """)),
            ("scope", "Query the default graph", """<p>Both <code>serve</code> and <code>serve-store</code> use the default graph for <code>/sparql</code> and <code>/explain</code>. Queries using <code>GRAPH</code>, <code>FROM</code> or <code>FROM NAMED</code> return HTTP 501. Enabling <code>/update</code> leaves this query scope unchanged.</p>
                <p>Use the <a href="sparql.html#graphs">named graph example</a> with the shell or an embedded API.</p>"""),
            ("update", "Enable updates on a durable store", """<p>Stop the file server before reusing port 7878. Set <code>TRIPLELIGHT_UPDATE_TOKEN</code> to a nonempty secret in the server environment. Updates are disabled by default.</p>
                <p>The following command imports <code>example.nt</code> on first creation. Keep <code>--disk</code> when reopening a disk store created by the shell or embedded API.</p>""" + code("Shell", """
                ./target/release/triplelight serve-store ./store 7878 --disk --init example.nt
            """) + "<p>Clients send the token as a bearer credential to <code>/update</code>. Use a TLS-terminating proxy when traffic crosses an untrusted network.</p>"),
            ("shared", "Share a store between read-only servers", """<p>By default, <code>serve-store</code> takes an exclusive directory lock even when updates are disabled. Stop the writer, then open the existing disk store with <code>--read-only</code>. Omit <code>--init</code> in this mode.</p>""" + code("Shell", """
                ./target/release/triplelight serve-store ./store 7878 --disk --read-only
            """) + "<p>In this mode, <code>/update</code> returns HTTP 403 even with a valid token. Additional read-only servers can open the same store on different ports. Close all of them before reopening the store for writing.</p>"),
            ("formats", "Result formats and diagnostics", f"""<p>SELECT defaults to SPARQL Results JSON. Request <code>text/csv</code> or <code>text/tab-separated-values</code> explicitly to negotiate tabular output. ASK and graph queries use their own response formats.</p>
                <p><code>POST /explain</code> executes a query and returns observed join steps. Use it for diagnostics because the trace adds timing overhead.</p>
                <p>{source("docs/explain.md#http", "HTTP EXPLAIN reference")} · {source("README.md#optional-sparql-http-server", "Server configuration")}</p>"""),
        ],
    },
    "storage": {
        "nav": "Storage",
        "title": "Store and load RDF data",
        "description": "Choose between an in-memory graph, a durable store, and a prebuilt disk snapshot.",
        "sections": [
            ("modes", "Choose a storage mode", """<dl class="definition-list">
                <dt>In-memory graph</dt><dd>Use for ephemeral work. The data disappears when the last handle is released.</dd>
                <dt>Durable store</dt><dd>Updates commit to a write-ahead log. Readers keep a consistent snapshot across updates and compaction. A writable store takes an exclusive lock. Several <a href="server.html#shared">read-only servers</a> can share an existing directory while the writer is closed.</dd>
                <dt>Disk snapshot</dt><dd>Build an immutable base for read-only queries and verification. A snapshot is distinct from a writable store directory with a WAL.</dd>
            </dl>"""),
            ("snapshot", "Build and verify a disk snapshot", "<p>From the repository root after building the CLI, choose a destination that does not exist. Use <code>--build-external</code> for a scratch-backed N-Triples build.</p>" + code("Shell", """
                ./target/release/triplelight build-disk example.nt ./snapshot --build-external
                ./target/release/triplelight verify ./snapshot
                ./target/release/triplelight query ./snapshot 'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }' --disk
            """) + "<p>The <code>--build-memory-mb</code> flag tunes build buffers. Process memory and scratch disk use include additional costs.</p>"),
            ("formats", "Import formats and persistence", f"""<p>The embedded load API accepts N-Triples, Turtle, N-Quads and TriG. N-Quads and TriG can load <a href="sparql.html#graphs">named graphs</a> with IRI graph names. The embedded load API parses the input before committing it atomically.</p>
                <p>{source("docs/persistence.md", "Disk formats, snapshots and recovery")} · {source("docs/embedded/README.md#bulk-disk-build", "Bulk loading options")}</p>"""),
        ],
    },
    "benchmarks": {
        "nav": "Benchmarks",
        "title": "Read the benchmarks",
        "description": "Compare embedded and HTTP results across engines and examine the effects of individual query policies.",
        "sections": [
            ("workloads", "Workloads", """<dl class="definition-list">
                <dt>BSBM Explore and BI</dt><dd>Product discovery and analytical queries over a synthetic e-commerce dataset.</dd>
                <dt>LUBM and WatDiv</dt><dd>Graph pattern workloads with separate aggregate query suites.</dd>
                <dt><a href="#directions">WDBench</a></dt><dd>Seven TripleLight policies on 2,658 queries over 1.25 billion mapped triples.</dd>
                <dt><a href="#grouped">SP²Bench variants</a></dt><dd>Eight grouped projections derived from Q4, including a separate HTTP comparison with Oxigraph.</dd>
            </dl>"""),
            ("timing", "What the timers include", """<p>Rust ID timers can stop before decoding. Owned Rust results include conversion to RDF terms. The Python studies measure iterator consumption or complete JSON. HTTP timings for successful calls include the request and complete response. Use the report for each cohort to check storage mode, cache and resource settings, query mix, and warmup schedule.</p>
                <p>DuckDB uses SQL translations over triples or a query-specific schema. The benchmark-specific answer gates include checks against Apache Jena, with the documented comparison rules for each suite.</p>"""),
            ("coverage", "Coverage by interface", f"""<p>Oxigraph was the only peer in the paired Rust runs with owned results. The embedded column also includes language bindings and SQL translations. Chart marks the <a href="#embedded">embedded controls</a>, <a href="#http">HTTP controls</a> or <a href="#paired">six-block study</a>. A dash means this inventory has no result for that interface.</p>
                <a href="assets/comparison-coverage.svg"><img class="comparison" src="assets/comparison-coverage.svg" alt="Coverage by interface. TripleLight and Oxigraph have timing charts in both modes. Jena, DuckDB and RDF4J also have results in both modes across separate studies."></a>
                <details><summary>Systems by study</summary>
                <ul>
                    <li>The charts compare TripleLight with Oxigraph in Rust and over HTTP, PyOxigraph and DuckDB SQL in embedded workloads, and Apache Jena Fuseki, QLever and Virtuoso over HTTP.</li>
                    <li><a href="#earlier-embedded">Earlier embedded timings</a> include Apache Jena, Eclipse RDF4J, Oxigraph JS, quadstore + Comunica, HDT + Jena and LadybugDB. <a href="#earlier-http">Earlier HTTP timings</a> include wrappers for DuckDB SQL and RDF4J.</li>
                    <li>Embedded checks include successes and failures for Blazegraph, Ontop on DuckDB, RDF Fusion, sparq-rdf, Grafeo, goRDFlib, dotNetRDF, Oxiland, Redland with Rasqal and Raptor, Oxrdflib, DuckDB RDF and a SQLite adapter.</li>
                    <li>Tests of RDFLib and storage adapters include BerkeleyDB, LevelDB, SQLAlchemy with SQLite, COTTAS, HDT and archival Kyoto Cabinet.</li>
                    <li>Oxilite passed 24/24 tiny checks on both macOS and Linux. Its LUBM import stopped at 12 GiB. Mulgara stopped at startup. License screening excluded GraphDB and RDFox.</li>
                </ul></details>
                <p>{source("docs/competitors.md#coverage-by-interface", "Coverage, study limits and linked evidence")}</p>"""),
            ("embedded", "Embedded queries", f"""<p>The embedded study targeted the opt-in TripleLight V10 build alongside Python and SQL controls. Across configurations, 752 of 792 calls matched, 32 differed, four raised errors and four were blocked. Six of ten generated labels matched on all five configurations, covering five distinct texts. The Python JSON comparison uses 74 labels with 72 distinct texts. PyOxigraph had the lower first-call median and TripleLight the lower repeat median. Each trial schedules one repeat per label. File pages can already be cached on the first call.</p>
                <a href="assets/comparison-embedded.svg"><img class="comparison" src="assets/comparison-embedded.svg" alt="TripleLight Rust had the lowest first and repeat medians on the six shared query labels. On Python JSON, PyOxigraph led on the first median and TripleLight on the repeat median."></a>
                <p>{source("bench/results/embedded-controls-01/README.md", "Embedded results, answer differences and replay")}</p>"""),
            ("http", "HTTP servers", f"""<p>Eight of 63 cases qualified on all six configurations. They were SELECTs on six of seven graphs. The historical TripleLight candidate had the lowest median. Oxigraph and Virtuoso had lower p95 and p99. Each shared case had a warmup and three timed requests per start. Service QPS divides 48 timed requests per configuration by their total service time in seconds. One client issued the requests. QLever cache clearing falls outside this clock.</p>
                <a href="assets/comparison-http.svg"><img class="comparison" src="assets/comparison-http.svg" alt="Latency and service throughput after warmup for two TripleLight versions, Oxigraph, Jena Fuseki, QLever and Virtuoso on 48 requests per configuration."></a>
                <p>{source("bench/results/system-peers-01/README.md", "HTTP results, exclusions and replay")}</p>"""),
            ("explore", "BSBM Explore with Oxigraph", f"""<p>Twenty captured SELECTs ran in two process pairs with opposite engine orders. Each interface matched all 480 Explore calls. Each query needed 24 matches. Cache settings differed. Earlier checks and requests can warm the cache before the first call for each query.</p>
                <p>In both interfaces TripleLight had the lower median of calls three through six in all 40 comparisons. Oxigraph was faster on most first calls and had lower Rust worker peaks and lower sampled HTTP server maxima.</p>
                <p><strong>Embedded Rust.</strong> The clock ends after materializing owned rows. The peak covers the whole worker, including opening the store, exporting and dropping results.</p>
                <a href="assets/explore-owned.svg"><img class="comparison" src="assets/explore-owned.svg" alt="Oxigraph took less time on 24 of 40 first calls and 18 six-call totals in Rust. TripleLight had the lower warm median in both process orders for every query."></a>
                <p><strong>Loopback HTTP.</strong> Timing includes receiving and closing the JSON response. Server memory samples after three-call groups can miss peaks.</p>
                <a href="assets/explore-http.svg"><img class="comparison" src="assets/explore-http.svg" alt="Over HTTP Oxigraph took less time on 27 of 40 first calls and 15 six-call totals. TripleLight had the lower warm median for all 40 comparisons."></a>
                <p>A separate HTTP panel matched 60 of 72 calls. All 12 Oxigraph Q3 responses differed in numeric spelling, so Q3 has no paired timing.</p>
                <p>{source("bench/results/bsbm-peer-01/README.md", f"Explore measurements and replay at {EXPLORE_REVISION[:8]}", EXPLORE_REVISION)} · {source("bench/results/bsbm-peer-01/horizons.md", "Cumulative times by engine order", EXPLORE_REVISION)}</p>"""),
            ("paired", "Earlier paired runs", f"""<p>On graphs of roughly ten million triples, each peer had its own interleaved TripleLight control. Each point shows the median of six block geometric means of peer time divided by TripleLight time. The line spans the six means. Eleven comparisons qualified across the three graphs, giving 1,176 timed request pairs. QLever differed on 13 of 20 BSBM labels, failing 156 of 240 checks across both passes. The chart omits that ratio.</p>
                <a href="assets/comparison-paired.svg"><img class="comparison" src="assets/comparison-paired.svg" alt="Paired Rust and HTTP runs on BSBM, LUBM and WatDiv. Eleven comparisons qualified and one has no timing."></a>
                <p>{source("docs/perf-vldb-wave50.md", "Six paired runs per workload and configuration")} · {source("docs/perf-vldb-wave50.md#three-incomplete-attempts", "QLever exclusions by check and label")}</p>"""),
            ("earlier-embedded", "Earlier embedded studies", f"""<p>Compare engines within one group and column. The first seven groups show seconds per pass. The graph mapping, inference and validation studies show milliseconds. Jena reused indexes in SHACL validation and TripleLight rebuilt them.</p>
                <a href="assets/history-embedded.svg"><img class="comparison" src="assets/history-embedded.svg" alt="Python, Node.js and Java timings, LadybugDB graph mappings and Jena comparisons. TripleLight led on inferred query totals. Jena led on validation."></a>
                <p>{source("docs/competitors.md#earlier-embedded-sessions", "Embedded workloads, limits and failures")}</p>"""),
            ("earlier-http", "Earlier HTTP studies", f"""<p>Each workload and scale has its own comparison. Virtuoso won the BSBM Explore total at 100M and truncated two large LUBM answers. The analytical runs accepted rounding and some QLever results required datatype relaxation.</p>
                <a href="assets/history-http.svg"><img class="comparison" src="assets/history-http.svg" alt="Historical query suites on macOS and Linux, plus aggregate and business intelligence pass totals with separate answer criteria."></a>
                <p>{source("docs/competitors.md#earlier-http-sessions", "HTTP workloads, checks and cache settings")}</p>"""),
            ("directions", "WDBench policies", f"""<p>Seven TripleLight settings ran once per interface. Each pass returned the same 1,236 primary matches. Another 16 answers passed separate checks. The 1,406 other assignments hit limits or fell outside the blank-node protocol.</p>
                <a href="assets/wd-directions.svg"><img class="comparison" src="assets/wd-directions.svg" alt="All six alternatives saved time on the same four path queries. On the remaining 1,232 primary matches each saved time in Rust and took longer over HTTP."></a>
                <p>Negative values mean less time than the baseline on that interface. An earlier study identified the four path queries. A single pass without a dispatch trace cannot establish which operator ran. The separate Oxigraph import failed its graph check before any WDBench query could run.</p>
                <p>{source("bench/results/wd-directions-01/README.md", "Direction study and replay")} · {source("bench/results/wd-directions-01/metrics.md", "Latency, regressions and throughput")} · {source("bench/results/wd-directions-01/tables.md", "All 37,212 attempts")} · {source("bench/results/wd-linux-oxigraph-01/README.md", "Oxigraph graph check")}</p>"""),
            ("grouped", "Grouped counts", f"""<p>Eight grouped variants of SP²Bench Q4 yielded 4,192 successful calls across Rust IDs, owned Rust terms and HTTP. The chart compares two settings in the same binary. Both read one side once. Mirror ranks it once and replay ranks it twice.</p>
                <a href="assets/ordered-counts.svg"><img class="comparison" src="assets/ordered-counts.svg" alt="Replay divided by mirror. All 12 ratios of summed request times favor mirror. Mirror lost nine individual calls out of 480."></a>
                <p>These runs predate the current spill and empty-prefix checks. The separate HTTP study of four variants with Oxigraph used different stores and cache settings. All 256 responses matched typed summaries.</p>
                <p>{source("bench/vldb/sp2/ordered/README.md", "Group counts and replay")} · {source("bench/vldb/sp2/ordered/README.md#http-peer-study", "HTTP comparison")}</p>"""),
            ("results", "Results and methodology", f"""<ul class="reference-list">
                <li>{source("docs/competitors.md#checks-without-workload-timings", "Untimed checks, failed qualifications and exclusions")}</li>
                <li>{source("bench/results/wd-linux-expanded-01/review/results.md", "WDBench with six settings changed together")}</li>
                <li>{source("bench/results/role-first-01/links/README.md", "Local and inverse position caching")} · {source("bench/results/role-first-01/pages/README.md", "Gap pages and sensitivity to a single graph")}</li>
                <li>{source("docs/benchmark-overview.md", "Published benchmark tables")}</li>
                <li>{source("docs/benchmarks.md", "Methodology and workload results")}</li>
                <li>{source("docs/embedded-store-inventory.md", "Evaluated engines and storage modes")}</li>
                <li>{source("bench/README.md", "Benchmark runner and reproduction instructions")}</li>
            </ul>"""),
        ],
    },
}
