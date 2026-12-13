//! Dev A/B tool (#236): copies a disk store with every triple index re-encoded in the block format
//! `TRIPLELIGHT_INDEX_FORMAT` selects (`6`: `RDFIDX06`; unset: the default format), so two arms differ only in the
//! index block format. Rows are read back through the old index and written as one sorted stream; each new index is
//! validated and its identity swapped into the copied manifest in place of the old one.
//!
//! `TRIPLELIGHT_INDEX_FORMAT=6 cargo run --release -p triplelight-storage --example recode_store -- <src> <dst>`
use std::fs::{self, File};
use std::io::{self, BufWriter, ErrorKind, Write};
use std::path::Path;
use std::time::Instant;
use triplelight_storage::disk_index::{DiskIndex, write_index_stream};

const ORDERS: [&str; 6] = ["spo", "sop", "pso", "pos", "osp", "ops"];
const STEP: u64 = 1 << 16;

fn main() -> io::Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let [_, src, dst] = args.as_slice() else {
        return Err(io::Error::new(ErrorKind::InvalidInput, "usage: recode_store <src-store> <dst-store>"));
    };
    let (src, dst) = (Path::new(src), Path::new(dst));
    if dst.exists() { return Err(io::Error::new(ErrorKind::AlreadyExists, "destination exists")) }
    fs::create_dir_all(dst)?;
    let mut manifest = fs::read(src.join("MANIFEST"))?;
    eprintln!("format={:?} searchable_writes={}", std::env::var("TRIPLELIGHT_INDEX_FORMAT").ok(), triplelight_storage::disk_index::searchable_writes());
    let mut names: Vec<String> = fs::read_dir(src)?.map(|e| e.map(|e| e.file_name().to_string_lossy().into_owned())).collect::<io::Result<_>>()?;
    names.sort();
    for name in &names {
        if name == "MANIFEST" { continue }
        if !ORDERS.contains(&name.as_str()) {
            fs::copy(src.join(name), dst.join(name))?;
            eprintln!("copied {name}");
            continue;
        }
        let start = Instant::now();
        let old = DiskIndex::<3>::open(src.join(name))?;
        let n = old.len();
        // `block_slice_uncached` returns at most one block, so advance by what it returned.
        let mut at = 0u64;
        let rows = std::iter::from_fn(|| {
            if at >= n { return None }
            Some(match old.block_slice_uncached(at, (at + STEP).min(n)) {
                Ok(rows) if !rows.is_empty() => { at += rows.len() as u64; rows.into_iter().map(Ok).collect::<Vec<_>>() }
                Ok(_) => { at = n; vec![Err(io::Error::new(ErrorKind::InvalidData, "empty block slice"))] }
                Err(e) => { at = n; vec![Err(e)] }
            })
        }).flatten();
        let mut out = BufWriter::new(File::create(dst.join(name))?);
        write_index_stream(&mut out, n, rows)?;
        out.flush()?;
        out.into_inner().map_err(|e| e.into_error())?.sync_all()?;
        let new = DiskIndex::<3>::open(dst.join(name))?;
        new.validate()?;
        if new.len() != n { return Err(io::Error::new(ErrorKind::InvalidData, "row count changed")) }
        let (was, now) = (old.identity(), new.identity());
        let hits: Vec<usize> = manifest.windows(32).enumerate().filter(|(_, w)| *w == was).map(|(i, _)| i).collect();
        let [at] = hits.as_slice() else {
            return Err(io::Error::new(ErrorKind::InvalidData, format!("{name}: identity found {} times in MANIFEST", hits.len())));
        };
        manifest[*at..*at + 32].copy_from_slice(&now);
        let (a, b) = (fs::metadata(src.join(name))?.len(), fs::metadata(dst.join(name))?.len());
        eprintln!("{name}: rows={n} bytes {a} -> {b} ({:.3}x) {:.1}s", b as f64 / a as f64, start.elapsed().as_secs_f64());
    }
    let mut m = File::create(dst.join("MANIFEST"))?;
    m.write_all(&manifest)?;
    m.sync_all()?;
    File::open(dst)?.sync_all()?;
    eprintln!("done");
    Ok(())
}
