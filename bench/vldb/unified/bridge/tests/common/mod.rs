//! The only answer source in these tests is an SPO vector populated by
//! export. All non-SPO accesses deliberately pay for sorting a fresh buffer.
use bridge::Bridge;
use production::contract::{Index, Order, Size, Triple, Work};
use serde_json::Value;
use std::{
    fs, io,
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
};
use triplelight::{
    exec::{self, Options, QueryResult, results},
    storage::{self, DiskSnapshot, Snapshot},
};

pub const BAG: &str = "SELECT ?s ?t WHERE { ?s <urn:a> <urn:A> . ?s <urn:b> <urn:B> . ?s <urn:c> <urn:C> . ?s <urn:left> ?l . ?s <urn:edge>+ ?t . ?t <urn:d> <urn:D> . ?t <urn:right> ?r }";
pub const COUNT: &str = "SELECT (COUNT(*) AS ?count) WHERE { ?s <urn:a> <urn:A> . ?s <urn:b> <urn:B> . ?s <urn:c> <urn:C> . ?s <urn:left> ?l . ?s <urn:edge>+ ?t . ?t <urn:d> <urn:D> . ?t <urn:right> ?r }";
pub const BOUND: &str = "SELECT ?s ?t WHERE { VALUES (?s ?t) { (<urn:start> <urn:middle>) (<urn:start> <urn:middle>) (<urn:start> <urn:last>) (<urn:middle> <urn:start>) (<urn:last> <urn:last>) (<urn:start> <urn:start>) } ?s <urn:edge>+ ?t }";
pub const LONG: &str = "SELECT ?s WHERE { ?s <urn:filler> <urn:target> }";

pub const QUERIES: &[&str] = &[
    BAG,
    COUNT,
    "SELECT DISTINCT ?s ?t WHERE { ?t ^<urn:edge>+ ?s }",
    "SELECT ?t (COUNT(?v) AS ?weight) WHERE { <urn:start> <urn:edge>+ ?t . OPTIONAL { ?t <urn:right> ?v } } GROUP BY ?t",
    "SELECT ?x ?v WHERE { ?x <urn:l> ?v . FILTER(?v > 0) }",
    "SELECT ?x ?v WHERE { ?x <urn:l> ?v . FILTER(LANGMATCHES(LANG(?v), 'fr')) }",
    "SELECT ?s ?o WHERE { { ?s <urn:left> ?o } UNION { ?s <urn:left> ?o } }",
    "SELECT ?s ?v WHERE { VALUES ?s { <urn:start> <urn:start> <urn:last> } OPTIONAL { ?s <urn:left> ?v } }",
    "SELECT ?x WHERE { ?x <urn:edge>* ?x . ?x <urn:d> <urn:D> }",
    "SELECT ?p WHERE { <urn:start> ?p <urn:middle> }",
    "SELECT ?s WHERE { ?s <urn:l> ?o } ORDER BY ?s LIMIT 2",
    "SELECT (COUNT(*) AS ?n) WHERE { ?x <urn:filler> <urn:target> }",
    "SELECT (COUNT(*) AS ?n) WHERE { ?x <urn:missing> <urn:nothing> }",
    "ASK WHERE { <urn:last> <urn:edge>+ <urn:last> }",
    "ASK WHERE { <urn:start> <urn:edge>+ <urn:start> }",
    "SELECT ?s ?t WHERE { ?s <urn:a> <urn:A> . ?s <urn:edge>+ ?t . ?t <urn:d> <urn:D> }",
    BOUND,
];

const GRAPH: &str = r#"<urn:start> <urn:a> <urn:A> .
<urn:start> <urn:b> <urn:B> .
<urn:start> <urn:c> <urn:C> .
<urn:start> <urn:left> <urn:l1> .
<urn:start> <urn:left> <urn:l2> .
<urn:start> <urn:left> <urn:l2> .
<urn:start> <urn:edge> <urn:middle> .
<urn:start> <urn:other> <urn:middle> .
<urn:start> <urn:edge> <urn:last> .
<urn:middle> <urn:edge> <urn:last> .
<urn:last> <urn:edge> <urn:middle> .
<urn:middle> <urn:d> <urn:D> .
<urn:last> <urn:d> <urn:D> .
<urn:middle> <urn:right> <urn:r1> .
<urn:middle> <urn:right> <urn:r2> .
<urn:last> <urn:right> <urn:r3> .
<urn:x> <urn:l> "02"^^<http://www.w3.org/2001/XMLSchema#integer> .
<urn:x-> <urn:l> "5"^^<http://www.w3.org/2001/XMLSchema#integer> .
_:z <urn:l> "bonjour"@fr .
"#;

pub struct Flat {
    rows: Vec<Triple>,
    cancel: Option<Arc<AtomicBool>>,
}
impl Index for Flat {
    const NAME: &'static str = "unindexed-test-relation";
    const METERED: bool = true;
    fn build(sorted: &[Triple]) -> Self {
        let mut rows = sorted.to_vec();
        rows.dedup();
        Self { rows, cancel: None }
    }
    fn size(&self) -> Size {
        Size {
            payload: self.rows.len() as u64 * 24,
            ..Size::default()
        }
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        for id in self.rows.as_flattened() {
            out.write_all(&id.to_le_bytes())?;
        }
        Ok(())
    }
    fn open(image: &[u8]) -> io::Result<Self> {
        let (records, tail) = image.as_chunks::<24>();
        if !tail.is_empty() {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let rows: Vec<Triple> = records
            .iter()
            .map(|r| {
                std::array::from_fn(|i| {
                    let p = 8 * i;
                    u64::from_le_bytes(r[p..p + 8].try_into().unwrap())
                })
            })
            .collect();
        Ok(Self { rows, cancel: None })
    }
    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if let Some(stop) = &self.cancel {
            stop.store(true, Ordering::Relaxed);
        }
        let mut keep: Vec<_> = self
            .rows
            .iter()
            .copied()
            .filter(|row| {
                let key = order.map(|i| row[i]);
                key.starts_with(prefix)
                    && key
                        .get(prefix.len())
                        .is_none_or(|&v| v >= lo && hi.is_none_or(|h| v < h))
            })
            .collect();
        work.read_bytes += 24 * self.rows.len() as u64;
        work.decoded += self.rows.len() as u64;
        work.buffered += keep.len() as u64;
        if order != [0, 1, 2] {
            keep.sort_unstable_by_key(|r| order.map(|i| r[i]));
            work.sorted += keep.len() as u64;
        }
        for row in keep {
            if !emit(row) {
                return;
            }
        }
    }
}

pub fn bag(mut result: Value) -> Value {
    if let Some(rows) = result
        .get_mut("results")
        .and_then(|v| v.get_mut("bindings"))
        .and_then(Value::as_array_mut)
    {
        rows.sort_by_key(Value::to_string);
    }
    result
}

pub fn answer(snap: &impl Snapshot, text: &str, raw: bool) -> Value {
    let opts = Options {
        raw_ids: raw,
        ..Options::default()
    };
    let result = exec::query_with(snap, text, &opts).unwrap();
    let body = match result {
        QueryResult::Ids(ids) => results::serialize_ids(&ids, snap).unwrap(),
        _ => results::serialize(&result).1,
    };
    bag(serde_json::from_str(&body).unwrap())
}

pub struct Fixture {
    pub base: PathBuf,
    pub terms: PathBuf,
    pub receipt: Value,
    pub expected: Vec<Value>,
    pub raw: Vec<u8>,
    root: PathBuf,
}

impl Fixture {
    pub fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let root = std::env::temp_dir().join(format!(
            "tl-level4-test-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&root).unwrap();
        let source = root.join("graph.nt");
        let mut graph = GRAPH.to_owned();
        for i in 0..8201 {
            graph.push_str(&format!("<urn:item:{i}> <urn:filler> <urn:target> .\n"));
        }
        fs::write(&source, graph).unwrap();
        let base = root.join("base");
        let terms = root.join("terms");
        storage::external_build::force_external_build();
        storage::external_build::set_build_budget_mb(64).unwrap();
        storage::build_disk_snapshot_with_workers(&base, Some(&source), 1).unwrap();
        let native = DiskSnapshot::open(&base).unwrap();
        native.verify().unwrap();
        let expected = QUERIES.iter().map(|q| answer(&native, q, false)).collect();
        drop(native);
        let mut raw = Vec::new();
        let shared = std::env::var("TL_SHARED_POS").as_deref() == Ok("share");
        let receipt = production::dump(if shared { b'C' } else { b'A' }, &base, &mut raw).unwrap();
        if shared {
            println!(
                "shared native layout adaptive={} donor references={}",
                receipt["adaptive"], receipt["references"]
            );
            assert_eq!(receipt["shared_pos"], true);
            assert!(receipt["references"].as_u64().unwrap() > 0);
            if std::env::var("TL_ADAPTIVE").as_deref() == Ok("all") {
                assert_eq!(receipt["adaptive"], true);
            }
        }
        fs::create_dir(&terms).unwrap();
        for name in ["MANIFEST", "dictionary.unified"] {
            fs::copy(base.join(name), terms.join(name)).unwrap();
        }
        // Remove every native answer source before opening the test adapter.
        fs::remove_dir_all(&base).unwrap();
        fs::remove_file(source).unwrap();
        Self {
            base,
            terms,
            receipt,
            expected,
            raw,
            root,
        }
    }

    pub fn open(&self, cancel: Option<Arc<AtomicBool>>) -> Bridge {
        let mut index = Flat::open(&self.raw).unwrap();
        index.cancel = cancel;
        assert!(!self.base.exists());
        Bridge::open(index, &self.terms, &self.receipt)
            .unwrap()
            .with_diagnostics()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.root).unwrap();
    }
}

const ROOT: &str = "TL_STRIPPED_TEST_CHILD";

impl Fixture {
    pub fn worker(&self, name: &str) -> std::process::Command {
        assert!(!self.base.exists());
        fs::write(self.root.join("ids"), &self.raw).unwrap();
        fs::write(self.root.join("receipt.json"), self.receipt.to_string()).unwrap();
        let mut worker = std::process::Command::new(std::env::current_exe().unwrap());
        worker
            .args(["--exact", name, "--nocapture"])
            .env(ROOT, &self.root)
            .env("TL_CRJ", "paired")
            .env("TL_CRJ_LOG", self.root.join("crj.jsonl"))
            .env("TRIPLELIGHT_TRACE_BLOCK_CACHE", "1");
        worker
    }

    pub fn check_trace(&self) {
        let lines = fs::read_to_string(self.root.join("crj.jsonl")).unwrap();
        let traces: Vec<Value> = lines
            .lines()
            .map(|s| serde_json::from_str(s).unwrap())
            .collect();
        let logged = traces
            .iter()
            .find(|v| v["eligible"] == true && v["pairs"] == 5 && v["rows"] == 6)
            .expect("missing bound pair trace");
        println!("stripped CRJ {logged}");
        assert_eq!(logged["strategy"], "paired");
        assert_eq!(logged["fallback"], false);
        assert_eq!(logged["sources"], 3);
        assert_eq!(logged["targets"], 3);
        assert!(logged["edges"].as_u64().unwrap() > 0);
    }
}

pub fn worker_bridge() -> Option<Bridge> {
    let root = PathBuf::from(std::env::var_os(ROOT)?);
    assert!(!root.join("base").exists());
    let receipt = serde_json::from_slice(&fs::read(root.join("receipt.json")).unwrap()).unwrap();
    let index = Flat::open(&fs::read(root.join("ids")).unwrap()).unwrap();
    Some(
        Bridge::open(index, root.join("terms"), &receipt)
            .unwrap()
            .with_diagnostics(),
    )
}
