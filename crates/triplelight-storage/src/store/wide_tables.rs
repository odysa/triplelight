//! Wide tables built from a view's SPO order (#140): an in-memory `TableCatalog`.
//!
//! Subjects are grouped by their set of `rdf:type` objects. A group becomes a table when its columns (the union of
//! its subjects' predicates) are filled well enough and it holds a large enough share of the triples; untyped
//! subjects and small or sparse groups stay triples-only. Each table keeps its subjects ascending, one CSR column
//! per predicate (offsets into a value array, values ascending per subject) and a bitset for `member`. Subjects,
//! offsets and values are frame-of-reference bit-packed (`PackedIds`); a column whose every subject has exactly
//! one value stores no offsets.
//! Built by two SPO scans; the view's indexes are untouched, so tables are only an extra access path.
use std::collections::{BTreeMap, HashMap};
use std::sync::{Arc, OnceLock};

use triplelight_core::model::{Perm, TermId};
use triplelight_core::wide::{ColumnMeta, ScanCounters, TableBatch, TableCatalog, TableId, TableMeta, TableScan, TABLE_BATCH_ROWS};

use super::packed_ids::{PackedIds, ReadCursor, BLOCK};

use crate::{Snapshot, StorageError};
use crate::memory_manager::{MemoryManager, Pool, Reservation};
use sha2::{Digest, Sha256};

/// The table file's name inside a disk base's directory, and its first bytes.
pub const TABLE_FILE: &str = "tables.v1";
const TABLE_FILE_MAGIC: &[u8; 8] = b"RDFTBL02";

/// Which groups become tables.
#[derive(Debug, Clone, Copy)]
pub struct BuildOptions {
    /// Minimum share of a table's cells (subjects x columns) that hold a value.
    pub min_fill: f64,
    /// Minimum share of the view's triples a table must hold.
    pub min_share: f64,
}

impl Default for BuildOptions {
    fn default() -> Self { BuildOptions { min_fill: 0.6, min_share: 0.01 } }
}

struct Column {
    predicate: TermId,
    /// `offsets[i]..offsets[i + 1]` are subject `i`'s values; `None` when the column is dense (`values[i]` is
    /// subject `i`'s only value, for every subject).
    offsets: Option<PackedIds>,
    values: PackedIds,
    /// Rebuilt lazily from this immutable catalog; never reused across a table generation.
    exact_counts: OnceLock<Option<Vec<(TermId, u64)>>>,
}

impl Column {
    fn dense(&self) -> bool { self.offsets.is_none() }
    /// Subject `i`'s values as an index range into `values`.
    #[inline]
    fn span(&self, i: usize) -> (usize, usize) {
        match &self.offsets { None => (i, i + 1), Some(o) => (o.get(i) as usize, o.get(i + 1) as usize) }
    }
    #[inline]
    fn value(&self, k: usize) -> TermId { TermId(self.values.get(k)) }
    fn bytes(&self) -> u64 { self.values.bytes() + self.offsets.as_ref().map_or(0, PackedIds::bytes) }
    fn exact_counts(&self) -> Option<&[(TermId, u64)]> {
        self.exact_counts.get_or_init(|| {
            let mut counts = BTreeMap::<TermId, u64>::new();
            for i in 0..self.values.len() {
                let value = self.value(i);
                if !counts.contains_key(&value) && counts.len() == 4096 { return None }
                *counts.entry(value).or_default() += 1;
            }
            Some(counts.into_iter().collect())
        }).as_deref()
    }
}

// The dense scan's `lo / BLOCK` names the packing block of a scan block only because the two sizes are equal.
const _: () = assert!(TABLE_BATCH_ROWS == BLOCK);

/// A column while the tables fill.
struct Filling { offsets: Vec<u64>, values: Vec<u64> }

struct Table {
    meta: TableMeta,
    subjects: PackedIds,
    /// Sorted by predicate.
    columns: Vec<Column>,
    /// Bit `id - first` is set for every subject (`first` = the smallest), when the subjects' ID span is dense
    /// enough (at most 64 bits per subject); otherwise `member` binary-searches `subjects`.
    first: u64,
    bits: Option<Vec<u64>>,
}

impl Table {
    fn column(&self, predicate: TermId) -> Option<&Column> {
        self.columns.binary_search_by_key(&predicate, |c| c.predicate).ok().map(|i| &self.columns[i])
    }
}

/// The wide tables of one immutable view.
pub struct WideTables {
    tables: Vec<Table>,
    /// predicate -> tables having it as a column, ascending.
    by_predicate: HashMap<TermId, Vec<TableId>>,
    triples: u64,
    /// Predicates every one of whose subjects is in a table.
    covered: std::collections::HashSet<TermId>,
}

/// One subject's predicate-object pairs from an SPO scan, in (p, o) order.
struct SubjectRows { subject: TermId, rows: Vec<(TermId, TermId)> }

/// Calls `f` once per subject with its rows, in SPO order.
fn for_each_subject(snap: &dyn Snapshot, mut f: impl FnMut(&SubjectRows)) -> Result<u64, StorageError> {
    let mut cur = SubjectRows { subject: TermId(0), rows: Vec::new() };
    let mut n = 0u64;
    for batch in snap.scan(Perm::Spo, &[]) {
        let b = batch?;
        for i in 0..b.len() {
            let (s, p, o) = (b.cols[0][i], b.cols[1][i], b.cols[2][i]);
            if s != cur.subject && !cur.rows.is_empty() { f(&cur); cur.rows.clear() }
            cur.subject = s;
            cur.rows.push((p, o));
            n += 1;
        }
    }
    if !cur.rows.is_empty() { f(&cur) }
    Ok(n)
}

fn type_key(rows: &[(TermId, TermId)], rdf_type: TermId) -> Vec<TermId> {
    // rows are sorted by (p, o), so the type objects are one ascending run
    rows.iter().filter(|(p, _)| *p == rdf_type).map(|(_, o)| *o).collect()
}

#[derive(Default)]
struct Group { subjects: u64, triples: u64, per_predicate: BTreeMap<TermId, u64> }

struct HashedInput<R> { inner: R, digest: Sha256 }

impl<R: std::io::Read> std::io::Read for HashedInput<R> {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        let n = self.inner.read(buf)?;
        self.digest.update(&buf[..n]);
        Ok(n)
    }
}

impl WideTables {
    /// Builds the tables of `snap`. `rdf_type` is the view's ID for `rdf:type` (`None`: no tables).
    pub fn build(snap: &dyn Snapshot, rdf_type: Option<TermId>, options: BuildOptions) -> Result<WideTables, StorageError> {
        let Some(rdf_type) = rdf_type else { return Ok(WideTables { tables: Vec::new(), by_predicate: HashMap::new(), triples: 0, covered: Default::default() }) };
        // Pass 1: group statistics.
        let mut groups: HashMap<Vec<TermId>, Group> = HashMap::new();
        // subjects per predicate over the whole view, for the exact coverage test
        let mut subjects_with: HashMap<TermId, u64> = HashMap::new();
        let total = for_each_subject(snap, |s| {
            let mut last = None;
            for &(p, _) in &s.rows { if last != Some(p) { *subjects_with.entry(p).or_default() += 1; last = Some(p) } }
            let key = type_key(&s.rows, rdf_type);
            if key.is_empty() { return }
            let g = groups.entry(key).or_default();
            g.subjects += 1;
            g.triples += s.rows.len() as u64;
            let mut last = None;
            for &(p, _) in &s.rows {
                if last != Some(p) { *g.per_predicate.entry(p).or_default() += 1; last = Some(p) }
            }
        })?;
        // Choose the tables.
        let mut chosen: Vec<(Vec<TermId>, Vec<TermId>)> = groups.iter()
            .filter(|(_, g)| {
                let cells = g.subjects as f64 * g.per_predicate.len() as f64;
                let filled: u64 = g.per_predicate.values().sum();
                cells > 0.0 && filled as f64 / cells >= options.min_fill && g.triples as f64 >= options.min_share * total as f64
            })
            .map(|(k, g)| (k.clone(), g.per_predicate.keys().copied().collect()))
            .collect();
        chosen.sort();
        let index: HashMap<Vec<TermId>, usize> = chosen.iter().enumerate().map(|(i, (k, _))| (k.clone(), i)).collect();
        // Pass 2: fill them (plain arrays), then pack.
        let mut filling: Vec<(Vec<u64>, Vec<Filling>)> = chosen.iter()
            .map(|(_, preds)| (Vec::new(), preds.iter().map(|_| Filling { offsets: vec![0], values: Vec::new() }).collect()))
            .collect();
        if !filling.is_empty() {
            for_each_subject(snap, |s| {
                let key = type_key(&s.rows, rdf_type);
                let Some(&t) = index.get(&key) else { return };
                let (subjects, cols) = &mut filling[t];
                subjects.push(s.subject.0);
                let mut j = 0;
                for (col, &p) in cols.iter_mut().zip(&chosen[t].1) {
                    while j < s.rows.len() && s.rows[j].0 < p { j += 1 }
                    while j < s.rows.len() && s.rows[j].0 == p { col.values.push(s.rows[j].1.0); j += 1 }
                    col.offsets.push(col.values.len() as u64);
                }
            })?;
        }
        let mut tables: Vec<Table> = Vec::with_capacity(filling.len());
        for ((subjects, cols), (_, preds)) in filling.into_iter().zip(&chosen) {
            let n = subjects.len();
            let (first, last) = (subjects.first().copied().unwrap_or(0), subjects.last().copied().unwrap_or(0));
            // IDs carry a kind tag in their top bits, so a table mixing IRIs and blank nodes spans ~2^60: only
            // allocate the bitset when it costs at most one word per subject (64 bits), else binary-search.
            let words = (last - first) / 64 + 1;
            let bits = (words <= (n as u64).max(1024)).then(|| {
                let mut bits = vec![0u64; words as usize];
                for s in &subjects { let k = s - first; bits[(k / 64) as usize] |= 1 << (k % 64) }
                bits
            });
            let mut metas = Vec::with_capacity(cols.len());
            let columns = cols.into_iter().zip(preds).map(|(c, &p)| {
                let non_null = c.offsets.windows(2).filter(|w| w[1] > w[0]).count() as u64;
                // every subject exactly one value: no offsets
                let dense = c.values.len() == n && c.offsets.windows(2).all(|w| w[1] - w[0] == 1);
                let col = Column { predicate: p, offsets: (!dense).then(|| PackedIds::from_slice(&c.offsets)), values: PackedIds::from_slice(&c.values), exact_counts: OnceLock::new() };
                metas.push(ColumnMeta { predicate: p, non_null, values: c.values.len() as u64, bytes: col.bytes() });
                col
            }).collect();
            let subjects = PackedIds::from_slice(&subjects);
            let meta = TableMeta { subjects: n as u64, columns: metas, subject_bytes: subjects.bytes() + bits.as_ref().map_or(0, Vec::len) as u64 * 8 };
            tables.push(Table { meta, subjects, columns, first, bits });
        }
        let mut by_predicate: HashMap<TermId, Vec<TableId>> = HashMap::new();
        for (t, table) in tables.iter().enumerate() {
            for c in &table.columns { by_predicate.entry(c.predicate).or_default().push(t as TableId) }
        }
        let mut in_tables: HashMap<TermId, u64> = HashMap::new();
        for t in &tables { for c in &t.meta.columns { *in_tables.entry(c.predicate).or_default() += c.non_null } }
        let covered = in_tables.into_iter().filter(|(p, n)| subjects_with.get(p) == Some(n)).map(|(p, _)| p).collect();
        Ok(WideTables { tables, by_predicate, triples: total, covered })
    }

    /// The file form (`tables.v1`), little-endian: magic, the base's manifest SHA-256, the build options and the
    /// `rdf:type` ID they were built with, the exact decoded Resident charge, the view's triple count and covered predicates, then per table its meta,
    /// membership bitset and packed subjects, and per column its predicate, offsets (unless dense) and values. A
    /// SHA-256 of everything before it ends the file. The packed arrays are stored as they are held, so reading is
    /// a copy, not a rebuild.
    fn encode(&self, base: [u8; 32], options: BuildOptions, rdf_type: Option<TermId>, charge: usize) -> Vec<u8> {
        let mut out = Vec::new();
        let u = |out: &mut Vec<u8>, v: u64| out.extend_from_slice(&v.to_le_bytes());
        out.extend_from_slice(TABLE_FILE_MAGIC);
        out.extend_from_slice(&base);
        u(&mut out, options.min_fill.to_bits());
        u(&mut out, options.min_share.to_bits());
        u(&mut out, rdf_type.map_or(0, |t| t.0));
        u(&mut out, charge as u64);
        u(&mut out, self.triples);
        let mut covered: Vec<TermId> = self.covered.iter().copied().collect();
        covered.sort();
        u(&mut out, covered.len() as u64);
        for p in covered { u(&mut out, p.0) }
        u(&mut out, self.tables.len() as u64);
        for t in &self.tables {
            u(&mut out, t.meta.subjects);
            u(&mut out, t.meta.subject_bytes);
            u(&mut out, t.meta.columns.len() as u64);
            for c in &t.meta.columns { for v in [c.predicate.0, c.non_null, c.values, c.bytes] { u(&mut out, v) } }
            u(&mut out, t.first);
            match &t.bits {
                None => out.push(0),
                Some(bits) => { out.push(1); u(&mut out, bits.len() as u64); for w in bits { u(&mut out, *w) } }
            }
            t.subjects.write(&mut out);
            for c in &t.columns {
                u(&mut out, c.predicate.0);
                match &c.offsets { None => out.push(0), Some(o) => { out.push(1); o.write(&mut out) } }
                c.values.write(&mut out);
            }
        }
        let sum = Sha256::digest(&out);
        out.extend_from_slice(&sum);
        out
    }

    /// Reads `encode`'s form. `Ok(None)` when the file is for another base, other build options or another
    /// `rdf:type` ID (the tables must be rebuilt); an error when it is damaged.
    fn decode<R: std::io::Read>(reader: R, file_len: usize, base: [u8; 32], options: BuildOptions,
        rdf_type: Option<TermId>) -> std::io::Result<Option<(WideTables, usize)>> {
        let bad = |what: &str| std::io::Error::new(std::io::ErrorKind::InvalidData, format!("table file: {what}"));
        if file_len < 72 + 32 { return Err(bad("short header")) }
        let mut hashed = HashedInput { inner: reader, digest: Sha256::new() };
        let result = {
            let mut input = ReadCursor::new(&mut hashed, file_len - 32);
            if input.fixed::<8>()? != *TABLE_FILE_MAGIC { return Err(bad("not a table file")) }
            if input.fixed::<32>()? != base { return Ok(None) }
            let (fill, share, ty) = (input.u64()?, input.u64()?, input.u64()?);
            if fill != options.min_fill.to_bits() || share != options.min_share.to_bits()
                || ty != rdf_type.map_or(0, |t| t.0) { return Ok(None) }
            let charge = usize::try_from(input.u64()?).map_err(|_| bad("charge"))?;
            // A serialized catalog cannot be larger than the decoded charge by more than small metadata overhead.
            // This also rejects a corrupt undersized charge before allocating any table vectors.
            if charge == 0 || file_len > charge.saturating_add(16 * 1024 * 1024) { return Err(bad("charge below file size")) }
            let triples = input.u64()?;
            let count = |input: &mut ReadCursor<'_>, each: usize| -> std::io::Result<usize> {
                let n = usize::try_from(input.u64()?).map_err(|_| bad("count"))?;
                if n > input.remaining() / each { return Err(bad("count past the end")) }
                Ok(n)
            };
            let n = count(&mut input, 8)?;
            let mut covered = std::collections::HashSet::with_capacity(n);
            for _ in 0..n { covered.insert(TermId(input.u64()?)); }
            let n_tables = count(&mut input, 8)?;
            let mut tables = Vec::with_capacity(n_tables);
            for _ in 0..n_tables {
                let (subjects, subject_bytes) = (input.u64()?, input.u64()?);
                let n_columns = count(&mut input, 32)?;
                let mut columns = Vec::with_capacity(n_columns);
                for _ in 0..n_columns {
                    columns.push(ColumnMeta { predicate: TermId(input.u64()?), non_null: input.u64()?,
                        values: input.u64()?, bytes: input.u64()? });
                }
                let meta = TableMeta { subjects, columns, subject_bytes };
                let first = input.u64()?;
                let bits = match input.byte()? {
                    0 => None,
                    1 => {
                        let n = count(&mut input, 8)?;
                        let mut bits = Vec::with_capacity(n);
                        for _ in 0..n { bits.push(input.u64()?) }
                        Some(bits)
                    }
                    _ => return Err(bad("membership flag")),
                };
                let packed = PackedIds::read_stream(&mut input)?;
                if packed.len() as u64 != subjects || (1..packed.len()).any(|i| packed.get(i - 1) >= packed.get(i)) {
                    return Err(bad("subjects"))
                }
                if let Some(bits) = &bits {
                    let set: u64 = bits.iter().map(|w| u64::from(w.count_ones())).sum();
                    let each = (0..packed.len()).all(|i| packed.get(i).checked_sub(first)
                        .is_some_and(|k| bits.get((k / 64) as usize).is_some_and(|w| w >> (k % 64) & 1 == 1)));
                    if set != subjects || !each { return Err(bad("membership bitset")) }
                }
                let mut cols = Vec::with_capacity(meta.columns.len());
                for m in &meta.columns {
                    let predicate = TermId(input.u64()?);
                    let offsets = match input.byte()? {
                        0 => None,
                        1 => Some(PackedIds::read_stream(&mut input)?),
                        _ => return Err(bad("offsets flag")),
                    };
                    let values = PackedIds::read_stream(&mut input)?;
                    let fits = match &offsets {
                        None => values.len() == packed.len(),
                        Some(o) => o.len() == packed.len() + 1 && o.get(0) == 0
                            && o.get(o.len() - 1) as usize == values.len()
                            && (1..o.len()).all(|i| o.get(i - 1) <= o.get(i)),
                    };
                    if predicate != m.predicate || !fits || values.len() as u64 != m.values { return Err(bad("column shape")) }
                    cols.push(Column { predicate, offsets, values, exact_counts: OnceLock::new() });
                }
                tables.push(Table { meta, subjects: packed, columns: cols, first, bits });
            }
            if input.remaining() != 0 { return Err(bad("trailing bytes")) }
            let mut by_predicate: HashMap<TermId, Vec<TableId>> = HashMap::new();
            for (t, table) in tables.iter().enumerate() {
                for c in &table.columns { by_predicate.entry(c.predicate).or_default().push(t as TableId) }
            }
            (WideTables { tables, by_predicate, triples, covered }, charge)
        };
        let mut sum = [0u8; 32];
        hashed.inner.read_exact(&mut sum)?;
        if hashed.digest.finalize().as_slice() != sum { return Err(bad("checksum mismatch")) }
        Ok(Some(result))
    }

    /// Number of tables.
    pub fn len(&self) -> usize { self.tables.len() }
    pub fn is_empty(&self) -> bool { self.tables.is_empty() }
    /// Triples of the view the tables were built from.
    pub fn view_triples(&self) -> u64 { self.triples }
    /// Triples stored in tables (each also stays in the indexes).
    pub fn table_triples(&self) -> u64 { self.tables.iter().map(|t| t.meta.columns.iter().map(|c| c.values).sum::<u64>()).sum() }
    /// Bytes of all tables.
    pub fn bytes(&self) -> u64 { self.tables.iter().map(|t| t.meta.subject_bytes + t.meta.columns.iter().map(|c| c.bytes).sum::<u64>()).sum() }

    /// Conservative resident charge: allocated vector capacity, hash buckets and the maximum lazy exact-count
    /// materialization. The latter is reserved up front so a query cannot grow the catalog outside the budget.
    fn resident_charge_bytes(&self) -> usize {
        let mut bytes = self.tables.capacity() * std::mem::size_of::<Table>();
        for table in &self.tables {
            bytes += table.meta.columns.capacity() * std::mem::size_of::<ColumnMeta>();
            bytes += table.columns.capacity() * std::mem::size_of::<Column>();
            bytes += table.subjects.allocated_bytes();
            bytes += table.bits.as_ref().map_or(0, |bits| bits.capacity() * std::mem::size_of::<u64>());
            for column in &table.columns {
                bytes += column.values.allocated_bytes();
                bytes += column.offsets.as_ref().map_or(0, PackedIds::allocated_bytes);
                // exact_counts may retain 4,096 pairs. This also covers its temporary BTreeMap
                // while it materializes, before the final Vec replaces the tree.
                bytes += 256 * 1024;
            }
        }
        // HashMap/HashSet include control bytes and alignment beyond their key/value payload.
        bytes += self.by_predicate.capacity() * (std::mem::size_of::<(TermId, Vec<TableId>)>() + 16);
        bytes += self.by_predicate.values().map(|ids| ids.capacity() * std::mem::size_of::<TableId>()).sum::<usize>();
        bytes += self.covered.capacity() * (std::mem::size_of::<TermId>() + 16);
        bytes.max(self.bytes() as usize)
    }
}

impl TableCatalog for WideTables {
    fn has_predicate(&self, predicate: TermId) -> bool { self.by_predicate.contains_key(&predicate) }

    fn tables_with(&self, predicates: &[TermId]) -> Vec<TableId> {
        let Some((&first, rest)) = predicates.split_first() else { return Vec::new() };
        let Some(candidates) = self.by_predicate.get(&first) else { return Vec::new() };
        candidates.iter().copied().filter(|&t| rest.iter().all(|&p| self.tables[t as usize].column(p).is_some())).collect()
    }

    fn meta(&self, table: TableId) -> &TableMeta { &self.tables[table as usize].meta }

    fn exact_value_counts(&self, table: TableId, predicate: TermId) -> Option<&[(TermId, u64)]> {
        self.tables.get(table as usize)?.column(predicate)?.exact_counts()
    }

    fn covers_all_subjects(&self, predicate: TermId) -> bool { self.covered.contains(&predicate) }

    fn member(&self, table: TableId, subject: TermId) -> bool {
        let t = &self.tables[table as usize];
        match &t.bits {
            Some(bits) => {
                let Some(k) = subject.0.checked_sub(t.first) else { return false };
                bits.get((k / 64) as usize).is_some_and(|w| w >> (k % 64) & 1 == 1)
            }
            None => {
                let i = t.subjects.partition_point(subject.0);
                i < t.subjects.len() && t.subjects.get(i) == subject.0
            }
        }
    }

    fn scan<'a>(&'a self, table: TableId, predicates: &[TermId], ranges: &[Option<(TermId, TermId)>]) -> Box<dyn TableScan + 'a> {
        let t = &self.tables[table as usize];
        let columns = predicates.iter().map(|&p| t.column(p).expect("scan of a predicate that is not a column")).collect();
        let ranges = (0..predicates.len()).map(|i| ranges.get(i).copied().flatten()).collect();
        Box::new(Scan { table: t, columns, ranges, next: 0, counters: ScanCounters::default(), picked: vec![Vec::new(); predicates.len()], pending: None, scratch: Vec::with_capacity(BLOCK), carry: None })
    }
}

struct Scan<'a> {
    table: &'a Table,
    columns: Vec<&'a Column>,
    ranges: Vec<Option<(TermId, TermId)>>,
    next: usize,
    counters: ScanCounters,
    /// This subject's values per requested column, after the ranges.
    picked: Vec<Vec<TermId>>,
    /// A subject whose combinations did not fit the last batch: its index and the next combination (an odometer
    /// over `picked`, the last column varying fastest). A subject's rows may therefore span batches, so a huge
    /// product never makes one huge batch.
    pending: Option<(usize, Vec<usize>)>,
    /// A decoded block, reused across batches.
    scratch: Vec<u64>,
    /// Dense scans: a filtered block whose rows did not all fit the last batch (block, remaining positions).
    carry: Option<(usize, Vec<u32>)>,
}

impl Scan<'_> {
    /// Loads subject `i`'s values into `picked`; whether it has at least one combination.
    fn load(&mut self, i: usize) -> bool {
        self.counters.subjects_scanned += 1;
        self.counters.bytes_read += 8;
        for (c, col) in self.columns.iter().enumerate() {
            let (a, b) = col.span(i);
            self.counters.values_read += (b - a) as u64;
            self.counters.bytes_read += 8 + 8 * (b - a) as u64;
            let picked = &mut self.picked[c];
            picked.clear();
            let vals = (a..b).map(|k| col.value(k));
            match self.ranges[c] {
                Some((lo, hi)) => picked.extend(vals.filter(|v| *v >= lo && *v < hi)),
                None => picked.extend(vals),
            }
            if picked.is_empty() { return false }
        }
        true
    }
}

impl TableScan for Scan<'_> {
    fn next_batch(&mut self) -> Option<Result<TableBatch, StorageError>> {
        let n = self.table.subjects.len();
        if self.pending.is_none() && self.columns.iter().all(|c| c.dense()) { return self.next_dense_batch() }
        if self.pending.is_none() && self.next >= n { return None }
        let k = self.columns.len();
        let mut out = TableBatch { subjects: Vec::with_capacity(TABLE_BATCH_ROWS), values: (0..k).map(|_| Vec::with_capacity(TABLE_BATCH_ROWS)).collect() };
        'subjects: while out.len() < TABLE_BATCH_ROWS {
            let (i, mut idx) = match self.pending.take() {
                Some(p) => p,
                None => {
                    if self.next >= n { break }
                    let i = self.next;
                    self.next += 1;
                    // Fast path: every requested column has exactly one value for this subject (most cells in a
                    // well-filled table), so the subject yields at most one row and nothing is copied twice.
                    if self.columns.iter().all(|col| { let (a, b) = col.span(i); b - a == 1 }) {
                        self.counters.subjects_scanned += 1;
                        self.counters.values_read += k as u64;
                        self.counters.bytes_read += 8 + 16 * k as u64;
                        for (c, col) in self.columns.iter().enumerate() {
                            let v = col.value(col.span(i).0);
                            if let Some((lo, hi)) = self.ranges[c] && !(v >= lo && v < hi) {
                                // undo the values pushed for this subject's earlier columns
                                for done in &mut out.values[..c] { done.pop(); }
                                continue 'subjects;
                            }
                            out.values[c].push(v);
                        }
                        out.subjects.push(TermId(self.table.subjects.get(i)));
                        self.counters.rows_emitted += 1;
                        continue;
                    }
                    if !self.load(i) { continue }
                    (i, vec![0usize; k])
                }
            };
            let subject = TermId(self.table.subjects.get(i));
            loop {
                out.subjects.push(subject);
                for (c, &k) in idx.iter().enumerate() { out.values[c].push(self.picked[c][k]) }
                self.counters.rows_emitted += 1;
                // advance the odometer; done when it wraps
                let mut c = idx.len();
                let wrapped = loop {
                    if c == 0 { break true }
                    c -= 1;
                    idx[c] += 1;
                    if idx[c] < self.picked[c].len() { break false }
                    idx[c] = 0;
                };
                if wrapped { break }
                if out.len() >= TABLE_BATCH_ROWS { self.pending = Some((i, idx)); break }
            }
        }
        if out.is_empty() { return None }
        Some(Ok(out))
    }

    fn counters(&self) -> ScanCounters { self.counters }
}

impl Scan<'_> {
    /// Every requested column is dense: subject `i`'s row is `values[c][i]`, so a batch is a block of subjects
    /// filtered column by column (ranged columns first, into a selection vector) and then gathered. Same rows,
    /// order and counters as the per-subject path.
    fn next_dense_batch(&mut self) -> Option<Result<TableBatch, StorageError>> {
        let n = self.table.subjects.len();
        let k = self.columns.len();
        let mut out = TableBatch { subjects: Vec::with_capacity(TABLE_BATCH_ROWS), values: (0..k).map(|_| Vec::with_capacity(TABLE_BATCH_ROWS)).collect() };
        // Fill the batch from successive blocks: a selective range keeps a few rows per block, and many tiny batches
        // cost more downstream than the scan itself. A block that does not fit is carried to the next call.
        while out.len() < TABLE_BATCH_ROWS {
            let (blk, sel) = match self.carry.take() {
                Some(c) => c,
                None => {
                    if self.next >= n { break }
                    let (lo, hi) = (self.next, (self.next + TABLE_BATCH_ROWS).min(n));
                    self.next = hi;
                    self.counters.subjects_scanned += (hi - lo) as u64;
                    self.counters.values_read += (hi - lo) as u64 * k as u64;
                    self.counters.bytes_read += (hi - lo) as u64 * (8 + 16 * k as u64);
                    let mut sel: Vec<u32> = (0..(hi - lo) as u32).collect();
                    // scan blocks start at multiples of TABLE_BATCH_ROWS, which is the packing block
                    let blk = lo / BLOCK;
                    for (c, col) in self.columns.iter().enumerate() {
                        let Some((a, b)) = self.ranges[c] else { continue };
                        col.values.select_in_range(blk, a.0, b.0, &mut self.scratch, &mut sel);
                        if sel.is_empty() { break }
                    }
                    if sel.is_empty() { continue }
                    (blk, sel)
                }
            };
            let take = sel.len().min(TABLE_BATCH_ROWS - out.len());
            // gather from decoded blocks: one sequential decode per column beats a random `get` per row
            let scratch = &mut self.scratch;
            let mut gather = |p: &PackedIds, into: &mut Vec<TermId>| {
                p.decode_block(blk, scratch);
                into.extend(sel[..take].iter().map(|&r| TermId(scratch[r as usize])));
            };
            gather(&self.table.subjects, &mut out.subjects);
            for (col, into) in self.columns.iter().zip(out.values.iter_mut()) { gather(&col.values, into) }
            if take < sel.len() { self.carry = Some((blk, sel[take..].to_vec())) }
        }
        if out.is_empty() { return None }
        self.counters.rows_emitted += out.len() as u64;
        Some(Ok(out))
    }
}

/// A view with wide tables attached: every read goes to `inner`, and `wide_tables` returns `tables`. The tables must
/// have been built from `inner` itself (same contents), which is the caller's promise; this is how embedded use and
/// the A/B harness get tables before the disk format carries them. DiskSnapshot::with_tables
/// installs a Resident reservation; in-memory callers can opt into the same reservation.
pub struct WithTables<S> { inner: S, tables: WideTables, _resident: Option<Reservation> }

impl<S: Snapshot> WithTables<S> {
    /// Inspect only the fixed header before reserving memory. Missing, old and stale catalogs are optional.
    pub(crate) fn sidecar_charge(inner: &S, dir: &std::path::Path, base: [u8; 32], options: BuildOptions)
        -> Result<(Option<usize>, &'static str), StorageError> {
        use std::io::Read;
        let rdf_type = inner.lookup(&triplelight_rdf::Term::from(
            triplelight_rdf::NamedNode::new("http://www.w3.org/1999/02/22-rdf-syntax-ns#type").expect("valid IRI")))?;
        let mut file = match std::fs::File::open(dir.join(TABLE_FILE)) {
            Ok(file) => file,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok((None, "no-sidecar")),
            Err(e) => return Err(e),
        };
        let mut header = [0u8; 72];
        if file.read_exact(&mut header).is_err() { return Ok((None, "damaged")) }
        if &header[..8] != TABLE_FILE_MAGIC || header[8..40] != base { return Ok((None, "no-sidecar")) }
        let value = |at: usize| u64::from_le_bytes(header[at..at + 8].try_into().expect("fixed header"));
        if value(40) != options.min_fill.to_bits() || value(48) != options.min_share.to_bits()
            || value(56) != rdf_type.map_or(0, |t| t.0) { return Ok((None, "no-sidecar")) }
        let Some(charge) = usize::try_from(value(64)).ok().filter(|&n| n > 0) else { return Ok((None, "damaged")) };
        let len = usize::try_from(file.metadata()?.len()).map_err(|_| std::io::Error::new(
            std::io::ErrorKind::InvalidData, "table file too large"))?;
        if len > charge.saturating_add(16 * 1024 * 1024) { return Ok((None, "damaged")) }
        Ok((Some(charge), "loaded"))
    }

    /// Load an already materialized catalog. A server open never builds or writes one.
    pub(crate) fn load_sidecar_or_inner(inner: S, dir: &std::path::Path, base: [u8; 32], options: BuildOptions)
        -> Result<Result<Self, (S, &'static str)>, StorageError> {
        let rdf_type = inner.lookup(&triplelight_rdf::Term::from(
            triplelight_rdf::NamedNode::new("http://www.w3.org/1999/02/22-rdf-syntax-ns#type").expect("valid IRI")))?;
        let file = match std::fs::File::open(dir.join(TABLE_FILE)) {
            Ok(file) => file,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Err((inner, "no-sidecar"))),
            Err(e) => return Err(e),
        };
        let len = usize::try_from(file.metadata()?.len()).map_err(|_| std::io::Error::new(
            std::io::ErrorKind::InvalidData, "table file too large"))?;
        match WideTables::decode(std::io::BufReader::new(file), len, base, options, rdf_type) {
            Ok(Some((tables, charge))) if tables.resident_charge_bytes() == charge =>
                Ok(Ok(WithTables { inner, tables, _resident: None })),
            Ok(None) => Ok(Err((inner, "no-sidecar"))),
            _ => Ok(Err((inner, "damaged"))),
        }
    }

    /// Recover the base snapshot when an optional table catalog cannot fit.
    pub fn into_inner(self) -> S { self.inner }
    /// Catalog size for diagnostics, without exposing the mutable access-path representation.
    pub fn table_count(&self) -> usize { self.tables.len() }
    pub fn table_bytes(&self) -> u64 { self.tables.bytes() }
    pub fn resident_charge_bytes(&self) -> usize { self.tables.resident_charge_bytes() }
    pub fn table_triples(&self) -> u64 { self.tables.table_triples() }
    pub fn view_triples(&self) -> u64 { self.tables.view_triples() }

    /// Builds the tables of `inner` (two SPO scans) and attaches them.
    pub fn build(inner: S, options: BuildOptions) -> Result<Self, StorageError> {
        let rdf_type = inner.lookup(&triplelight_rdf::Term::from(
            triplelight_rdf::NamedNode::new("http://www.w3.org/1999/02/22-rdf-syntax-ns#type").expect("valid IRI")))?;
        let tables = WideTables::build(&inner, rdf_type, options)?;
        Ok(WithTables { inner, tables, _resident: None })
    }
}

/// How `WithTables::open` got its tables.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TablesSource {
    /// Read from the base's `tables.v1`.
    Loaded,
    /// Built (why: `reason`), then written to `tables.v1` for the next open.
    Built { reason: Rebuild },
    /// Built (why: `reason`), but `tables.v1` could not be written (a read-only base): they live for this open only.
    BuiltUnsaved { reason: Rebuild },
}

/// Why `WithTables::open` built the tables instead of reading them.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Rebuild {
    /// No `tables.v1` beside the base.
    Missing,
    /// A `tables.v1` for another base, other build options or another `rdf:type` ID.
    Stale,
    /// A `tables.v1` that failed its checksum or shape checks. The tables are derived from the base (every triple
    /// is still in its indexes), so damage here costs a rebuild, never the open; callers should log it.
    Damaged,
}

impl<S: Snapshot> WithTables<S> {
    /// `inner` with its tables, kept in `dir/tables.v1`: read from that file when it was written for `base` (an
    /// identity of `inner`'s contents, such as a disk base's manifest SHA-256), these build options and this
    /// `rdf:type` ID, else built and, when `persist`, written there (temp file, fsync, rename, directory fsync). With
    /// `persist` false (a read-only store, which promises never to write to its directory) nothing is written and
    /// built tables are `BuiltUnsaved`. Only a failure to read `inner` itself is an error. `DiskSnapshot::with_tables`
    /// is the disk base's entry point.
    pub fn open_persisted(inner: S, dir: &std::path::Path, base: [u8; 32], options: BuildOptions, persist: bool) -> Result<(Self, TablesSource), StorageError> {
        let rdf_type = inner.lookup(&triplelight_rdf::Term::from(
            triplelight_rdf::NamedNode::new("http://www.w3.org/1999/02/22-rdf-syntax-ns#type").expect("valid IRI")))?;
        let reason = match std::fs::File::open(dir.join(TABLE_FILE)) {
            Ok(file) => {
                let len = usize::try_from(file.metadata()?.len()).map_err(|_| std::io::Error::new(
                    std::io::ErrorKind::InvalidData, "table file too large"))?;
                match WideTables::decode(std::io::BufReader::new(file), len, base, options, rdf_type) {
                Ok(Some((tables, charge))) if tables.resident_charge_bytes() == charge =>
                    return Ok((WithTables { inner, tables, _resident: None }, TablesSource::Loaded)),
                Ok(Some(_)) => Rebuild::Damaged,
                Ok(None) => Rebuild::Stale,
                Err(_) => Rebuild::Damaged,
                }
            }
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Rebuild::Missing,
            Err(_) => Rebuild::Damaged,
        };
        let tables = WideTables::build(&inner, rdf_type, options)?;
        if !persist { return Ok((WithTables { inner, tables, _resident: None }, TablesSource::BuiltUnsaved { reason })) }
        // The decoder's vector capacities define the runtime charge. Derive it from that exact representation
        // before writing the header; the offline builder can use a separate, larger build budget.
        let charge = {
            let provisional = tables.encode(base, options, rdf_type, usize::MAX);
            let (decoded, _) = WideTables::decode(std::io::Cursor::new(&provisional), provisional.len(), base, options, rdf_type)?
                .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::InvalidData, "table identity changed"))?;
            decoded.resident_charge_bytes()
        };
        let source = match write_atomically(dir, &tables.encode(base, options, rdf_type, charge)) {
            Ok(()) => TablesSource::Built { reason },
            Err(_) => TablesSource::BuiltUnsaved { reason },
        };
        Ok((WithTables { inner, tables, _resident: None }, source))
    }

    /// Keep the catalog charged to the base's Resident pool for this wrapper's lifetime.
    pub fn reserve_resident(&mut self, memory: &Arc<MemoryManager>) -> Result<(), StorageError> {
        if self._resident.is_some() { return Ok(()) }
        let bytes = self.resident_charge_bytes();
        let hold = memory.reserve(Pool::Resident, bytes).map_err(|e| {
            std::io::Error::new(std::io::ErrorKind::OutOfMemory,
                format!("wide table catalog needs {bytes} resident bytes; available {}", e.available))
        })?;
        self._resident = Some(hold);
        Ok(())
    }

    /// Retain a reservation taken before construction, releasing the unused upper-bound bytes.
    pub(crate) fn retain_precharged(&mut self, mut hold: Reservation) -> Result<(), StorageError> {
        let bytes = self.resident_charge_bytes();
        if bytes > hold.bytes() {
            hold.try_grow(bytes - hold.bytes()).map_err(|e| std::io::Error::new(
                std::io::ErrorKind::OutOfMemory,
                format!("wide table catalog needs {bytes} resident bytes; available {}", e.available),
            ))?;
        } else {
            hold.shrink(hold.bytes() - bytes);
        }
        self._resident = Some(hold);
        Ok(())
    }
}

/// Writes `bytes` as `dir/tables.v1`: a temporary file, fsynced, renamed over it, then the directory fsynced.
fn write_atomically(dir: &std::path::Path, bytes: &[u8]) -> std::io::Result<()> {
    use std::io::Write;
    // A crash between create and rename leaves a temporary file: remove any before writing a new one.
    for entry in std::fs::read_dir(dir)?.flatten() {
        if entry.file_name().to_string_lossy().starts_with(&format!(".{TABLE_FILE}.tmp-")) { let _ = std::fs::remove_file(entry.path()); }
    }
    let tmp = dir.join(format!(".{TABLE_FILE}.tmp-{}", std::process::id()));
    let written = (|| {
        let mut f = std::fs::File::create(&tmp)?;
        f.write_all(bytes)?;
        f.sync_all()?;
        std::fs::rename(&tmp, dir.join(TABLE_FILE))?;
        std::fs::File::open(dir)?.sync_all()
    })();
    if written.is_err() { let _ = std::fs::remove_file(&tmp); }
    written
}

impl<S: Snapshot> crate::Dictionary for WithTables<S> {
    fn lookup(&self, term: &triplelight_rdf::Term) -> Result<Option<TermId>, StorageError> { self.inner.lookup(term) }
    fn resolve(&self, id: TermId) -> Result<triplelight_rdf::Term, StorageError> { self.inner.resolve(id) }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(triplelight_rdf::TermRef<'_>)) -> Result<(), StorageError> { self.inner.with_term(id, f) }
    fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, triplelight_rdf::TermRef<'_>)) -> Result<(), StorageError> { self.inner.with_terms(ids, f) }
    fn literal_text_bound(&self, text: &str, strict: bool) -> Result<Option<TermId>, StorageError> { self.inner.literal_text_bound(text, strict) }
    #[cfg(feature = "rdf-12")]
    fn triple_term_parts(&self, id: TermId) -> Result<Option<[TermId; 3]>, StorageError> { self.inner.triple_term_parts(id) }
}

impl<S: Snapshot> Snapshot for WithTables<S> {
    fn is_immutable_default_base(&self) -> bool { self.inner.is_immutable_default_base() }
    fn persisted_stats(&self) -> Option<crate::PersistedStats> { self.inner.persisted_stats() }
    fn scan<'a>(&'a self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<triplelight_core::model::TripleBatch, StorageError>> + 'a> { self.inner.scan(perm, prefix) }
    fn scan_for_stats(&self) -> Box<dyn Iterator<Item = Result<triplelight_core::model::TripleBatch, StorageError>> + '_> { self.inner.scan_for_stats() }
    fn first_keys(&self, perm: Perm) -> Result<Vec<TermId>, StorageError> { self.inner.first_keys(perm) }
    fn prefetch(&self, probes: &[(Perm, &[TermId])], depth: usize) -> usize { self.inner.prefetch(probes, depth) }
    fn scan_from<'a>(&'a self, perm: Perm, prefix: &[TermId], from: TermId) -> Box<dyn Iterator<Item = Result<triplelight_core::model::TripleBatch, StorageError>> + 'a> { self.inner.scan_from(perm, prefix, from) }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { self.inner.count(perm, prefix) }
    // forward the cursor too: the default would wrap `self` statelessly and lose `inner`'s cursor (#349)
    fn probe(&self, perm: Perm) -> Box<dyn triplelight_core::storage::Probe + '_> { self.inner.probe(perm) }
    fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> { self.inner.seek(perm, prefix, target) }
    fn matching_rows(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 3]]> { self.inner.matching_rows(perm, prefix) }
    fn matching_tail(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 2]]> { self.inner.matching_tail(perm, prefix) }
    fn has_rdf12_terms(&self) -> bool { self.inner.has_rdf12_terms() }
    fn text_candidates(&self, tokens: &[&str], limit: usize) -> Option<triplelight_core::storage::TextCandidates> { self.inner.text_candidates(tokens, limit) }
    fn object_memo(&self) -> Option<&triplelight_core::storage::ObjectMemo> { self.inner.object_memo() }
    fn wide_tables(&self) -> Option<&dyn TableCatalog> { (!self.tables.is_empty()).then_some(&self.tables) }
    fn base_memory(&self) -> Option<(usize, usize, usize)> { self.inner.base_memory() }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::MemorySnapshot;
    use crate::Dictionary;
    use crate::memory_manager::{MemoryManager, Pool};
    use triplelight_rdf::{Literal, NamedNode, Term, Triple};

    fn iri(s: &str) -> NamedNode { NamedNode::new(format!("urn:{s}")).unwrap() }
    const TYPE: &str = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type";

    fn data() -> MemorySnapshot { data_with(Vec::new()) }

    #[test]
    fn resident_catalog_refuses_when_it_cannot_fit_and_releases_its_hold() {
        let mut wide = WithTables::build(data(), BuildOptions { min_fill: 0.6, min_share: 0.0 }).unwrap();
        assert!(wide.table_count() > 0);
        let bytes = wide.resident_charge_bytes();
        let too_small = MemoryManager::new(bytes - 1);
        assert_eq!(wide.reserve_resident(&too_small).unwrap_err().kind(), std::io::ErrorKind::OutOfMemory);
        assert_eq!(too_small.used(Pool::Resident), 0);
        let budget = MemoryManager::new(bytes);
        wide.reserve_resident(&budget).unwrap();
        assert_eq!(budget.used(Pool::Resident), bytes);
        drop(wide);
        assert_eq!(budget.used(Pool::Resident), 0);
    }

    fn data_with(extra: Vec<Triple>) -> MemorySnapshot {
        let ty = NamedNode::new(TYPE).unwrap();
        let mut t = Vec::new();
        // 40 reviews: product + date, review 0 has two products (multi-valued), review 1 has no date
        for i in 0..40 {
            let r = iri(&format!("review{i}"));
            t.push(Triple::new(r.clone(), ty.clone(), iri("Review")));
            t.push(Triple::new(r.clone(), iri("reviewFor"), iri(&format!("product{}", i % 7))));
            if i == 0 { t.push(Triple::new(r.clone(), iri("reviewFor"), iri("product99"))) }
            if i != 1 { t.push(Triple::new(r.clone(), iri("date"), Literal::new_simple_literal(format!("2008-01-{:02}", i % 28 + 1)))) }
        }
        // 10 offers in another table, and 3 untyped subjects with the same predicates
        for i in 0..10 {
            let o = iri(&format!("offer{i}"));
            t.push(Triple::new(o.clone(), ty.clone(), iri("Offer")));
            t.push(Triple::new(o.clone(), iri("reviewFor"), iri(&format!("product{}", i % 3))));
            t.push(Triple::new(o.clone(), iri("date"), Literal::new_simple_literal("2008-02-01")));
        }
        for i in 0..3 {
            let u = iri(&format!("loose{i}"));
            t.push(Triple::new(u.clone(), iri("reviewFor"), iri("product1")));
            t.push(Triple::new(u.clone(), iri("date"), Literal::new_simple_literal("2008-03-01")));
        }
        t.extend(extra);
        MemorySnapshot::from_triples(t)
    }

    /// The star ?s <reviewFor> ?p . ?s <date> ?d over the indexes, as a sorted bag of (s, p, d).
    fn star_by_indexes(snap: &MemorySnapshot, p1: TermId, p2: TermId, keep: impl Fn(TermId) -> bool) -> Vec<[TermId; 3]> {
        let mut out = Vec::new();
        for b in snap.scan(Perm::Pso, &[p1]) {
            let b = b.unwrap();
            for i in 0..b.len() {
                let (s, o1) = (b.cols[1][i], b.cols[2][i]);
                if !keep(s) { continue }
                for b2 in snap.scan(Perm::Spo, &[s, p2]) {
                    let b2 = b2.unwrap();
                    for &o2 in &b2.cols[2] { out.push([s, o1, o2]) }
                }
            }
        }
        out.sort();
        out
    }

    #[test]
    fn union_of_tables_plus_residual_equals_the_bgp_as_bags() {
        let snap = data();
        let ty = snap.lookup(&Term::from(NamedNode::new(TYPE).unwrap())).unwrap();
        let wide = WideTables::build(&snap, ty, BuildOptions { min_fill: 0.6, min_share: 0.0 }).unwrap();
        assert_eq!(wide.len(), 2, "Review and Offer");
        // the untyped `loose` subjects have reviewFor and date but no table, so neither predicate is covered
        let (rf, dt) = (snap.lookup(&iri("reviewFor").into()).unwrap().unwrap(), snap.lookup(&iri("date").into()).unwrap().unwrap());
        assert!(wide.has_predicate(rf) && wide.has_predicate(dt));
        assert!(!wide.has_predicate(TermId(u64::MAX)));
        assert!(!wide.covers_all_subjects(rf) && !wide.covers_all_subjects(dt));
        let p1 = snap.lookup(&iri("reviewFor").into()).unwrap().unwrap();
        let p2 = snap.lookup(&iri("date").into()).unwrap().unwrap();
        let tables = wide.tables_with(&[p1, p2]);
        assert_eq!(tables.len(), 2);
        let mut got = Vec::new();
        for &t in &tables {
            let mut scan = wide.scan(t, &[p1, p2], &[None, None]);
            while let Some(b) = scan.next_batch() {
                let b = b.unwrap();
                for r in 0..b.len() { got.push([b.subjects[r], b.values[0][r], b.values[1][r]]) }
            }
            let c = scan.counters();
            assert!(c.rows_emitted > 0 && c.subjects_scanned == wide.meta(t).subjects);
        }
        // residual: subjects in no selected table
        got.extend(star_by_indexes(&snap, p1, p2, |s| !tables.iter().any(|&t| wide.member(t, s))));
        got.sort();
        assert_eq!(got, star_by_indexes(&snap, p1, p2, |_| true), "tables + residual must equal the BGP as a bag");
        // review0 has two products, so two rows; review1 has no date, so none
        let r0 = snap.lookup(&iri("review0").into()).unwrap().unwrap();
        let r1 = snap.lookup(&iri("review1").into()).unwrap().unwrap();
        assert_eq!(got.iter().filter(|r| r[0] == r0).count(), 2);
        assert_eq!(got.iter().filter(|r| r[0] == r1).count(), 0);
    }

    #[test]
    fn an_empty_catalog_is_absent_from_the_snapshot() {
        let wide = WithTables::build(MemorySnapshot::from_triples(Vec::new()), BuildOptions::default()).unwrap();
        assert_eq!(wide.table_count(), 0);
        assert!(wide.wide_tables().is_none());
    }

    #[test]
    fn ranges_filter_values_before_expansion_and_predicates_may_repeat() {
        let snap = data();
        let ty = snap.lookup(&Term::from(NamedNode::new(TYPE).unwrap())).unwrap();
        let wide = WideTables::build(&snap, ty, BuildOptions { min_fill: 0.6, min_share: 0.0 }).unwrap();
        let p1 = snap.lookup(&iri("reviewFor").into()).unwrap().unwrap();
        let t = wide.tables_with(&[p1])[0];
        // ?s <reviewFor> ?a . ?s <reviewFor> ?b on review0: 2 x 2 = 4 rows
        let mut scan = wide.scan(t, &[p1, p1], &[None, None]);
        let mut rows = 0;
        let r0 = snap.lookup(&iri("review0").into()).unwrap().unwrap();
        while let Some(b) = scan.next_batch() { rows += b.unwrap().subjects.iter().filter(|s| **s == r0).count() }
        assert_eq!(rows, 4);
        // an empty range keeps nothing
        let mut scan = wide.scan(t, &[p1], &[Some((TermId(0), TermId(0)))]);
        let mut n = 0;
        while let Some(b) = scan.next_batch() { n += b.unwrap().len() }
        assert_eq!(n, 0);
    }

    #[test]
    fn dense_columns_drop_offsets_and_scan_by_blocks_with_the_same_rows_and_counters() {
        // 2500 single-valued reviews (three blocks) plus one with two products, in a second type so that the
        // first table is dense and the second is not
        let ty = NamedNode::new(TYPE).unwrap();
        let mut t = Vec::new();
        for i in 0..2500 {
            let r = iri(&format!("r{i:05}"));
            t.push(Triple::new(r.clone(), ty.clone(), iri("Dense")));
            t.push(Triple::new(r.clone(), iri("reviewFor"), iri(&format!("product{}", i % 13))));
            t.push(Triple::new(r.clone(), iri("date"), Literal::new_simple_literal(format!("2008-{:02}-01", i % 12 + 1))));
        }
        t.push(Triple::new(iri("m"), ty.clone(), iri("Multi")));
        t.push(Triple::new(iri("m"), iri("reviewFor"), iri("product1")));
        t.push(Triple::new(iri("m"), iri("reviewFor"), iri("product2")));
        t.push(Triple::new(iri("m"), iri("date"), Literal::new_simple_literal("2008-05-01")));
        let snap = MemorySnapshot::from_triples(t);
        let tyid = snap.lookup(&Term::from(ty)).unwrap();
        let wide = WideTables::build(&snap, tyid, BuildOptions { min_fill: 0.0, min_share: 0.0 }).unwrap();
        let (p1, p2) = (snap.lookup(&iri("reviewFor").into()).unwrap().unwrap(), snap.lookup(&iri("date").into()).unwrap().unwrap());
        let tables = wide.tables_with(&[p1, p2]);
        assert_eq!(tables.len(), 2);
        let dense: Vec<bool> = tables.iter().map(|&t| wide.tables[t as usize].columns.iter().all(Column::dense)).collect();
        assert_eq!(dense.iter().filter(|d| **d).count(), 1, "one dense table, one with a multi-valued column");
        // a date range by ID: the IDs of the March..June literals
        let mut dates: Vec<TermId> = (3..=6).map(|m| snap.lookup(&Literal::new_simple_literal(format!("2008-{m:02}-01")).into()).unwrap().unwrap()).collect();
        dates.sort();
        let (lo, hi) = (dates[0], TermId(dates[3].0 + 1));
        let keep = |d: TermId| d >= lo && d < hi;
        for (&t, &is_dense) in tables.iter().zip(&dense) {
            let mut got = Vec::new();
            let mut scan = wide.scan(t, &[p1, p2], &[None, Some((lo, hi))]);
            while let Some(b) = scan.next_batch() {
                let b = b.unwrap();
                assert!(b.len() <= TABLE_BATCH_ROWS);
                for r in 0..b.len() { got.push([b.subjects[r], b.values[0][r], b.values[1][r]]) }
            }
            assert!(got.windows(2).all(|w| w[0][0] <= w[1][0]), "subjects ascending");
            let mut want: Vec<[TermId; 3]> = star_by_indexes(&snap, p1, p2, |s| wide.member(t, s)).into_iter().filter(|r| keep(r[2])).collect();
            want.sort();
            let mut sorted = got.clone();
            sorted.sort();
            assert_eq!(sorted, want, "dense={is_dense}");
            let c = scan.counters();
            let n = wide.meta(t).subjects;
            assert_eq!((c.subjects_scanned, c.values_read, c.rows_emitted), (n, if is_dense { 2 * n } else { c.values_read }, got.len() as u64));
            if is_dense { assert!(wide.meta(t).columns.iter().map(|c| c.bytes).sum::<u64>() < 2 * n * 8, "packed, no offsets") }
        }
        // unfiltered, a dense scan fills every batch (blocks carried across batches) and loses no row
        let t = tables[dense.iter().position(|d| *d).unwrap()];
        let mut scan = wide.scan(t, &[p1, p2], &[None, None]);
        let mut sizes = Vec::new();
        let mut subjects = Vec::new();
        while let Some(b) = scan.next_batch() { let b = b.unwrap(); sizes.push(b.len()); subjects.extend(b.subjects) }
        assert_eq!(sizes, vec![1024, 1024, 452]);
        assert!(subjects.windows(2).all(|w| w[0] < w[1]) && subjects.len() == 2500);
        // with a range, batches are still full: only the last one may be short
        let mut scan = wide.scan(t, &[p1, p2], &[None, Some((lo, hi))]);
        let sizes: Vec<usize> = std::iter::from_fn(|| scan.next_batch()).map(|b| b.unwrap().len()).collect();
        let total: usize = sizes.iter().sum();
        assert!(total > 0 && sizes.len() == total.div_ceil(TABLE_BATCH_ROWS), "{sizes:?}");
    }

    #[test]
    fn a_large_product_spans_batches_without_losing_rows() {
        let ty = NamedNode::new(TYPE).unwrap();
        let mut t = vec![Triple::new(iri("x"), ty.clone(), iri("T"))];
        for i in 0..40 { t.push(Triple::new(iri("x"), iri("a"), iri(&format!("a{i}")))) }
        for i in 0..40 { t.push(Triple::new(iri("x"), iri("b"), iri(&format!("b{i}")))) }
        let snap = MemorySnapshot::from_triples(t);
        let wide = WithTables::build(snap, BuildOptions { min_fill: 0.0, min_share: 0.0 }).unwrap();
        let (a, b) = (wide.lookup(&iri("a").into()).unwrap().unwrap(), wide.lookup(&iri("b").into()).unwrap().unwrap());
        let tbl = wide.tables.tables_with(&[a, b])[0];
        let mut scan = wide.tables.scan(tbl, &[a, b], &[None, None]);
        let (mut rows, mut batches, mut seen) = (0, 0, std::collections::HashSet::new());
        while let Some(batch) = scan.next_batch() {
            let batch = batch.unwrap();
            assert!(batch.len() <= TABLE_BATCH_ROWS);
            for r in 0..batch.len() { assert!(seen.insert((batch.values[0][r], batch.values[1][r]))) }
            rows += batch.len(); batches += 1;
        }
        assert_eq!((rows, batches), (1600, 2), "40 x 40 combinations, each once, over two batches");
        assert!(wide.tables.covers_all_subjects(a) && wide.tables.covers_all_subjects(b), "x is the only subject with a and b, and it is in a table");
        assert!(wide.wide_tables().is_some());
    }

    #[test]
    fn sparse_or_small_groups_and_untyped_subjects_get_no_table() {
        let snap = data();
        let ty = snap.lookup(&Term::from(NamedNode::new(TYPE).unwrap())).unwrap();
        let wide = WideTables::build(&snap, ty, BuildOptions { min_fill: 0.6, min_share: 0.5 }).unwrap();
        assert_eq!(wide.len(), 1, "only Review holds half of the triples");
        let loose = snap.lookup(&iri("loose0").into()).unwrap().unwrap();
        assert!(!(0..wide.len() as TableId).any(|t| wide.member(t, loose)));
        assert!(WideTables::build(&snap, None, BuildOptions::default()).unwrap().is_empty());
    }

    /// Every table's meta, membership and full scan (all columns, rows, order, counters), for comparing two catalogs.
    fn catalog_view(w: &WideTables, subjects: &[TermId]) -> Vec<String> {
        let mut out = vec![format!("{} {} {:?}", w.len(), w.triples, { let mut c: Vec<_> = w.covered.iter().collect(); c.sort(); c })];
        for t in 0..w.len() as TableId {
            let meta = w.meta(t).clone();
            out.push(format!("{meta:?} {:?}", subjects.iter().map(|&s| w.member(t, s)).collect::<Vec<_>>()));
            let preds: Vec<TermId> = meta.columns.iter().map(|c| c.predicate).collect();
            let mut scan = w.scan(t, &preds, &[]);
            while let Some(b) = scan.next_batch() { let b = b.unwrap(); out.push(format!("{:?} {:?}", b.subjects, b.values)) }
            out.push(format!("{:?}", scan.counters()));
        }
        out
    }

    /// A fresh, empty directory for one test's `tables.v1`.
    fn table_dir(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("tl-tables-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }
    const BASE: [u8; 32] = [7; 32];

    /// The first open builds the tables and writes `tables.v1`; the next reads them back identical (meta, membership,
    /// every scan with its counters); a damaged file costs a rebuild, never the open.
    #[test]
    fn persisted_tables_read_back_identical_and_damage_only_rebuilds() {
        let dir = table_dir("roundtrip");
        let options = BuildOptions { min_fill: 0.6, min_share: 0.0 };
        let (built, source) = WithTables::open_persisted(data(), &dir, BASE, options, true).unwrap();
        assert_eq!(source, TablesSource::Built { reason: Rebuild::Missing });
        assert!(built.table_count() > 0);
        let subjects: Vec<TermId> = built.first_keys(Perm::Spo).unwrap();
        let want = catalog_view(&built.tables, &subjects);
        let date = built.lookup(&Term::NamedNode(iri("date"))).unwrap().unwrap();
        let histograms = |tables: &WideTables| {
            tables.tables_with(&[date]).into_iter().map(|table| {
                tables.exact_value_counts(table, date).unwrap().to_vec()
            }).collect::<Vec<_>>()
        };
        let want_histograms = histograms(&built.tables);
        let (loaded, source) = WithTables::open_persisted(data(), &dir, BASE, options, true).unwrap();
        assert_eq!(source, TablesSource::Loaded);
        assert_eq!(catalog_view(&loaded.tables, &subjects), want);
        assert_eq!(histograms(&loaded.tables), want_histograms);
        // other build options: rebuilt (and rewritten), not loaded
        let (_, source) = WithTables::open_persisted(data(), &dir, BASE, BuildOptions { min_fill: 0.5, min_share: 0.0 }, true).unwrap();
        assert_eq!(source, TablesSource::Built { reason: Rebuild::Stale });
        let (_, source) = WithTables::open_persisted(data(), &dir, BASE, options, true).unwrap();
        assert_eq!(source, TablesSource::Built { reason: Rebuild::Stale }, "the file now holds the 0.5 tables");
        let bytes = std::fs::read(dir.join(TABLE_FILE)).unwrap();
        // A flipped byte anywhere: the open still succeeds, the tables are rebuilt and identical, and the indexes
        // answer as before. Identity fields are classified as stale before the checksum is checked.
        let triples = loaded.count(Perm::Spo, &[]).unwrap();
        for at in [0, 9, 40, bytes.len() / 2, bytes.len() - 1] {
            let mut bad = bytes.clone();
            bad[at] ^= 0x10;
            std::fs::write(dir.join(TABLE_FILE), &bad).unwrap();
            let (again, source) = WithTables::open_persisted(data(), &dir, BASE, options, true).unwrap();
            let reason = if at == 9 || at == 40 { Rebuild::Stale } else { Rebuild::Damaged };
            assert_eq!(source, TablesSource::Built { reason }, "flipped byte {at}");
            assert_eq!(catalog_view(&again.tables, &subjects), want, "flipped byte {at}");
            assert_eq!(again.count(Perm::Spo, &[]).unwrap(), triples);
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// A read-only open (`persist` false) builds the tables but writes nothing into the base directory, not even a
    /// temporary file; a stale temporary file from a crashed writer is removed by the next writable open.
    #[test]
    fn a_read_only_open_writes_nothing_and_a_writable_one_clears_crash_leftovers() {
        let dir = table_dir("readonly");
        let options = BuildOptions { min_fill: 0.6, min_share: 0.0 };
        let listing = |d: &std::path::Path| { let mut v: Vec<_> = std::fs::read_dir(d).unwrap().map(|e| e.unwrap().file_name()).collect(); v.sort(); v };
        let before = listing(&dir);
        let (tables, source) = WithTables::open_persisted(data(), &dir, BASE, options, false).unwrap();
        assert_eq!(source, TablesSource::BuiltUnsaved { reason: Rebuild::Missing });
        assert!(tables.table_count() > 0);
        assert_eq!(listing(&dir), before, "a read-only open created no file");
        std::fs::write(dir.join(format!(".{TABLE_FILE}.tmp-999999")), b"partial").unwrap();
        let (_, source) = WithTables::open_persisted(data(), &dir, BASE, options, true).unwrap();
        assert_eq!(source, TablesSource::Built { reason: Rebuild::Missing });
        let mut want = before.clone();
        want.push(TABLE_FILE.into());
        want.sort();
        assert_eq!(listing(&dir), want, "the leftover is gone and only tables.v1 was added");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// A table file written for another base (another content identity) is never used: the tables are rebuilt.
    #[test]
    fn a_table_file_from_another_base_is_rebuilt_not_loaded() {
        let options = BuildOptions { min_fill: 0.6, min_share: 0.0 };
        let dir = table_dir("foreign");
        WithTables::open_persisted(data(), &dir, BASE, options, true).unwrap();
        let (_, source) = WithTables::open_persisted(data(), &dir, [8; 32], options, true).unwrap();
        assert_eq!(source, TablesSource::Built { reason: Rebuild::Stale });
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Tables describe the base alone: an overlay with no change shows them, and after one insert it shows none, so
    /// the index path answers and sees the new triple.
    #[test]
    fn an_overlay_with_changes_shows_no_tables() {
        let dir = table_dir("delta");
        let (with, _) = WithTables::open_persisted(data(), &dir, BASE, BuildOptions { min_fill: 0.6, min_share: 0.0 }, true).unwrap();
        let base = crate::store::Overlay::from_base(std::sync::Arc::new(with));
        assert!(base.wide_tables().is_some());
        let before = base.count(Perm::Spo, &[]).unwrap();
        let (changed, n) = base.with_changes(&[(triplelight_core::model::Change::Insert, Triple::new(iri("review999"), iri("date"), Literal::new_simple_literal("2009-01-01")))]).unwrap();
        assert_eq!(n, 1);
        assert!(changed.wide_tables().is_none(), "stale tables must not answer");
        assert_eq!(changed.count(Perm::Spo, &[]).unwrap(), before + 1);
        std::fs::remove_dir_all(&dir).unwrap();
    }

}
