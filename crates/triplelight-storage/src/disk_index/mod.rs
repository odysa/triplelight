//! Fallible immutable on-disk ordered index with block checksums.
//! Checksums detect accidental corruption; the manifest is not authenticated.
use crate::model::TermId;
use sha2::{Digest, Sha256};
mod io_pool;
mod pending_read;
mod probe_pool;
mod read_ahead;
mod read_window;
mod scan_prefetch;
pub(crate) use scan_prefetch::ScanPrefetch;

use std::collections::{HashMap, VecDeque};
use std::fs::File;
use std::io::{self, ErrorKind, Write};
use std::os::unix::fs::FileExt;
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, OnceLock, RwLock};

const MAGIC_V2: &[u8; 8] = b"RDFIDX02";
const MAGIC_V3: &[u8; 8] = b"RDFIDX03";
/// `RDFIDX03` plus tag-rotated columns in blocks (`block_codec::ROTATED`, task #105). Written by default; `RDFIDX03`
/// files stay readable.
const MAGIC_V4: &[u8; 8] = b"RDFIDX04";
/// `RDFIDX04` with a CRC-32C per block instead of SHA-256, and a 4-byte checksum in each directory entry (#143: the
/// SHA-256 of a block cost more than decoding it). Written by default; `RDFIDX03`/`RDFIDX04` stay readable. The
/// footer is still a SHA-256 of header and directory, and is the file's identity; since the directory now holds a
/// CRC-32C per block, that identity binds block contents via CRC-32C: it detects accidental change, not deliberate
/// change (the files are not authenticated in any format).
const MAGIC_V5: &[u8; 8] = b"RDFIDX05";
/// `RDFIDX05` with searchable blocks (`block_codec::v6`, #143 round 2): every column fixed-width packed, so a block
/// can be searched without decoding it. Read always; written only when `TRIPLELIGHT_INDEX_FORMAT=6`
/// (`searchable_writes`) until its gate passes.
const MAGIC_V6: &[u8; 8] = b"RDFIDX06";
/// `RDFIDX06` with a SHA-256 per block instead of CRC-32C: written only with `TRIPLELIGHT_INDEX_FORMAT=6sha`, so the
/// IDX06 gate can judge CRC-32C as its own arm (#362 could not resolve it on this machine). Read always.
const MAGIC_V6_SHA: &[u8; 8] = b"RDFIDX6S";
/// Generation 7 (next-gen L2, #177): `RDFIDX06` whose blocks may also use the layouts the L2 gate's rulings place per
/// order (`v6::Layouts::generation7`), so `RDFIDX06` readers, which know only `TAG_FOR`/`TAG_RUNS`, refuse it by
/// magic. Read always; written only when `TRIPLELIGHT_INDEX_FORMAT=7` until its gate passes. Triple orders only.
const MAGIC_V7: &[u8; 8] = b"RDFIDX07";
/// Graph-first quad indexes (task #36): four IDs per row, otherwise the `RDFIDX03` layout.
const MAGIC_QUAD_V1: &[u8; 8] = b"RDFQIX01";
/// `RDFQIX01` plus tag-rotated columns, as `RDFIDX04` is to `RDFIDX03`.
const MAGIC_QUAD_V2: &[u8; 8] = b"RDFQIX02";
/// `RDFQIX02` with per-block CRC-32C, as `RDFIDX05` is to `RDFIDX04`.
const MAGIC_QUAD_V3: &[u8; 8] = b"RDFQIX03";
/// `RDFQIX03` with searchable blocks, as `RDFIDX06` is to `RDFIDX05`.
const MAGIC_QUAD_V4: &[u8; 8] = b"RDFQIX04";
/// `RDFQIX04` with SHA-256 per block, as `RDFIDX6S` is to `RDFIDX06`.
const MAGIC_QUAD_V4_SHA: &[u8; 8] = b"RDFQIX4S";
const HEADER: u64 = 24;
/// Cache shares of a triple-only snapshot (see `DiskIndex::open_with_share`).
pub const DEFAULT_SHARES: usize = 9;
/// Cache shares when a base also has the six quad orders.
pub const DATASET_SHARES: usize = 15;
const ROW: u64 = 24;
const BLOCK_ROWS: u64 = 256;
const META: u64 = 56;
// Instrumentation branch only: counters are process-wide and include concurrent
// work; a single-query run after background statistics has finished isolates it.
static TRACE_ENABLED: OnceLock<bool> = OnceLock::new();
static HITS: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
static MISSES: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
static READS: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
static BYTES: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
static EVICTIONS: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
pub fn cache_trace_enabled() -> bool {
    *TRACE_ENABLED.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_BLOCK_CACHE").is_some())
}
pub(super) fn trace_dictionary(slot: usize, metric: usize, value: u64) {
    if !cache_trace_enabled() {
        return;
    }
    let counters = match metric {
        0 => &HITS,
        1 => &MISSES,
        2 => &READS,
        3 => &BYTES,
        4 => &EVICTIONS,
        _ => unreachable!(),
    };
    counters[slot].fetch_add(value, Ordering::Relaxed);
}
/// Trace slots: 0-5 the triple orders (`Perm::ALL`), 6 and 7 the dictionary lookups (by term, by ID), 8 the six
/// graph-first quad orders of a named-graph base together.
pub const TRACE_SLOTS: usize = 9;
/// The trace slot shared by the quad orders.
pub const QUAD_TRACE_SLOT: usize = 8;
/// Storage-read share for the phase trace (`TRIPLELIGHT_TRACE_PHASES`): time spent reading, checksumming, decoding
/// and validating blocks on a cache miss, [index blocks, dictionary blocks]. Cache hits are not counted. Process-wide
/// and summed over threads, so a parallel scan can exceed wall time; logging only, no answer depends on it.
static READ_NS: [AtomicU64; 2] = [const { AtomicU64::new(0) }; 2];
pub(crate) const READ_INDEX: usize = 0;
pub(crate) const READ_DICTIONARY: usize = 1;
fn read_share_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_PHASES").is_some())
}
/// Times one block read into `READ_NS[kind]` when the phase trace is on.
pub(crate) fn timed_read<T>(kind: usize, f: impl FnOnce() -> T) -> T {
    if !read_share_enabled() { return f() }
    let t = std::time::Instant::now();
    let out = f();
    READ_NS[kind].fetch_add(t.elapsed().as_nanos() as u64, Ordering::Relaxed);
    out
}
/// Always-on storage I/O totals for `/io-stats`: `pread` calls and bytes for index and dictionary blocks, and blocks
/// evicted from the index and dictionary caches. Bumped only on the miss and evict paths, where a syscall or a cache
/// lock is already paid, never on a hit. Process-wide and cumulative: a client reads them before and after a request.
static IO_TOTALS: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];
pub(crate) const IO_PREADS: usize = 0;
pub(crate) const IO_PREAD_BYTES: usize = 1;
pub(crate) const IO_EVICTIONS: usize = 2;
pub(crate) fn io_total(kind: usize, n: u64) { IO_TOTALS[kind].fetch_add(n, Ordering::Relaxed); }
/// `[pread calls, pread bytes, evicted blocks]` since the process started.
pub fn io_totals() -> [u64; 3] { IO_TOTALS.each_ref().map(|c| c.load(Ordering::Relaxed)) }
/// Block-read totals in microseconds since the last call, then reset: `[index, dictionary]`.
pub fn take_read_share() -> [u64; 2] { READ_NS.each_ref().map(|c| c.swap(0, Ordering::Relaxed) / 1000) }
/// Decoded index-block bytes cached now, per trace slot (index files only), over every open base: a level, not a
/// count, for the block-cache trace.
static RESIDENT: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
/// Block reads answered by a thread's memo (`block`), per trace slot, which the shard counters never see. With
/// `HITS` they give every block access a query makes, the count an encoded cache would decode on (#144). The memo hit
/// is the hottest path there is, so each thread counts on its own cache line and the trace sums them when it prints:
/// no shared atomic per hit, and nothing at all with tracing off.
type MemoHits = [AtomicU64; TRACE_SLOTS];
static MEMO_HIT_THREADS: std::sync::Mutex<Vec<Arc<MemoHits>>> = std::sync::Mutex::new(Vec::new());
thread_local! {
    static MEMO_HITS: Arc<MemoHits> = {
        let mine = Arc::new([const { AtomicU64::new(0) }; TRACE_SLOTS]);
        MEMO_HIT_THREADS.lock().unwrap_or_else(|p| p.into_inner()).push(Arc::clone(&mine));
        mine
    };
}
/// Memo hits over every thread since the last call, then reset.
pub fn take_memo_hits() -> [u64; TRACE_SLOTS] {
    let threads = MEMO_HIT_THREADS.lock().unwrap_or_else(|p| p.into_inner());
    std::array::from_fn(|i| threads.iter().map(|t| t[i].swap(0, Ordering::Relaxed)).sum())
}
/// Room-making in a shared budget, for the block-cache trace (#144): `[global calls, global CLOCK steps, local
/// evictions]` since the last call, then reset. Counted only while tracing.
static ROOM: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];
/// Two-tier cache events per trace slot, for the block-cache trace: `[E hits, promotions, demotions]`.
static TIER: [[AtomicU64; TRACE_SLOTS]; 3] = [const { [const { AtomicU64::new(0) }; TRACE_SLOTS] }; 3];
/// Decoded bytes held by two-tier caches now, per trace slot (part of `RESIDENT`).
static RESIDENT_DECODED: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
/// Two-tier events since the last call, then reset: `[E hits, promotions, demotions]` per trace slot.
pub fn take_tier_trace() -> [[u64; TRACE_SLOTS]; 3] { TIER.each_ref().map(|t| t.each_ref().map(|c| c.swap(0, Ordering::Relaxed))) }
/// Decoded bytes of two-tier caches now, per trace slot.
pub fn cache_resident_decoded_bytes() -> [u64; TRACE_SLOTS] { RESIDENT_DECODED.each_ref().map(|c| c.load(Ordering::Relaxed)) }
pub fn take_room_trace() -> [u64; 3] { ROOM.each_ref().map(|c| c.swap(0, Ordering::Relaxed)) }
pub fn cache_resident_bytes() -> [u64; TRACE_SLOTS] { RESIDENT.each_ref().map(|c| c.load(Ordering::Relaxed)) }
pub fn cache_trace_snapshot() -> [[u64; 5]; TRACE_SLOTS] {
    std::array::from_fn(|i| {
        [
            HITS[i].load(Ordering::Relaxed),
            MISSES[i].load(Ordering::Relaxed),
            READS[i].load(Ordering::Relaxed),
            BYTES[i].load(Ordering::Relaxed),
            EVICTIONS[i].load(Ordering::Relaxed),
        ]
    })
}

static CACHE_MB_OVERRIDE: AtomicUsize = AtomicUsize::new(0);
static DEFAULT_CACHE_MB: OnceLock<usize> = OnceLock::new();
/// Sets the per-snapshot aggregate block cache target before opening a snapshot.
pub fn set_cache_budget_mb(value: usize) -> io::Result<()> {
    if value == 0 {
        return Err(io::Error::new(
            ErrorKind::InvalidInput,
            "cache budget must be nonzero",
        ));
    }
    crate::refuse_after_fixed_split("the cache budget")?;
    CACHE_MB_OVERRIDE.store(value, Ordering::Relaxed);
    Ok(())
}
pub use crate::process_limit::physical_memory_bytes;
/// `cache_budget_mb` in bytes: the one budget a base splits between its dictionary and its index files.
pub fn cache_budget_bytes() -> usize { cache_budget_mb().saturating_mul(1024 * 1024) }
pub(super) fn cache_budget_mb() -> usize {
    // The caches are a share of the process limit (L3): an explicit budget is capped at the limit, and the default is
    // a quarter of physical memory but at most half the limit.
    let limit_mb = usize::try_from(crate::process_limit::process_limit().bytes >> 20).unwrap_or(usize::MAX).max(1);
    let value = CACHE_MB_OVERRIDE.load(Ordering::Relaxed);
    if value != 0 {
        return value.min(limit_mb);
    }
    *DEFAULT_CACHE_MB.get_or_init(|| {
        crate::process_limit::physical_memory_bytes().map_or(256, |bytes| {
            usize::try_from(bytes / 4 / (1024 * 1024))
                .unwrap_or(256)
                .max(1)
        }).min((limit_mb / 2).max(1))
    })
}

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, reason)
}
/// A row width the index supports: 3 (triples, `RDFIDX02`/`RDFIDX03`) or 4 (graph-first quads, `RDFQIX01`). Each
/// width has its own per-thread block memo, so the triple index's hot path is unchanged.
pub struct Width<const N: usize>;
pub trait SupportedWidth<const N: usize> {
    /// The compressed format written: tag-rotated columns allowed, per-block CRC-32C.
    #[doc(hidden)]
    const MAGIC: &'static [u8; 8];
    /// Searchable blocks (`block_codec::v6`), per-block CRC-32C. Read always, written behind `searchable_writes`.
    #[doc(hidden)]
    const SEARCHABLE: &'static [u8; 8];
    /// Searchable blocks with per-block SHA-256 (the IDX06 gate's CRC arm). Read always, written behind a flag.
    #[doc(hidden)]
    const SEARCHABLE_SHA: &'static [u8; 8];
    /// Generation 7 (`RDFIDX07`), for widths that have it: searchable blocks with per-order layouts, CRC-32C.
    #[doc(hidden)]
    const GENERATION7: Option<&'static [u8; 8]>;
    /// The previous format: tag-rotated columns allowed, per-block SHA-256. Still read.
    #[doc(hidden)]
    const SHA_ROTATED: &'static [u8; 8];
    /// The previous compressed format (no rotated columns), still read.
    #[doc(hidden)]
    const OLDER: &'static [u8; 8];
    #[doc(hidden)]
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<N>; MEMO_SLOTS]>>;
    #[doc(hidden)]
    fn leaf_memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[LeafMemo<N>; LEAF_MEMO_SLOTS]>>;
}
impl SupportedWidth<3> for Width<3> {
    const MAGIC: &'static [u8; 8] = MAGIC_V5;
    const SEARCHABLE: &'static [u8; 8] = MAGIC_V6;
    const SEARCHABLE_SHA: &'static [u8; 8] = MAGIC_V6_SHA;
    const GENERATION7: Option<&'static [u8; 8]> = Some(MAGIC_V7);
    const SHA_ROTATED: &'static [u8; 8] = MAGIC_V4;
    const OLDER: &'static [u8; 8] = MAGIC_V3;
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<3>; MEMO_SLOTS]>> { &BLOCK_MEMO }
    fn leaf_memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[LeafMemo<3>; LEAF_MEMO_SLOTS]>> { &LEAF_MEMO }
}
impl SupportedWidth<4> for Width<4> {
    const MAGIC: &'static [u8; 8] = MAGIC_QUAD_V3;
    const SEARCHABLE: &'static [u8; 8] = MAGIC_QUAD_V4;
    const SEARCHABLE_SHA: &'static [u8; 8] = MAGIC_QUAD_V4_SHA;
    const GENERATION7: Option<&'static [u8; 8]> = None;
    const SHA_ROTATED: &'static [u8; 8] = MAGIC_QUAD_V2;
    const OLDER: &'static [u8; 8] = MAGIC_QUAD_V1;
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<4>; MEMO_SLOTS]>> { &BLOCK_MEMO_QUAD }
    fn leaf_memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[LeafMemo<4>; LEAF_MEMO_SLOTS]>> { &LEAF_MEMO_QUAD }
}
/// Bytes of one uncompressed row of width `N`.
const fn row_bytes(n: usize) -> u64 { n as u64 * 8 }

fn decode_row<const N: usize>(row: &[u8]) -> [TermId; N] {
    std::array::from_fn(|i| {
        TermId(u64::from_le_bytes(
            row[i * 8..i * 8 + 8].try_into().unwrap(),
        ))
    })
}
/// Writes strictly increasing keys, block hashes and a checksummed footer.
/// The caller owns atomic file publication and durability.
#[cfg(test)]
fn write_index_v2(
    mut out: impl Write,
    rows: impl ExactSizeIterator<Item = [TermId; 3]>,
) -> io::Result<()> {
    let count = rows.len() as u64;
    let mut header = [0u8; 24];
    header[..8].copy_from_slice(MAGIC_V2);
    header[8..16].copy_from_slice(&count.to_le_bytes());
    header[16..].copy_from_slice(&BLOCK_ROWS.to_le_bytes());
    out.write_all(&header)?;
    let (mut written, mut in_block) = (0u64, 0u64);
    let mut previous = None;
    let mut hash = Sha256::new();
    let mut meta = Vec::new();
    for row in rows {
        if row.iter().any(|id| id.0 == 0) || previous.is_some_and(|p| p >= row) {
            return Err(invalid("keys must be nonzero, sorted and unique"));
        }
        let mut bytes = [0u8; 24];
        for i in 0..3 {
            bytes[i * 8..i * 8 + 8].copy_from_slice(&row[i].0.to_le_bytes());
        }
        out.write_all(&bytes)?;
        hash.update(bytes);
        written += 1;
        in_block += 1;
        previous = Some(row);
        if in_block == BLOCK_ROWS || written == count {
            meta.extend_from_slice(&bytes);
            meta.extend_from_slice(&hash.finalize_reset());
            in_block = 0;
        }
    }
    if written != count {
        return Err(invalid("iterator length changed"));
    }
    out.write_all(&meta)?;
    let mut footer = Sha256::new();
    footer.update(header);
    footer.update(&meta);
    out.write_all(&footer.finalize())?;
    Ok(())
}
/// Writes compressed, independently checksummed blocks and a checksummed directory.
pub fn write_index<const N: usize>(
    out: impl Write,
    rows: impl ExactSizeIterator<Item = [TermId; N]>,
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    let count = rows.len() as u64;
    write_index_stream(out, count, rows.map(Ok))
}

/// Write a sorted stream whose exact row count is known; propagate source read errors.
pub fn write_index_stream<const N: usize>(
    out: impl Write,
    count: u64,
    rows: impl Iterator<Item = io::Result<[TermId; N]>>,
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    write_index_order(out, count, rows, None)
}
/// `write_index_stream` for the index of triple order `order` (`None`: a quad order or no order), which picks the
/// per-order block layouts of the generation-7 format when that is the format written.
pub(crate) fn write_index_order<const N: usize>(
    out: impl Write,
    count: u64,
    rows: impl Iterator<Item = io::Result<[TermId; N]>>,
    order: Option<crate::model::Perm>,
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    #[cfg(test)]
    if WRITE_OLDER_ON_THIS_THREAD.with(|c| c.get()) { return write_index_format(out, count, rows, Format::Older, None) }
    write_index_format(out, count, rows, written_format(), order)
}
/// Reads `(index, block)` pairs `depth` at a time through each index's normal cache path: the caller plus persistent
/// reader threads (`probe_pool`), so a call per leapfrog morsel pays no thread setup, and the caller's wait is a plain
/// block that never runs another executor morsel. An empty batch returns at once, so a warm probe batch costs only its cache checks. A read that fails here is
/// left to the probe that needs the block, which reports it.
pub(crate) fn read_blocks_parallel<const N: usize>(work: &[(&DiskIndex<N>, u64)], depth: usize)
where
    Width<N>: SupportedWidth<N>,
{
    probe_pool::run(work.len(), depth, &|i| {
        let (index, id) = work[i];
        let _ = index.block_ref(id);
    });
}
/// The format new indexes are written in, from `TRIPLELIGHT_INDEX_FORMAT` (read once): `6` writes `RDFIDX06`/`RDFQIX04`
/// and `6sha` their SHA-256 variant, the flags the searchable blocks sit behind until their gate passes; `7` writes
/// generation 7 (`RDFIDX07` triple orders, quads as `6`). Any other value, or none, writes the current format.
fn written_format() -> Format {
    static FORMAT: std::sync::OnceLock<Format> = std::sync::OnceLock::new();
    *FORMAT.get_or_init(|| match std::env::var("TRIPLELIGHT_INDEX_FORMAT").as_deref() {
        Ok("6") => Format::Searchable,
        Ok("6sha") => Format::SearchableSha,
        Ok("7") => Format::Generation7,
        _ => Format::Current,
    })
}
/// Whether new indexes are written with searchable blocks (`written_format`).
pub fn searchable_writes() -> bool { matches!(written_format(), Format::Searchable | Format::SearchableSha | Format::Generation7) }

#[cfg(test)]
thread_local! {
    static WRITE_OLDER_ON_THIS_THREAD: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}
/// Tests: every index this thread writes uses the previous format (`RDFIDX03`/`RDFQIX01`), as an older binary would.
#[cfg(test)]
pub(super) fn write_older_format_on_this_thread(on: bool) { WRITE_OLDER_ON_THIS_THREAD.with(|c| c.set(on)) }
/// The test-only format switch of this thread, carried by the build into its worker threads (always `false`
/// outside tests).
pub(super) fn index_format_of_this_thread() -> bool {
    #[cfg(test)]
    return WRITE_OLDER_ON_THIS_THREAD.with(|c| c.get());
    #[cfg(not(test))]
    false
}
pub(super) fn set_index_format_of_this_thread(_older: bool) {
    #[cfg(test)]
    WRITE_OLDER_ON_THIS_THREAD.with(|c| c.set(_older));
}
/// Which compressed format an index is written in. Only `Current` is written outside tests; the others let tests
/// check that files from older binaries stay readable.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Format {
    /// `SupportedWidth::MAGIC`: tag-rotated columns, per-block CRC-32C.
    Current,
    /// `SupportedWidth::SEARCHABLE`: `block_codec::v6` blocks, per-block CRC-32C.
    Searchable,
    /// `SupportedWidth::SEARCHABLE_SHA`: `block_codec::v6` blocks, per-block SHA-256.
    SearchableSha,
    /// `SupportedWidth::GENERATION7`: searchable blocks with the per-order layouts, per-block CRC-32C; a width without
    /// it (quads) writes `Searchable`.
    Generation7,
    /// `SupportedWidth::SHA_ROTATED`: tag-rotated columns, per-block SHA-256.
    #[cfg_attr(not(test), allow(dead_code))]
    ShaRotated,
    /// `SupportedWidth::OLDER`: no rotated columns, per-block SHA-256.
    #[cfg_attr(not(test), allow(dead_code))]
    Older,
}
fn write_index_format<const N: usize>(
    mut out: impl Write,
    count: u64,
    rows: impl Iterator<Item = io::Result<[TermId; N]>>,
    format: Format,
    order: Option<crate::model::Perm>,
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    let generation7 = <Width<N> as SupportedWidth<N>>::GENERATION7;
    let format = if format == Format::Generation7 && generation7.is_none() { Format::Searchable } else { format };
    let layouts = match (format, order) {
        (Format::Generation7, Some(order)) => super::block_codec::v6::Layouts::generation7(order),
        _ => super::block_codec::v6::Layouts::V6,
    };
    let (rotate, crc, searchable) = (format != Format::Older, matches!(format, Format::Current | Format::Searchable | Format::Generation7), matches!(format, Format::Searchable | Format::SearchableSha | Format::Generation7));
    let mut header = [0u8; 24];
    header[..8].copy_from_slice(match format {
        Format::Current => <Width<N> as SupportedWidth<N>>::MAGIC,
        Format::Searchable => <Width<N> as SupportedWidth<N>>::SEARCHABLE,
        Format::SearchableSha => <Width<N> as SupportedWidth<N>>::SEARCHABLE_SHA,
        Format::Generation7 => generation7.expect("quads write Searchable"),
        Format::ShaRotated => <Width<N> as SupportedWidth<N>>::SHA_ROTATED,
        Format::Older => <Width<N> as SupportedWidth<N>>::OLDER,
    });
    header[8..16].copy_from_slice(&count.to_le_bytes());
    header[16..].copy_from_slice(&BLOCK_ROWS.to_le_bytes());
    out.write_all(&header)?;
    let mut meta = Vec::new();
    let mut block = Vec::with_capacity(BLOCK_ROWS as usize);
    let mut previous = None;
    let mut written = 0u64;
    let flush =
        |block: &mut Vec<[TermId; N]>, out: &mut dyn Write, meta: &mut Vec<u8>| -> io::Result<()> {
            if block.is_empty() {
                return Ok(());
            }
            let bytes = if searchable { super::block_codec::v6::encode(block, rotate, layouts)? } else { super::block_codec::encode(block, rotate)? };
            for id in block.last().unwrap() {
                meta.extend_from_slice(&id.0.to_le_bytes());
            }
            if crc { meta.extend_from_slice(&super::block_codec::crc32c::crc32c(&bytes).to_le_bytes()) } else { meta.extend_from_slice(&Sha256::digest(&bytes)) }
            meta.extend_from_slice(&(bytes.len() as u64).to_le_bytes());
            out.write_all(&bytes)?;
            block.clear();
            Ok(())
        };
    for row in rows {
        let row = row?;
        if row.iter().any(|id| id.0 == 0) || previous.is_some_and(|p| p >= row) {
            return Err(invalid("keys must be nonzero, sorted and unique"));
        }
        previous = Some(row);
        block.push(row);
        written += 1;
        if block.len() == BLOCK_ROWS as usize {
            flush(&mut block, &mut out, &mut meta)?;
        }
    }
    if written != count {
        return Err(invalid("iterator length changed"));
    }
    flush(&mut block, &mut out, &mut meta)?;
    out.write_all(&meta)?;
    let mut digest = Sha256::new();
    digest.update(header);
    digest.update(&meta);
    out.write_all(&digest.finalize())?;
    Ok(())
}
/// One block's directory entry. Public only because the paged directory's per-thread leaf memo (`LeafMemo`) names
/// it in `SupportedWidth`; its fields stay private.
#[doc(hidden)]
#[derive(Clone, Copy)]
pub struct BlockMeta<const N: usize> {
    last: [TermId; N],
    /// CRC-32C of the block (`RDFIDX05`/`RDFQIX03` and later); zero for SHA-256 formats, whose digests are kept in
    /// `DiskIndex::sha` (or a paged directory's leaves) so the resident entry stays 40 bytes for N = 3 (#162).
    crc: [u8; 4],
    /// Where the block starts; it ends where the next block starts (blocks are contiguous), or at `data_end`.
    offset: u64,
}
/// The resident directory entry stays 40 bytes for triples (#162): last row 24, CRC 4, offset 8 (+4 padding).
const _: () = assert!(std::mem::size_of::<BlockMeta<3>>() == 40);
/// Directory entries per leaf of a paged directory: 10 KB of entries for triples, read with one `pread`.
const LEAF_ENTRIES: usize = 256;
/// Entries per leaf when directories are paged, or `None` to keep them flat: `TRIPLELIGHT_DIRECTORY_PAGED=1` (read
/// once) pages the directory of compressed files and of dictionaries (`lazy_dictionary`); tests override it per thread
/// (`paged_directory_on_this_thread`).
pub(crate) fn paged_leaf_entries() -> Option<usize> {
    #[cfg(test)]
    if let Some((k, _)) = PAGED_ON_THIS_THREAD.with(|c| c.get()) { return (k > 0).then_some(k) }
    static ON: OnceLock<bool> = OnceLock::new();
    (*ON.get_or_init(|| matches!(std::env::var("TRIPLELIGHT_DIRECTORY_PAGED").as_deref(), Ok("1")))).then_some(LEAF_ENTRIES)
}
/// Leaves one paged directory caches: `TRIPLELIGHT_DIRECTORY_LEAF_CACHE_KB` (default 1024, read once) of `leaf`-byte
/// leaves, at least 8.
pub(crate) fn leaf_cache_capacity(leaf: usize) -> usize {
    #[cfg(test)]
    if let Some((_, cap)) = PAGED_ON_THIS_THREAD.with(|c| c.get()) && cap > 0 { return cap }
    static KB: OnceLock<usize> = OnceLock::new();
    let kb = *KB.get_or_init(|| std::env::var("TRIPLELIGHT_DIRECTORY_LEAF_CACHE_KB").ok().and_then(|v| v.parse().ok()).unwrap_or(1024));
    (kb.saturating_mul(1024) / leaf.max(1)).max(8)
}
#[cfg(test)]
thread_local! {
    /// Tests: `Some((k, cap))` pages the directory of every compressed index and dictionary this thread opens, `k`
    /// entries per leaf and a cache of `cap` leaves (0: the default); `k == 0` keeps it flat whatever the environment
    /// says. `None` follows the environment.
    static PAGED_ON_THIS_THREAD: std::cell::Cell<Option<(usize, usize)>> = const { std::cell::Cell::new(None) };
}
#[cfg(test)]
pub(crate) fn paged_directory_on_this_thread(paged: Option<(usize, usize)>) { PAGED_ON_THIS_THREAD.with(|c| c.set(paged)) }
/// Paged-directory leaf lookups (`TRIPLELIGHT_TRACE_BLOCK_CACHE`): leaf-cache hits, misses, bytes read. A thread memo
/// hit is not counted (the hot path, as for blocks). Process-wide; logging only.
static LEAF_TRACE: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];
const LEAF_HITS: usize = 0;
const LEAF_MISSES: usize = 1;
const LEAF_READ_BYTES: usize = 2;
fn leaf_trace(kind: usize, n: u64) { if cache_trace_enabled() { LEAF_TRACE[kind].fetch_add(n, Ordering::Relaxed); } }
/// Leaf lookups since the last call, then reset: `[cache hits, misses, bytes read]`.
pub fn take_leaf_trace() -> [u64; 3] { LEAF_TRACE.each_ref().map(|c| c.swap(0, Ordering::Relaxed)) }
#[doc(hidden)]
pub const LEAF_MEMO_SLOTS: usize = 4;
/// (index instance, leaf, its entries and digests). Leaves are immutable for an instance and `clear_cache` leaves them
/// alone (they were verified against the open-time fences, not the block cache), so no epoch. Up to `LEAF_MEMO_SLOTS`
/// leaves per thread (10 KB each for triples, 18 KB with SHA-256 digests) stay pinned outside `directory_bytes` until
/// the slot is reused.
#[doc(hidden)]
pub type LeafMemo<const N: usize> = Option<(u64, usize, Arc<Leaf<N>>)>;
/// One leaf of a paged directory: its entries and, for SHA-256 formats, their blocks' digests (empty for CRC-32C
/// formats, whose CRC sits in `BlockMeta`). Public only because `LeafMemo` is.
#[doc(hidden)]
pub struct Leaf<const N: usize> {
    metas: Box<[BlockMeta<N>]>,
    sha: Box<[[u8; 32]]>,
}
thread_local! {
    static LEAF_MEMO: std::cell::RefCell<[LeafMemo<3>; LEAF_MEMO_SLOTS]> = const { std::cell::RefCell::new([const { None }; LEAF_MEMO_SLOTS]) };
    static LEAF_MEMO_QUAD: std::cell::RefCell<[LeafMemo<4>; LEAF_MEMO_SLOTS]> = const { std::cell::RefCell::new([const { None }; LEAF_MEMO_SLOTS]) };
}
/// The block directory. `Flat` keeps every entry resident for the index's life, as always (40 B per block for
/// triples, about 59 MiB on BSBM-100). `Paged` keeps one fence per leaf of `leaf_entries` entries and reads leaves from
/// the file's own directory on demand into a small bounded cache. The file is byte-identical either way.
enum Directory<const N: usize> { Flat(Vec<BlockMeta<N>>), Paged(Paged<N>) }
/// A paged directory's resident summary of one leaf.
#[derive(Clone, Copy)]
struct Fence<const N: usize> {
    /// The leaf's last row (that of its last block).
    last: [TermId; N],
    /// Where the leaf's first block starts.
    first_offset: u64,
    /// CRC-32C of the leaf's raw directory bytes, taken at open after the footer verified them: a leaf read later is
    /// checked against it, so a file changed under an open index reads as an error, never as a wrong directory.
    crc: u32,
}
struct Paged<const N: usize> {
    fences: Box<[Fence<N>]>,
    blocks: usize,
    leaf_entries: usize,
    /// Where the directory starts, which is also where the block data ends.
    data_end: u64,
    entry_size: usize,
    /// SHA-256 format: entries carry a 32-byte digest (kept in the leaf) where CRC-32C formats carry 4 bytes.
    sha: bool,
    file: Arc<File>,
    /// The index's instance, which keys the thread leaf memo.
    instance: u64,
    leaves: std::sync::Mutex<LeafCache<N>>,
    /// Leaves `leaves` holds at most.
    capacity: usize,
}
/// Leaves read so far, under CLOCK. Already charged in full: `directory_bytes` counts this cache at its capacity, and a
/// base charges that to its Resident pool at open, so nothing should charge it again.
struct LeafCache<const N: usize> {
    entries: HashMap<usize, (Arc<Leaf<N>>, bool)>,
    clock: VecDeque<usize>,
    bytes: usize,
}
/// Bytes a cached leaf of `n` entries counts in `directory_bytes`: its entries (and digests for `sha`), plus 96 for the
/// `Arc` header, the two boxed-slice pointers, the map slot and the CLOCK entry.
fn leaf_bytes<const N: usize>(n: usize, sha: bool) -> usize {
    n * (std::mem::size_of::<BlockMeta<N>>() + if sha { 32 } else { 0 }) + 96
}
impl<const N: usize> Directory<N>
where
    Width<N>: SupportedWidth<N>,
{
    fn len(&self) -> usize {
        match self { Directory::Flat(blocks) => blocks.len(), Directory::Paged(p) => p.blocks }
    }
    /// Block `i`'s predecessor's last row (`i > 0`), for the ordering check of a block read.
    fn prev_last(&self, i: usize) -> io::Result<[TermId; N]> {
        match self { Directory::Flat(blocks) => Ok(blocks[i - 1].last), Directory::Paged(p) => p.prev_last(i) }
    }
    /// The first block whose last row fails `before` (the directory is partitioned by it); `len()` for none.
    fn partition_point(&self, before: impl Fn(&[TermId; N]) -> bool) -> io::Result<usize> {
        match self { Directory::Flat(blocks) => Ok(blocks.partition_point(|m| before(&m.last))), Directory::Paged(p) => p.partition_point(before) }
    }
    /// Bytes resident for the index's life outside the block cache: every entry, or the fences and cached leaves.
    fn resident_bytes(&self) -> usize {
        match self {
            Directory::Flat(blocks) => blocks.capacity() * std::mem::size_of::<BlockMeta<N>>(),
            // The leaf cache at its full capacity, not what it holds now: a base charges this once at open (Resident
            // pool) and gives the same amount back on drop, so the figure must not move while leaves come and go.
            Directory::Paged(p) => p.fences.len() * std::mem::size_of::<Fence<N>>() + p.capacity * leaf_bytes::<N>(p.leaf_entries, p.sha),
        }
    }
}
impl<const N: usize> Paged<N>
where
    Width<N>: SupportedWidth<N>,
{
    /// Fences over the directory `raw` that open has just verified and parsed into `entries` (`sha`: a SHA-256 format).
    fn new(raw: &[u8], entries: &[BlockMeta<N>], leaf_entries: usize, entry_size: usize, sha: bool, data_end: u64, file: Arc<File>, instance: u64) -> Self {
        let leaf_entries = leaf_entries.max(1);
        let fences = entries.chunks(leaf_entries).zip(raw.chunks(leaf_entries * entry_size)).map(|(leaf, bytes)| Fence {
            last: leaf[leaf.len() - 1].last,
            first_offset: leaf[0].offset,
            crc: super::block_codec::crc32c::crc32c(bytes),
        }).collect::<Box<[Fence<N>]>>();
        let fence_count = fences.len();
        Paged {
            fences,
            blocks: entries.len(),
            leaf_entries,
            data_end,
            entry_size,
            sha,
            file,
            instance,
            leaves: std::sync::Mutex::new(LeafCache { entries: HashMap::new(), clock: VecDeque::new(), bytes: 0 }),
            // Never more leaves than the file has: the capacity is what open charges (`resident_bytes`).
            capacity: leaf_cache_capacity(leaf_bytes::<N>(leaf_entries, sha)).min(fence_count).max(1),
        }
    }
    /// `f` over leaf `l`'s entries and digests: from this thread's memo without touching the leaf's shared count (an
    /// `Arc` clone per lookup would contend across threads on a hot leaf, as #349 suspected for blocks), else from the
    /// cache or the file, then memoized.
    fn with_leaf<R>(&self, l: usize, f: impl FnOnce(&Leaf<N>) -> R) -> io::Result<R> {
        let memo = <Width<N> as SupportedWidth<N>>::leaf_memo();
        let mut f = Some(f);
        let hit = memo.with(|m| {
            m.borrow().iter().flatten().find(|e| e.0 == self.instance && e.1 == l).map(|e| (f.take().unwrap())(&*e.2))
        });
        if let Some(out) = hit { return Ok(out) }
        let leaf = self.leaf_shared(l)?;
        memo.with(|m| {
            let mut m = m.borrow_mut();
            let slot = m.iter().position(Option::is_none).unwrap_or_else(|| { m.rotate_left(1); LEAF_MEMO_SLOTS - 1 });
            m[slot] = Some((self.instance, l, Arc::clone(&leaf)));
        });
        Ok((f.take().unwrap())(&*leaf))
    }
    /// Leaf `l` from the cache, or read on a miss (outside the lock; concurrent misses may each read it, the first
    /// insert wins).
    fn leaf_shared(&self, l: usize) -> io::Result<Arc<Leaf<N>>> {
        if let Some((leaf, referenced)) = self.leaves.lock().map_err(|_| poisoned())?.entries.get_mut(&l) {
            *referenced = true;
            leaf_trace(LEAF_HITS, 1);
            return Ok(Arc::clone(leaf));
        }
        leaf_trace(LEAF_MISSES, 1);
        let leaf = self.read_leaf(l)?;
        let mut guard = self.leaves.lock().map_err(|_| poisoned())?;
        let cache = &mut *guard;
        if let Some((cached, _)) = cache.entries.get(&l) { return Ok(Arc::clone(cached)) }
        while cache.entries.len() >= self.capacity {
            let Some(old) = cache.clock.pop_front() else { break };
            let Some((_, referenced)) = cache.entries.get_mut(&old) else { continue };
            if std::mem::take(referenced) { cache.clock.push_back(old); continue }
            if let Some((gone, _)) = cache.entries.remove(&old) { cache.bytes -= leaf_bytes::<N>(gone.metas.len(), self.sha) }
        }
        cache.bytes += leaf_bytes::<N>(leaf.metas.len(), self.sha);
        cache.entries.insert(l, (Arc::clone(&leaf), true));
        cache.clock.push_back(l);
        Ok(leaf)
    }
    /// Reads leaf `l` from the file, checks it against its fence's CRC-32C, and rebuilds its entries' offsets from the
    /// fence's first offset and the entries' lengths (the checks open made on the whole directory, cheaply again).
    fn read_leaf(&self, l: usize) -> io::Result<Arc<Leaf<N>>> {
        let fence = self.fences.get(l).ok_or_else(|| invalid("missing block directory leaf"))?;
        let first = l * self.leaf_entries;
        let n = (self.blocks - first).min(self.leaf_entries);
        let mut raw = vec![0u8; n * self.entry_size];
        read_exact_at(&self.file, &mut raw, self.data_end + (first * self.entry_size) as u64)?;
        leaf_trace(LEAF_READ_BYTES, raw.len() as u64);
        if super::block_codec::crc32c::crc32c(&raw) != fence.crc {
            return Err(invalid("index directory leaf checksum mismatch"));
        }
        // Last row, the block checksum (4-byte CRC-32C, or a 32-byte SHA-256 kept beside the entries), 8-byte length.
        let (w, sum_len) = (row_bytes(N) as usize, if self.sha { 32 } else { 4 });
        let (mut offset, mut prev) = (fence.first_offset, l.checked_sub(1).map(|p| self.fences[p].last));
        let mut entries = Vec::with_capacity(n);
        let mut sha: Vec<[u8; 32]> = Vec::with_capacity(if self.sha { n } else { 0 });
        for item in raw.chunks_exact(self.entry_size) {
            let last = decode_row::<N>(&item[..w]);
            if prev.is_some_and(|p| p >= last) { return Err(invalid("invalid block directory leaf")) }
            let mut crc = [0u8; 4];
            if self.sha { sha.push(item[w..w + 32].try_into().unwrap()) } else { crc.copy_from_slice(&item[w..w + 4]) }
            entries.push(BlockMeta { last, crc, offset });
            let len = u64::from_le_bytes(item[w + sum_len..w + sum_len + 8].try_into().unwrap());
            offset = offset.checked_add(len).ok_or_else(|| invalid("invalid block directory leaf"))?;
            prev = Some(last);
        }
        let end = self.fences.get(l + 1).map_or(self.data_end, |f| f.first_offset);
        if offset != end || prev != Some(fence.last) { return Err(invalid("invalid block directory leaf")) }
        Ok(Arc::new(Leaf { metas: entries.into_boxed_slice(), sha: sha.into_boxed_slice() }))
    }
    /// Block `i`'s entry, byte length (to the next block's start, the next leaf's, or the end of the data) and, for a
    /// SHA-256 format, digest: one leaf access.
    fn entry_len(&self, i: usize) -> io::Result<(BlockMeta<N>, usize, Option<[u8; 32]>)> {
        if i >= self.blocks { return Err(invalid("missing block directory entry")) }
        let (l, j) = (i / self.leaf_entries, i % self.leaf_entries);
        let next_leaf = self.fences.get(l + 1).map_or(self.data_end, |f| f.first_offset);
        self.with_leaf(l, |leaf| {
            let (metas, meta) = (&leaf.metas, leaf.metas[j]);
            let end = metas.get(j + 1).map_or(next_leaf, |b| b.offset);
            (meta, (end - meta.offset) as usize, leaf.sha.get(j).copied())
        })
    }
    fn prev_last(&self, i: usize) -> io::Result<[TermId; N]> {
        let (l, j) = (i / self.leaf_entries, i % self.leaf_entries);
        if j == 0 { return Ok(self.fences[l - 1].last) }
        self.with_leaf(l, |leaf| leaf.metas[j - 1].last)
    }
    fn partition_point(&self, before: impl Fn(&[TermId; N]) -> bool) -> io::Result<usize> {
        let l = self.fences.partition_point(|f| before(&f.last));
        self.within(l, before)
    }
    /// The answer of a search whose first leaf with a last row failing `before` is `l`: a search of that leaf.
    fn within(&self, l: usize, before: impl Fn(&[TermId; N]) -> bool) -> io::Result<usize> {
        if l == self.fences.len() { return Ok(self.blocks) }
        self.with_leaf(l, |leaf| l * self.leaf_entries + leaf.metas.partition_point(|m| before(&m.last)))
    }
    /// `DiskIndex::block_for`'s search from hinted block `b` and anchor `a`, with the same four cases: the hinted block,
    /// a gallop forward within its leaf (or, when the answer lies past that leaf, a search of the later fences), a
    /// gallop forward from the anchor when the key is behind the hint but not behind the anchor, and a full search of
    /// the fences and then one leaf. Also says whether it was a full search (the caller moves the anchor there).
    fn block_for(&self, b: usize, a: usize, before: impl Fn(&[TermId; N]) -> bool) -> io::Result<(usize, bool)> {
        enum Found { At(usize), Beyond, Full }
        if b < self.blocks {
            let (l, j) = (b / self.leaf_entries, b % self.leaf_entries);
            let prev_fence = l.checked_sub(1).map(|p| self.fences[p].last);
            let found = self.with_leaf(l, |leaf| {
                let leaf = &leaf.metas[..];
                if !before(&leaf[j].last) {
                    let prev_past = if j > 0 { before(&leaf[j - 1].last) } else { prev_fence.is_none_or(|p| before(&p)) };
                    if !prev_past { return Found::Full }
                    probe_trace(PROBE_SAME_BLOCK);
                    return Found::At(b);
                }
                probe_trace(PROBE_GALLOP);
                if before(&leaf[leaf.len() - 1].last) { return Found::Beyond }
                // Every entry below `lo` is before the key; widen the step until one that is not (the leaf's last is).
                let (mut lo, mut hi, mut step) = (j + 1, j + 1, 1);
                while hi < leaf.len() && before(&leaf[hi].last) { lo = hi + 1; hi = lo + step; step *= 2; }
                let end = hi.min(leaf.len());
                Found::At(l * self.leaf_entries + lo + leaf[lo..end].partition_point(|m| before(&m.last)))
            })?;
            match found {
                Found::At(block) => return Ok((block, false)),
                Found::Beyond => return Ok((self.beyond(l, &before)?, false)),
                Found::Full => {}
            }
        }
        if a < self.blocks && a < b && (a == 0 || before(&self.prev_last(a)?)) {
            // Every block below the anchor is before the key, so the answer is the anchor block or ahead of it.
            probe_trace(PROBE_ANCHOR);
            return Ok((self.forward(a, &before)?, false));
        }
        probe_trace(PROBE_FULL);
        Ok((self.partition_point(before)?, true))
    }
    /// The answer when every block of leaf `l` is before the key: a search of the later fences, then one leaf.
    fn beyond(&self, l: usize, before: &impl Fn(&[TermId; N]) -> bool) -> io::Result<usize> {
        self.within(l + 1 + self.fences[l + 1..].partition_point(|f| before(&f.last)), before)
    }
    /// The answer when every block below `start` is known to be before the key: a gallop from `start` within its leaf,
    /// or, when that leaf's last row is before the key too, a search of the later fences.
    fn forward(&self, start: usize, before: &impl Fn(&[TermId; N]) -> bool) -> io::Result<usize> {
        let (l, j) = (start / self.leaf_entries, start % self.leaf_entries);
        let found = self.with_leaf(l, |leaf| {
            let leaf = &leaf.metas[..];
            if before(&leaf[leaf.len() - 1].last) { return None }
            let (mut lo, mut hi, mut step) = (j, j, 1);
            while hi < leaf.len() && before(&leaf[hi].last) { lo = hi + 1; hi = lo + step; step *= 2; }
            Some(l * self.leaf_entries + lo + leaf[lo..hi.min(leaf.len())].partition_point(|m| before(&m.last)))
        })?;
        match found { Some(block) => Ok(block), None => self.beyond(l, before) }
    }
}
struct CacheShard<const N: usize> {
    /// Block id -> its cached tiers and CLOCK bits. The bits are atomic so hits need only the shard's read lock.
    entries: HashMap<u64, Entry<N>>,
    /// CLOCK over every entry: eviction drops both tiers.
    clock: VecDeque<u64>,
    /// Two-tier entries holding decoded rows, oldest promotion first (may hold ids since evicted or demoted).
    decoded: VecDeque<u64>,
    /// Bumped by `clear_cache`; a block read from disk is inserted only if no clear happened since its lookup began.
    generation: u64,
}
/// One cached block: decoded rows (D), and for a two-tier cache its verified encoded bytes and layout (E).
struct Entry<const N: usize> {
    rows: Option<Arc<Vec<[TermId; N]>>>,
    encoded: Option<Arc<Encoded<N>>>,
    /// Bytes charged for the tiers held.
    charged: u64,
    /// CLOCK referenced bit, set by every hit.
    referenced: AtomicBool,
    /// An E entry hit once since it was cached or demoted: the next hit promotes it.
    touched: AtomicBool,
}
/// A searchable block's verified bytes and its parsed layout, so a hit decodes without a read, a checksum or a
/// header parse.
#[doc(hidden)]
pub struct Encoded<const N: usize> {
    bytes: Box<[u8]>,
    layout: super::block_codec::v6::Layout<N>,
}
/// A block as the reader paths use it: decoded rows (a D hit, a miss, or a file without searchable blocks), or a
/// searchable block's verified bytes and layout (an E hit), which seeks and single-row reads search in place
/// without decoding it (#143/#144: lookup + 17-30 ns against a 0.5-0.8 us decode). Held by the thread memo and
/// cursor hints, so repeated seeks into an E block skip the shard lock as they do for decoded blocks.
#[doc(hidden)]
#[derive(Clone)]
pub enum BlockRef<const N: usize> {
    Rows(Arc<Vec<[TermId; N]>>),
    Encoded(Arc<Encoded<N>>),
    /// A block read within this thread's index slot of the I/O headroom (the limit refused a reservation): the rows
    /// with the slot's lease, which frees when the last holder drops them. Never cached, memoized or kept by a hint.
    Leased(Arc<Leased<N>>),
}
/// `BlockRef::Leased`'s rows and lease.
#[doc(hidden)]
pub struct Leased<const N: usize> { rows: Vec<[TermId; N]>, _lease: SlotLease }
impl<const N: usize> BlockRef<N> {
    /// The first row `>= key` (`> key` when `upper`), as a block-relative position: `partition_point` on decoded
    /// rows, a binary search on the encoded bytes otherwise (rows are unique, so at most one equals `key`).
    fn bound(&self, key: &[TermId; N], upper: bool) -> usize {
        match self {
            BlockRef::Rows(r) => r.partition_point(|x| x < key || (upper && x == key)),
            BlockRef::Leased(l) => l.rows.partition_point(|x| x < key || (upper && x == key)),
            BlockRef::Encoded(e) => {
                let view = e.layout.view(&e.bytes);
                let at = view.lower_bound(&key[..]);
                if upper && at < e.layout.rows() && view.row(at) == *key { at + 1 } else { at }
            }
        }
    }
    /// `bound`, starting from row `from` of this block where the previous search of the same block landed (#236): that
    /// row itself when it is the answer, a gallop forward when the key is ahead, else a search of the rows before it.
    /// Leapfrog seeks usually land a few rows past the previous one, so this replaces a search of all 256 rows (about
    /// eight three-column compares) by one to three. Encoded blocks keep their in-place search.
    fn bound_near(&self, key: &[TermId; N], upper: bool, from: Option<usize>) -> usize {
        let BlockRef::Rows(r) = self else { return self.bound(key, upper) };
        let before = |x: &[TermId; N]| x < key || (upper && x == key);
        let Some(s) = from.filter(|&s| s < r.len()) else {
            let at = r.partition_point(before);
            inblock_trace(INBLOCK_FRESH, at as u64);
            return at
        };
        if !before(&r[s]) {
            // Rows are sorted, so everything from `s` on fails `before`: the answer is `s` or lies before it.
            if s == 0 || before(&r[s - 1]) { inblock_trace(INBLOCK_AT, 0); return s }
            let at = r[..s].partition_point(before);
            inblock_trace(INBLOCK_BACK, (s - at) as u64);
            return at
        }
        let (mut lo, mut hi, mut step) = (s + 1, s + 1, 1);
        while hi < r.len() && before(&r[hi]) { lo = hi + 1; hi = lo + step; step *= 2; }
        let at = lo + r[lo..hi.min(r.len())].partition_point(before);
        inblock_trace(INBLOCK_FORWARD, (at - s) as u64);
        at
    }
    /// Row `i`, or `None` past the block's end.
    fn row(&self, i: usize) -> Option<[TermId; N]> {
        match self {
            BlockRef::Rows(r) => r.get(i).copied(),
            BlockRef::Leased(l) => l.rows.get(i).copied(),
            BlockRef::Encoded(e) => (i < e.layout.rows()).then(|| e.layout.view(&e.bytes).row(i)),
        }
    }
    /// All rows, decoding an E block.
    fn rows(&self) -> io::Result<Arc<Vec<[TermId; N]>>> {
        match self {
            BlockRef::Rows(r) => Ok(Arc::clone(r)),
            BlockRef::Encoded(e) => Ok(Arc::new(timed_read(READ_INDEX, || e.decode())?)),
            BlockRef::Leased(_) => Err(io::Error::other("a block read within the I/O headroom is not handed out as shared rows")),
        }
    }
}
impl<const N: usize> Encoded<N> {
    /// Bytes an E entry is charged: its block bytes, its layout, and the entry, map and CLOCK slots around it.
    fn charged(&self) -> u64 { (self.bytes.len() + std::mem::size_of::<Self>() + 16 + ENTRY_OVERHEAD) as u64 }
    fn decode(&self) -> io::Result<Vec<[TermId; N]>> { self.layout.view(&self.bytes).decode() }
}
/// Map entry, CLOCK slot and `Arc` header around a cached block, charged to an E entry (a decoded block's
/// charge has always been its rows only).
const ENTRY_OVERHEAD: usize = 96;
/// The share of a shared budget that decoded rows of two-tier caches may hold, over all files (the simulator's
/// 10%, #143/#144). `TRIPLELIGHT_DECODED_SHARE` (a percentage, 1-100) overrides it for experiments.
fn decoded_share_percent() -> u64 {
    static P: OnceLock<u64> = OnceLock::new();
    *P.get_or_init(|| std::env::var("TRIPLELIGHT_DECODED_SHARE").ok().and_then(|v| v.parse().ok()).filter(|p| (1..=100).contains(p)).unwrap_or(10))
}
/// Two tiers for searchable files in a shared budget; `TRIPLELIGHT_TWO_TIER=0` keeps them decoded only.
fn two_tier_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| !matches!(std::env::var("TRIPLELIGHT_TWO_TIER").as_deref(), Ok("0")))
}
#[doc(hidden)]
pub const MEMO_SLOTS: usize = 8;
/// (index instance, cache epoch, block id, block). Up to `MEMO_SLOTS` blocks per long-lived thread stay pinned outside
/// the cache budget (about 6 KB decoded, 0.6-1.9 KB encoded), also after the index is dropped, until the slot is
/// reused.
/// Memo hits are not counted by the shared-cache trace counters.
#[doc(hidden)]
pub type MemoEntry<const N: usize> = Option<(u64, u64, u64, BlockRef<N>)>;
thread_local! {
    static BLOCK_MEMO: std::cell::RefCell<[MemoEntry<3>; MEMO_SLOTS]> = const { std::cell::RefCell::new([const { None }; MEMO_SLOTS]) };
    static BLOCK_MEMO_QUAD: std::cell::RefCell<[MemoEntry<4>; MEMO_SLOTS]> = const { std::cell::RefCell::new([const { None }; MEMO_SLOTS]) };
}
#[cfg(test)]
thread_local! {
    /// Test-only: runs in `block_shared` after a miss's disk read, before it takes the write lock to insert.
    static MISS_HOOK: std::cell::RefCell<Option<Box<dyn FnOnce(&dyn std::any::Any)>>> = const { std::cell::RefCell::new(None) };
}
#[cfg(test)]
thread_local! {
    /// Test-only: runs inside `clear_cache` between emptying the shards and bumping the epoch.
    static CLEAR_HOOK: std::cell::RefCell<Option<Box<dyn FnOnce(&dyn std::any::Any)>>> = const { std::cell::RefCell::new(None) };
}
/// Where the previous search of one index landed: a block id (`usize::MAX` for none) and, for a cursor (`keep`), its
/// rows. A one-off search keeps only the id: holding the rows would cost two more atomic updates of a hot block's
/// shared count per search, which contend across threads (suspected in #349's slower parallel leapfrog on LUBM q9).
/// `pos` is the (block, row) the previous search landed on, for `BlockRef::bound_near`; `anchor` the block the last full
/// search landed on, where a later search behind `block` resumes when it can.
struct Hint<const N: usize> { block: usize, keep: bool, rows: Option<(usize, BlockRef<N>)>, pos: (usize, usize), anchor: usize }
impl<const N: usize> Default for Hint<N> { fn default() -> Self { Hint { block: usize::MAX, keep: false, rows: None, pos: (usize::MAX, 0), anchor: usize::MAX } } }
/// The block `block_for` found: lent from a cursor's hint, or owned by a one-off search.
enum Rows<'h, const N: usize> { Held(&'h BlockRef<N>), Owned(BlockRef<N>) }
impl<const N: usize> std::ops::Deref for Rows<'_, N> {
    type Target = BlockRef<N>;
    fn deref(&self) -> &BlockRef<N> { match self { Rows::Held(rows) => rows, Rows::Owned(rows) => rows } }
}
/// `DiskIndex::cursor`: `range` and `seek_value` that resume from the previous call's block.
pub struct Cursor<'a, const N: usize> { index: &'a DiskIndex<N>, hint: Hint<N> }
impl<const N: usize> Cursor<'_, N>
where
    Width<N>: SupportedWidth<N>,
{
    pub fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> { self.index.range_from(&mut self.hint, prefix).map(|r| r.end - r.start) }
    pub fn seek_value(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> { self.index.seek_value_from(&mut self.hint, prefix, target) }
}
/// Block-directory searches by kind (`TRIPLELIGHT_TRACE_BLOCK_CACHE`): the hinted block was the answer, a galloping
/// search forward from it, a binary search of the whole directory. Process-wide and reset by whoever takes them, so a
/// per-request reading is exact only when one request runs at a time (as the cache counters); logging only.
static PROBE_SEARCHES: [AtomicU64; 6] = [const { AtomicU64::new(0) }; 6];
thread_local! {
    /// Set by a miss read within the I/O headroom: the block it returned must not be memoized or kept by a cursor
    /// hint, so this thread holds at most one such block (its slot). Read and cleared by the callers that keep blocks.
    static TRANSIENT: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}
const PROBE_SAME_BLOCK: usize = 0;
const PROBE_GALLOP: usize = 1;
const PROBE_FULL: usize = 2;
/// A search whose block was the one its hint already held, so no cache lookup either (#236).
const PROBE_ROWS_KEPT: usize = 3;
/// A search behind its hint that resumed from the block the hint's last full search landed in instead of searching the
/// whole directory (#236: a leapfrog that restarts under an unchanged prefix seeks back to that prefix's start).
const PROBE_ANCHOR: usize = 4;
/// A search that took its block from the cache (`block_ref`: thread memo, then shared cache): the lookups `ROWS_KEPT`
/// saved are the searches that did not.
const PROBE_LOOKUPS: usize = 5;
/// In-block searches of `BlockRef::bound_near` by case (`TRIPLELIGHT_TRACE_BLOCK_CACHE`, #236): the first search in a
/// block (no previous row; its landing row summed), the previous row was the answer, a search back from it (rows moved
/// back summed), a gallop forward from it (rows moved forward summed). `[count, rows]` per case; logging only.
static INBLOCK: [[AtomicU64; 2]; 4] = [const { [const { AtomicU64::new(0) }; 2] }; 4];
const INBLOCK_FRESH: usize = 0;
const INBLOCK_AT: usize = 1;
const INBLOCK_BACK: usize = 2;
const INBLOCK_FORWARD: usize = 3;
fn inblock_trace(kind: usize, rows: u64) {
    if cache_trace_enabled() { INBLOCK[kind][0].fetch_add(1, Ordering::Relaxed); INBLOCK[kind][1].fetch_add(rows, Ordering::Relaxed); }
}
/// In-block searches since the last call, then reset: `[fresh, at, back, forward]`, each `[count, rows]`.
pub fn take_inblock_trace() -> [[u64; 2]; 4] { INBLOCK.each_ref().map(|k| k.each_ref().map(|c| c.swap(0, Ordering::Relaxed))) }
fn probe_trace(kind: usize) { if cache_trace_enabled() { PROBE_SEARCHES[kind].fetch_add(1, Ordering::Relaxed); } }
/// Directory searches since the last call, then reset: `[same block, gallop, full, rows kept, anchor, lookups]`.
pub fn take_probe_trace() -> [u64; 6] { PROBE_SEARCHES.each_ref().map(|c| c.swap(0, Ordering::Relaxed)) }
/// Unique per opened index, so a thread's block memo can never confuse two indexes (no address reuse).
static NEXT_INSTANCE: AtomicU64 = AtomicU64::new(1);
/// An immutable sorted index of `N`-ID rows (3 for triples, 4 for graph-first quads).
pub struct DiskIndex<const N: usize = 3> {
    instance: u64,
    /// Bumped by `clear_cache`; memo entries from an older epoch are ignored, so verification re-reads from disk.
    epoch: AtomicU64,
    file: Arc<File>,
    rows: u64,
    identity: [u8; 32],
    /// The block directory, flat or paged (`Directory`).
    dir: Directory<N>,
    /// SHA-256 formats with a flat directory only: each block's digest (empty for CRC formats, whose 4-byte CRC sits
    /// in `BlockMeta`, and for a paged directory, whose leaves carry them).
    sha: Vec<[u8; 32]>,
    /// Where the block data ends (the directory's start): the last block's end.
    data_end: u64,
    compressed: bool,
    /// The format allows tag-rotated block columns (`RDFIDX04`/`RDFQIX02` and later).
    rotated: bool,
    /// Blocks carry a CRC-32C (`RDFIDX05`/`RDFQIX03` and later) in the first 4 bytes of `BlockMeta::checksum`, not a
    /// SHA-256.
    crc: bool,
    /// Blocks are `block_codec::v6` (`RDFIDX06`/`RDFQIX04`).
    searchable: bool,
    cache: Arc<BlockCache<N>>,
    shard_capacity: usize,
    trace_slot: Option<usize>,
}

/// The block caches of one base's index files, sharing one byte budget (#105). Each file keeps a floor, half the
/// fixed share it had before, so a scan of one file cannot starve another; above the floors the budget goes to
/// whichever file's blocks stay hot. Room is made by one global CLOCK hand: it visits the files above their floor in
/// turn and advances that file's CLOCK one entry (a referenced block loses its bit, an unreferenced one is evicted),
/// so idle files' cold blocks go first and a hot file keeps its working set. The global hand is the expensive path
/// (a member upgrade and a `try_write` per step), so a file above its floor evicts from its own shard, under the lock
/// its insert holds, on all but every `GLOBAL_EVERY`th miss; a file at its floor always uses the global hand. Every shard is taken with `try_write`
/// only, never waiting, so no two caches can wait on each other; a busy shard is skipped. Concurrent misses can
/// overshoot the budget by a block each, as they already could.
pub(crate) struct SharedBlockBudget {
    capacity: u64,
    used: AtomicU64,
    /// The files registered so far; frozen into `sealed` once the base has opened them all.
    members: std::sync::Mutex<Vec<std::sync::Weak<dyn ClockMember>>>,
    /// The member list after `seal`: read on every miss at a full budget, with no lock and no allocation.
    sealed: OnceLock<Box<[std::sync::Weak<dyn ClockMember>]>>,
    /// Files that join after `seal` (a view's index, #192 views v2), and leave when dropped. `make_room` reads them
    /// only while `late_count` is nonzero, with `try_read`, so a base without them pays one atomic load.
    late: std::sync::RwLock<Vec<std::sync::Weak<dyn ClockMember>>>,
    late_count: AtomicUsize,
    hand: AtomicUsize,
    /// Decoded bytes of two-tier caches (part of `used`), and their cap (`decoded_share_percent` of `capacity`).
    decoded: AtomicU64,
    decoded_cap: u64,
    /// The memory budget (L3) the caches charge, with read-ahead and other query work.
    memory: Arc<crate::memory_manager::MemoryManager>,
    /// The dictionary, which borrows what these files leave unused; asked to repay before each insert.
    lender: OnceLock<std::sync::Weak<dyn Lender>>,
    /// The I/O headroom of the bases sharing the memory manager: a miss the limit refuses reads within it.
    headroom: OnceLock<Arc<crate::memory_manager::ReadHeadroom>>,
}
/// A cache outside the budget (the dictionary) that may borrow the index files' unused bytes, and repays them when
/// an index file needs them: `repay` frees up to what `need` more bytes require, and returns what it freed.
pub(crate) trait Lender: Send + Sync {
    fn repay(&self, need: u64) -> u64;
}
/// A cache that `SharedBlockBudget` can take room from.
trait ClockMember: Send + Sync {
    /// Bytes this cache holds, and the floor below which it gives none.
    fn used(&self) -> u64;
    fn floor(&self) -> u64;
    /// Advances one shard's CLOCK by one entry, if that shard can be locked without waiting: the bytes evicted
    /// (0 when the entry kept a second chance), or `None` for a busy or empty shard.
    fn clock_step(&self) -> Option<u64>;
}
impl SharedBlockBudget {
    /// Counts decoded bytes of a two-tier cache in (positive) or out of the decoded tier (already in `charge`).
    pub(crate) fn charge_decoded(&self, bytes: i64) {
        if bytes >= 0 { self.decoded.fetch_add(bytes as u64, Ordering::Relaxed); } else { self.decoded.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
    }
    /// Whether `more` decoded bytes fit under the decoded tier's cap.
    pub(crate) fn decoded_fits(&self, more: u64) -> bool { self.decoded.load(Ordering::Relaxed) + more <= self.decoded_cap }
    /// Whether the decoded tier holds more than its cap (a promotion then demotes).
    pub(crate) fn decoded_over(&self) -> bool { !self.decoded_fits(0) }
    /// Decoded bytes held now, and the decoded tier's cap (tests).
    #[cfg(test)]
    pub(crate) fn decoded_level(&self) -> (u64, u64) { (self.decoded.load(Ordering::Relaxed), self.decoded_cap) }
    #[cfg(test)]
    pub(crate) fn new(capacity: u64) -> Arc<Self> { Self::in_memory(capacity, crate::memory_manager::MemoryManager::new(capacity as usize)) }
    /// `capacity` cache bytes, charged to `memory` too, so the caches leave room for what it grants elsewhere (L3).
    /// It registers with `memory`, so a reservation that finds no free bytes can take index blocks back, unless the
    /// memory policy keeps them (`Policy::index_recalled`).
    pub(crate) fn in_memory(capacity: u64, memory: Arc<crate::memory_manager::MemoryManager>) -> Arc<Self> {
        let budget = Arc::new(SharedBlockBudget {
            capacity,
            used: AtomicU64::new(0),
            members: Default::default(),
            sealed: OnceLock::new(),
            late: Default::default(),
            late_count: AtomicUsize::new(0),
            hand: AtomicUsize::new(0),
            decoded: AtomicU64::new(0),
            decoded_cap: capacity / 100 * decoded_share_percent(),
            memory,
            lender: OnceLock::new(),
            headroom: OnceLock::new(),
        });
        if budget.memory.policy().index_recalled() {
            let evictable: Arc<dyn crate::memory_manager::Evictable> = budget.clone();
            budget.memory.register(&evictable);
        }
        budget
    }
    /// Sets the cache that borrows these files' unused bytes (once; later calls are ignored).
    pub(crate) fn lend_to(&self, lender: std::sync::Weak<dyn Lender>) { let _ = self.lender.set(lender); }
    /// The reading threads the I/O headroom was reserved for at open (0 without one), for receipts.
    #[cfg(test)]
    pub(crate) fn headroom_slots(&self) -> usize { self.headroom.get().map_or(0, |h| h.slots()) }
    /// The I/O headroom's bytes (0 without one), for receipts.
    #[cfg(test)]
    pub(crate) fn headroom_bytes(&self) -> usize { self.headroom.get().map_or(0, |h| h.bytes()) }
    /// Reads through the I/O headroom so far and their bytes (`(0, 0)` without one), for receipts.
    #[cfg(test)]
    pub(crate) fn headroom_uses(&self) -> (usize, usize) { self.headroom.get().map_or((0, 0), |h| h.uses()) }
    /// Sets the I/O headroom misses fall back to (once; later calls are ignored).
    pub(crate) fn use_headroom(&self, headroom: Arc<crate::memory_manager::ReadHeadroom>) { let _ = self.headroom.set(headroom); }
    /// Has the borrower give back what `need` more bytes require, before an insert.
    fn recall(&self, need: u64) {
        if let Some(lender) = self.lender.get().and_then(std::sync::Weak::upgrade) { lender.repay(need); }
    }
    /// Counts `bytes` in (positive) or out.
    fn charge(&self, bytes: i64) {
        let n = bytes.unsigned_abs();
        if bytes >= 0 { self.used.fetch_add(n, Ordering::Relaxed); self.memory.charge_cache_admitted(n as usize) }
        else { self.used.fetch_sub(n, Ordering::Relaxed); self.memory.uncharge_cache(n as usize) }
    }
    /// Bytes charged now.
    pub(crate) fn used(&self) -> u64 { self.used.load(Ordering::Relaxed) }
    /// A file opened while the base opens is a base member; one opened after `seal` joins as a late member (a view's
    /// index), which `make_room` visits too until the file is dropped. Joining prunes members already dropped.
    fn register(&self, member: std::sync::Weak<dyn ClockMember>) {
        if self.sealed.get().is_none() {
            self.members.lock().unwrap_or_else(|p| p.into_inner()).push(member);
            return;
        }
        let mut late = self.late.write().unwrap_or_else(|p| p.into_inner());
        late.retain(|m| m.strong_count() > 0);
        late.push(member);
        self.late_count.store(late.len(), Ordering::Release);
    }
    /// Freezes the member list once every file is registered, so `make_room` reads it without a lock. Called by the
    /// base after it has opened its index files; files registered later are not members.
    pub(crate) fn seal(&self) {
        let members = std::mem::take(&mut *self.members.lock().unwrap_or_else(|p| p.into_inner()));
        let _ = self.sealed.set(members.into_boxed_slice());
    }
    /// Evicts until `need` more bytes fit, or gives up after a bounded number of steps (busy shards, every file at
    /// its floor): the caller inserts anyway, a bounded overshoot. Before `seal` there is no room-making (the base is
    /// still opening, and nothing is cached yet).
    fn make_room(&self, need: u64) {
        if self.fits(need) { return }
        let Some(members) = self.sealed.get() else { return };
        // Late members (views), if any and their list is not being changed right now; else the base's alone.
        let late = if self.late_count.load(Ordering::Acquire) == 0 { None } else { self.late.try_read().ok() };
        let late: &[std::sync::Weak<dyn ClockMember>] = late.as_deref().map_or(&[], |l| l.as_slice());
        let all = members.len() + late.len();
        if all == 0 { return }
        let trace = cache_trace_enabled();
        if trace { ROOM[0].fetch_add(1, Ordering::Relaxed); }
        // Two full CLOCK passes over every shard of every file at most (a second chance costs one pass).
        let steps = all * CACHE_SHARDS * 2 * 64;
        for _ in 0..steps {
            if self.fits(need) { return }
            if trace { ROOM[1].fetch_add(1, Ordering::Relaxed); }
            let i = self.hand.fetch_add(1, Ordering::Relaxed) % all;
            let member = if i < members.len() { &members[i] } else { &late[i - members.len()] };
            let Some(m) = member.upgrade() else { continue };
            if m.used() <= m.floor() { continue }
            m.clock_step();
        }
        // This base's files are at their floors and the process limit is still short: the room can only come from
        // other caches (another base held across a swap, #228). Asked explicitly; `insert` skips the block if not.
        if self.used.load(Ordering::Relaxed) + need <= self.capacity { self.memory.make_cache_room(need as usize); }
    }
    /// Whether `need` more bytes fit the process limit now (the cache budget may still overshoot by a block; the
    /// process limit may not). Before `seal` everything fits, as for `fits`.
    fn fits_process(&self, need: u64) -> bool {
        self.sealed.get().is_none() || self.memory.total() + need as usize <= self.memory.limit()
    }
    /// Whether `need` more bytes fit now. Before `seal` everything fits (no room-making while the base opens).
    fn fits(&self, need: u64) -> bool {
        self.sealed.get().is_none()
            || (self.used.load(Ordering::Relaxed) + need <= self.capacity && self.memory.total() + need as usize <= self.memory.limit())
    }
}
/// The caches hold this budget, so it drops after the last of them: what they still hold leaves the memory budget.
impl Drop for SharedBlockBudget {
    fn drop(&mut self) { self.memory.uncharge_cache(*self.used.get_mut() as usize) }
}
/// Under pressure, the index caches give back blocks through the shared CLOCK hand (the same walk as `make_room`,
/// files above their floors only) until `target` bytes are freed or two passes find nothing more.
impl crate::memory_manager::Evictable for SharedBlockBudget {
    fn release(&self, target: usize) -> usize {
        let before = self.used.load(Ordering::Relaxed);
        let goal = before.saturating_sub(target as u64);
        let Some(members) = self.sealed.get().filter(|m| !m.is_empty()) else { return 0 };
        for _ in 0..members.len() * CACHE_SHARDS * 2 * 64 {
            if self.used.load(Ordering::Relaxed) <= goal { break }
            let Some(m) = members[self.hand.fetch_add(1, Ordering::Relaxed) % members.len()].upgrade() else { continue };
            if m.used() > m.floor() { m.clock_step(); }
        }
        before.saturating_sub(self.used.load(Ordering::Relaxed)) as usize
    }
    fn held(&self) -> usize { self.used.load(Ordering::Relaxed) as usize }
}
/// Shards per index cache.
const CACHE_SHARDS: usize = 16;
/// One reading thread's index slot of the I/O headroom: the widest index block's bytes read and decoded at once.
pub(crate) const READ_SLOT_BYTES: usize = 2 * (BLOCK_ROWS * row_bytes(4)) as usize;
/// A class of read that has its own slot per thread: an index block, a dictionary block. One of each can be live on a
/// thread at once (a dictionary block held while the same thread takes an index miss), never two of one class.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum SlotClass { Index = 0, Dictionary = 1 }
thread_local! {
    /// Whether this thread's slot of each class holds a block now (`SlotLease`). Shared through an `Arc`, so a lease
    /// dropped on another thread (rows handed to a worker) clears its owner's flag, never the dropping thread's.
    static SLOT_BUSY: [Arc<AtomicBool>; 2] = [Arc::new(AtomicBool::new(false)), Arc::new(AtomicBool::new(false))];
}
/// This thread's I/O headroom slot of one class, held while a block read within it is live; the slot frees when the
/// lease drops. Leases travel with the bytes they cover (`Held`, `BlockRef::Leased`).
#[derive(Debug)]
pub(crate) struct SlotLease { bytes: usize, payload: usize, busy: Arc<AtomicBool>, headroom: Arc<crate::memory_manager::ReadHeadroom>, class: usize }
impl SlotLease {
    /// Takes this thread's slot of `class` for `bytes`, counting a headroom use. Refused if the slot is in use (a
    /// second read of the same class nested in a live one, which the pressure tests show no query path makes) or
    /// too small.
    pub(crate) fn take(headroom: &Arc<crate::memory_manager::ReadHeadroom>, class: SlotClass, bytes: usize) -> Result<Self, String> {
        let payload = headroom.class_bytes(class as usize);
        if bytes > payload { return Err(format!("{bytes} bytes pass the {class:?} I/O headroom slot's {payload}")) }
        let busy = SLOT_BUSY.with(|b| Arc::clone(&b[class as usize]));
        if busy.swap(true, Ordering::AcqRel) {
            SLOT_REFUSALS.fetch_add(1, Ordering::Relaxed);
            return Err(format!("this thread's {class:?} I/O headroom slot is in use"));
        }
        // Never more slots in use than the open reserved: a thread beyond that count (a read pool grown after the
        // open) is refused, never served from bytes nobody reserved.
        if !headroom.acquire(class as usize) {
            busy.store(false, Ordering::Release);
            SLOT_REFUSALS.fetch_add(1, Ordering::Relaxed);
            return Err(format!("all {} reserved {class:?} I/O headroom slots are in use (more reading threads than the open reserved)", headroom.slots()));
        }
        headroom.record(bytes);
        Ok(SlotLease { bytes, payload, busy, headroom: Arc::clone(headroom), class: class as usize })
    }
    /// Grows the lease within the slot's payload.
    pub(crate) fn grow(&mut self, more: usize) -> Result<(), String> {
        if self.bytes + more > self.payload { return Err(format!("{} bytes pass the I/O headroom slot's {}", self.bytes + more, self.payload)) }
        self.bytes += more;
        Ok(())
    }
}
impl Drop for SlotLease {
    fn drop(&mut self) {
        self.headroom.release(self.class);
        self.busy.store(false, Ordering::Release)
    }
}
/// Slot takes refused because the thread's slot of that class was in use: 0 in every query test (the guard's case).
pub(crate) static SLOT_REFUSALS: AtomicU64 = AtomicU64::new(0);
/// Threads that can read a block at once, as the process configured them (`crate::set_reading_threads`).
pub(crate) fn reading_threads() -> usize { crate::reading_threads() }
/// In a full shared budget, a file above its floor takes room through the global hand on one miss in this many and
/// from its own shard on the rest (#144: the global hand on every miss cost BI's churn queries 4-7%).
const GLOBAL_EVERY: u64 = 8;
fn poisoned() -> io::Error { io::Error::other("index cache lock poisoned") }

/// One index file's block cache: shards of decoded blocks under CLOCK, alone (at most `shard_capacity` blocks per
/// shard) or in a base's `SharedBlockBudget` (`shared`: the budget and this file's floor in bytes).
/// One index file's block cache: shards under CLOCK, alone (at most `shard_capacity` blocks per shard, decoded) or in
/// a base's `SharedBlockBudget` (`shared`: the budget and this file's floor in bytes).
///
/// Two tiers (#144), for searchable (`RDFIDX06`) files in a shared budget: a miss caches the block's verified
/// encoded bytes and its parsed `v6::Layout` (E), at 0.6-1.9 KB per block instead of 6.1 KB decoded. A hit on an E
/// entry decodes it from memory (no read, no checksum); the second such hit promotes it, keeping the decoded rows
/// too (D, inclusive). D is capped at `DECODED_SHARE` of the budget over all files and demotes its oldest entries
/// in the inserting shard first, so the decoded working set stays small and hot. Evicting an entry drops both
/// tiers. Other files keep one tier, decoded, as before.
struct BlockCache<const N: usize> {
    shards: Vec<RwLock<CacheShard<N>>>,
    /// Bytes charged, over all shards and both tiers.
    bytes: AtomicU64,
    shared: Option<(Arc<SharedBlockBudget>, u64)>,
    /// Two tiers: the file is searchable and in a shared budget.
    encoded: bool,
    /// The shard `clock_step` visits next.
    hand: AtomicUsize,
    /// Inserts at a full shared budget while above the floor, for `GLOBAL_EVERY`.
    full_inserts: AtomicU64,
    trace_slot: Option<usize>,
}
/// A cache hit: decoded rows (D), or an encoded block (E) to decode, and whether this hit promotes it.
enum Hit<const N: usize> {
    Rows(Arc<Vec<[TermId; N]>>),
    Encoded(Arc<Encoded<N>>, bool),
}
impl<const N: usize> BlockCache<N> {
    /// The shared budget this cache draws on, in bytes, when it is in one.
    fn budget_bytes(&self) -> Option<u64> { self.shared.as_ref().map(|(budget, _)| budget.capacity) }
    /// Bytes one decoded block is charged.
    const BLOCK_BYTES: u64 = BLOCK_ROWS * row_bytes(N);
    fn new(shared: Option<(Arc<SharedBlockBudget>, u64)>, encoded: bool, trace_slot: Option<usize>) -> Self {
        BlockCache {
            shards: (0..CACHE_SHARDS).map(|_| RwLock::new(CacheShard { entries: HashMap::new(), clock: VecDeque::new(), decoded: VecDeque::new(), generation: 0 })).collect(),
            bytes: AtomicU64::new(0),
            encoded: encoded && shared.is_some() && two_tier_enabled(),
            shared,
            hand: AtomicUsize::new(0),
            full_inserts: AtomicU64::new(0),
            trace_slot,
        }
    }
    /// Counts `bytes` in (> 0) or out, here and in the shared budget.
    fn charge(&self, bytes: i64) {
        if bytes >= 0 { self.bytes.fetch_add(bytes as u64, Ordering::Relaxed); } else { self.bytes.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        // A level for the trace only: kept while tracing (fixed per process), so it costs nothing otherwise.
        if cache_trace_enabled() && let Some(i) = self.trace_slot {
            if bytes >= 0 { RESIDENT[i].fetch_add(bytes as u64, Ordering::Relaxed); } else { RESIDENT[i].fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        }
        if let Some((budget, _)) = &self.shared { budget.charge(bytes) }
    }
    /// `charge` for bytes the memory manager already counts as cache (a read buffer's reservation turned into the
    /// entry's charge): here and in the shared budget's own count only.
    fn charge_claimed(&self, bytes: u64) {
        self.bytes.fetch_add(bytes, Ordering::Relaxed);
        if cache_trace_enabled() && let Some(i) = self.trace_slot { RESIDENT[i].fetch_add(bytes, Ordering::Relaxed); }
        if let Some((budget, _)) = &self.shared { budget.used.fetch_add(bytes, Ordering::Relaxed); }
    }
    /// Counts decoded bytes of the two-tier cache in or out of the budget's D tier (already in `charge`).
    fn charge_decoded(&self, bytes: i64) {
        if let Some((budget, _)) = &self.shared {
            budget.charge_decoded(bytes);
        }
        if cache_trace_enabled() && let Some(i) = self.trace_slot {
            if bytes >= 0 { RESIDENT_DECODED[i].fetch_add(bytes as u64, Ordering::Relaxed); } else { RESIDENT_DECODED[i].fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        }
    }
    fn shard(&self, id: u64) -> &RwLock<CacheShard<N>> { &self.shards[(id as usize) % self.shards.len()] }
    /// Whether block `id` is cached, in either tier: a read-locked peek that sets no CLOCK or promotion bit, so a
    /// read-ahead planner (#187) can ask without changing what is evicted or promoted.
    fn cache_holds(&self, id: u64) -> bool { self.shard(id).read().unwrap().entries.contains_key(&id) }
    /// Whether block `id` is cached decoded (tests).
    #[cfg(test)]
    fn holds_decoded(&self, id: u64) -> bool { self.shard(id).read().unwrap().entries.get(&id).is_some_and(|e| e.rows.is_some()) }
    /// A hit (shared read lock only, so concurrent readers of hot blocks don't serialize), or the shard's
    /// generation for the miss's later `insert`. An E hit marks the entry touched; a hit on an already touched E
    /// entry asks for promotion.
    fn lookup(&self, id: u64) -> io::Result<Result<Hit<N>, u64>> {
        let cache = self.shard(id).read().map_err(|_| poisoned())?;
        if let Some(entry) = cache.entries.get(&id) {
            entry.referenced.store(true, Ordering::Relaxed);
            if let Some(rows) = &entry.rows {
                if cache_trace_enabled() && let Some(i) = self.trace_slot { HITS[i].fetch_add(1, Ordering::Relaxed); }
                return Ok(Ok(Hit::Rows(Arc::clone(rows))));
            }
            if let Some(encoded) = &entry.encoded {
                if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[0][i].fetch_add(1, Ordering::Relaxed); }
                let promote = entry.touched.swap(true, Ordering::Relaxed);
                return Ok(Ok(Hit::Encoded(Arc::clone(encoded), promote)));
            }
        }
        if cache_trace_enabled() && let Some(i) = self.trace_slot { MISSES[i].fetch_add(1, Ordering::Relaxed); }
        Ok(Err(cache.generation))
    }
    /// Makes room for `need` bytes before inserting into shard `id`, as the shared budget asks: true if the caller
    /// should evict from its own shard, under the lock it takes (a file above its floor, on all but every
    /// `GLOBAL_EVERY`th such miss); otherwise the global hand made room already.
    fn room(&self, need: u64) -> bool {
        let Some((budget, floor)) = &self.shared else { return false };
        budget.recall(need);
        if budget.fits(need) { return false }
        let local = self.used() > *floor && !self.full_inserts.fetch_add(1, Ordering::Relaxed).is_multiple_of(GLOBAL_EVERY);
        if !local { budget.make_room(need) }
        local
    }
    /// Evicts from `cache` (this file's shard, write lock held) until `need` more bytes fit the budget, within two
    /// CLOCK passes: whether anything was evicted.
    fn evict_local(&self, cache: &mut CacheShard<N>, need: u64) -> bool {
        let Some((budget, _)) = &self.shared else { return false };
        let mut evicted = false;
        for _ in 0..=2 * cache.clock.len() {
            if budget.fits(need) { break }
            match self.step_locked(cache) { Some(true) => evicted = true, Some(false) => {} None => break }
        }
        if evicted && cache_trace_enabled() { ROOM[2].fetch_add(1, Ordering::Relaxed); }
        evicted
    }
    /// Caches a block read on a miss that saw `generation`: decoded `rows` for a one-tier cache, or `encoded` (E
    /// only) for a two-tier one. Alone, a full shard (`capacity` blocks) evicts its own cold blocks; in a shared
    /// budget, room is made as `room` says. A block another miss inserted meanwhile wins; a clear since
    /// `generation` leaves it uncached. Returns the rows the caller should use.
    fn insert(
        &self, id: u64, rows: Arc<Vec<[TermId; N]>>, encoded: Option<Encoded<N>>, generation: u64, capacity: usize,
        hold: Option<crate::memory_manager::Reservation>,
    ) -> io::Result<Arc<Vec<[TermId; N]>>> {
        let encoded = encoded.filter(|_| self.encoded);
        // D on miss (#144 report): the miss already decoded the rows to validate the block, so while D is under its
        // cap they are kept as D straight away, with E beside them (inclusive, as after a promotion). Otherwise the
        // block's first two hits each decode it again (E hit, then the promoting hit), which a fresh server pays on
        // every block a query touches. Once D is full, misses go to E only, as before.
        let d_on_miss = encoded.is_some()
            && self.shared.as_ref().is_some_and(|(b, _)| b.decoded_fits(Self::BLOCK_BYTES));
        let bytes = encoded.as_ref().map_or(Self::BLOCK_BYTES, Encoded::charged) + if d_on_miss { Self::BLOCK_BYTES } else { 0 };
        // The read buffer's reservation, sized to what the entry charges: the process bytes are claimed already (a
        // grow evicts only what the caches can cover), so admission below cannot pass the limit. Refused: uncached.
        let mut hold = hold;
        if let Some(h) = &mut hold {
            let held = h.bytes();
            if bytes as usize > held { if h.try_grow(bytes as usize - held).is_err() { return Ok(rows) } } else { h.shrink(held - bytes as usize) }
        }
        let local = self.room(bytes);
        let mut cache = self.shard(id).write().map_err(|_| poisoned())?;
        if let Some(entry) = cache.entries.get(&id) {
            entry.referenced.store(true, Ordering::Relaxed);
            if let Some(cached) = &entry.rows { return Ok(Arc::clone(cached)) }
            return Ok(rows);
        }
        if cache.generation != generation { return Ok(rows) }
        if self.shared.is_none() {
            while cache.entries.len() >= capacity {
                if self.step_locked(&mut cache).is_none() { break }
            }
        }
        let evicted = local && self.evict_local(&mut cache, bytes);
        if hold.is_none() && let Some((budget, _)) = &self.shared && !budget.fits_process(bytes) {
            // Room-making could not bring the process within its limit: serve this read uncached rather than charge
            // past the limit. Retry once with the room taken globally (other caches included), outside the lock.
            drop(cache);
            budget.make_room(bytes);
            if !budget.fits_process(bytes) { return Ok(rows) }
            cache = self.shard(id).write().map_err(|_| poisoned())?;
            if let Some(entry) = cache.entries.get(&id) {
                entry.referenced.store(true, Ordering::Relaxed);
                if let Some(cached) = &entry.rows { return Ok(Arc::clone(cached)) }
                return Ok(rows);
            }
            if cache.generation != generation { return Ok(rows) }
        }
        let entry = match encoded {
            Some(e) if d_on_miss => Entry { rows: Some(Arc::clone(&rows)), encoded: Some(Arc::new(e)), charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(true) },
            Some(e) => Entry { rows: None, encoded: Some(Arc::new(e)), charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(false) },
            None => Entry { rows: Some(Arc::clone(&rows)), encoded: None, charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(false) },
        };
        match hold {
            // The reservation becomes the entry's cache charge in one step; refused (a fixed cache share): uncached.
            Some(h) => match h.into_cache() {
                Ok(_) => self.charge_claimed(bytes),
                Err(_) => return Ok(rows),
            },
            None => self.charge(bytes as i64),
        }
        cache.entries.insert(id, entry);
        cache.clock.push_back(id);
        if d_on_miss { cache.decoded.push_back(id) }
        if d_on_miss {
            self.charge_decoded(Self::BLOCK_BYTES as i64);
            if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[1][i].fetch_add(1, Ordering::Relaxed); }
        }
        drop(cache);
        // This shard had nothing to give (empty, or emptied by the pass): take the room globally instead.
        if local && !evicted && let Some((budget, _)) = &self.shared { budget.make_room(0) }
        Ok(rows)
    }
    /// Gives back this file's own cold blocks until `need` bytes are freed or every shard is empty (second chances
    /// included, below the floor too): the explicit eviction a miss makes before it may read past a refusal.
    fn evict_own(&self, need: u64) -> u64 {
        let before = self.bytes.load(Ordering::Relaxed);
        for shard in &self.shards {
            let Ok(mut cache) = shard.write() else { continue };
            for _ in 0..=2 * cache.clock.len() {
                if before.saturating_sub(self.bytes.load(Ordering::Relaxed)) >= need { return need }
                if self.step_locked(&mut cache).is_none() { break }
            }
        }
        before.saturating_sub(self.bytes.load(Ordering::Relaxed))
    }
    /// Keeps `rows`, decoded from E entry `id` by a promoting hit, as its D tier, then demotes this shard's oldest
    /// decoded entries while D is over its share. Two threads promoting one entry decode it twice; the first keeps
    /// its rows, the other's are only returned.
    fn promote(&self, id: u64, rows: &Arc<Vec<[TermId; N]>>) -> io::Result<()> {
        let Some((budget, _)) = &self.shared else { return Ok(()) };
        let mut cache = self.shard(id).write().map_err(|_| poisoned())?;
        let Some(entry) = cache.entries.get_mut(&id) else { return Ok(()) };
        if entry.rows.is_some() { return Ok(()) }
        // The D tier never charges past the process limit: the bytes are claimed atomically (no eviction) before the
        // rows are kept; refused, the rows are only returned and the entry stays E.
        if budget.sealed.get().is_some() {
            if budget.memory.charge_cache(Self::BLOCK_BYTES as usize).is_err() { return Ok(()) }
            self.charge_claimed(Self::BLOCK_BYTES);
        } else {
            self.charge(Self::BLOCK_BYTES as i64);
        }
        entry.rows = Some(Arc::clone(rows));
        entry.charged += Self::BLOCK_BYTES;
        cache.decoded.push_back(id);
        self.charge_decoded(Self::BLOCK_BYTES as i64);
        if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[1][i].fetch_add(1, Ordering::Relaxed); }
        // Demote oldest-promoted first (FIFO: D is small and refilled by second touches), never the block just kept.
        let mut passes = cache.decoded.len();
        while budget.decoded_over() && passes > 0 {
            passes -= 1;
            let Some(old) = cache.decoded.pop_front() else { break };
            if old == id { cache.decoded.push_back(old); continue }
            if let Some(e) = cache.entries.get_mut(&old) && e.rows.take().is_some() {
                e.charged -= Self::BLOCK_BYTES;
                e.touched.store(false, Ordering::Relaxed);
                self.charge(-(Self::BLOCK_BYTES as i64));
                self.charge_decoded(-(Self::BLOCK_BYTES as i64));
                if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[2][i].fetch_add(1, Ordering::Relaxed); }
            }
        }
        // Making room for the decoded copy: as for an insert.
        if !budget.fits(0) {
            let local = self.room(0);
            if local { self.evict_local(&mut cache, 0); }
        }
        Ok(())
    }
    /// Empties every shard and bumps its generation, returning the blocks' bytes to the budget.
    fn clear(&self) -> io::Result<()> {
        for shard in &self.shards {
            let mut cache = shard.write().map_err(|_| poisoned())?;
            let (mut bytes, mut decoded) = (0u64, 0u64);
            for entry in cache.entries.values() {
                bytes += entry.charged;
                if entry.rows.is_some() && entry.encoded.is_some() { decoded += Self::BLOCK_BYTES }
            }
            self.charge(-(bytes as i64));
            self.charge_decoded(-(decoded as i64));
            cache.entries.clear();
            cache.clock.clear();
            cache.decoded.clear();
            cache.generation += 1;
        }
        Ok(())
    }
    /// One CLOCK step on `cache` (its write lock held): `Some(true)` evicted (both tiers), `Some(false)` a second
    /// chance.
    fn step_locked(&self, cache: &mut CacheShard<N>) -> Option<bool> {
        let old = cache.clock.pop_front()?;
        let referenced = cache.entries.get(&old).is_some_and(|e| e.referenced.swap(false, Ordering::Relaxed));
        // A block a reader still holds (thread memo, cursor hint, a batch) is not evicted: its charge follows its
        // bytes until the last reader drops it. It goes round like a referenced one.
        let pinned = cache.entries.get(&old).is_some_and(|e| {
            e.rows.as_ref().is_some_and(|r| Arc::strong_count(r) > 1) || e.encoded.as_ref().is_some_and(|x| Arc::strong_count(x) > 1)
        });
        if referenced || pinned {
            cache.clock.push_back(old);
            return Some(false);
        }
        if let Some(entry) = cache.entries.remove(&old) {
            self.charge(-(entry.charged as i64));
            if entry.rows.is_some() && entry.encoded.is_some() { self.charge_decoded(-(Self::BLOCK_BYTES as i64)) }
            io_total(IO_EVICTIONS, 1);
        }
        if cache_trace_enabled() && let Some(i) = self.trace_slot { EVICTIONS[i].fetch_add(1, Ordering::Relaxed); }
        Some(true)
    }
}
/// A dropped cache gives back what it is charged, to its shared budget, the budget's decoded (D) count and the memory
/// manager: a view's index leaves its base's budget this way, and a base dropped while its manager lives on (a
/// server's shared manager) no longer leaves its cache bytes counted there.
impl<const N: usize> Drop for BlockCache<N> {
    fn drop(&mut self) {
        let decoded: u64 = self.shards.iter_mut()
            .map(|s| s.get_mut().map_or(0, |c| c.entries.values().filter(|e| e.rows.is_some() && e.encoded.is_some()).count() as u64))
            .sum::<u64>() * Self::BLOCK_BYTES;
        if decoded > 0 { self.charge_decoded(-(decoded as i64)) }
        let bytes = *self.bytes.get_mut();
        if bytes > 0 { self.charge(-(bytes as i64)) }
    }
}
impl<const N: usize> ClockMember for BlockCache<N> {
    fn used(&self) -> u64 { self.bytes.load(Ordering::Relaxed) }
    fn floor(&self) -> u64 { self.shared.as_ref().map_or(0, |(_, floor)| *floor) }
    fn clock_step(&self) -> Option<u64> {
        let shard = &self.shards[self.hand.fetch_add(1, Ordering::Relaxed) % self.shards.len()];
        let mut cache = shard.try_write().ok()?;
        let before = self.bytes.load(Ordering::Relaxed);
        self.step_locked(&mut cache).map(|_| before.saturating_sub(self.bytes.load(Ordering::Relaxed)))
    }
}
impl<const N: usize> DiskIndex<N>
where
    Width<N>: SupportedWidth<N>,
{
    pub fn open(path: impl AsRef<Path>) -> io::Result<Self> {
        Self::open_with_share(path, DEFAULT_SHARES)
    }
    /// Blocks one cache shard holds (tests check the share a snapshot gave this index).
    #[cfg(test)]
    pub(super) fn shard_capacity(&self) -> usize { self.shard_capacity }
    /// Opens with a block cache of `1 / shares` of the snapshot budget (the dictionary takes three shares; a
    /// triple-only snapshot's six orders one each, so 9; with the six quad orders of a named-graph base, 15).
    pub fn open_with_share(path: impl AsRef<Path>, shares: usize) -> io::Result<Self> { Self::open_cached(path, shares, None) }
    /// Opens in `budget`, the byte budget a base's index files share, keeping at least `floor` bytes of blocks once it
    /// has them (a base gives each file half of the `1 / shares` it would otherwise have alone).
    pub(crate) fn open_in_budget(path: impl AsRef<Path>, shares: usize, budget: &Arc<SharedBlockBudget>, floor: u64) -> io::Result<Self> {
        let index = Self::open_cached(path, shares, Some((Arc::clone(budget), floor)))?;
        let member: Arc<dyn ClockMember> = index.cache.clone();
        budget.register(Arc::downgrade(&member));
        Ok(index)
    }
    fn open_cached(path: impl AsRef<Path>, shares: usize, shared: Option<(Arc<SharedBlockBudget>, u64)>) -> io::Result<Self> {
        let trace_slot = match path.as_ref().file_name().and_then(|v| v.to_str()) {
            Some("spo") => Some(0),
            Some("sop") => Some(1),
            Some("pso") => Some(2),
            Some("pos") => Some(3),
            Some("osp") => Some(4),
            Some("ops") => Some(5),
            // All six graph-first quad orders share one slot (task #36).
            Some("gspo" | "gsop" | "gpso" | "gpos" | "gosp" | "gops") => Some(QUAD_TRACE_SLOT),
            _ => None,
        };
        let file = open_data_file(path.as_ref())?;
        let mut header = [0; 24];
        read_exact_at(&file, &mut header, 0)?;
        let (compressed, rotated, crc, searchable) = match &header[..8] {
            m if N == 3 && m == MAGIC_V2 => (false, false, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::OLDER => (true, false, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::SHA_ROTATED => (true, true, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::MAGIC => (true, true, true, false),
            m if m == <Width<N> as SupportedWidth<N>>::SEARCHABLE => (true, true, true, true),
            m if m == <Width<N> as SupportedWidth<N>>::SEARCHABLE_SHA => (true, true, false, true),
            m if Some(m) == <Width<N> as SupportedWidth<N>>::GENERATION7.map(|g| &g[..]) => (true, true, true, true),
            _ => return Err(invalid("bad index magic or version")),
        };
        // Directory entry: last row, the block checksum (4 bytes of CRC-32C or 32 of SHA-256), the block's length.
        let sum_len: usize = if crc { 4 } else { 32 };
        let rows = u64::from_le_bytes(header[8..16].try_into().unwrap());
        if u64::from_le_bytes(header[16..24].try_into().unwrap()) != BLOCK_ROWS {
            return Err(invalid("bad block size"));
        }
        let blocks = rows.div_ceil(BLOCK_ROWS);
        let entry_size = if compressed { row_bytes(N) + sum_len as u64 + 8 } else { META };
        let meta_len = blocks
            .checked_mul(entry_size)
            .ok_or_else(|| invalid("index length overflow"))?;
        let file_len = file.metadata()?.len();
        let offset = file_len
            .checked_sub(32)
            .and_then(|n| n.checked_sub(meta_len))
            .filter(|n| *n >= HEADER)
            .ok_or_else(|| invalid("index length mismatch"))?;
        if !compressed
            && offset
                != HEADER
                    .checked_add(
                        rows.checked_mul(row_bytes(N))
                            .ok_or_else(|| invalid("index length overflow"))?,
                    )
                    .ok_or_else(|| invalid("index length overflow"))?
        {
            return Err(invalid("index length mismatch"));
        }
        let size = usize::try_from(meta_len).map_err(|_| invalid("block directory too large"))?;
        let mut raw = vec![0u8; size];
        read_exact_at(&file, &mut raw, offset)?;
        let mut footer = [0u8; 32];
        read_exact_at(&file, &mut footer, offset + meta_len)?;
        let mut check = Sha256::new();
        check.update(header);
        check.update(&raw);
        if check.finalize().as_slice() != footer {
            return Err(invalid("index header/directory checksum mismatch"));
        }
        // Exact capacity: the directory is resident for the index's whole life (#162), so no growth slack.
        let capacity = usize::try_from(blocks).map_err(|_| invalid("block directory too large"))?;
        let mut entries = Vec::with_capacity(capacity);
        // SHA-256 formats only: one digest per block, outside the entries.
        let mut sha: Vec<[u8; 32]> = Vec::with_capacity(if crc { 0 } else { capacity });
        let mut data_pos = HEADER;
        for (i, item) in raw.chunks_exact(entry_size as usize).enumerate() {
            let w = row_bytes(N) as usize;
            let last = decode_row::<N>(&item[..w]);
            let mut crc_bytes = [0u8; 4];
            if crc { crc_bytes.copy_from_slice(&item[w..w + 4]) } else { sha.push(item[w..w + 32].try_into().unwrap()) }
            if last.iter().any(|x| x.0 == 0)
                || entries.last().is_some_and(|b: &BlockMeta<N>| b.last >= last)
            {
                return Err(invalid("invalid block directory"));
            }
            let len = if compressed {
                u64::from_le_bytes(item[w + sum_len..w + sum_len + 8].try_into().unwrap())
            } else {
                (rows - (i as u64) * BLOCK_ROWS).min(BLOCK_ROWS) * ROW
            };
            // A v6 block is a tag byte, headers and packed columns; its run-table layout adds at most a run table.
            let codec_header = if searchable { 1 + 9 * N as u64 } else { super::block_codec::header_len(N) as u64 };
            let codec_max = codec_header + BLOCK_ROWS * row_bytes(N) + if searchable { 13 + BLOCK_ROWS * 9 } else { 0 };
            if compressed && !(codec_header..=codec_max).contains(&len) {
                return Err(invalid("invalid compressed block length"));
            }
            let next = data_pos
                .checked_add(len)
                .filter(|n| *n <= offset)
                .ok_or_else(|| invalid("block offset out of range"))?;
            entries.push(BlockMeta {
                last,
                crc: crc_bytes,
                offset: data_pos,
            });
            data_pos = next;
        }
        if data_pos != offset {
            return Err(invalid("index data length mismatch"));
        }
        let instance = NEXT_INSTANCE.fetch_add(1, Ordering::Relaxed);
        let file = Arc::new(file);
        // Paged: fences over the directory just verified, then the entries, digests and raw bytes are dropped (a
        // SHA-256 format's digests are read back with their leaf). Compressed formats only.
        // Paged only where it charges less than the flat directory: a small file's fences plus a leaf cache at
        // capacity can exceed its whole directory.
        let flat_bytes = entries.len() * std::mem::size_of::<BlockMeta<N>>() + sha.len() * 32;
        let (dir, sha) = match paged_leaf_entries().filter(|_| compressed) {
            Some(k) => {
                let paged = Directory::Paged(Paged::new(&raw, &entries, k, entry_size as usize, !crc, offset, Arc::clone(&file), instance));
                if paged.resident_bytes() < flat_bytes { (paged, Vec::new()) } else { (Directory::Flat(entries), sha) }
            }
            None => (Directory::Flat(entries), sha),
        };
        Ok(Self {
            instance,
            epoch: AtomicU64::new(0),
            file,
            rows,
            trace_slot,
            identity: footer,
            dir,
            sha,
            data_end: offset,
            compressed,
            rotated,
            crc,
            searchable,
            cache: Arc::new(BlockCache::new(shared, compressed && searchable, trace_slot)),
            shard_capacity: cache_budget_mb()
                .saturating_mul(1024 * 1024)
                .checked_div(shares.max(1) * 16 * BLOCK_ROWS as usize * row_bytes(N) as usize)
                .unwrap_or(1)
                .max(1),
        })
    }
    pub fn identity(&self) -> [u8; 32] {
        self.identity
    }
    pub fn clear_cache(&self) -> io::Result<()> {
        self.cache.clear()?;
        #[cfg(test)]
        if let Some(hook) = CLEAR_HOOK.with(|h| h.borrow_mut().take()) { hook(self as &dyn std::any::Any) }
        // Then invalidate every thread's memo entries (they are keyed by epoch). Order matters under concurrent
        // reads: a reader memoizes under the epoch it loaded *before* its lookup. A reader that saw the old epoch
        // can only memoize under the old epoch (invalid after this bump), whatever it fetched. A reader that sees
        // the new epoch started after every shard was emptied, so its block comes from disk (checksummed): shards
        // are only ever filled from disk reads, never from memo entries.
        self.epoch.fetch_add(1, Ordering::AcqRel);
        Ok(())
    }
    /// Block `id`'s directory entry, byte length (to the next block's start, or to the end of the data for the last
    /// block) and, for a SHA-256 format, digest. A paged directory may read the leaf holding it.
    fn block_entry(&self, id: usize) -> io::Result<(BlockMeta<N>, usize, Option<[u8; 32]>)> {
        match &self.dir {
            Directory::Flat(blocks) => {
                let meta = *blocks.get(id).ok_or_else(|| invalid("missing block directory entry"))?;
                let end = blocks.get(id + 1).map_or(self.data_end, |b| b.offset);
                Ok((meta, (end - meta.offset) as usize, self.sha.get(id).copied()))
            }
            Directory::Paged(paged) => paged.entry_len(id),
        }
    }
    /// Bytes this index keeps resident outside the block cache budget: its block directory, one `BlockMeta` per block
    /// and SHA-256 digest (#162 memory breakdown, #177), or for a paged directory its fences and cached leaves (digests
    /// included). Nothing in the cache budget counts them.
    pub fn directory_bytes(&self) -> usize {
        self.dir.resident_bytes() + self.sha.capacity() * 32
    }
    /// Bytes this file's block cache is charged now.
    pub(crate) fn cache_used(&self) -> u64 { self.cache.used() }
    pub fn len(&self) -> u64 {
        self.rows
    }
    pub fn is_empty(&self) -> bool {
        self.rows == 0
    }
    /// Decoded rows of block `id` (scans and slices). An E block in the memo is decoded once and kept decoded there.
    fn block(&self, id: u64) -> io::Result<Arc<Vec<[TermId; N]>>> {
        match self.block_ref(id)? {
            BlockRef::Rows(rows) => Ok(rows),
            // Read within the headroom slot: verified by the read; its rows are not handed out as shared rows.
            BlockRef::Leased(_) => Ok(Arc::new(Vec::new())),
            encoded => {
                let rows = encoded.rows()?;
                let epoch = self.epoch.load(Ordering::Acquire);
                <Width<N> as SupportedWidth<N>>::memo().with(|m| {
                    for e in m.borrow_mut().iter_mut().flatten() {
                        if e.0 == self.instance && e.1 == epoch && e.2 == id { e.3 = BlockRef::Rows(Arc::clone(&rows)) }
                    }
                });
                Ok(rows)
            }
        }
    }
    /// Block `id` for a seek or a single-row read: decoded, or encoded when the cache holds it encoded only.
    /// Promotion follows shared-cache lookups only: a memo or cursor-hint hit never reaches `lookup`, so a block one
    /// thread keeps re-seeking stays encoded there, served at view cost (cheaper per seek than decoded rows).
    fn block_ref(&self, id: u64) -> io::Result<BlockRef<N>> {
        self.block_ref_with(id, None)
    }

    fn block_ref_with(
        &self, id: u64, prefetched: Option<(u64, &[u8])>,
    ) -> io::Result<BlockRef<N>> {
        // Per-thread memo of recently used blocks: leapfrog seeks and index nested-loop probes hit the same few
        // blocks back to back from every rayon worker, and taking the shard mutex each time serialized them
        // (mutex waits dominated a disk LUBM-1000 Q2 profile). Blocks are immutable for an index instance, so a
        // memo entry keyed by (instance, block) never goes stale.
        let epoch = self.epoch.load(Ordering::Acquire);
        let memo = <Width<N> as SupportedWidth<N>>::memo();
        if let Some(block) = self.memoized(id, epoch) {
            if cache_trace_enabled() && let Some(i) = self.trace_slot { MEMO_HITS.with(|c| c[i].fetch_add(1, Ordering::Relaxed)); }
            return Ok(block);
        }
        let bytes = prefetched.filter(|(read_epoch, _)| *read_epoch == epoch).map(|(_, bytes)| bytes);
        TRANSIENT.with(|t| t.set(false));
        let block = self.block_shared_ref(id, bytes)?;
        if TRANSIENT.with(|t| t.get()) { return Ok(block) }
        memo.with(|m| {
            let mut m = m.borrow_mut();
            let slot = m.iter().position(Option::is_none).unwrap_or_else(|| { m.rotate_left(1); MEMO_SLOTS - 1 });
            m[slot] = Some((self.instance, epoch, id, block.clone()));
        });
        Ok(block)
    }
    /// This thread's memo entry for block `id` at `epoch`, if any.
    fn memoized(&self, id: u64, epoch: u64) -> Option<BlockRef<N>> {
        <Width<N> as SupportedWidth<N>>::memo().with(|m| m.borrow().iter().flatten().find(|e| e.0 == self.instance && e.1 == epoch && e.2 == id).map(|e| e.3.clone()))
    }
    /// `block_shared` without decoding an E hit, unless the hit promotes it (its second touch keeps it decoded).
    fn block_shared_ref(&self, id: u64, prefetched: Option<&[u8]>) -> io::Result<BlockRef<N>> {
        match self.cache.lookup(id)? {
            Ok(Hit::Rows(rows)) => Ok(BlockRef::Rows(rows)),
            Ok(Hit::Encoded(encoded, promote)) => {
                if !promote { return Ok(BlockRef::Encoded(encoded)) }
                let rows = Arc::new(timed_read(READ_INDEX, || encoded.decode())?);
                self.cache.promote(id, &rows)?;
                Ok(BlockRef::Rows(rows))
            }
            Err(generation) => self.block_miss(id, generation, prefetched),
        }
    }
    #[cfg(test)]
    fn block_shared(&self, id: u64) -> io::Result<Arc<Vec<[TermId; N]>>> {
        let generation = match self.cache.lookup(id)? {
            Ok(Hit::Rows(rows)) => return Ok(rows),
            // E hit: decode from memory (the bytes were verified when cached); a second hit keeps the rows in D.
            Ok(Hit::Encoded(encoded, promote)) => {
                let rows = Arc::new(timed_read(READ_INDEX, || encoded.decode())?);
                if promote { self.cache.promote(id, &rows)? }
                return Ok(rows);
            }
            Err(generation) => generation,
        };
        match self.block_miss(id, generation, None)? {
            BlockRef::Rows(rows) => Ok(rows),
            _ => Err(io::Error::other("a block read within the I/O headroom is not handed out as shared rows")),
        }
    }
    /// A miss: read, verify and decode without holding the lock. Concurrent misses on one block may each read and
    /// decode it (first insert wins), so decoded blocks can transiently exceed the nominal cache budget.
    fn block_miss(
        &self, id: u64, generation: u64, prefetched: Option<&[u8]>,
    ) -> io::Result<BlockRef<N>> {
        // In a shared budget the read buffer is held in the process limit for the whole read: a reservation that a
        // kept block turns into its cache charge. Refused, this file first gives back its own cold blocks (explicitly,
        // below its floor if need be) and asks again; still refused, the block is read within this thread's slot of
        // the I/O headroom the base charged at open, and is never cached or kept by a cursor (`TRANSIENT`).
        use crate::memory_manager::Pool;
        let need = BlockCache::<N>::BLOCK_BYTES as usize;
        let mut hold = None;
        let mut headroom = None;
        // Under `Policy::Fixed` the caches keep to their own share, as before: no read reservation from the others'.
        if let Some((budget, _)) = &self.cache.shared && budget.sealed.get().is_some()
            && budget.memory.policy() != crate::memory_manager::Policy::Fixed
        {
            match budget.memory.reserve(Pool::Pipeline, need) {
                Ok(h) => hold = Some(h),
                Err(_) => {
                    self.cache.evict_own(need as u64);
                    match budget.memory.reserve(Pool::Pipeline, need) {
                        Ok(h) => hold = Some(h),
                        Err(need_spill) => {
                            let h = budget.headroom.get().ok_or_else(|| io::Error::new(ErrorKind::OutOfMemory,
                                format!("index block read refused by the memory limit ({need_spill:?}) and the base has no I/O headroom")))?;
                            // Read and decode within this thread's slot; the lease frees it once the block is decoded.
                            headroom = Some(SlotLease::take(h, SlotClass::Index, READ_SLOT_BYTES).map_err(|e| io::Error::new(ErrorKind::OutOfMemory,
                                format!("index block read refused by the memory limit ({need_spill:?}): {e}")))?);
                        }
                    }
                }
            }
        }
        let (rows, encoded) = timed_read(READ_INDEX, || {
            self.read_block_parts(id, self.cache.encoded && headroom.is_none(), prefetched)
        })?;
        #[cfg(test)]
        if let Some(hook) = MISS_HOOK.with(|h| h.borrow_mut().take()) { hook(self as &dyn std::any::Any) }
        if let Some(lease) = headroom {
            // The rows leave with their lease, never cached, memoized or kept by a hint (`TRANSIENT`).
            TRANSIENT.with(|t| t.set(true));
            return Ok(BlockRef::Leased(Arc::new(Leased { rows, _lease: lease })));
        }
        self.cache.insert(id, Arc::new(rows), encoded, generation, self.shard_capacity, hold).map(BlockRef::Rows)
    }
    /// Reads, checksums, decodes and validates one block from the file (no caching).
    fn read_block(&self, id: u64) -> io::Result<Vec<[TermId; N]>> {
        timed_read(READ_INDEX, || self.read_block_untimed(id))
    }
    fn read_block_untimed(&self, id: u64) -> io::Result<Vec<[TermId; N]>> { Ok(self.read_block_parts(id, false, None)?.0) }
    /// `read_block`, also keeping a searchable block's verified bytes and layout when `keep` (a two-tier cache's E
    /// entry).
    fn read_block_parts(
        &self, id: u64, keep: bool, prefetched: Option<&[u8]>,
    ) -> io::Result<(Vec<[TermId; N]>, Option<Encoded<N>>)> {
        let start = id
            .checked_mul(BLOCK_ROWS)
            .ok_or_else(|| invalid("block overflow"))?;
        if start >= self.rows {
            return Err(invalid("block out of range"));
        }
        let n = (self.rows - start).min(BLOCK_ROWS) as usize;
        let (meta, len, sha) = self.block_entry(id as usize)?;
        if let Some(bytes) = prefetched
            && let Ok((rows, layout)) = self.decode_block_bytes(id, n, &meta, len, sha, bytes)
        {
            let encoded = layout.filter(|_| keep).map(|layout| Encoded { bytes: bytes.into(), layout });
            return Ok((rows, encoded));
        }
        let mut bytes = vec![0; len];
        read_exact_at_traced(&self.file, &mut bytes, meta.offset, self.trace_slot)?;
        let (rows, layout) = self.decode_block_bytes(id, n, &meta, len, sha, &bytes)?;
        let encoded = layout.filter(|_| keep).map(|layout| Encoded { bytes: bytes.into_boxed_slice(), layout });
        Ok((rows, encoded))
    }

    /// Verify and decode an exact directory span (`len` bytes) from demand or read-ahead. `sha`: the block's digest
    /// (SHA-256 formats).
    fn decode_block_bytes(
        &self, id: u64, n: usize, meta: &BlockMeta<N>, len: usize, sha: Option<[u8; 32]>, bytes: &[u8],
    ) -> io::Result<(Vec<[TermId; N]>, Option<super::block_codec::v6::Layout<N>>)> {
        if bytes.len() != len {
            return Err(invalid("index block length mismatch"));
        }
        let intact = if self.crc { super::block_codec::crc32c::crc32c(bytes).to_le_bytes() == meta.crc } else { sha.is_some_and(|d| Sha256::digest(bytes).as_slice() == d) };
        if !intact {
            return Err(invalid("index block checksum mismatch"));
        }
        let mut layout = None;
        let rows: Vec<_> = if self.compressed {
            if self.searchable {
                let l = super::block_codec::v6::Layout::<N>::parse(bytes, n)?;
                let rows = l.view(bytes).decode()?;
                layout = Some(l);
                rows
            } else {
                super::block_codec::decode::<N>(bytes, n, self.rotated)?
            }
        } else {
            bytes.chunks_exact(row_bytes(N) as usize).map(decode_row::<N>).collect()
        };
        if rows.iter().any(|r| r.iter().any(|id| id.0 == 0))
            || rows.windows(2).any(|w| w[0] >= w[1])
            || rows.last() != Some(&meta.last)
            || (id > 0 && rows[0] <= self.dir.prev_last(id as usize)?)
        {
            return Err(invalid("invalid index block ordering"));
        }
        Ok((rows, layout))
    }
    fn row(&self, i: u64) -> io::Result<[TermId; N]> {
        if i >= self.rows {
            return Err(io::Error::new(
                ErrorKind::UnexpectedEof,
                "index row out of bounds",
            ));
        }
        self.block_ref(i / BLOCK_ROWS)?.row((i % BLOCK_ROWS) as usize).ok_or_else(|| invalid("index block shorter than its directory"))
    }
    /// The first row `>= key` (`> key` when `upper`), as a position; `hint` is where the previous search landed.
    fn bound_from(&self, hint: &mut Hint<N>, key: [TermId; N], upper: bool) -> io::Result<u64> {
        let prev = hint.pos;
        let Some((block, rows)) = self.block_for(hint, |m| m < &key || (upper && m == &key))? else { return Ok(self.rows) };
        let at = rows.bound_near(&key, upper, (prev.0 == block).then_some(prev.1));
        drop(rows);
        hint.pos = (block, at);
        Ok(block as u64 * BLOCK_ROWS + at as u64)
    }
    /// The first block whose last row fails `before` (the block directory is partitioned by it), with its rows, or
    /// `None` past the end. Starts from `hint`: the hinted block itself when it is the answer, else a galloping search
    /// forward from it when the answer is ahead, else a binary search of the whole directory. Updates `hint`.
    /// A cursor's hint (`keep`) holds the block and lends it out: a search that stays in the held block touches no
    /// shared count at all, and a move to another block moves the new `BlockRef` into the hint without a clone. Every
    /// rayon worker probes the same hot blocks, so each clone and drop of their `Arc` is a contended atomic.
    fn block_for<'h>(&self, hint: &'h mut Hint<N>, before: impl Fn(&[TermId; N]) -> bool) -> io::Result<Option<(usize, Rows<'h, N>)>> {
        let (b, a) = (hint.block, hint.anchor);
        let (block, len, full) = match &self.dir {
            Directory::Flat(blocks) => {
                let past = |i: usize| before(&blocks[i].last);
                let (block, full) = if b < blocks.len() && !past(b) && (b == 0 || past(b - 1)) {
                    probe_trace(PROBE_SAME_BLOCK);
                    (b, false)
                } else if b < blocks.len() && past(b) {
                    // Every block below `lo` is before the key; widen the step until a block that is not.
                    probe_trace(PROBE_GALLOP);
                    let (mut lo, mut hi, mut step) = (b + 1, b + 1, 1);
                    while hi < blocks.len() && past(hi) { lo = hi + 1; hi = lo + step; step *= 2; }
                    let end = hi.min(blocks.len());
                    (lo + blocks[lo..end].partition_point(|m| before(&m.last)), false)
                } else if a < blocks.len() && a < b && (a == 0 || past(a - 1)) {
                    // Behind the hint but not behind the anchor: the answer is the anchor block or ahead of it (gallop).
                    probe_trace(PROBE_ANCHOR);
                    if !past(a) { (a, false) } else {
                        let (mut lo, mut hi, mut step) = (a + 1, a + 1, 1);
                        while hi < blocks.len() && past(hi) { lo = hi + 1; hi = lo + step; step *= 2; }
                        (lo + blocks[lo..hi.min(blocks.len())].partition_point(|m| before(&m.last)), false)
                    }
                } else {
                    probe_trace(PROBE_FULL);
                    (blocks.partition_point(|m| before(&m.last)), true)
                };
                (block, blocks.len(), full)
            }
            Directory::Paged(paged) => {
                let (block, full) = paged.block_for(b, a, &before)?;
                (block, paged.blocks, full)
            }
        };
        if full { hint.anchor = block }
        if block == len { return Ok(None) }
        if !hint.keep {
            probe_trace(PROBE_LOOKUPS);
            TRANSIENT.with(|t| t.set(false));
            let rows = self.block_ref(block as u64)?;
            TRANSIENT.with(|t| t.set(false));
            hint.block = block;
            return Ok(Some((block, Rows::Owned(rows))));
        }
        if matches!(&hint.rows, Some((id, _)) if *id == block) {
            probe_trace(PROBE_ROWS_KEPT);
        } else {
            probe_trace(PROBE_LOOKUPS);
            TRANSIENT.with(|t| t.set(false));
            let rows = self.block_ref(block as u64)?;
            if TRANSIENT.with(|t| t.replace(false)) {
                // A block read within the I/O headroom is not kept: the cursor keeps only its position (`block`).
                hint.rows = None;
                hint.block = block;
                return Ok(Some((block, Rows::Owned(rows))));
            }
            hint.rows = Some((block, rows));
        }
        hint.block = block;
        let hint: &'h Hint<N> = hint;
        let Some((_, rows)) = &hint.rows else { unreachable!("a kept hint holds the block it just found") };
        Ok(Some((block, Rows::Held(rows))))
    }
    pub fn range(&self, prefix: &[TermId]) -> io::Result<std::ops::Range<u64>> { self.range_from(&mut Hint::default(), prefix) }
    /// The positions of the rows whose first column lies in `[lo, hi)`. Both ends are insertion points, so neither
    /// needs to occur in the index; `lo >= hi` is empty.
    pub fn range_between(&self, lo: TermId, hi: TermId) -> io::Result<std::ops::Range<u64>> {
        let mut hint = Hint::default();
        let mut key = [TermId(0); N];
        key[0] = lo;
        let start = self.bound_from(&mut hint, key, false)?;
        if lo >= hi { return Ok(start..start) }
        key[0] = hi;
        Ok(start..self.bound_from(&mut hint, key, false)?)
    }
    fn range_from(&self, hint: &mut Hint<N>, prefix: &[TermId]) -> io::Result<std::ops::Range<u64>> {
        if prefix.len() > N {
            return Err(io::Error::new(
                ErrorKind::InvalidInput,
                "prefix longer than the index rows",
            ));
        }
        let (mut low, mut high) = ([TermId(0); N], [TermId(u64::MAX); N]);
        low[..prefix.len()].copy_from_slice(prefix);
        high[..prefix.len()].copy_from_slice(prefix);
        Ok(self.bound_from(hint, low, false)?..self.bound_from(hint, high, true)?)
    }
    /// Counts and seeks that resume from the previous probe's block (`Probe`): about one block step per probe when
    /// the probe keys ascend, and never worse than `range` / `seek_value` otherwise.
    pub fn cursor(&self) -> Cursor<'_, N> { Cursor { index: self, hint: Hint { keep: true, ..Hint::default() } } }
    /// Copies at most one decoded block from the given position.
    pub fn block_slice(&self, start: u64, end: u64) -> io::Result<Vec<[TermId; N]>> {
        self.block_slice_with(start, end, None)
    }

    fn block_slice_with(
        &self, start: u64, end: u64, prefetched: Option<(u64, &[u8])>,
    ) -> io::Result<Vec<[TermId; N]>> {
        if start >= end || end > self.rows {
            return Err(invalid("invalid block slice"));
        }
        let from = (start % BLOCK_ROWS) as usize;
        let count = (end - start).min(BLOCK_ROWS - start % BLOCK_ROWS) as usize;
        // A cached encoded block is read in place, only the rows asked for, with no decode of the whole block and no
        // promotion (#144: the storage gate's timed runs decoded ~400 E blocks per watdiv query this way).
        match self.block_ref_with(start / BLOCK_ROWS, prefetched)? {
            BlockRef::Rows(rows) => Ok(rows[from..from + count].to_vec()),
            BlockRef::Leased(l) => Ok(l.rows.get(from..from + count).ok_or_else(|| invalid("index block shorter than its directory"))?.to_vec()),
            BlockRef::Encoded(e) => {
                if from + count > e.layout.rows() { return Err(invalid("index block shorter than its directory")) }
                let mut out = Vec::with_capacity(count);
                e.layout.view(&e.bytes).rows_into(from, from + count, &mut out);
                Ok(out)
            }
        }
    }
    /// Read a full-scan block without populating the shared query cache.
    pub fn block_slice_uncached(&self, start: u64, end: u64) -> io::Result<Vec<[TermId; N]>> {
        if start >= end || end > self.rows { return Err(invalid("invalid block slice")); }
        let rows = self.read_block(start / BLOCK_ROWS)?;
        let from = (start % BLOCK_ROWS) as usize;
        let count = (end - start).min(BLOCK_ROWS - start % BLOCK_ROWS) as usize;
        Ok(rows[from..from + count].to_vec())
    }

    pub fn seek_value(&self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        self.seek_value_from(&mut Hint::default(), prefix, target)
    }
    fn seek_value_from(&self, hint: &mut Hint<N>, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        if prefix.len() >= N {
            return Ok(None);
        }
        let mut key = [TermId(0); N];
        key[..prefix.len()].copy_from_slice(prefix);
        key[prefix.len()] = target;
        let prev = hint.pos;
        let Some((block, rows)) = self.block_for(hint, |m| m < &key)? else { return Ok(None) };
        let at = rows.bound_near(&key, false, (prev.0 == block).then_some(prev.1));
        let row = rows.row(at);
        drop(rows);
        hint.pos = (block, at);
        let Some(row) = row else {
            return Ok(None);
        };
        if &row[..prefix.len()] == prefix {
            Ok(Some(row[prefix.len()]))
        } else {
            Ok(None)
        }
    }
    pub fn get(&self, i: u64) -> io::Result<[TermId; N]> {
        self.row(i)
    }
    /// Read-ahead planning (#187, L3b): block `block`'s byte range in the file, `(offset, length)`, from the
    /// directory, without reading or caching any block; `None` past the last block. Blocks are laid out in order, so
    /// adjacent blocks whose ranges touch can be read with one `pread`. A paged directory may read a leaf; one that
    /// fails to read gives `None` too, which only plans no read-ahead: the block's demand read reports the error.
    pub fn block_span(&self, block: u64) -> Option<(u64, usize)> {
        let id = usize::try_from(block).ok()?;
        self.block_entry(id).ok().map(|(b, len, _)| (b.offset, len))
    }
    /// Read-ahead planning (#187): whether block `block` is in the shared cache, in either tier. A peek: unlike a
    /// read, it marks nothing referenced and promotes nothing. (A thread's own block memo is not consulted.)
    pub fn is_cached(&self, block: u64) -> bool { self.cache.cache_holds(block) }
    /// Read-ahead planning (#187): whether a read of `block` on **this thread** would be served from memory, by the
    /// shared cache or by this thread's block memo (which can still hold a block the cache has evicted). A peek, as
    /// `is_cached`; call it on the thread that will consume the block, since every thread has its own memo.
    pub fn is_cached_here(&self, block: u64) -> bool {
        self.cache.cache_holds(block) || self.memoized(block, self.epoch.load(Ordering::Acquire)).is_some()
    }
    /// The most blocks one `prefetch_prefixes` batch may read: half the budget this index's cache draws on.
    fn prefetch_cap_blocks(&self) -> usize {
        let block = BlockCache::<N>::BLOCK_BYTES;
        let budget = self.cache.budget_bytes().unwrap_or((self.shard_capacity * CACHE_SHARDS) as u64 * block);
        usize::try_from(budget / 2 / block).unwrap_or(usize::MAX).max(1)
    }
    /// Batched probes (#192): the distinct blocks that `prefixes` start in and the shared cache doesn't hold, at most
    /// half this index's cache budget (`prefetch_cap_blocks`), so one large morsel can't flush the hot set.
    pub fn prefetch_plan(&self, prefixes: &[&[TermId]]) -> Vec<u64> {
        let mut ids: Vec<u64> = prefixes.iter().filter_map(|p| {
            let mut key = [TermId(0); N];
            key[..p.len().min(N)].copy_from_slice(&p[..p.len().min(N)]);
            // A paged directory leaf that fails to read skips the prefix: the probe's own search reports it.
            let b = self.dir.partition_point(|m| m < &key).ok()?;
            (b < self.dir.len()).then_some(b as u64)
        }).collect();
        ids.sort_unstable();
        ids.dedup();
        ids.retain(|&id| !self.is_cached(id));
        ids.truncate(self.prefetch_cap_blocks());
        ids
    }
    /// `prefetch_plan`, then those blocks read `depth` at a time. On a store larger than the cache each probe's block
    /// is a random device read (about 110 us on this machine's SSD); a join's probes issued as one batch overlap those
    /// reads instead of paying them one by one. Returns how many blocks were read.
    pub fn prefetch_prefixes(&self, prefixes: &[&[TermId]], depth: usize) -> usize {
        let ids = self.prefetch_plan(prefixes);
        let work: Vec<(&Self, u64)> = ids.iter().map(|&id| (self, id)).collect();
        read_blocks_parallel(&work, depth);
        ids.len()
    }
    /// The distinct first-column values, ascending: every block is read, verified and decoded as by a scan, in
    /// parallel and without populating the shared cache (like `block_slice_uncached`).
    pub fn first_keys(&self) -> io::Result<Vec<TermId>> {
        use rayon::prelude::*;
        let parts: Vec<Vec<TermId>> = (0..self.dir.len())
            .into_par_iter()
            .with_min_len(64)
            .map(|id| {
                let rows = self.read_block(id as u64)?;
                let mut keys: Vec<TermId> = Vec::new();
                for r in &rows { if keys.last() != Some(&r[0]) { keys.push(r[0]) } }
                Ok(keys)
            })
            .collect::<io::Result<_>>()?;
        let mut out: Vec<TermId> = Vec::with_capacity(parts.iter().map(Vec::len).sum());
        for part in parts {
            // Blocks are in key order, so only a block's first value can repeat the previous block's last.
            let skip = usize::from(out.last().is_some() && out.last() == part.first());
            out.extend_from_slice(&part[skip..]);
        }
        Ok(out)
    }
    /// Read and verify every data block; can be expensive for large indexes.
    pub fn validate(&self) -> io::Result<()> {
        for i in 0..self.dir.len() {
            self.block(i as u64)?;
        }
        Ok(())
    }
}
/// Opens a store data file (an index or the dictionary) for reading. With `TRIPLELIGHT_COLD_READS=1` (measurement only,
/// #192), reads bypass the OS page cache on macOS (`F_NOCACHE`), so every block read reaches the device as it would
/// for a store far larger than RAM, without root and without touching other processes' cache. The application's own
/// caches are unaffected. Other systems ignore the variable (the Linux harness caps the page cache with a cgroup).
pub(crate) fn open_data_file(path: &Path) -> io::Result<File> {
    let file = File::open(path)?;
    #[cfg(target_os = "macos")]
    if cold_reads() {
        use std::os::fd::AsRawFd;
        const F_NOCACHE: std::ffi::c_int = 48;
        unsafe extern "C" { fn fcntl(fd: std::ffi::c_int, cmd: std::ffi::c_int, ...) -> std::ffi::c_int; }
        // SAFETY: an fcntl flag on a descriptor this function owns.
        if unsafe { fcntl(file.as_raw_fd(), F_NOCACHE, 1 as std::ffi::c_int) } == -1 {
            return Err(io::Error::last_os_error());
        }
    }
    Ok(file)
}
/// Whether `TRIPLELIGHT_COLD_READS=1` is set (read once).
pub fn cold_reads() -> bool {
    static COLD: OnceLock<bool> = OnceLock::new();
    *COLD.get_or_init(|| std::env::var_os("TRIPLELIGHT_COLD_READS").is_some_and(|v| v == "1"))
}
fn read_exact_at(file: &File, buf: &mut [u8], offset: u64) -> io::Result<()> {
    read_exact_at_traced(file, buf, offset, None)
}
fn read_exact_at_traced(
    file: &File,
    mut buf: &mut [u8],
    mut offset: u64,
    slot: Option<usize>,
) -> io::Result<()> {
    while !buf.is_empty() {
        if cache_trace_enabled() && let Some(i) = slot {
            READS[i].fetch_add(1, Ordering::Relaxed);
        }
        io_total(IO_PREADS, 1);
        match file.read_at(buf, offset) {
            Ok(0) => return Err(io::Error::new(ErrorKind::UnexpectedEof, "short index read")),
            Ok(n) => {
                io_total(IO_PREAD_BYTES, n as u64);
                if cache_trace_enabled() && let Some(i) = slot {
                    BYTES[i].fetch_add(n as u64, Ordering::Relaxed);
                }
                offset += n as u64;
                buf = &mut buf[n..];
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(())
}
#[cfg(test)]
mod tests;
