//! Fallible immutable on-disk ordered index with block checksums.
//! Checksums detect accidental corruption; the manifest is not authenticated.
use crate::model::TermId;
use sha2::{Digest, Sha256};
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
    CACHE_MB_OVERRIDE.store(value, Ordering::Relaxed);
    Ok(())
}
pub(super) fn cache_budget_mb() -> usize {
    let value = CACHE_MB_OVERRIDE.load(Ordering::Relaxed);
    if value != 0 {
        return value;
    }
    *DEFAULT_CACHE_MB.get_or_init(|| {
        physical_memory_bytes().map_or(256, |bytes| {
            usize::try_from(bytes / 4 / (1024 * 1024))
                .unwrap_or(256)
                .max(1)
        })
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
    /// The previous format: tag-rotated columns allowed, per-block SHA-256. Still read.
    #[doc(hidden)]
    const SHA_ROTATED: &'static [u8; 8];
    /// The previous compressed format (no rotated columns), still read.
    #[doc(hidden)]
    const OLDER: &'static [u8; 8];
    #[doc(hidden)]
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<N>; MEMO_SLOTS]>>;
}
impl SupportedWidth<3> for Width<3> {
    const MAGIC: &'static [u8; 8] = MAGIC_V5;
    const SEARCHABLE: &'static [u8; 8] = MAGIC_V6;
    const SEARCHABLE_SHA: &'static [u8; 8] = MAGIC_V6_SHA;
    const SHA_ROTATED: &'static [u8; 8] = MAGIC_V4;
    const OLDER: &'static [u8; 8] = MAGIC_V3;
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<3>; MEMO_SLOTS]>> { &BLOCK_MEMO }
}
impl SupportedWidth<4> for Width<4> {
    const MAGIC: &'static [u8; 8] = MAGIC_QUAD_V3;
    const SEARCHABLE: &'static [u8; 8] = MAGIC_QUAD_V4;
    const SEARCHABLE_SHA: &'static [u8; 8] = MAGIC_QUAD_V4_SHA;
    const SHA_ROTATED: &'static [u8; 8] = MAGIC_QUAD_V2;
    const OLDER: &'static [u8; 8] = MAGIC_QUAD_V1;
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<4>; MEMO_SLOTS]>> { &BLOCK_MEMO_QUAD }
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
    #[cfg(test)]
    if WRITE_OLDER_ON_THIS_THREAD.with(|c| c.get()) { return write_index_format(out, count, rows, Format::Older) }
    write_index_format(out, count, rows, written_format())
}
/// The format new indexes are written in, from `TRIPLELIGHT_INDEX_FORMAT` (read once): `6` writes `RDFIDX06`/`RDFQIX04`
/// and `6sha` their SHA-256 variant, the flags the searchable blocks sit behind until their gate passes. Any other
/// value, or none, writes the current format.
fn written_format() -> Format {
    static FORMAT: std::sync::OnceLock<Format> = std::sync::OnceLock::new();
    *FORMAT.get_or_init(|| match std::env::var("TRIPLELIGHT_INDEX_FORMAT").as_deref() {
        Ok("6") => Format::Searchable,
        Ok("6sha") => Format::SearchableSha,
        _ => Format::Current,
    })
}
/// Whether new indexes are written with searchable blocks (`written_format`).
pub fn searchable_writes() -> bool { matches!(written_format(), Format::Searchable | Format::SearchableSha) }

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
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    let (rotate, crc, searchable) = (format != Format::Older, matches!(format, Format::Current | Format::Searchable), matches!(format, Format::Searchable | Format::SearchableSha));
    let mut header = [0u8; 24];
    header[..8].copy_from_slice(match format {
        Format::Current => <Width<N> as SupportedWidth<N>>::MAGIC,
        Format::Searchable => <Width<N> as SupportedWidth<N>>::SEARCHABLE,
        Format::SearchableSha => <Width<N> as SupportedWidth<N>>::SEARCHABLE_SHA,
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
            let bytes = if searchable { super::block_codec::v6::encode(block, rotate)? } else { super::block_codec::encode(block, rotate)? };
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
#[derive(Clone, Copy)]
struct BlockMeta<const N: usize> {
    last: [TermId; N],
    checksum: [u8; 32],
    offset: u64,
    length: usize,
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
    /// The thread that inserted it, which allocated its blocks: an eviction elsewhere hands them back there (#168).
    home: home_free::Home,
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
}
impl<const N: usize> BlockRef<N> {
    /// The first row `>= key` (`> key` when `upper`), as a block-relative position: `partition_point` on decoded
    /// rows, a binary search on the encoded bytes otherwise (rows are unique, so at most one equals `key`).
    fn bound(&self, key: &[TermId; N], upper: bool) -> usize {
        match self {
            BlockRef::Rows(r) => r.partition_point(|x| x < key || (upper && x == key)),
            BlockRef::Encoded(e) => {
                let view = e.layout.view(&e.bytes);
                let at = view.lower_bound(&key[..]);
                if upper && at < e.layout.rows() && view.row(at) == *key { at + 1 } else { at }
            }
        }
    }
    /// Row `i`, or `None` past the block's end.
    fn row(&self, i: usize) -> Option<[TermId; N]> {
        match self {
            BlockRef::Rows(r) => r.get(i).copied(),
            BlockRef::Encoded(e) => (i < e.layout.rows()).then(|| e.layout.view(&e.bytes).row(i)),
        }
    }
    /// All rows, decoding an E block.
    fn rows(&self) -> io::Result<Arc<Vec<[TermId; N]>>> {
        match self { BlockRef::Rows(r) => Ok(Arc::clone(r)), BlockRef::Encoded(e) => Ok(Arc::new(timed_read(READ_INDEX, || e.decode())?)) }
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
struct Hint<const N: usize> { block: usize, keep: bool, rows: Option<(usize, BlockRef<N>)> }
impl<const N: usize> Default for Hint<N> { fn default() -> Self { Hint { block: usize::MAX, keep: false, rows: None } } }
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
static PROBE_SEARCHES: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];
const PROBE_SAME_BLOCK: usize = 0;
const PROBE_GALLOP: usize = 1;
const PROBE_FULL: usize = 2;
fn probe_trace(kind: usize) { if cache_trace_enabled() { PROBE_SEARCHES[kind].fetch_add(1, Ordering::Relaxed); } }
/// Directory searches since the last call, then reset: `[same block, gallop, full]`.
pub fn take_probe_trace() -> [u64; 3] { PROBE_SEARCHES.each_ref().map(|c| c.swap(0, Ordering::Relaxed)) }
/// Unique per opened index, so a thread's block memo can never confuse two indexes (no address reuse).
static NEXT_INSTANCE: AtomicU64 = AtomicU64::new(1);
/// An immutable sorted index of `N`-ID rows (3 for triples, 4 for graph-first quads).
pub struct DiskIndex<const N: usize = 3> {
    instance: u64,
    /// Bumped by `clear_cache`; memo entries from an older epoch are ignored, so verification re-reads from disk.
    epoch: AtomicU64,
    file: File,
    rows: u64,
    identity: [u8; 32],
    blocks: Vec<BlockMeta<N>>,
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
    hand: AtomicUsize,
    /// Decoded bytes of two-tier caches (part of `used`), and their cap (`decoded_share_percent` of `capacity`).
    decoded: AtomicU64,
    decoded_cap: u64,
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
    pub(crate) fn new(capacity: u64) -> Arc<Self> {
        Arc::new(SharedBlockBudget {
            capacity,
            used: AtomicU64::new(0),
            members: Default::default(),
            sealed: OnceLock::new(),
            hand: AtomicUsize::new(0),
            decoded: AtomicU64::new(0),
            decoded_cap: capacity / 100 * decoded_share_percent(),
        })
    }
    /// Counts `bytes` in (positive) or out.
    fn charge(&self, bytes: i64) {
        if bytes >= 0 { self.used.fetch_add(bytes as u64, Ordering::Relaxed); } else { self.used.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
    }
    /// Bytes charged now.
    #[cfg(test)]
    fn used(&self) -> u64 { self.used.load(Ordering::Relaxed) }
    fn register(&self, member: std::sync::Weak<dyn ClockMember>) {
        self.members.lock().unwrap_or_else(|p| p.into_inner()).push(member);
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
        if members.is_empty() { return }
        let trace = cache_trace_enabled();
        if trace { ROOM[0].fetch_add(1, Ordering::Relaxed); }
        // Two full CLOCK passes over every shard of every file at most (a second chance costs one pass).
        let steps = members.len() * CACHE_SHARDS * 2 * 64;
        for _ in 0..steps {
            if self.fits(need) { return }
            if trace { ROOM[1].fetch_add(1, Ordering::Relaxed); }
            let Some(m) = members[self.hand.fetch_add(1, Ordering::Relaxed) % members.len()].upgrade() else { continue };
            if m.used() <= m.floor() { continue }
            m.clock_step();
        }
    }
    /// Whether `need` more bytes fit now. Before `seal` everything fits (no room-making while the base opens).
    fn fits(&self, need: u64) -> bool {
        self.sealed.get().is_none() || self.used.load(Ordering::Relaxed) + need <= self.capacity
    }
}
/// Shards per index cache.
const CACHE_SHARDS: usize = 16;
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
        self.charge_member(bytes);
        if let Some((budget, _)) = &self.shared { budget.charge(bytes) }
    }
    /// `charge` without the shared budget: for blocks leaving the cache, whose budget bytes are returned only when
    /// they are actually freed (`bury`).
    fn charge_member(&self, bytes: i64) {
        if bytes >= 0 { self.bytes.fetch_add(bytes as u64, Ordering::Relaxed); } else { self.bytes.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        // A level for the trace only: kept while tracing (fixed per process), so it costs nothing otherwise.
        if cache_trace_enabled() && let Some(i) = self.trace_slot {
            if bytes >= 0 { RESIDENT[i].fetch_add(bytes as u64, Ordering::Relaxed); } else { RESIDENT[i].fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        }
    }
    /// Frees blocks that left the cache (shard lock released), each on the thread that allocated it when that is
    /// another live thread with room in its mailbox, and returns their bytes to the shared budget once freed.
    /// Until then they count as used: a miss meanwhile may evict a little more than CLOCK alone would, at most
    /// `home_free::SLOTS`-many mailboxes of `home_free::CAP` blocks, well under 1% of a 0.5 GiB budget.
    fn bury(&self, dead: Vec<Entry<N>>) {
        for e in dead {
            let budget = |bytes: u64| budget_bytes(&self.shared, bytes);
            match (e.rows, e.encoded) {
                (Some(rows), Some(enc)) => {
                    home_free::release(rows, &e.home, budget(Self::BLOCK_BYTES));
                    home_free::release(enc, &e.home, budget(e.charged - Self::BLOCK_BYTES));
                }
                (Some(rows), None) => home_free::release(rows, &e.home, budget(e.charged)),
                (None, Some(enc)) => home_free::release(enc, &e.home, budget(e.charged)),
                (None, None) => if let Some((b, _)) = &self.shared { b.charge(-(e.charged as i64)) },
            }
        }
    }
    /// Counts decoded bytes of the two-tier cache in or out of the budget's D tier (already in `charge`).
    fn charge_decoded(&self, bytes: i64) {
        if let Some((budget, _)) = &self.shared {
            if bytes >= 0 { budget.decoded.fetch_add(bytes as u64, Ordering::Relaxed); } else { budget.decoded.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        }
        if cache_trace_enabled() && let Some(i) = self.trace_slot {
            if bytes >= 0 { RESIDENT_DECODED[i].fetch_add(bytes as u64, Ordering::Relaxed); } else { RESIDENT_DECODED[i].fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        }
    }
    fn shard(&self, id: u64) -> &RwLock<CacheShard<N>> { &self.shards[(id as usize) % self.shards.len()] }
    /// Whether block `id` is cached, in either tier (tests).
    #[cfg(test)]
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
        if budget.fits(need) { return false }
        let local = self.used() > *floor && !self.full_inserts.fetch_add(1, Ordering::Relaxed).is_multiple_of(GLOBAL_EVERY);
        if !local { budget.make_room(need) }
        local
    }
    /// Evicts from `cache` (this file's shard, write lock held) until `need` more bytes fit the budget, within two
    /// CLOCK passes: whether anything was evicted.
    fn evict_local(&self, cache: &mut CacheShard<N>, need: u64, dead: &mut Vec<Entry<N>>) -> bool {
        let Some((budget, _)) = &self.shared else { return false };
        let mut evicted = false;
        for _ in 0..=2 * cache.clock.len() {
            if budget.fits(need) { break }
            match self.step_locked(cache, dead) { Some(true) => evicted = true, Some(false) => {} None => break }
        }
        if evicted && cache_trace_enabled() { ROOM[2].fetch_add(1, Ordering::Relaxed); }
        evicted
    }
    /// Caches a block read on a miss that saw `generation`: decoded `rows` for a one-tier cache, or `encoded` (E
    /// only) for a two-tier one. Alone, a full shard (`capacity` blocks) evicts its own cold blocks; in a shared
    /// budget, room is made as `room` says. A block another miss inserted meanwhile wins; a clear since
    /// `generation` leaves it uncached. Returns the rows the caller should use.
    fn insert(&self, id: u64, rows: Arc<Vec<[TermId; N]>>, encoded: Option<Encoded<N>>, generation: u64, capacity: usize) -> io::Result<Arc<Vec<[TermId; N]>>> {
        let encoded = encoded.filter(|_| self.encoded);
        let bytes = encoded.as_ref().map_or(Self::BLOCK_BYTES, Encoded::charged);
        // Blocks this thread allocated and another thread evicted are freed here, by their own thread (#168).
        home_free::drain();
        let local = self.room(bytes);
        // Declared before the guard, so evicted blocks are freed after the shard lock is released.
        let mut dead = Vec::new();
        let mut cache = self.shard(id).write().map_err(|_| poisoned())?;
        if let Some(entry) = cache.entries.get(&id) {
            entry.referenced.store(true, Ordering::Relaxed);
            if let Some(cached) = &entry.rows { return Ok(Arc::clone(cached)) }
            return Ok(rows);
        }
        if cache.generation != generation { return Ok(rows) }
        if self.shared.is_none() {
            while cache.entries.len() >= capacity {
                if self.step_locked(&mut cache, &mut dead).is_none() { break }
            }
        }
        let evicted = local && self.evict_local(&mut cache, bytes, &mut dead);
        let entry = match encoded {
            Some(e) => Entry { rows: None, encoded: Some(Arc::new(e)), charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(false), home: home_free::here() },
            None => Entry { rows: Some(Arc::clone(&rows)), encoded: None, charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(false), home: home_free::here() },
        };
        cache.entries.insert(id, entry);
        cache.clock.push_back(id);
        self.charge(bytes as i64);
        drop(cache);
        self.bury(dead);
        // This shard had nothing to give (empty, or emptied by the pass): take the room globally instead.
        if local && !evicted && let Some((budget, _)) = &self.shared { budget.make_room(0) }
        Ok(rows)
    }
    /// Keeps `rows`, decoded from E entry `id` by a promoting hit, as its D tier, then demotes this shard's oldest
    /// decoded entries while D is over its share. Two threads promoting one entry decode it twice; the first keeps
    /// its rows, the other's are only returned.
    fn promote(&self, id: u64, rows: &Arc<Vec<[TermId; N]>>) -> io::Result<()> {
        let Some((budget, _)) = &self.shared else { return Ok(()) };
        // Demoted rows and evicted blocks are freed after the shard lock is released (declared before the guard).
        let mut demoted: Vec<(Arc<Vec<[TermId; N]>>, home_free::Home)> = Vec::new();
        let mut dead = Vec::new();
        let mut cache = self.shard(id).write().map_err(|_| poisoned())?;
        let Some(entry) = cache.entries.get_mut(&id) else { return Ok(()) };
        if entry.rows.is_some() { return Ok(()) }
        entry.rows = Some(Arc::clone(rows));
        entry.charged += Self::BLOCK_BYTES;
        cache.decoded.push_back(id);
        self.charge(Self::BLOCK_BYTES as i64);
        self.charge_decoded(Self::BLOCK_BYTES as i64);
        if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[1][i].fetch_add(1, Ordering::Relaxed); }
        // Demote oldest-promoted first (FIFO: D is small and refilled by second touches), never the block just kept.
        let mut passes = cache.decoded.len();
        while budget.decoded.load(Ordering::Relaxed) > budget.decoded_cap && passes > 0 {
            passes -= 1;
            let Some(old) = cache.decoded.pop_front() else { break };
            if old == id { cache.decoded.push_back(old); continue }
            if let Some(e) = cache.entries.get_mut(&old) && let Some(rows) = e.rows.take() {
                demoted.push((rows, e.home.clone()));
                e.charged -= Self::BLOCK_BYTES;
                e.touched.store(false, Ordering::Relaxed);
                self.charge_member(-(Self::BLOCK_BYTES as i64));
                self.charge_decoded(-(Self::BLOCK_BYTES as i64));
                if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[2][i].fetch_add(1, Ordering::Relaxed); }
            }
        }
        // Making room for the decoded copy: as for an insert.
        if !budget.fits(0) {
            let local = self.room(0);
            if local { self.evict_local(&mut cache, 0, &mut dead); }
        }
        drop(cache);
        self.bury(dead);
        for (rows, home) in demoted {
            home_free::release(rows, &home, budget_bytes(&self.shared, Self::BLOCK_BYTES));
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
            self.charge_member(-(bytes as i64));
            self.charge_decoded(-(decoded as i64));
            let entries = std::mem::take(&mut cache.entries);
            cache.clock.clear();
            cache.decoded.clear();
            cache.generation += 1;
            drop(cache);
            self.bury(entries.into_values().collect());
        }
        Ok(())
    }
    /// One CLOCK step on `cache` (its write lock held): `Some(true)` evicted (both tiers), `Some(false)` a second
    /// chance.
    /// The evicted entry goes to `dead`, for the caller to drop once the lock is released: freeing a block can be the
    /// slow path of the allocator (a free from another thread than the one that allocated it, #152/#168), and
    /// under the write lock it would stall every reader of the shard.
    fn step_locked(&self, cache: &mut CacheShard<N>, dead: &mut Vec<Entry<N>>) -> Option<bool> {
        let old = cache.clock.pop_front()?;
        let referenced = cache.entries.get(&old).is_some_and(|e| e.referenced.swap(false, Ordering::Relaxed));
        if referenced {
            cache.clock.push_back(old);
            return Some(false);
        }
        if let Some(entry) = cache.entries.remove(&old) {
            // The budget gets these bytes back when `bury` frees the block.
            self.charge_member(-(entry.charged as i64));
            if entry.rows.is_some() && entry.encoded.is_some() { self.charge_decoded(-(Self::BLOCK_BYTES as i64)) }
            dead.push(entry);
        }
        if cache_trace_enabled() && let Some(i) = self.trace_slot { EVICTIONS[i].fetch_add(1, Ordering::Relaxed); }
        Some(true)
    }
}
impl<const N: usize> ClockMember for BlockCache<N> {
    fn used(&self) -> u64 { self.bytes.load(Ordering::Relaxed) }
    fn floor(&self) -> u64 { self.shared.as_ref().map_or(0, |(_, floor)| *floor) }
    fn clock_step(&self) -> Option<u64> {
        let shard = &self.shards[self.hand.fetch_add(1, Ordering::Relaxed) % self.shards.len()];
        let mut dead = Vec::new();
        let mut cache = shard.try_write().ok()?;
        let before = self.bytes.load(Ordering::Relaxed);
        let stepped = self.step_locked(&mut cache, &mut dead).map(|_| before.saturating_sub(self.bytes.load(Ordering::Relaxed)));
        drop(cache);
        self.bury(dead);
        stepped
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
        let file = File::open(path)?;
        let mut header = [0; 24];
        read_exact_at(&file, &mut header, 0)?;
        let (compressed, rotated, crc, searchable) = match &header[..8] {
            m if N == 3 && m == MAGIC_V2 => (false, false, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::OLDER => (true, false, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::SHA_ROTATED => (true, true, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::MAGIC => (true, true, true, false),
            m if m == <Width<N> as SupportedWidth<N>>::SEARCHABLE => (true, true, true, true),
            m if m == <Width<N> as SupportedWidth<N>>::SEARCHABLE_SHA => (true, true, false, true),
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
        let mut entries = Vec::new();
        let mut data_pos = HEADER;
        for (i, item) in raw.chunks_exact(entry_size as usize).enumerate() {
            let w = row_bytes(N) as usize;
            let last = decode_row::<N>(&item[..w]);
            let mut checksum = [0u8; 32];
            checksum[..sum_len].copy_from_slice(&item[w..w + sum_len]);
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
                checksum,
                offset: data_pos,
                length: usize::try_from(len).map_err(|_| invalid("block too large"))?,
            });
            data_pos = next;
        }
        if data_pos != offset {
            return Err(invalid("index data length mismatch"));
        }
        Ok(Self {
            instance: NEXT_INSTANCE.fetch_add(1, Ordering::Relaxed),
            epoch: AtomicU64::new(0),
            file,
            rows,
            trace_slot,
            identity: footer,
            blocks: entries,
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
    pub fn len(&self) -> u64 {
        self.rows
    }
    pub fn is_empty(&self) -> bool {
        self.rows == 0
    }
    /// Decoded rows of block `id` (scans and slices). An E block in the memo is decoded once and kept decoded there.
    fn block(&self, id: u64) -> io::Result<Arc<Vec<[TermId; N]>>> {
        match self.block_ref_for(id, true)? {
            BlockRef::Rows(rows) => Ok(rows),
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
    /// Seeks never promote (#167 profile): an encoded block is searched in place at view cost, cheaper per seek
    /// than decoded rows, so decoding it for a seek only spends a decode (and, with D capped, a demotion and
    /// re-promotion of the same blocks under a large seek working set such as LUBM q9). Scans (`block`) promote.
    fn block_ref(&self, id: u64) -> io::Result<BlockRef<N>> { self.block_ref_for(id, false) }
    /// `block_ref`; `scan`: the caller will decode the block anyway, so a promoting E hit keeps the rows (D).
    /// Promotion follows shared-cache lookups only: a memo or cursor-hint hit never reaches `lookup`.
    fn block_ref_for(&self, id: u64, scan: bool) -> io::Result<BlockRef<N>> {
        // Per-thread memo of recently used blocks: leapfrog seeks and index nested-loop probes hit the same few
        // blocks back to back from every rayon worker, and taking the shard mutex each time serialized them
        // (mutex waits dominated a disk LUBM-1000 Q2 profile). Blocks are immutable for an index instance, so a
        // memo entry keyed by (instance, block) never goes stale.
        let epoch = self.epoch.load(Ordering::Acquire);
        let memo = <Width<N> as SupportedWidth<N>>::memo();
        if let Some(block) = memo.with(|m| m.borrow().iter().flatten().find(|e| e.0 == self.instance && e.1 == epoch && e.2 == id).map(|e| e.3.clone())) {
            if cache_trace_enabled() && let Some(i) = self.trace_slot { MEMO_HITS.with(|c| c[i].fetch_add(1, Ordering::Relaxed)); }
            return Ok(block);
        }
        let block = self.block_shared_ref(id, scan)?;
        memo.with(|m| {
            let mut m = m.borrow_mut();
            let slot = m.iter().position(Option::is_none).unwrap_or_else(|| { m.rotate_left(1); MEMO_SLOTS - 1 });
            m[slot] = Some((self.instance, epoch, id, block.clone()));
        });
        Ok(block)
    }
    /// `block_shared` without decoding an E hit, unless the hit promotes it on a scan (its second touch keeps it
    /// decoded).
    fn block_shared_ref(&self, id: u64, scan: bool) -> io::Result<BlockRef<N>> {
        match self.cache.lookup(id)? {
            Ok(Hit::Rows(rows)) => Ok(BlockRef::Rows(rows)),
            Ok(Hit::Encoded(encoded, promote)) => {
                if !(promote && scan) { return Ok(BlockRef::Encoded(encoded)) }
                let rows = Arc::new(timed_read(READ_INDEX, || encoded.decode())?);
                self.cache.promote(id, &rows)?;
                Ok(BlockRef::Rows(rows))
            }
            Err(generation) => Ok(BlockRef::Rows(self.block_miss(id, generation)?)),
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
        self.block_miss(id, generation)
    }
    /// A miss: read, verify and decode without holding the lock. Concurrent misses on one block may each read and
    /// decode it (first insert wins), so decoded blocks can transiently exceed the nominal cache budget.
    fn block_miss(&self, id: u64, generation: u64) -> io::Result<Arc<Vec<[TermId; N]>>> {
        let (rows, encoded) = timed_read(READ_INDEX, || self.read_block_parts(id, self.cache.encoded))?;
        #[cfg(test)]
        if let Some(hook) = MISS_HOOK.with(|h| h.borrow_mut().take()) { hook(self as &dyn std::any::Any) }
        self.cache.insert(id, Arc::new(rows), encoded, generation, self.shard_capacity)
    }
    /// Reads, checksums, decodes and validates one block from the file (no caching).
    fn read_block(&self, id: u64) -> io::Result<Vec<[TermId; N]>> {
        timed_read(READ_INDEX, || self.read_block_untimed(id))
    }
    fn read_block_untimed(&self, id: u64) -> io::Result<Vec<[TermId; N]>> { Ok(self.read_block_parts(id, false)?.0) }
    /// `read_block`, also keeping a searchable block's verified bytes and layout when `keep` (a two-tier cache's E
    /// entry).
    fn read_block_parts(&self, id: u64, keep: bool) -> io::Result<(Vec<[TermId; N]>, Option<Encoded<N>>)> {
        let start = id
            .checked_mul(BLOCK_ROWS)
            .ok_or_else(|| invalid("block overflow"))?;
        if start >= self.rows {
            return Err(invalid("block out of range"));
        }
        let n = (self.rows - start).min(BLOCK_ROWS) as usize;
        let meta = self
            .blocks
            .get(id as usize)
            .ok_or_else(|| invalid("missing block directory entry"))?;
        let mut bytes = vec![0; meta.length];
        read_exact_at_traced(&self.file, &mut bytes, meta.offset, self.trace_slot)?;
        let intact = if self.crc { super::block_codec::crc32c::crc32c(&bytes).to_le_bytes() == meta.checksum[..4] } else { Sha256::digest(&bytes).as_slice() == meta.checksum };
        if !intact {
            return Err(invalid("index block checksum mismatch"));
        }
        let mut layout = None;
        let rows: Vec<_> = if self.compressed {
            if self.searchable {
                let l = super::block_codec::v6::Layout::<N>::parse(&bytes, n)?;
                let rows = l.view(&bytes).decode()?;
                layout = Some(l);
                rows
            } else {
                super::block_codec::decode::<N>(&bytes, n, self.rotated)?
            }
        } else {
            bytes.chunks_exact(row_bytes(N) as usize).map(decode_row::<N>).collect()
        };
        if rows.iter().any(|r| r.iter().any(|id| id.0 == 0))
            || rows.windows(2).any(|w| w[0] >= w[1])
            || rows.last() != Some(&meta.last)
            || (id > 0 && rows[0] <= self.blocks[id as usize - 1].last)
        {
            return Err(invalid("invalid index block ordering"));
        }
        let encoded = layout.filter(|_| keep).map(|layout| Encoded { bytes: bytes.into_boxed_slice(), layout });
        Ok((rows, encoded))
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
        let Some((block, rows)) = self.block_for(hint, |m| m < &key || (upper && m == &key))? else { return Ok(self.rows) };
        Ok(block as u64 * BLOCK_ROWS + rows.bound(&key, upper) as u64)
    }
    /// The first block whose last row fails `before` (the block directory is partitioned by it), with its rows, or
    /// `None` past the end. Starts from `hint`: the hinted block itself when it is the answer, else a galloping search
    /// forward from it when the answer is ahead, else a binary search of the whole directory. Updates `hint`.
    fn block_for(&self, hint: &mut Hint<N>, before: impl Fn(&[TermId; N]) -> bool) -> io::Result<Option<(usize, BlockRef<N>)>> {
        let (blocks, b) = (&self.blocks, hint.block);
        let past = |i: usize| before(&blocks[i].last);
        let block = if b < blocks.len() && !past(b) && (b == 0 || past(b - 1)) {
            probe_trace(PROBE_SAME_BLOCK);
            b
        } else if b < blocks.len() && past(b) {
            // Every block below `lo` is before the key; widen the step until a block that is not.
            probe_trace(PROBE_GALLOP);
            let (mut lo, mut hi, mut step) = (b + 1, b + 1, 1);
            while hi < blocks.len() && past(hi) { lo = hi + 1; hi = lo + step; step *= 2; }
            let end = hi.min(blocks.len());
            lo + blocks[lo..end].partition_point(|m| before(&m.last))
        } else {
            probe_trace(PROBE_FULL);
            blocks.partition_point(|m| before(&m.last))
        };
        if block == blocks.len() { return Ok(None) }
        let rows = match &hint.rows {
            Some((id, rows)) if *id == block => rows.clone(),
            _ => self.block_ref(block as u64)?,
        };
        hint.block = block;
        if hint.keep { hint.rows = Some((block, rows.clone())) }
        Ok(Some((block, rows)))
    }
    pub fn range(&self, prefix: &[TermId]) -> io::Result<std::ops::Range<u64>> { self.range_from(&mut Hint::default(), prefix) }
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
        if start >= end || end > self.rows {
            return Err(invalid("invalid block slice"));
        }
        let rows = self.block(start / BLOCK_ROWS)?;
        let from = (start % BLOCK_ROWS) as usize;
        let count = (end - start).min(BLOCK_ROWS - start % BLOCK_ROWS) as usize;
        Ok(rows[from..from + count].to_vec())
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
        let Some((_, rows)) = self.block_for(hint, |m| m < &key)? else { return Ok(None) };
        let Some(row) = rows.row(rows.bound(&key, false)) else {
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
    /// The distinct first-column values, ascending: every block is read, verified and decoded as by a scan, in
    /// parallel and without populating the shared cache (like `block_slice_uncached`).
    pub fn first_keys(&self) -> io::Result<Vec<TermId>> {
        use rayon::prelude::*;
        let parts: Vec<Vec<TermId>> = (0..self.blocks.len())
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
        for i in 0..self.blocks.len() {
            self.block(i as u64)?;
        }
        Ok(())
    }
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
        match file.read_at(buf, offset) {
            Ok(0) => return Err(io::Error::new(ErrorKind::UnexpectedEof, "short index read")),
            Ok(n) => {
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
/// Memory available to this process in bytes, if it can be determined: macOS `sysctl hw.memsize`; Linux
/// `/proc/meminfo` `MemTotal`, capped by the process's cgroup memory limit (a container or a `systemd-run` scope), so
/// the default cache and build budgets fit inside the limit.
/// Computed once per process. On macOS this spawns `sysctl`, and a child process may briefly share the parent's
/// open file descriptions until it execs; spawning on every disk open made it likely that a concurrently closed
/// database's directory lock (flock) outlived its close for a few milliseconds. Caching removes this repeated
/// source; it does not make immediate reopen race-free against the first call or any other child spawned by the
/// process.
pub fn physical_memory_bytes() -> Option<u64> {
    static MEMORY: std::sync::OnceLock<Option<u64>> = std::sync::OnceLock::new();
    *MEMORY.get_or_init(read_physical_memory_bytes)
}

/// The tightest memory limit on the process's cgroups, from `/proc/self/cgroup` (`groups`) and the files `read` returns:
/// cgroup v2 `memory.max` of the process's group and of each ancestor, or cgroup v1 `memory.limit_in_bytes`. `None` if
/// there is no numeric limit (`max`, or nothing readable). A v1 "unlimited" value is a huge number, which the caller's
/// `min` with `MemTotal` makes harmless.
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn cgroup_memory_limit(groups: &str, read: &dyn Fn(&str) -> Option<String>) -> Option<u64> {
    let number = |file: String| read(&file).and_then(|t| t.trim().parse::<u64>().ok());
    let mut tightest: Option<u64> = None;
    for line in groups.lines() {
        let mut parts = line.splitn(3, ':');
        let (Some(_), Some(controllers), Some(path)) = (parts.next(), parts.next(), parts.next()) else { continue };
        let path = path.trim_end_matches('/');
        let limits: Vec<u64> = if controllers.is_empty() {
            // v2: "0::/a/b". The group and every ancestor up to the root can carry a limit.
            let mut dir = path.to_string();
            let mut found = Vec::new();
            loop {
                found.extend(number(format!("/sys/fs/cgroup{dir}/memory.max")));
                match dir.rfind('/') { Some(i) => dir.truncate(i), None => break }
            }
            found
        } else if controllers.split(',').any(|c| c == "memory") {
            // The group's own path, or, inside a v1 container whose memory mount is its own group, the mount root.
            let own = number(format!("/sys/fs/cgroup/memory{path}/memory.limit_in_bytes"));
            own.or_else(|| number("/sys/fs/cgroup/memory/memory.limit_in_bytes".to_string())).into_iter().collect()
        } else {
            Vec::new()
        };
        for limit in limits { tightest = Some(tightest.map_or(limit, |t| t.min(limit))) }
    }
    tightest
}

fn read_physical_memory_bytes() -> Option<u64> {
    #[cfg(target_os = "macos")]
    {
        let out = std::process::Command::new("/usr/sbin/sysctl")
            .args(["-n", "hw.memsize"])
            .output()
            .ok()?;
        if !out.status.success() {
            return None;
        }
        return String::from_utf8_lossy(&out.stdout)
            .trim()
            .parse::<u64>()
            .ok();
    }
    #[cfg(target_os = "linux")]
    {
        let info = std::fs::read_to_string("/proc/meminfo").ok()?;
        let kb: u64 = info
            .lines()
            .find(|l| l.starts_with("MemTotal:"))?
            .split_whitespace()
            .nth(1)?
            .parse()
            .ok()?;
        let total = kb * 1024;
        let groups = std::fs::read_to_string("/proc/self/cgroup").unwrap_or_default();
        let limit = cgroup_memory_limit(&groups, &|path| std::fs::read_to_string(path).ok());
        return Some(limit.map_or(total, |limit| limit.min(total)));
    }
    #[allow(unreachable_code)]
    None
}

/// `bytes` of `shared`'s budget, to return when a block is freed (`home_free::release`).
fn budget_bytes(shared: &Option<(Arc<SharedBlockBudget>, u64)>, bytes: u64) -> Option<(Arc<SharedBlockBudget>, u64)> {
    shared.as_ref().map(|(b, _)| (Arc::clone(b), bytes))
}

/// Evicted cache blocks are freed on the thread that allocated them (#168). A block decoded by one query thread and
/// evicted by another was freed by the evictor: with mimalloc that is a cross-thread free, and the #152 profile put
/// 235 of 236 `mi_free_try_collect_mt` frames on exactly that drop. Each thread has a mailbox; an evictor on another
/// thread puts the block there, and the owner frees it at its next cache insert, a same-thread free. The mailbox is
/// bounded (`CAP`), never grows past it (so its buffer is the owner's own allocation), and closes when its thread
/// exits, draining what it holds; a full or closed mailbox means the evictor frees the block itself, as before.
/// A block still referenced elsewhere (a thread memo, a cursor hint) is freed wherever that last reference drops.
mod home_free {
    use super::SharedBlockBudget;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{Arc, Mutex};

    /// Blocks a mailbox holds at most.
    pub(super) const CAP: usize = 8;

    pub(super) struct Mailbox {
        items: Mutex<Vec<Garbage>>,
        open: AtomicBool,
    }
    /// Where a block goes back to: its allocating thread's mailbox (8 bytes per cache entry).
    pub(super) type Home = Arc<Mailbox>;

    /// One `Arc` handed over as a raw pointer plus its drop, so the mailbox holds blocks of any width without
    /// boxing them (a box made by the evictor would itself be freed cross-thread). Dropping it frees the block and
    /// then returns its bytes to the budget, exactly once.
    struct Garbage {
        ptr: *const (),
        drop_arc: unsafe fn(*const ()),
        budget: Option<(Arc<SharedBlockBudget>, u64)>,
    }
    // SAFETY: built only from `Arc<T>` with `T: Send + Sync` (`release`), so dropping it on any thread is sound.
    unsafe impl Send for Garbage {}
    impl Drop for Garbage {
        fn drop(&mut self) {
            // SAFETY: `ptr` came from `Arc::<T>::into_raw` in `release`, with `drop_arc` = `drop_raw::<T>`, and is
            // dropped once.
            unsafe { (self.drop_arc)(self.ptr) };
            if let Some((budget, bytes)) = self.budget.take() { budget.charge(-(bytes as i64)) }
        }
    }
    unsafe fn drop_raw<T>(ptr: *const ()) {
        // SAFETY: see `Garbage::drop`.
        drop(unsafe { Arc::from_raw(ptr as *const T) })
    }

    /// The thread's own mailbox; closing it on thread exit frees what it holds.
    struct Own(Home);
    impl Drop for Own {
        fn drop(&mut self) {
            let mut items = self.0.items.lock().unwrap_or_else(|p| p.into_inner());
            self.0.open.store(false, Ordering::Release);
            items.clear();
        }
    }
    thread_local! {
        static OWN: Own = Own(Arc::new(Mailbox { items: Mutex::new(Vec::with_capacity(CAP)), open: AtomicBool::new(true) }));
    }

    /// This thread's mailbox, for a block it is caching. A thread already exiting gets a closed one, so blocks it
    /// cached are freed by whoever evicts them.
    pub(super) fn here() -> Home {
        OWN.try_with(|o| Arc::clone(&o.0)).unwrap_or_else(|_| Arc::new(Mailbox { items: Mutex::new(Vec::new()), open: AtomicBool::new(false) }))
    }

    /// Frees the blocks other threads handed back to this one.
    pub(super) fn drain() {
        let _ = OWN.try_with(|o| {
            let Ok(mut items) = o.0.items.try_lock() else { return };
            // Popping keeps the buffer (allocated by this thread) for the next round.
            while items.pop().is_some() {}
        });
    }

    /// Drops `block` on `home`'s thread if that is another live thread with room, otherwise here; `budget` bytes go
    /// back to the shared budget when the block is freed.
    pub(super) fn release<T: Send + Sync>(block: Arc<T>, home: &Home, budget: Option<(Arc<SharedBlockBudget>, u64)>) {
        let g = Garbage { ptr: Arc::into_raw(block) as *const (), drop_arc: drop_raw::<T>, budget };
        let mine = OWN.try_with(|o| Arc::ptr_eq(&o.0, home)).unwrap_or(true);
        if mine || !home.open.load(Ordering::Acquire) { return }
        let mut items = home.items.lock().unwrap_or_else(|p| p.into_inner());
        if home.open.load(Ordering::Acquire) && items.len() < CAP { items.push(g); return }
        drop(items);
    }

    #[cfg(test)]
    pub(super) fn pending(home: &Home) -> usize { home.items.lock().unwrap().len() }
}

#[cfg(test)]
mod tests {
    /// The cgroup limit is the tightest `memory.max` on the group or an ancestor (v2), or the v1 memory controller's
    /// limit; `max` or a missing file means no limit.
    #[test]
    fn cgroup_memory_limit_takes_the_tightest_limit() {
        let files = |entries: &'static [(&'static str, &'static str)]| move |path: &str| {
            entries.iter().find(|(p, _)| *p == path).map(|(_, v)| v.to_string())
        };
        let v2 = files(&[
            ("/sys/fs/cgroup/system.slice/bench.scope/memory.max", "8589934592\n"),
            ("/sys/fs/cgroup/system.slice/memory.max", "max\n"),
            ("/sys/fs/cgroup/memory.max", "max\n"),
        ]);
        assert_eq!(cgroup_memory_limit("0::/system.slice/bench.scope\n", &v2), Some(8 << 30));
        let parent = files(&[("/sys/fs/cgroup/a/memory.max", "4294967296"), ("/sys/fs/cgroup/a/b/memory.max", "max")]);
        assert_eq!(cgroup_memory_limit("0::/a/b", &parent), Some(4 << 30), "an ancestor's limit applies");
        let nested = files(&[("/sys/fs/cgroup/a/memory.max", "4294967296"), ("/sys/fs/cgroup/a/b/memory.max", "8589934592")]);
        assert_eq!(cgroup_memory_limit("0::/a/b", &nested), Some(4 << 30), "the tightest of several limits wins");
        let docker = files(&[("/sys/fs/cgroup/memory.max", "17179869184")]);
        assert_eq!(cgroup_memory_limit("0::/\n", &docker), Some(16 << 30), "a container sees its group as the root");
        assert_eq!(cgroup_memory_limit("0::/x", &files(&[("/sys/fs/cgroup/x/memory.max", "max")])), None);
        let v1 = files(&[("/sys/fs/cgroup/memory/docker/abc/memory.limit_in_bytes", "2147483648")]);
        assert_eq!(cgroup_memory_limit("12:cpu,cpuacct:/docker/abc\n11:memory:/docker/abc\n", &v1), Some(2 << 30));
        let v1_container = files(&[("/sys/fs/cgroup/memory/memory.limit_in_bytes", "1073741824")]);
        assert_eq!(cgroup_memory_limit("11:memory:/docker/abc\n", &v1_container), Some(1 << 30), "a v1 container sees its group at the mount root");
        assert_eq!(cgroup_memory_limit("", &files(&[])), None);
        assert_eq!(cgroup_memory_limit("garbage\n", &files(&[])), None);
    }
    use super::*;
    /// #168: a block another thread evicts goes back to the thread that allocated it, and is freed (and its bytes
    /// returned to the budget) at that thread's next drain; a full or closed mailbox frees it on the evicting
    /// thread; a thread that exits frees what its mailbox holds.
    #[test]
    fn evicted_blocks_are_freed_on_their_own_thread() {
        use std::sync::mpsc;
        struct Probe(Arc<AtomicUsize>);
        impl Drop for Probe { fn drop(&mut self) { self.0.fetch_add(1, Ordering::SeqCst); } }
        let cap = home_free::CAP;
        let budget = SharedBlockBudget::new(1 << 20);
        budget.charge(100 * (cap as i64 + 2));
        let freed = Arc::new(AtomicUsize::new(0));
        let (to_owner, owner_rx) = mpsc::channel::<()>();
        let (to_test, test_rx) = mpsc::channel::<(home_free::Home, Vec<Arc<Probe>>)>();
        let f = Arc::clone(&freed);
        let owner = std::thread::spawn(move || {
            let home = home_free::here();
            let blocks: Vec<Arc<Probe>> = (0..cap + 1).map(|_| Arc::new(Probe(Arc::clone(&f)))).collect();
            to_test.send((Arc::clone(&home), blocks)).unwrap();
            owner_rx.recv().unwrap();
            // The evictor filled the mailbox; this thread's drain frees those blocks here.
            assert_eq!(home_free::pending(&home), cap);
            home_free::drain();
            assert_eq!(home_free::pending(&home), 0);
            owner_rx.recv().unwrap();
        });
        let (home, blocks) = test_rx.recv().unwrap();
        for b in blocks { home_free::release(b, &home, Some((Arc::clone(&budget), 100))) }
        // CAP went to the owner's mailbox, still charged; the one past CAP was freed here at once.
        assert_eq!(freed.load(Ordering::SeqCst), 1);
        assert_eq!(budget.used(), 100 * (cap as u64 + 1));
        to_owner.send(()).unwrap();
        while freed.load(Ordering::SeqCst) < cap + 1 { std::thread::yield_now() }
        while budget.used() > 100 { std::thread::yield_now() }
        // A block for a thread that has exited is freed by the evictor.
        to_owner.send(()).unwrap();
        owner.join().unwrap();
        home_free::release(Arc::new(Probe(Arc::clone(&freed))), &home, Some((Arc::clone(&budget), 100)));
        assert_eq!(freed.load(Ordering::SeqCst), cap + 2);
        assert_eq!(budget.used(), 0);
        // Blocks still in a mailbox when its thread exits are freed then.
        let (tx, rx) = mpsc::channel::<home_free::Home>();
        let (go, wait) = mpsc::channel::<()>();
        let t = std::thread::spawn(move || { tx.send(home_free::here()).unwrap(); wait.recv().unwrap(); });
        let home = rx.recv().unwrap();
        home_free::release(Arc::new(Probe(Arc::clone(&freed))), &home, None);
        assert_eq!(home_free::pending(&home), 1);
        go.send(()).unwrap();
        t.join().unwrap();
        assert_eq!(freed.load(Ordering::SeqCst), cap + 3);
        // A block released on its own thread is freed at once.
        home_free::release(Arc::new(Probe(Arc::clone(&freed))), &home_free::here(), None);
        assert_eq!(freed.load(Ordering::SeqCst), cap + 4);
    }
    #[test]
    fn fallible_stream_propagates_errors_and_rejects_wrong_count() {
        let row = [TermId(1), TermId(2), TermId(3)];
        let input = vec![Ok(row), Err(io::Error::other("source failed"))];
        let err = write_index_stream(Vec::new(), 2, input.into_iter()).unwrap_err();
        assert!(err.to_string().contains("source failed"));
        assert!(write_index_stream(Vec::new(), 2, [Ok(row)].into_iter()).is_err());
    }
    #[test]
    fn block_boundaries_cache_and_late_short_read() {
        let path = std::env::temp_dir().join(format!("rdf-cache-{}", std::process::id()));
        let rows: Vec<_> = (1..=700)
            .map(|i| [TermId(i), TermId(1), TermId(2)])
            .collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        for n in [1, 255, 256, 257, 512, 513, 700, 701] {
            let start = (n - 1).min(700);
            assert_eq!(
                index.range(&[TermId(n)]).unwrap(),
                start..(start + u64::from(n <= 700))
            );
        }
        // Cached blocks remain usable by design; a miss after external truncation reports an error.
        drop(index);
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let cut = index.blocks[2].offset as usize + index.blocks[2].length / 2;
        std::fs::write(&path, &bytes[..cut]).unwrap();
        assert!(index.get(699).is_err());
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn first_keys_match_a_scan_across_block_boundaries_and_check_corruption() {
        let path = std::env::temp_dir().join(format!("rdf-first-keys-{}", std::process::id()));
        // Runs of 1..=300 rows per key, so keys span block boundaries (256 rows) in every way: a key ending a block,
        // starting the next, and one covering whole blocks.
        let rows: Vec<[TermId; 3]> = (1..=200u64)
            .flat_map(|k| (1..=(k * 37) % 301 + 1).map(move |j| [TermId(k * 3), TermId(1), TermId(j)]))
            .collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        assert!(index.blocks.len() > 64, "enough blocks to split across threads");
        let mut expected: Vec<TermId> = rows.iter().map(|r| r[0]).collect();
        expected.dedup();
        assert_eq!(index.first_keys().unwrap(), expected);
        // Every block is verified, as by a scan.
        drop(index);
        let mut bad = bytes.clone();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let at = index.blocks[70].offset as usize + 3;
        bad[at] ^= 0xff;
        std::fs::write(&path, &bad).unwrap();
        assert!(index.first_keys().is_err());
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn uncached_stats_blocks_do_not_pollute_cache_and_check_corruption() {
        let path = std::env::temp_dir().join(format!("rdf-stats-uncached-{}", std::process::id()));
        let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        assert_eq!(index.block_slice_uncached(256, 512).unwrap(), rows[256..512]);
        assert_eq!(index.cache.used(), 0);
        let mut bad = bytes;
        bad[index.blocks[1].offset as usize + 3] ^= 0xff;
        std::fs::write(&path, bad).unwrap();
        assert!(index.block_slice_uncached(256, 512).is_err());
        std::fs::remove_file(path).unwrap();
    }
    /// Two index files in one shared budget: the one being read grows past half the budget (its old fixed share)
    /// by taking the idle file's cold blocks, the idle one keeps its floor, and the total stays within the budget.
    #[test]
    fn a_shared_budget_gives_a_hot_file_the_idle_files_room_down_to_its_floor() {
        let dir = std::env::temp_dir().join(format!("rdf-shared-budget-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let rows: Vec<[TermId; 3]> = (1..=40 * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let block = BlockCache::<3>::BLOCK_BYTES;
        // room for 20 blocks in all; each file's old share would be 10, its floor is 4
        let budget = SharedBlockBudget::new(20 * block);
        let open = |name: &str| {
            let mut bytes = Vec::new();
            write_index(&mut bytes, rows.clone().into_iter()).unwrap();
            std::fs::write(dir.join(name), &bytes).unwrap();
            DiskIndex::<3>::open_in_budget(dir.join(name), 2, &budget, 4 * block).unwrap()
        };
        let (hot, idle) = (open("hot"), open("idle"));
        budget.seal();
        // the idle file is read once, end to end: it fills its half
        for i in 0..10 { idle.get(i * BLOCK_ROWS).unwrap(); }
        // the hot file reads 16 blocks over and over (more than its old share of 10)
        for _ in 0..4 { for i in 0..16 { hot.block_shared(i).unwrap(); } }
        let (h, d) = (hot.cache.used() / block, idle.cache.used() / block);
        assert!(h >= 15, "the hot file grew past its old share: {h} blocks (idle {d})");
        assert!(d >= 4, "the idle file kept its floor: {d} blocks");
        assert!(h + d <= 20 + 1, "the budget holds: {h} + {d}");
        // clearing a file returns its bytes to the budget
        hot.clear_cache().unwrap();
        assert_eq!(budget.used(), idle.cache.used());
        std::fs::remove_dir_all(&dir).unwrap();
    }
    /// A hot file above its floor evicts mostly its own blocks, but a file below its floor still gets its floor back
    /// from it: the budget stays shared (#144).
    #[test]
    fn a_file_below_its_floor_takes_room_from_a_hot_file_that_evicts_locally() {
        let dir = std::env::temp_dir().join(format!("rdf-shared-floor-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let rows: Vec<[TermId; 3]> = (1..=40 * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let block = BlockCache::<3>::BLOCK_BYTES;
        let budget = SharedBlockBudget::new(20 * block);
        let open = |name: &str| {
            let mut bytes = Vec::new();
            write_index(&mut bytes, rows.clone().into_iter()).unwrap();
            std::fs::write(dir.join(name), &bytes).unwrap();
            DiskIndex::<3>::open_in_budget(dir.join(name), 2, &budget, 4 * block).unwrap()
        };
        let (hot, late) = (open("hot"), open("late"));
        budget.seal();
        // the hot file fills the whole budget and churns over 40 blocks
        for _ in 0..3 { for i in 0..40 { hot.block_shared(i).unwrap(); } }
        assert!(late.cache.used() == 0 && hot.cache.used() >= 19 * block);
        // the late file reads 6 blocks twice: below its floor it takes room from the hot file every miss
        for _ in 0..2 { for i in 0..6 { late.block_shared(i).unwrap(); } }
        let (h, l) = (hot.cache.used() / block, late.cache.used() / block);
        assert!(l >= 4, "the late file reached its floor: {l} blocks (hot {h})");
        assert!(h + l <= 20 + 1, "the budget holds: {h} + {l}");
        std::fs::remove_dir_all(&dir).unwrap();
    }
    /// A searchable file in a shared budget, as a base opens it: `n` blocks of 256 rows.
    fn searchable_in_budget(dir: &Path, name: &str, n: u64, budget: &Arc<SharedBlockBudget>, floor: u64) -> DiskIndex<3> {
        let rows: Vec<[TermId; 3]> = (1..=n * BLOCK_ROWS).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index_format(&mut bytes, rows.len() as u64, rows.into_iter().map(Ok), Format::Searchable).unwrap();
        std::fs::write(dir.join(name), &bytes).unwrap();
        DiskIndex::<3>::open_in_budget(dir.join(name), 2, budget, floor).unwrap()
    }
    /// Two tiers (#144): a miss caches the block encoded only; the first hit decodes it from memory without
    /// promoting; the second keeps it decoded too. The answers are the same at every step.
    #[test]
    fn a_searchable_block_is_cached_encoded_and_promoted_on_its_second_hit() {
        let dir = std::env::temp_dir().join(format!("rdf-two-tier-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
        let index = searchable_in_budget(&dir, "spo", 8, &budget, 0);
        budget.seal();
        assert!(index.cache.encoded, "a searchable file in a shared budget has two tiers");
        let first = index.block_shared(3).unwrap();
        assert!(index.cache.cache_holds(3) && !index.cache.holds_decoded(3), "a miss caches E only");
        let encoded_bytes = index.cache.used();
        assert!(encoded_bytes < BlockCache::<3>::BLOCK_BYTES, "an E entry costs less than a decoded block: {encoded_bytes}");
        assert_eq!(*index.block_shared(3).unwrap(), *first);
        assert!(!index.cache.holds_decoded(3), "the first hit decodes without promoting");
        assert_eq!(*index.block_shared(3).unwrap(), *first);
        assert!(index.cache.holds_decoded(3), "the second hit promotes");
        assert_eq!(index.cache.used(), encoded_bytes + BlockCache::<3>::BLOCK_BYTES);
        assert_eq!(budget.decoded.load(Ordering::Relaxed), BlockCache::<3>::BLOCK_BYTES);
        assert_eq!(*index.block_shared(3).unwrap(), *first, "a D hit");
        index.clear_cache().unwrap();
        assert_eq!((budget.used(), budget.decoded.load(Ordering::Relaxed)), (0, 0), "a clear returns both tiers");
        std::fs::remove_dir_all(&dir).unwrap();
    }
    /// The reader paths search an E block in place (#143/#144): `get`, `range`, `seek_value` and a cursor give the
    /// same answers on encoded blocks as on decoded rows, for every prefix length and for keys on, between and past
    /// rows, and an E hit stays encoded (no decode, no promotion) until its second touch.
    #[test]
    fn seeks_on_encoded_blocks_answer_as_decoded_blocks_do() {
        let dir = std::env::temp_dir().join(format!("rdf-view-seeks-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        // Runs of equal subjects and predicates (the run-table layout) and spread objects (frame of reference).
        let mut rows: Vec<[TermId; 3]> = (0..40 * BLOCK_ROWS).map(|i| [TermId(1 + i / 7), TermId(1 + (i * 13) % 5), TermId(1 + (i * 7919) % 100_000)]).collect();
        rows.sort_unstable();
        rows.dedup();
        let path = dir.join("spo");
        let mut bytes = Vec::new();
        write_index_format(&mut bytes, rows.len() as u64, rows.iter().copied().map(Ok), Format::Searchable).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
        let enc = DiskIndex::<3>::open_in_budget(&path, 2, &budget, 0).unwrap();
        budget.seal();
        let plain = DiskIndex::<3>::open(&path).unwrap();
        assert!(enc.cache.encoded && !plain.cache.encoded);
        // One miss per block caches it encoded; a later lookup outside the memo is an E hit.
        let blocks = enc.blocks.len() as u64;
        for b in 0..blocks { enc.block_shared(b).unwrap(); }
        assert!(matches!(enc.block_ref(5).unwrap(), BlockRef::Encoded(_)), "an E hit is searched in place");
        assert!(!enc.cache.holds_decoded(5), "and is neither decoded nor promoted");
        // Seeks never promote, however often they touch a block (#167 profile): block 6 is looked up through the
        // shared cache many times (memo cleared each time) and stays encoded; a scan of it then promotes it.
        for _ in 0..4 {
            <Width<3> as SupportedWidth<3>>::memo().with(|m| m.borrow_mut().iter_mut().for_each(|e| *e = None));
            assert!(matches!(enc.block_ref(6).unwrap(), BlockRef::Encoded(_)), "a seek is served encoded");
        }
        assert!(!enc.cache.holds_decoded(6), "repeated seeks don't promote");
        <Width<3> as SupportedWidth<3>>::memo().with(|m| m.borrow_mut().iter_mut().for_each(|e| *e = None));
        enc.block(6).unwrap();
        assert!(enc.cache.holds_decoded(6), "a scan of a touched block promotes it");
        let mut keys: Vec<Vec<TermId>> = vec![vec![], vec![TermId(1)], vec![TermId(u64::MAX)]];
        for r in rows.iter().step_by(37) {
            for k in 1..=3 {
                keys.push(r[..k].to_vec());
                let mut next = r[..k].to_vec();
                next[k - 1] = TermId(next[k - 1].0 + 1);
                keys.push(next);
            }
        }
        let (mut ce, mut cp) = (enc.cursor(), plain.cursor());
        for key in &keys {
            assert_eq!(enc.range(key).unwrap(), plain.range(key).unwrap(), "range {key:?}");
            assert_eq!(ce.count(key).unwrap(), cp.count(key).unwrap(), "cursor count {key:?}");
            if let Some((target, prefix)) = key.split_last() {
                for t in [*target, TermId(target.0 + 1)] {
                    assert_eq!(enc.seek_value(prefix, t).unwrap(), plain.seek_value(prefix, t).unwrap(), "seek {prefix:?} {t:?}");
                    assert_eq!(ce.seek_value(prefix, t).unwrap(), cp.seek_value(prefix, t).unwrap(), "cursor seek {prefix:?} {t:?}");
                }
            }
        }
        for i in (0..rows.len() as u64).step_by(53) { assert_eq!(enc.get(i).unwrap(), plain.get(i).unwrap(), "get {i}") }
        assert_eq!(enc.block_slice(256, 300).unwrap(), rows[256..300], "a slice decodes");
        std::fs::remove_dir_all(&dir).unwrap();
    }
    /// The decoded tier stays near its share of the budget: promotions past it demote the shard's oldest decoded
    /// blocks, which stay cached encoded, and the total stays within the budget.
    #[test]
    fn promotions_past_the_decoded_share_demote_and_keep_the_block_encoded() {
        let dir = std::env::temp_dir().join(format!("rdf-two-tier-cap-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let block = BlockCache::<3>::BLOCK_BYTES;
        let budget = SharedBlockBudget::new(320 * block);
        let cap = budget.decoded_cap;
        let index = searchable_in_budget(&dir, "spo", 160, &budget, 0);
        budget.seal();
        let want: Vec<_> = (0..160).map(|i| index.read_block(i).unwrap()).collect();
        for _ in 0..3 { for i in 0..160 { assert_eq!(*index.block_shared(i).unwrap(), want[i as usize]); } }
        let decoded = budget.decoded.load(Ordering::Relaxed);
        assert!(decoded <= cap + CACHE_SHARDS as u64 * block, "D {decoded} stays near its cap {cap}");
        assert!((0..160).all(|i| index.cache.cache_holds(i)), "every block stays cached, demoted ones encoded");
        assert!(budget.used() <= budget.capacity + block, "the budget holds: {} of {}", budget.used(), budget.capacity);
        std::fs::remove_dir_all(&dir).unwrap();
    }
    /// Two threads promoting one block at once charge its decoded rows once.
    #[test]
    fn concurrent_promotions_of_one_block_charge_it_once() {
        let dir = std::env::temp_dir().join(format!("rdf-two-tier-race-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let budget = SharedBlockBudget::new(64 * BlockCache::<3>::BLOCK_BYTES);
        let index = searchable_in_budget(&dir, "spo", 4, &budget, 0);
        budget.seal();
        index.block_shared(1).unwrap();
        index.block_shared(1).unwrap();
        let rows = Arc::new(index.read_block(1).unwrap());
        std::thread::scope(|s| { for _ in 0..8 { s.spawn(|| index.cache.promote(1, &rows).unwrap()); } });
        assert_eq!(budget.decoded.load(Ordering::Relaxed), BlockCache::<3>::BLOCK_BYTES);
        std::fs::remove_dir_all(&dir).unwrap();
    }
    #[test]
    fn clear_cache_invalidates_thread_memo() {
        // Warm a block on this thread, corrupt it on disk, clear caches: the next read must hit disk and fail.
        let path = std::env::temp_dir().join(format!("rdf-memo-{}", std::process::id()));
        let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        assert!(index.get(300).is_ok());
        let mut bad = bytes.clone();
        let pos = index.blocks[1].offset as usize + 3;
        bad[pos] ^= 0xff;
        std::fs::write(&path, &bad).unwrap();
        assert!(index.get(300).is_ok(), "memoized/cached read before invalidation");
        index.clear_cache().unwrap();
        assert!(index.get(300).is_err(), "corruption must be detected after clear_cache");
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn read_between_shard_clear_and_epoch_bump_leaves_no_usable_memo() {
        // The race window: a reader runs after the shards are emptied but before the epoch bump, while the file is
        // already corrupt. Whatever it gets, nothing it memoizes may survive the bump.
        let path = std::env::temp_dir().join(format!("rdf-memo-race-{}", std::process::id()));
        let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        assert!(index.get(300).is_ok());
        let mut bad = bytes.clone();
        bad[index.blocks[1].offset as usize + 3] ^= 0xff;
        std::fs::write(&path, &bad).unwrap();
        CLEAR_HOOK.with(|h| *h.borrow_mut() = Some(Box::new(|ix: &dyn std::any::Any| {
            let ix = ix.downcast_ref::<DiskIndex>().unwrap();
            let _ = ix.get(300); // old-epoch reader inside the window (may be served from its old memo)
            let _ = ix.get(301);
        })));
        index.clear_cache().unwrap();
        assert!(index.get(300).is_err(), "a block memoized inside the clear window must not survive the epoch bump");
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn clear_during_inflight_miss_does_not_repopulate_shard() {
        // A miss reads a block, then (before inserting) a clear_cache runs: the cleared shard must stay empty.
        let path = std::env::temp_dir().join(format!("rdf-miss-race-{}", std::process::id()));
        let rows: Vec<_> = (1..=700).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        MISS_HOOK.with(|h| *h.borrow_mut() = Some(Box::new(|ix: &dyn std::any::Any| ix.downcast_ref::<DiskIndex>().unwrap().clear_cache().unwrap())));
        assert!(index.block_shared(1).is_ok());
        assert!(!index.cache.cache_holds(1), "pre-clear read must not repopulate the cleared shard");
        // Without a concurrent clear, a miss is cached as usual.
        assert!(index.block_shared(2).is_ok());
        assert!(index.cache.cache_holds(2));
        std::fs::remove_file(path).unwrap();
    }
    /// `RDFIDX03` files (no rotated columns) stay readable, and `RDFIDX04` stores mixed-tag columns in less space.
    #[test]
    fn older_and_current_formats_read_the_same_rows_and_mixed_tags_shrink() {
        // Objects mix IRIs (tag 1), literals (tag 3) and inline numbers (tag 0xf), as in an SPO order.
        let tag = |t: u64, rank: u64| TermId((t << 60) | rank);
        let rows: Vec<[TermId; 3]> = (0..2000u64)
            .map(|i| [tag(1, 10 + i / 6), tag(1, 3 + i % 6), tag([1, 3, 0xf][(i % 3) as usize], 1 + i * 37)])
            .collect();
        let (mut current, mut older) = (Vec::new(), Vec::new());
        write_index_format(&mut current, rows.len() as u64, rows.iter().copied().map(Ok), Format::Current).unwrap();
        write_index_format(&mut older, rows.len() as u64, rows.iter().copied().map(Ok), Format::Older).unwrap();
        assert_eq!(&current[..8], MAGIC_V5);
        assert_eq!(&older[..8], MAGIC_V3);
        let mut searchable = Vec::new();
        write_index_format(&mut searchable, rows.len() as u64, rows.iter().copied().map(Ok), Format::Searchable).unwrap();
        assert_eq!(&searchable[..8], MAGIC_V6);
        assert!(current.len() * 3 < older.len() * 2, "rotated object columns: {} against {} bytes", current.len(), older.len());
        for (name, bytes) in [("current", &current), ("older", &older), ("searchable", &searchable)] {
            let path = std::env::temp_dir().join(format!("rdf-index-format-{name}-{}", std::process::id()));
            std::fs::write(&path, bytes).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            index.validate().unwrap();
            let got: Vec<[TermId; 3]> = (0..index.len()).map(|i| index.get(i).unwrap()).collect();
            assert_eq!(got, rows, "{name}");
            let r = index.range(&[rows[700][0]]).unwrap(); assert_eq!(r.end - r.start, 6, "{name}");
            std::fs::remove_file(&path).unwrap();
        }
    }
    /// Each readable format (`RDFIDX03`, `RDFIDX04` with SHA-256, `RDFIDX05` with CRC-32C, `RDFIDX06` searchable) reads
    /// back the same rows, and
    /// in each one a single flipped byte in a block is caught when that block is read (#143).
    #[test]
    fn every_format_reads_the_same_rows_and_rejects_a_flipped_block_byte() {
        let rows: Vec<[TermId; 3]> = (0..1500u64).map(|i| [TermId(1 + i / 5), TermId(2 + i % 5), TermId(7 + i * 3)]).collect();
        for (format, magic, entry) in [(Format::Older, MAGIC_V3, 24 + 40), (Format::ShaRotated, MAGIC_V4, 24 + 40), (Format::Current, MAGIC_V5, 24 + 12), (Format::Searchable, MAGIC_V6, 24 + 12), (Format::SearchableSha, MAGIC_V6_SHA, 24 + 40)] {
            let mut bytes = Vec::new();
            write_index_format(&mut bytes, rows.len() as u64, rows.iter().copied().map(Ok), format).unwrap();
            assert_eq!(&bytes[..8], magic, "{format:?}");
            let path = std::env::temp_dir().join(format!("rdf-index-flip-{format:?}-{}", std::process::id()));
            std::fs::write(&path, &bytes).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            assert_eq!(index.blocks.len(), rows.len().div_ceil(BLOCK_ROWS as usize), "{format:?}");
            // The directory sits before the 32-byte footer: one entry per block, of this format's size.
            let directory = bytes.len() - 32 - index.blocks.len() * entry;
            assert_eq!(directory as u64, index.blocks.last().map(|b| b.offset + b.length as u64).unwrap(), "{format:?} entry size");
            index.validate().unwrap();
            assert_eq!((0..index.len()).map(|i| index.get(i).unwrap()).collect::<Vec<_>>(), rows, "{format:?}");
            // Flip one byte in the middle of block 2's encoded bytes: reading that block fails, the others still read.
            let meta = index.blocks[2];
            drop(index);
            let mut bad = bytes.clone();
            bad[(meta.offset as usize) + meta.length / 2] ^= 0x10;
            std::fs::write(&path, &bad).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            let err = index.get(2 * BLOCK_ROWS).unwrap_err();
            assert!(err.to_string().contains("checksum mismatch"), "{format:?}: {err}");
            assert_eq!(index.get(0).unwrap(), rows[0], "{format:?}: block 0 is intact");
            std::fs::remove_file(&path).unwrap();
        }
    }
    /// A cursor answers every count and seek as a sorted-row model does (and as the stateless `range`), for probe sequences
    /// that mostly ascend (landing in the same block, galloping ahead across many blocks) and sometimes jump back.
    #[test]
    fn a_cursor_answers_like_the_stateless_searches() {
        let path = std::env::temp_dir().join(format!("rdf-index-cursor-{}", std::process::id()));
        // Three predicates, subjects with 0-4 objects each: groups straddle block boundaries.
        let mut rows: Vec<[TermId; 3]> = Vec::new();
        for p in 1..=3u64 {
            for s in 1..=900u64 {
                for o in 0..(s * p) % 5 { rows.push([TermId(p), TermId(s * 2), TermId(o + 1)]) }
            }
        }
        assert!(rows.len() > 20 * BLOCK_ROWS as usize, "spans many blocks: {}", rows.len());
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let mut cursor = index.cursor();
        // An oracle independent of the block search: the sorted rows themselves.
        let model_count = |prefix: &[TermId]| rows.iter().filter(|r| r[..prefix.len()] == *prefix).count() as u64;
        let model_seek = |prefix: &[TermId], target: TermId| {
            rows.iter().filter(|r| r[..prefix.len()] == *prefix && r[prefix.len()] >= target).map(|r| r[prefix.len()]).min()
        };
        let mut state = 0x9e37_79b9_7f4a_7c15u64;
        let mut next = |m: u64| { state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (state >> 33) % m };
        let (mut p, mut s) = (1u64, 0u64);
        for _ in 0..20_000 {
            match next(100) {
                0 => { p = 1 + next(3); s = next(1900) }      // jump anywhere, often backwards
                1..=4 => s += 50 + next(400),                    // far ahead: gallops over several blocks
                _ => s += next(4),                               // the next few subjects: usually the same block
            }
            if s > 1900 { p = p % 3 + 1; s = next(10) }
            let (pid, sid) = (TermId(p), TermId(s));
            for prefix in [vec![pid], vec![pid, sid], vec![pid, sid, TermId(1 + next(4))]] {
                let want = index.range(&prefix).unwrap();
                assert_eq!(want.end - want.start, model_count(&prefix), "stateless count {prefix:?}");
                assert_eq!(cursor.count(&prefix).unwrap(), want.end - want.start, "count {prefix:?}");
            }
            assert_eq!(cursor.seek_value(&[pid], sid).unwrap(), model_seek(&[pid], sid), "seek {p} {s}");
            let target = TermId(next(6));
            assert_eq!(cursor.seek_value(&[pid, sid], target).unwrap(), model_seek(&[pid, sid], target), "seek {p} {s} {target:?}");
        }
        std::fs::remove_file(&path).unwrap();
    }
    /// A graph-first quad index answers `range`, `seek_value`, `get` and block reads like a sorted row model, across
    /// block boundaries, and each width refuses the other's files.
    #[test]
    fn quad_index_matches_a_row_model_and_widths_do_not_mix() {
        let path = std::env::temp_dir().join(format!("rdf-quad-index-{}", std::process::id()));
        let mut rows: Vec<[TermId; 4]> = Vec::new();
        for g in 1..=4u64 {
            for s in 1..=12u64 {
                for p in 1..=4u64 {
                    for o in 1..=(1 + (g * s + p) % 5) { rows.push([TermId(g * 10), TermId(s), TermId(p), TermId(o * 7)]) }
                }
            }
        }
        assert!(rows.len() > 2 * BLOCK_ROWS as usize, "spans several blocks: {}", rows.len());
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        assert_eq!(&bytes[..8], MAGIC_QUAD_V3);
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<4>::open(&path).unwrap();
        index.validate().unwrap();
        assert_eq!(index.len(), rows.len() as u64);
        let mut prefixes: Vec<Vec<TermId>> = vec![vec![], vec![TermId(5)], vec![TermId(20), TermId(100)], vec![TermId(u64::MAX)]];
        for r in rows.iter().step_by(13) { for k in 1..=4 { prefixes.push(r[..k].to_vec()) } }
        for prefix in &prefixes {
            let want: Vec<usize> = (0..rows.len()).filter(|&i| rows[i][..prefix.len()] == prefix[..]).collect();
            let range = index.range(prefix).unwrap();
            match (want.first(), want.last()) {
                (Some(&a), Some(&b)) => assert_eq!(range, a as u64..b as u64 + 1, "{prefix:?}"),
                _ => assert!(range.is_empty(), "{prefix:?}"),
            }
            if prefix.len() < 4 {
                for target in [TermId(0), TermId(3), TermId(7), TermId(30), TermId(u64::MAX)] {
                    let expect = want.iter().map(|&i| rows[i][prefix.len()]).filter(|&v| v >= target).min();
                    assert_eq!(index.seek_value(prefix, target).unwrap(), expect, "{prefix:?} {target:?}");
                }
            }
        }
        for i in [0, 255, 256, rows.len() - 1] { assert_eq!(index.get(i as u64).unwrap(), rows[i]) }
        assert_eq!(index.block_slice(250, 260).unwrap(), rows[250..256]);
        assert!(index.range(&[TermId(1); 5]).is_err());
        // Widths do not mix: a quad file is not a triple index and vice versa.
        assert!(DiskIndex::<3>::open(&path).is_err());
        let triples: Vec<[TermId; 3]> = (1..=10).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut tbytes = Vec::new();
        write_index(&mut tbytes, triples.into_iter()).unwrap();
        std::fs::write(&path, &tbytes).unwrap();
        assert!(DiskIndex::<4>::open(&path).is_err());
        // Block corruption is detected on read.
        let mut bad = bytes.clone();
        bad[index.blocks[1].offset as usize + 5] ^= 0xff;
        std::fs::write(&path, &bad).unwrap();
        let corrupt = DiskIndex::<4>::open(&path).unwrap();
        assert!(corrupt.validate().is_err());
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn range_and_corruption() {
        let rows = vec![
            [TermId(1), TermId(2), TermId(3)],
            [TermId(1), TermId(3), TermId(4)],
            [TermId(2), TermId(1), TermId(5)],
        ];
        let path = std::env::temp_dir().join(format!(
            "rdf-index-{}-{}",
            std::process::id(),
            std::thread::current().name().unwrap_or("test")
        ));
        let mut data = Vec::new();
        write_index_v2(&mut data, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &data).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        index.validate().unwrap();
        assert_eq!(index.range(&[]).unwrap(), 0..3);
        assert_eq!(index.range(&[TermId(1)]).unwrap(), 0..2);
        assert_eq!(index.range(&[TermId(1), TermId(3)]).unwrap(), 1..2);
        assert_eq!(
            index.range(&[TermId(1), TermId(3), TermId(4)]).unwrap(),
            1..2
        );
        assert_eq!(index.range(&[TermId(3)]).unwrap(), 3..3);
        assert_eq!(index.get(1).unwrap(), rows[1]);
        assert!(index.range(&[TermId(1); 4]).is_err());
        drop(index);
        std::fs::write(&path, &data[..data.len() - 1]).unwrap();
        assert!(DiskIndex::<3>::open(&path).is_err());
        std::fs::remove_file(path).unwrap();
        assert!(write_index(Vec::new(), [rows[0], rows[0]].into_iter()).is_err());
    }
}

