//! Untimed native snapshot export. No lexical re-coding or change of ID order.
use crate::{
    image::{self, Inventory, invalid},
    model::Perm,
};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, Read, Write},
    path::Path,
};
use triplelight_storage::{DiskSnapshot, Snapshot};

pub type Receipt = serde_json::Value;

pub(crate) fn inspect(root: &Path, mode: u8) -> io::Result<Inventory> {
    if !matches!(mode, b'A' | b'B' | b'C') {
        return Err(invalid("unknown layout"));
    }
    let manifest = fs::read(root.join("MANIFEST"))?;
    let mask = if mode == b'B' {
        triplelight_storage::ALL_ORDERS
    } else {
        triplelight_storage::REQUIRED_ORDERS
    };
    let matches = match manifest.get(..8) {
        Some(b"RDFSNAP4") => mode == b'B',
        Some(b"RDFSNAP6") => manifest.get(8..10) == Some(&[mask, 0]),
        _ => false,
    };
    if !matches {
        return Err(invalid(
            "wrong order set or unsupported graph/dictionary format",
        ));
    }
    for entry in fs::read_dir(root)? {
        let entry = entry?;
        let name = entry.file_name();
        let name = name
            .to_str()
            .ok_or_else(|| invalid("unsupported filename"))?;
        if !(image::FILES.contains(&name) || matches!(name, "dictionary.unified" | "MANIFEST"))
            || !entry.file_type()?.is_file()
        {
            return Err(invalid("unaccounted data in the snapshot directory"));
        }
    }
    Inventory::inspect(root, mode)
}

pub(crate) fn digest_hex(digest: Sha256) -> String {
    use std::fmt::Write as _;
    let mut value = String::with_capacity(64);
    for byte in digest.finalize() {
        write!(value, "{byte:02x}").unwrap();
    }
    value
}

pub(crate) fn dictionary(path: &Path) -> io::Result<(u64, String)> {
    let mut file = File::open(path)?;
    let mut buf = [0; 65536];
    let mut sha = Sha256::new();
    let mut bytes = 0;
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        bytes += n as u64;
        sha.update(&buf[..n]);
    }
    Ok((bytes, digest_hex(sha)))
}

/// Write headerless little-endian u64 triples in strict SPO ID order.
/// A successful call returns the exact raw and dictionary digests plus a
/// disjoint accounting of native bytes. Discard partial output on error.
pub fn dump(mode: u8, base: impl AsRef<Path>, out: &mut dyn Write) -> io::Result<Receipt> {
    let root = base.as_ref();
    let snapshot = DiskSnapshot::open(root)?;
    let info = inspect(root, mode)?;
    let (dict_bytes, dict_sha) = dictionary(&root.join("dictionary.unified"))?;
    let manifest_bytes = fs::metadata(root.join("MANIFEST"))?.len();
    let mut last = None;
    let mut count = 0u64;
    let mut digest = Sha256::new();
    let mut bytes = Vec::with_capacity(4096 * 24);
    for batch in snapshot.scan(Perm::Spo, &[]) {
        let batch = batch?;
        bytes.clear();
        for i in 0..batch.len() {
            let spo = batch.cols.each_ref().map(|col| col[i].0);
            if spo.contains(&0) || last.is_some_and(|prev| prev >= spo) {
                return Err(invalid("native SPO is not a strict nonzero ID stream"));
            }
            for id in spo {
                bytes.extend_from_slice(&id.to_le_bytes());
            }
            last = Some(spo);
        }
        count += batch.len() as u64;
        digest.update(&bytes);
        out.write_all(&bytes)?;
    }
    out.flush()?;
    if count != info.rows {
        return Err(invalid("native row count mismatch"));
    }
    let totals = info.totals;
    let index: u64 = info.lengths.iter().sum();
    if index != totals.payload + totals.replicas + totals.navigation + totals.framing {
        return Err(invalid("physical byte accounting mismatch"));
    }
    let orders: serde_json::Map<String, Receipt> = image::FILES
        .into_iter()
        .zip(info.lengths)
        .map(|(name, n)| (name.to_owned(), n.into()))
        .collect();
    Ok(json!({
        "schema": "triplelight-unified-production-1",
        "layout": char::from(mode), "rows": count, "order": "SPO",
        "encoding": "u64le[3]", "dump_bytes": count * 24,
        "dump_sha256": digest_hex(digest),
        "dictionary_bytes": dict_bytes, "dictionary_sha256": dict_sha,
        "manifest_bytes": manifest_bytes, "index_bytes": index,
        "native_bytes": index + dict_bytes + manifest_bytes, "order_bytes": orders,
        "payload_bytes": totals.payload, "navigation_bytes": totals.navigation,
        "replica_bytes": totals.replicas, "framing_bytes": totals.framing,
        "image_bytes": index + info.bundle().framing - totals.framing,
        "adaptive": info.adaptive, "shared_pos": info.shared,
        "references": info.references
    }))
}
