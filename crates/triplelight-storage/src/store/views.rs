//! Precomputed views (#192): storage-side support. A view is exact for the base it was built from; version 1 uses it
//! only while the query's snapshot has no change to any predicate the view reads (`Overlay::touches_predicate`),
//! otherwise the query takes the base plan. See `deliverables/views192/STORAGE.md` for the full design.

use std::io::{self, Write};
use std::path::Path;

use sha2::{Digest, Sha256};
use triplelight_core::model::{Perm, TermId};

use crate::block_codec::crc32c::crc32c;

const MANIFEST_MAGIC: &[u8; 8] = b"RDFVWM01";
const ROWS_MAGIC: &[u8; 8] = b"RDFVWR01";
const MANIFEST_FILE: &str = "MANIFEST";
const ROWS_FILE: &str = "rows";

/// What a stored view says about itself (`base-N/views/<id>/MANIFEST`). Everything a matcher must check before using
/// the view is here: the definition, the base and regime it was built for, the predicates it reads, and the scalars.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ViewManifest {
    /// The logical definition hash (canonical IRIs, constants, roles and equality topology; the planner computes it).
    pub definition: [u8; 32],
    /// The base it was built from: sha256 of that base directory's MANIFEST (`base_identity`).
    pub base: [u8; 32],
    /// The entailment regime and dataset it was built under (e.g. `simple`, `default`): a query under another regime
    /// or dataset must not use it.
    pub entailment: String,
    pub dataset: String,
    /// Predicates its patterns read, `rdf:type` included: any write to one makes the view ineligible (version 1).
    pub predicates: Vec<TermId>,
    /// Rows (positive keys), the sum of their witness counts, build wall time and bytes on disk.
    pub rows: u64,
    pub total_witnesses: u64,
    pub build_ms: u64,
    pub disk_bytes: u64,
    rows_crc: u32,
}

/// The identity a view is bound to: sha256 of the base directory's MANIFEST (immutable for that base).
pub fn base_identity(base_dir: &Path) -> io::Result<[u8; 32]> {
    Ok(Sha256::digest(std::fs::read(base_dir.join("MANIFEST"))?).into())
}

/// Writes a view into `dir` (created; an existing one is replaced only once the new one is complete): `rows` sorted by
/// key with positive counts, the scalars derived from them. Fails, writing nothing visible, on unsorted or zero rows or
/// a count overflow.
#[allow(clippy::too_many_arguments)]
pub fn write_view(
    dir: &Path, definition: [u8; 32], base: [u8; 32], entailment: &str, dataset: &str, predicates: &[TermId],
    rows: &[(TermId, u64)], build_ms: u64,
) -> io::Result<ViewManifest> {
    let bad = |m: &str| io::Error::new(io::ErrorKind::InvalidInput, format!("view not written: {m}"));
    if rows.windows(2).any(|w| w[0].0 >= w[1].0) { return Err(bad("rows not strictly sorted by key")) }
    if rows.iter().any(|r| r.1 == 0) { return Err(bad("a row with no witnesses")) }
    let total = rows.iter().try_fold(0u64, |a, r| a.checked_add(r.1)).ok_or_else(|| bad("witness count overflow"))?;
    let mut body = Vec::with_capacity(16 + rows.len() * 16);
    body.extend_from_slice(ROWS_MAGIC);
    body.extend_from_slice(&(rows.len() as u64).to_le_bytes());
    for (x, n) in rows { body.extend_from_slice(&x.0.to_le_bytes()); body.extend_from_slice(&n.to_le_bytes()); }
    let rows_crc = crc32c(&body);
    body.extend_from_slice(&rows_crc.to_le_bytes());
    let mut manifest = ViewManifest {
        definition, base, entailment: entailment.into(), dataset: dataset.into(), predicates: predicates.to_vec(),
        rows: rows.len() as u64, total_witnesses: total, build_ms, disk_bytes: 0, rows_crc,
    };
    let tmp = dir.with_extension("tmp");
    let _ = std::fs::remove_dir_all(&tmp);
    std::fs::create_dir_all(&tmp)?;
    write_synced(&tmp.join(ROWS_FILE), &body)?;
    manifest.disk_bytes = body.len() as u64 + manifest.encode().len() as u64;
    write_synced(&tmp.join(MANIFEST_FILE), &manifest.encode())?;
    let _ = std::fs::remove_dir_all(dir);
    std::fs::rename(&tmp, dir)?;
    Ok(manifest)
}

fn write_synced(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let mut f = std::fs::File::create(path)?;
    f.write_all(bytes)?;
    f.sync_all()
}

impl ViewManifest {
    /// `COUNT(DISTINCT ?x)` over the view's pattern: the number of keys with a witness.
    pub fn positive_keys(&self) -> u64 { self.rows }

    fn encode(&self) -> Vec<u8> {
        let mut b = Vec::new();
        b.extend_from_slice(MANIFEST_MAGIC);
        b.extend_from_slice(&self.definition);
        b.extend_from_slice(&self.base);
        for s in [&self.entailment, &self.dataset] { b.extend_from_slice(&(s.len() as u32).to_le_bytes()); b.extend_from_slice(s.as_bytes()); }
        b.extend_from_slice(&(self.predicates.len() as u32).to_le_bytes());
        for p in &self.predicates { b.extend_from_slice(&p.0.to_le_bytes()); }
        for v in [self.rows, self.total_witnesses, self.build_ms, self.disk_bytes] { b.extend_from_slice(&v.to_le_bytes()); }
        b.extend_from_slice(&self.rows_crc.to_le_bytes());
        let crc = crc32c(&b);
        b.extend_from_slice(&crc.to_le_bytes());
        b
    }

    /// Reads the view in `dir` for the base whose identity is `base`, checking the manifest's checksum and that the
    /// rows file holds what the manifest says (count, checksum, and that its witness counts sum to `total_witnesses`).
    /// `Err` carries why the view cannot be used (foreign base, corrupt, unreadable): the caller takes the base plan.
    pub fn open(dir: &Path, base: &[u8; 32]) -> Result<Self, String> {
        let bytes = std::fs::read(dir.join(MANIFEST_FILE)).map_err(|e| format!("manifest unreadable: {e}"))?;
        let m = Self::decode(&bytes).ok_or("manifest corrupt")?;
        if &m.base != base { return Err("built for another base".into()) }
        let rows = std::fs::read(dir.join(ROWS_FILE)).map_err(|e| format!("rows unreadable: {e}"))?;
        let ok = rows.len() == 20 + m.rows as usize * 16
            && &rows[..8] == ROWS_MAGIC
            && u64::from_le_bytes(rows[8..16].try_into().unwrap()) == m.rows
            && crc32c(&rows[..rows.len() - 4]) == m.rows_crc
            && u32::from_le_bytes(rows[rows.len() - 4..].try_into().unwrap()) == m.rows_crc;
        if !ok { return Err("rows corrupt".into()) }
        let sum = rows[16..rows.len() - 4].chunks_exact(16)
            .try_fold(0u64, |a, r| a.checked_add(u64::from_le_bytes(r[8..].try_into().unwrap())));
        if sum != Some(m.total_witnesses) { return Err("scalars disagree with rows".into()) }
        Ok(m)
    }

    fn decode(b: &[u8]) -> Option<Self> {
        let (body, crc) = b.split_at(b.len().checked_sub(4)?);
        if crc32c(body).to_le_bytes() != crc || body.get(..8)? != MANIFEST_MAGIC { return None }
        let mut at = 8;
        let mut take = |n: usize| { let s = body.get(at..at + n)?; at += n; Some(s) };
        let definition = take(32)?.try_into().ok()?;
        let base = take(32)?.try_into().ok()?;
        let mut text = || { let n = u32::from_le_bytes(take(4)?.try_into().ok()?) as usize; String::from_utf8(take(n)?.to_vec()).ok() };
        let (entailment, dataset) = (text()?, text()?);
        let n = u32::from_le_bytes(take(4)?.try_into().ok()?) as usize;
        let predicates = (0..n).map(|_| Some(TermId(u64::from_le_bytes(take(8)?.try_into().ok()?)))).collect::<Option<Vec<_>>>()?;
        let mut num = || Some(u64::from_le_bytes(take(8)?.try_into().ok()?));
        let (rows, total_witnesses, build_ms, disk_bytes) = (num()?, num()?, num()?, num()?);
        let rows_crc = u32::from_le_bytes(take(4)?.try_into().ok()?);
        (at == body.len()).then_some(ViewManifest { definition, base, entailment, dataset, predicates, rows, total_witnesses, build_ms, disk_bytes, rows_crc })
    }
}

impl super::Overlay {
    /// Whether this snapshot's delta inserts or deletes any default-graph triple with predicate `p`. Answered from the
    /// snapshot's own frozen delta (two binary searches on its PSO rows), so it is consistent with every read of the
    /// same snapshot: a view checked here and the query run on this snapshot see the same writes.
    pub fn touches_predicate(&self, p: TermId) -> bool { !self.delta.untouched(Perm::Pso, &[p]) }
}

#[cfg(test)]
mod tests {
    use super::super::{Change, Overlay, Store, Triple};
    use triplelight_core::storage::Dictionary;
    use triplelight_rdf::{NamedNode, Term};

    fn id(snap: &Overlay, iri: &str) -> triplelight_core::model::TermId {
        snap.lookup(&Term::from(NamedNode::new(iri).unwrap())).unwrap().expect("term present")
    }

    use super::{ViewManifest, write_view};
    use triplelight_core::model::TermId;

    fn view_dir(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("rdf-view-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir.join("v1")
    }

    /// A written view opens for its own base with the scalars both aggregates need, and is refused for another base,
    /// with damaged rows or a damaged manifest; bad input writes nothing.
    #[test]
    fn a_view_opens_only_intact_and_for_its_own_base() {
        let dir = view_dir("roundtrip");
        let rows = [(TermId(3), 2), (TermId(7), 1)];
        let preds = [TermId(10), TermId(11)];
        let m = write_view(&dir, [1; 32], [2; 32], "simple", "default", &preds, &rows, 5).unwrap();
        assert_eq!((m.total_witnesses, m.positive_keys()), (3, 2), "COUNT(*) and COUNT(DISTINCT ?x)");
        assert_eq!(ViewManifest::open(&dir, &[2; 32]).unwrap(), m);
        assert_eq!(ViewManifest::open(&dir, &[9; 32]).unwrap_err(), "built for another base");
        let rows_file = dir.join("rows");
        let mut bytes = std::fs::read(&rows_file).unwrap();
        bytes[24] ^= 1;
        std::fs::write(&rows_file, &bytes).unwrap();
        assert_eq!(ViewManifest::open(&dir, &[2; 32]).unwrap_err(), "rows corrupt");
        write_view(&dir, [1; 32], [2; 32], "simple", "default", &preds, &rows, 5).unwrap();
        let manifest_file = dir.join("MANIFEST");
        let mut bytes = std::fs::read(&manifest_file).unwrap();
        bytes[40] ^= 1;
        std::fs::write(&manifest_file, &bytes).unwrap();
        assert_eq!(ViewManifest::open(&dir, &[2; 32]).unwrap_err(), "manifest corrupt");
        for bad in [&[(TermId(7), 1), (TermId(3), 2)][..], &[(TermId(3), 0)][..], &[(TermId(1), u64::MAX), (TermId(2), 1)][..]] {
            let other = dir.with_file_name("v2");
            assert!(write_view(&other, [1; 32], [2; 32], "simple", "default", &preds, bad, 5).is_err());
            assert!(!other.exists(), "nothing visible after a refused write");
        }
        std::fs::remove_dir_all(dir.parent().unwrap()).unwrap();
    }

    /// A write touches its predicate in the snapshots after it, never in one taken before; deletes count as touches;
    /// a compaction folds the delta into the base and the predicate is untouched again.
    #[test]
    fn a_snapshot_reports_exactly_the_predicates_its_writes_touch() {
        let dir = std::env::temp_dir().join(format!("rdf-view-touch-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open(&dir, None, 1).unwrap();
        let t = |s: &str, p: &str| Triple::new(NamedNode::new(s).unwrap(), NamedNode::new(p).unwrap(), NamedNode::new("urn:o").unwrap());
        store.commit(&[(Change::Insert, t("urn:a", "urn:p")), (Change::Insert, t("urn:a", "urn:q"))]).unwrap();
        store.compact().unwrap();
        let before = store.snapshot();
        let (p, q) = (id(&before, "urn:p"), id(&before, "urn:q"));
        assert!(!before.touches_predicate(p) && !before.touches_predicate(q), "a compacted base has no delta");
        store.commit(&[(Change::Insert, t("urn:b", "urn:p"))]).unwrap();
        let after_insert = store.snapshot();
        assert!(after_insert.touches_predicate(p) && !after_insert.touches_predicate(q), "only the written predicate");
        assert!(!before.touches_predicate(p), "an earlier snapshot keeps its own view of the writes");
        store.commit(&[(Change::Delete, t("urn:a", "urn:q"))]).unwrap();
        assert!(store.snapshot().touches_predicate(q), "a delete touches its predicate too");
        store.compact().unwrap();
        let compacted = store.snapshot();
        assert!(!compacted.touches_predicate(p) && !compacted.touches_predicate(q));
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
