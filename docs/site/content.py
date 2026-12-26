"""Documentation pages and navigation for the pinned TripleLight source revision."""

from html import escape
from textwrap import dedent

REVISION = "edf1fb64fc968b89945c495f0030cd409ab05bf0"
SOURCE = f"https://github.com/odysa/triplelight/blob/{REVISION}/"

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


def source(path, label):
    return f'<a href="{SOURCE}{path}">{escape(label)} <span aria-hidden="true">↗</span></a>'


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
  {card("benchmarks.html", "Benchmarks", "Understand what the published measurements compare.")}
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
        "description": "Find the measured workloads, answer checks, and comparison boundaries.",
        "sections": [
            ("workloads", "Workloads", """<dl class="definition-list">
                <dt>BSBM Explore and BI</dt><dd>Product discovery and analytical queries over a synthetic e-commerce dataset.</dd>
                <dt>LUBM and WatDiv</dt><dd>Graph pattern workloads with separate aggregate query suites.</dd>
            </dl>"""),
            ("timing", "What the timers include", """<p>Embedded timings include full result consumption through the language API. HTTP timings include the request and complete response. Use the report for each cohort to check storage mode, cache and resource settings, query mix, and warmup schedule.</p>
                <p>The embedded Python DuckDB baseline uses SQL translations over a triples table. The benchmark-specific answer gates include checks against Apache Jena, with the documented comparison rules for each suite.</p>"""),
            ("embedded", "Embedded queries", f"""<p>Six of ten generated query labels matched on all five configurations. They cover five distinct texts. The Python JSON comparison uses 74 labels with 72 distinct texts. Open the figure for a larger view.</p>
                <a href="assets/comparison-embedded.svg"><img class="comparison" src="assets/comparison-embedded.svg" alt="Warm embedded latency. TripleLight Rust has the lowest median on the six shared query labels. The JSON rows use separate timings."></a>
                <p>{source("bench/results/embedded-controls-01/README.md", "Embedded results, answer differences and replay")}</p>"""),
            ("http", "HTTP servers", f"""<p>Eight of 63 cases qualified on all six configurations. They were SELECTs on six of seven graphs. The TripleLight candidate had the lowest median. Oxigraph and Virtuoso had lower p95 and p99.</p>
                <a href="assets/comparison-http.svg"><img class="comparison" src="assets/comparison-http.svg" alt="Latency and service throughput for two TripleLight versions, Oxigraph, Jena Fuseki, QLever and Virtuoso on 48 requests per configuration."></a>
                <p>{source("bench/results/system-peers-01/README.md", "HTTP results, exclusions and replay")}</p>"""),
            ("paired", "Larger graphs", f"""<p>On graphs of roughly ten million triples, each peer had its own interleaved TripleLight control. The chart shows the median and range of six geometric mean ratios per pair. The QLever comparison on BSBM failed the answer check.</p>
                <a href="assets/comparison-paired.svg"><img class="comparison" src="assets/comparison-paired.svg" alt="Paired Rust and HTTP runs on BSBM, LUBM and WatDiv. Eleven comparisons qualified and one has no timing."></a>
                <p>{source("docs/perf-vldb-wave50.md", "Six paired runs per workload and configuration")}</p>"""),
            ("coverage", "Coverage by interface", """<p>Chart marks a system in one of the plots above. Timed means another study reports workload times. Checked includes passes and failures. A dash means this inventory has no result for that interface.</p>
                <a href="assets/comparison-coverage.svg"><img class="comparison" src="assets/comparison-coverage.svg" alt="Coverage by interface. TripleLight and Oxigraph have timing charts in both modes. Jena, DuckDB and RDF4J also have results in both modes across separate studies."></a>
                <p><a href="https://github.com/odysa/triplelight/blob/main/docs/competitors.md#coverage-by-interface">Read the table, study limits and linked evidence</a></p>"""),
            ("earlier-embedded", "Earlier embedded studies", """<p>Compare engines within one group and column. The first seven groups show seconds per pass. The graph mapping, inference and validation studies show milliseconds. Jena reused indexes in SHACL validation and TripleLight rebuilt them.</p>
                <a href="assets/history-embedded.svg"><img class="comparison" src="assets/history-embedded.svg" alt="Python, Node.js and Java timings, LadybugDB graph mappings and Jena comparisons. TripleLight led on inferred query totals. Jena led on validation."></a>
                <p><a href="https://github.com/odysa/triplelight/blob/main/docs/competitors.md#earlier-embedded-sessions">See the embedded workloads, limits and failures</a></p>"""),
            ("earlier-http", "Earlier HTTP studies", """<p>Each workload and scale has its own comparison. Virtuoso won the BSBM Explore total at 100M and truncated two large LUBM answers. The analytical runs accepted rounding and some QLever results required datatype relaxation.</p>
                <a href="assets/history-http.svg"><img class="comparison" src="assets/history-http.svg" alt="Historical query suites on macOS and Linux, plus aggregate and business intelligence pass totals with separate answer criteria."></a>
                <p><a href="https://github.com/odysa/triplelight/blob/main/docs/competitors.md#earlier-http-sessions">See the HTTP workloads, checks and cache settings</a></p>"""),
            ("results", "Results and methodology", f"""<ul class="reference-list">
                <li>{source("bench/results/wd-linux-expanded-01/review/results.md", "WDBench on a billion triples")}</li>
                <li>{source("docs/benchmark-overview.md", "Published benchmark tables")}</li>
                <li>{source("docs/benchmarks.md", "Methodology and workload results")}</li>
                <li>{source("docs/embedded-store-inventory.md", "Evaluated engines and storage modes")}</li>
                <li>{source("bench/README.md", "Benchmark runner and reproduction instructions")}</li>
            </ul>"""),
        ],
    },
}
