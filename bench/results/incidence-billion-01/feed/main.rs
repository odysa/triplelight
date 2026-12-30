//! Direct, read-only feed for the four physically retained RDFIDX05 orders.
use std::fs::{self, File};
use std::io::{self, BufWriter, IsTerminal, Read, Result, Write};
use std::os::fd::AsFd;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::time::Instant;

#[cfg(not(test))]
use {
    sha2::{Digest, Sha256},
    triplelight_core::model::{Perm, TermId, TripleBatch as Batch},
    triplelight_rdf::{NamedNode, Term},
    triplelight_storage::{Dictionary, DiskSnapshot, Snapshot, disk_index},
};

mod stream;
use stream::{Order, Report, Spec, Stream};

#[cfg(test)]
mod tests;
#[cfg(test)]
use tests::*;

#[cfg(not(test))]
struct Hash(Sha256);
#[cfg(not(test))]
impl Hash {
    fn new() -> Self {
        Self(Sha256::new())
    }
    fn update(&mut self, bytes: &[u8]) {
        self.0.update(bytes)
    }
    fn finish(self) -> String {
        self.0
            .finalize()
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect()
    }
}

const TRIPLES: u64 = 1_253_567_798;
const SUBSET: [u64; 2] = [8_531_447, 3_127_958];
const MANIFEST: &str = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202";
const FILES: [(&str, u64); 6] = [
    ("MANIFEST", 170),
    ("dictionary.unified", 3_086_177_252),
    ("osp", 5_230_626_183),
    ("pos", 4_723_253_938),
    ("pso", 5_695_211_725),
    ("spo", 7_716_328_826),
];
const CACHE: usize = 64;
const USAGE: &str = "fullfeed STORE PSO|POS|SPO|OSP [--smoke]";

fn bad(s: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, s)
}
fn require(ok: bool, s: &str) -> Result<()> {
    if ok { Ok(()) } else { Err(bad(s)) }
}

#[derive(PartialEq)]
struct Stamp(u64, u64, u64, i64, i64, i64, i64);
fn stamp(path: &Path) -> Result<Stamp> {
    let m = path.symlink_metadata()?;
    require(m.is_file(), "expected a regular nonsymlink file")?;
    Ok(Stamp(
        m.dev(),
        m.ino(),
        m.len(),
        m.mtime(),
        m.mtime_nsec(),
        m.ctime(),
        m.ctime_nsec(),
    ))
}
fn inventory(dir: &Path) -> Result<Vec<Stamp>> {
    let names = fs::read_dir(dir)?.collect::<Result<Vec<_>>>()?;
    require(names.len() == FILES.len(), "unexpected graph inventory")?;
    let mut stamps = Vec::new();
    for (name, size) in FILES {
        let path = dir.join(name);
        let before = stamp(&path)?;
        require(before.2 == size, "snapshot length mismatch")?;
        let mut file = File::open(&path)?;
        if name == "MANIFEST" {
            let mut raw = [0; 170];
            file.read_exact(&mut raw)?;
            let mut h = Hash::new();
            h.update(&raw);
            require(h.finish() == MANIFEST, "wrong manifest digest")?;
        } else if name != "dictionary.unified" {
            let mut header = [0; 24];
            file.read_exact(&mut header)?;
            require(
                &header[..8] == b"RDFIDX05"
                    && header[8..16] == TRIPLES.to_le_bytes()
                    && header[16..] == 256u64.to_le_bytes(),
                "wrong V5 index header",
            )?;
        }
        require(before == stamp(&path)?, "changed source file")?;
        stamps.push(before);
    }
    Ok(stamps)
}

fn lookup(db: &DiskSnapshot, key: &str) -> Result<u64> {
    let term = Term::NamedNode(NamedNode::new(key).map_err(|_| bad("predicate IRI"))?);
    let id = db
        .lookup(&term)?
        .ok_or_else(|| bad("missing calibration predicate"))?;
    require(
        id.0 >> 60 == 1 && db.resolve(id)? == term,
        "dictionary roundtrip failed",
    )?;
    Ok(id.0)
}

fn pipe(db: &DiskSnapshot, spec: Spec, out: &mut impl Write) -> Result<Report> {
    let perm = match spec.order {
        Order::Pso => Perm::Pso,
        Order::Pos => Perm::Pos,
        Order::Spo => Perm::Spo,
        Order::Osp => Perm::Osp,
    };
    require(db.count(perm, &[])? == spec.graph, "graph count")?;
    let mut feed = Stream::new(spec);
    if spec.smoke && spec.order.grouped() {
        for (key, n) in spec.selected.into_iter().zip(spec.expected) {
            let prefix = [TermId(key)];
            require(db.count(perm, &prefix)? == n, "wrong selected prefix count")?;
            for answer in db.scan(perm, &prefix) {
                feed.batch(&answer?, Some(key), out)?
            }
        }
    } else {
        for answer in db.scan(perm, &[]) {
            feed.batch(&answer?, None, out)?
        }
    }
    out.flush()?;
    let result = feed.finish()?;
    for group in &result.predicates {
        require(
            db.count(perm, &[TermId(group.id)])? == group.counts.rows,
            "prefix count differs from observed rows",
        )?;
    }
    Ok(result)
}

fn parse(args: Vec<std::ffi::OsString>) -> Result<(PathBuf, Order, bool)> {
    require((2..=3).contains(&args.len()), USAGE)?;
    let order = match args[1].to_str() {
        Some("PSO") => Order::Pso,
        Some("POS") => Order::Pos,
        Some("SPO") => Order::Spo,
        Some("OSP") => Order::Osp,
        _ => return Err(bad(USAGE)),
    };
    require(args.len() == 2 || args[2] == "--smoke", USAGE)?;
    Ok((PathBuf::from(&args[0]), order, args.len() == 3))
}

fn send() -> Result<String> {
    let (root, order, smoke) = parse(std::env::args_os().skip(1).collect())?;
    require(
        !io::stdout().is_terminal(),
        "redirect the binary stream to a consumer",
    )?;
    let dir = root.canonicalize()?;
    let pins = inventory(&dir)?;
    disk_index::set_cache_budget_mb(CACHE)?;
    let db = DiskSnapshot::open(&dir)?;
    let selected = [
        lookup(&db, "http://www.wikidata.org/prop/direct/P106")?,
        lookup(&db, "http://www.wikidata.org/prop/direct/P279")?,
    ];
    require(selected[0] < selected[1], "predicate order")?;
    let spec = Spec {
        order,
        smoke,
        graph: TRIPLES,
        selected,
        expected: SUBSET,
    };
    // Duplicating the stdout descriptor avoids newline-oriented terminal buffering.
    let file = File::from(io::stdout().as_fd().try_clone_to_owned()?);
    let mut buffer = BufWriter::with_capacity(1 << 20, file);
    let answer = pipe(&db, spec, &mut buffer);
    // Do not try to flush again in Drop after a partial write error.
    let _ = buffer.into_parts();
    let report = answer?;
    require(
        root.canonicalize()? == dir && inventory(&dir)? == pins,
        "source drift during feed",
    )?;
    let scope = if smoke { "P106+P279" } else { "full" };
    Ok(format!(
        "\"order\":\"{}\",\"scope\":\"{scope}\",\"manifest_sha256\":\"{MANIFEST}\",\"graph_rows\":{TRIPLES},\"cache_mib\":{CACHE},\"P106\":{{\"id\":\"{}\",\"rows\":{}}},\"P279\":{{\"id\":\"{}\",\"rows\":{}}},{}",
        order.label(),
        selected[0],
        report.selected[0],
        selected[1],
        report.selected[1],
        report.fields()
    ))
}

fn escape(input: &str) -> String {
    let mut text = String::new();
    for ch in input.chars().take(1024) {
        match ch {
            '"' => text.push_str("\\\""),
            '\\' => text.push_str("\\\\"),
            x if x < ' ' => text.push_str(&format!("\\u{:04x}", x as u32)),
            _ => text.push(ch),
        }
    }
    text
}

fn main() -> std::process::ExitCode {
    let start = Instant::now();
    std::panic::set_hook(Box::new(|_| {}));
    let result = std::panic::catch_unwind(send).unwrap_or_else(|_| Err(bad("feed panic")));
    let ok = result.is_ok();
    let fields = result.unwrap_or_else(|e| format!("\"error\":\"{}\"", escape(&e.to_string())));
    let logged = writeln!(
        io::stderr().lock(),
        "{{\"version\":\"v5-fullfeed-01\",\"ok\":{ok},\"elapsed_ns\":{},{fields}}}",
        start.elapsed().as_nanos()
    );
    if ok && logged.is_ok() {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::FAILURE
    }
}
