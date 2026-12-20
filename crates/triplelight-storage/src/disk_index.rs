//! Fallible immutable on-disk ordered index with block checksums.
//! Checksums detect accidental corruption; the manifest is not authenticated.
use crate::model::TermId;
use sha2::{Digest, Sha256};
use std::collections::{HashMap, VecDeque};
use std::fs::File;
use std::io::{self, ErrorKind, Seek, SeekFrom, Write};
use std::os::unix::fs::FileExt;
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, OnceLock, RwLock};

const MAGIC_V2: &[u8; 8] = b"RDFIDX02";
const MAGIC_V3: &[u8; 8] = b"RDFIDX03";
/// `RDFIDX03` plus tag-rotated columns in blocks (`block_codec::ROTATED`, task #105). Still readable.
const MAGIC_V4: &[u8; 8] = b"RDFIDX04";
/// `RDFIDX04` with 4-byte CRC-32C block checksums instead of 32-byte SHA-256 (task #143). Written by default;
/// `RDFIDX02/03/04` stay readable. Footer identity remains SHA-256 of header + directory (binding blocks via CRC-32C).
const MAGIC_V5: &[u8; 8] = b"RDFIDX05";
/// Graph-first quad indexes (task #36): four IDs per row, otherwise the `RDFIDX03` layout.
const MAGIC_QUAD_V1: &[u8; 8] = b"RDFQIX01";
/// `RDFQIX01` plus tag-rotated columns, as `RDFIDX04` is to `RDFIDX03`.
const MAGIC_QUAD_V2: &[u8; 8] = b"RDFQIX02";
/// `RDFQIX02` with 4-byte CRC-32C block checksums, as `RDFIDX05` is to `RDFIDX04`. Written by default.
const MAGIC_QUAD_V3: &[u8; 8] = b"RDFQIX03";
const HEADER: u64 = 24;
/// Cache shares of a triple-only snapshot (see `DiskIndex::open_with_share`).
pub const DEFAULT_SHARES: usize = 9;
/// Cache shares when a base also has the six quad orders.
pub const DATASET_SHARES: usize = 15;
const ROW: u64 = 24;
pub(super) const BLOCK_ROWS: u64 = 256;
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
    /// The current compressed format written (tag-rotated columns, CRC-32C block checksums).
    #[doc(hidden)]
    const MAGIC: &'static [u8; 8];
    /// Previous compressed format with tag-rotated columns and SHA-256 block checksums (`RDFIDX04`/`RDFQIX02`).
    #[doc(hidden)]
    const ROTATED_SHA: &'static [u8; 8];
    /// Earlier compressed format (no rotated columns, SHA-256 block checksums), still read.
    #[doc(hidden)]
    const OLDER: &'static [u8; 8];
    #[doc(hidden)]
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<N>; MEMO_SLOTS]>>;
    #[doc(hidden)]
    fn scratch() -> &'static std::thread::LocalKey<std::cell::RefCell<Vec<[TermId; N]>>>;
}
impl SupportedWidth<3> for Width<3> {
    const MAGIC: &'static [u8; 8] = MAGIC_V5;
    const ROTATED_SHA: &'static [u8; 8] = MAGIC_V4;
    const OLDER: &'static [u8; 8] = MAGIC_V3;
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<3>; MEMO_SLOTS]>> { &BLOCK_MEMO }
    fn scratch() -> &'static std::thread::LocalKey<std::cell::RefCell<Vec<[TermId; 3]>>> { &BLOCK_SCRATCH }
}
impl SupportedWidth<4> for Width<4> {
    const MAGIC: &'static [u8; 8] = MAGIC_QUAD_V3;
    const ROTATED_SHA: &'static [u8; 8] = MAGIC_QUAD_V2;
    const OLDER: &'static [u8; 8] = MAGIC_QUAD_V1;
    fn memo() -> &'static std::thread::LocalKey<std::cell::RefCell<[MemoEntry<4>; MEMO_SLOTS]>> { &BLOCK_MEMO_QUAD }
    fn scratch() -> &'static std::thread::LocalKey<std::cell::RefCell<Vec<[TermId; 4]>>> { &BLOCK_SCRATCH_QUAD }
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

/// Compressed index version to write (`V3` = `OLDER`, `V4` = `ROTATED_SHA`, `V5` = `MAGIC` with CRC-32C).
#[derive(Clone, Copy, PartialEq, Eq)]
enum IndexVersion {
    #[cfg(test)]
    V3,
    #[cfg(test)]
    V4,
    V5,
}
impl IndexVersion {
    fn rotated(self) -> bool {
        #[cfg(test)]
        return !matches!(self, Self::V3);
        #[cfg(not(test))]
        true
    }
    fn crc32c(self) -> bool {
        matches!(self, Self::V5)
    }
    fn magic<const N: usize>(self) -> &'static [u8; 8]
    where
        Width<N>: SupportedWidth<N>,
    {
        match self {
            #[cfg(test)]
            Self::V3 => <Width<N> as SupportedWidth<N>>::OLDER,
            #[cfg(test)]
            Self::V4 => <Width<N> as SupportedWidth<N>>::ROTATED_SHA,
            Self::V5 => <Width<N> as SupportedWidth<N>>::MAGIC,
        }
    }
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
    if WRITE_OLDER_ON_THIS_THREAD.with(|c| c.get()) {
        return write_index_format(out, count, rows, IndexVersion::V3);
    }
    write_index_format(out, count, rows, IndexVersion::V5)
}

/// Write a sorted stream in a single pass without knowing the row count up front, seeking back to
/// overwrite the 24-byte header once all rows and the directory footer have been written.
pub fn write_index_seekable<const N: usize>(
    out: impl Write + Seek,
    rows: impl Iterator<Item = io::Result<[TermId; N]>>,
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    #[cfg(test)]
    if WRITE_OLDER_ON_THIS_THREAD.with(|c| c.get()) {
        return write_index_seekable_format(out, rows, IndexVersion::V3);
    }
    write_index_seekable_format(out, rows, IndexVersion::V5)
}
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
fn index_header<const N: usize>(count: u64, version: IndexVersion) -> [u8; 24]
where
    Width<N>: SupportedWidth<N>,
{
    let mut header = [0u8; 24];
    header[..8].copy_from_slice(version.magic::<N>());
    header[8..16].copy_from_slice(&count.to_le_bytes());
    header[16..].copy_from_slice(&BLOCK_ROWS.to_le_bytes());
    header
}
fn encode_index_body<const N: usize>(
    out: &mut dyn Write,
    rows: impl Iterator<Item = io::Result<[TermId; N]>>,
    version: IndexVersion,
) -> io::Result<(u64, Vec<u8>)>
where
    Width<N>: SupportedWidth<N>,
{
    let mut meta = Vec::new();
    let mut block = Vec::with_capacity(BLOCK_ROWS as usize);
    let mut previous = None;
    let mut written = 0u64;
    let flush =
        |block: &mut Vec<[TermId; N]>, out: &mut dyn Write, meta: &mut Vec<u8>| -> io::Result<()> {
            if block.is_empty() {
                return Ok(());
            }
            let bytes = super::block_codec::encode(block, version.rotated())?;
            for id in block.last().unwrap() {
                meta.extend_from_slice(&id.0.to_le_bytes());
            }
            if version.crc32c() {
                meta.extend_from_slice(&super::block_codec::crc32c(&bytes).to_le_bytes());
            } else {
                meta.extend_from_slice(&Sha256::digest(&bytes));
            }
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
            flush(&mut block, out, &mut meta)?;
        }
    }
    flush(&mut block, out, &mut meta)?;
    Ok((written, meta))
}
fn write_index_format<const N: usize>(
    mut out: impl Write,
    count: u64,
    rows: impl Iterator<Item = io::Result<[TermId; N]>>,
    version: IndexVersion,
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    let header = index_header::<N>(count, version);
    out.write_all(&header)?;
    let (written, meta) = encode_index_body(&mut out, rows, version)?;
    if written != count {
        return Err(invalid("iterator length changed"));
    }
    out.write_all(&meta)?;
    let mut digest = Sha256::new();
    digest.update(header);
    digest.update(&meta);
    out.write_all(&digest.finalize())?;
    Ok(())
}
fn write_index_seekable_format<const N: usize>(
    mut out: impl Write + Seek,
    rows: impl Iterator<Item = io::Result<[TermId; N]>>,
    version: IndexVersion,
) -> io::Result<()>
where
    Width<N>: SupportedWidth<N>,
{
    let start = out.stream_position()?;
    out.write_all(&[0u8; 24])?;
    let (written, meta) = encode_index_body(&mut out, rows, version)?;
    let header = index_header::<N>(written, version);
    out.write_all(&meta)?;
    let mut digest = Sha256::new();
    digest.update(header);
    digest.update(&meta);
    out.write_all(&digest.finalize())?;
    out.seek(SeekFrom::Start(start))?;
    out.write_all(&header)?;
    Ok(())
}
/// Compact per-block metadata (16 B vs 48 B previously): CRC-32C lives inline; legacy SHA-256 hashes live in
/// `DiskIndex::legacy_sha256` so `RDFIDX05`/`RDFQIX03` avoid wasting 28-32 B per block in memory (task #144).
#[derive(Clone, Copy)]
struct BlockMeta {
    offset: u64,
    length: u32,
    checksum: u32,
}
/// Fast non-cryptographic hasher for `u64` block IDs in `CacheShard::entries`.
/// Mixes high bits into low bits (`x ^ (x >> 33)`) because all keys in one shard share the same `id % 16` low bits.
#[derive(Default)]
struct BlockIdHasher(u64);
impl std::hash::Hasher for BlockIdHasher {
    fn finish(&self) -> u64 { self.0 }
    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 = (self.0.rotate_left(5) ^ u64::from(b)).wrapping_mul(0x517c_c1b7_2722_0a95);
        }
    }
    fn write_u64(&mut self, i: u64) {
        let x = (self.0 ^ i).wrapping_mul(0x517c_c1b7_2722_0a95);
        self.0 = x ^ (x >> 33);
    }
}
type BlockIdBuildHasher = std::hash::BuildHasherDefault<BlockIdHasher>;
struct CacheShard<const N: usize> {
    /// Block id -> (rows, CLOCK referenced bit). The bit is atomic so hits need only the shard's read lock.
    entries: HashMap<u64, (Arc<Vec<[TermId; N]>>, AtomicBool), BlockIdBuildHasher>,
    clock: VecDeque<u64>,
    /// Bumped by `clear_cache`; a block read from disk is inserted only if no clear happened since its lookup began.
    generation: u64,
}
#[doc(hidden)]
pub const MEMO_SLOTS: usize = 8;
/// (index instance, cache epoch, block id, rows). Up to `MEMO_SLOTS` decoded blocks per long-lived thread stay
/// pinned outside the cache budget (about 6 KB each), also after the index is dropped, until the slot is reused.
/// Memo hits are not counted by the shared-cache trace counters.
#[doc(hidden)]
pub type MemoEntry<const N: usize> = Option<(u64, u64, u64, Arc<Vec<[TermId; N]>>)>;
thread_local! {
    static BLOCK_MEMO: std::cell::RefCell<[MemoEntry<3>; MEMO_SLOTS]> = const { std::cell::RefCell::new([const { None }; MEMO_SLOTS]) };
    static BLOCK_MEMO_QUAD: std::cell::RefCell<[MemoEntry<4>; MEMO_SLOTS]> = const { std::cell::RefCell::new([const { None }; MEMO_SLOTS]) };
    /// Per-thread scratch buffer for raw on-disk block bytes, avoiding a heap allocation on every cache miss.
    static READ_BUF: std::cell::RefCell<Vec<u8>> = const { std::cell::RefCell::new(Vec::new()) };
    /// Per-thread scratch buffers for decoded block rows used by `first_keys` and uncached `scan_range_into`.
    static BLOCK_SCRATCH: std::cell::RefCell<Vec<[TermId; 3]>> = const { std::cell::RefCell::new(Vec::new()) };
    static BLOCK_SCRATCH_QUAD: std::cell::RefCell<Vec<[TermId; 4]>> = const { std::cell::RefCell::new(Vec::new()) };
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
/// Where the previous search of one index landed: a block id (`usize::MAX` for none), the row offset inside that
/// block, and, for a cursor (`keep`), its rows. A one-off search keeps only the id: holding the rows would cost two
/// more atomic updates of a hot block's shared count per search, which contend across threads (suspected in #349's
/// slower parallel leapfrog on LUBM q9).
struct Hint<const N: usize> { block: usize, offset: usize, keep: bool, rows: Option<(usize, Arc<Vec<[TermId; N]>>)> }
impl<const N: usize> Default for Hint<N> { fn default() -> Self { Hint { block: usize::MAX, offset: 0, keep: false, rows: None } } }

const LINEAR_STEP: usize = 16;

#[inline(always)]
fn row_lt<const N: usize>(a: &[TermId; N], b: &[TermId; N]) -> bool {
    let mut lt = false;
    let mut eq = true;
    let mut i = 0;
    while i < N {
        let x = a[i].0;
        let y = b[i].0;
        lt |= eq & (x < y);
        eq &= x == y;
        i += 1;
    }
    lt
}

#[inline(always)]
fn row_le<const N: usize>(a: &[TermId; N], b: &[TermId; N]) -> bool {
    let mut gt = false;
    let mut eq = true;
    let mut i = 0;
    while i < N {
        let x = a[i].0;
        let y = b[i].0;
        gt |= eq & (x > y);
        eq &= x == y;
        i += 1;
    }
    !gt
}

/// First index in `rows` where `before` is false, starting from the hinted `start` offset:
/// checks `LINEAR_STEP` rows linearly when advancing forward before galloping, and narrows
/// backward searches to `..start - 1`.
#[inline]
fn find_row_from<const N: usize>(
    rows: &[[TermId; N]],
    start: usize,
    before: impl Fn(&[TermId; N]) -> bool,
) -> usize {
    let len = rows.len();
    let start = start.min(len);
    if start == 0 {
        return rows.partition_point(before);
    }
    if start < len && before(&rows[start]) {
        let lin_end = (start + 1 + LINEAR_STEP).min(len);
        let mut i = start + 1;
        while i < lin_end {
            if !before(&rows[i]) {
                return i;
            }
            i += 1;
        }
        if i >= len {
            return len;
        }
        let mut lo = i;
        let mut step = 1usize;
        let mut hi = lo;
        while hi < len && before(&rows[hi]) {
            lo = hi + 1;
            hi = lo.saturating_add(step);
            step <<= 1;
        }
        let end = hi.min(len);
        lo + rows[lo..end].partition_point(&before)
    } else if !before(&rows[start - 1]) {
        rows[..start - 1].partition_point(before)
    } else {
        start
    }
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
impl Cursor<'_, 3> {
    /// Locate the prefix once per block. The cursor pins the decoded block,
    /// so a callback can freely reenter the index through another cursor.
    pub(super) fn visit_tail(&mut self, prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> io::Result<()> {
        self.walk_tail(prefix, None, |id| { emit(id); true }).map(|_| ())
    }

    pub(super) fn bounded_tail(&mut self, prefix: &[TermId; 2], limit: usize, out: &mut Vec<TermId>) -> io::Result<bool> {
        out.clear();
        let fits = self.walk_tail(prefix, Some(limit), |id| {
            if out.len() == limit { return false }
            out.push(id);
            true
        })?;
        if !fits { out.clear(); }
        Ok(fits)
    }

    fn walk_tail(&mut self, prefix: &[TermId; 2], mut limit: Option<usize>, mut emit: impl FnMut(TermId) -> bool) -> io::Result<bool> {
        let mut low = [prefix[0], prefix[1], TermId(0)];
        loop {
            let Some(start) = self.index.with_block_for(
                &mut self.hint,
                |m| row_lt(m, &low),
                |_, rows, start| {
                    let at = find_row_from(rows, start, |r| row_lt(r, &low));
                    (at, at)
                },
            )? else { return Ok(true) };
            let (_, rows) = self.hint.rows.as_ref().expect("a cursor retains its block");
            // If a group spans blocks, reject a hub before walking all
            // of them. The group contains the first excess row whenever
            // the directory key at the end of that block still matches.
            if let Some(cap) = limit.take()
                && rows.last().unwrap()[..2] == *prefix
                && let Some(past) = (self.hint.block as u64 * BLOCK_ROWS + start as u64).checked_add(cap as u64)
                && past < self.index.rows
                && self.index.last_keys[(past / BLOCK_ROWS) as usize][..2] == *prefix
            { return Ok(false) }
            for row in &rows[start..] {
                if row[..2] != *prefix { return Ok(true); }
                if !emit(row[2]) { return Ok(false) }
                self.hint.offset += 1;
            }
            let Some(next) = rows.last().unwrap()[2].0.checked_add(1) else { return Ok(true) };
            low[2] = TermId(next);
        }
    }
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
    /// Last row of each block, stored densely in parallel with `blocks` so directory searches stay cache-compact.
    last_keys: Vec<[TermId; N]>,
    blocks: Vec<BlockMeta>,
    /// Populated only for legacy SHA-256 formats (`RDFIDX02/03/04`, `RDFQIX01/02`); `None` for CRC-32C formats.
    legacy_sha256: Option<Vec<[u8; 32]>>,
    compressed: bool,
    /// The format allows tag-rotated block columns (`RDFIDX04`/`RDFIDX05`, `RDFQIX02`/`RDFQIX03`).
    rotated: bool,
    cache: Vec<RwLock<CacheShard<N>>>,
    shard_capacity: usize,
    verification: Mutex<()>,
    trace_slot: Option<usize>,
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
    pub fn open_with_share(path: impl AsRef<Path>, shares: usize) -> io::Result<Self> {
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
        let (compressed, rotated, use_crc32c) = match &header[..8] {
            m if N == 3 && m == MAGIC_V2 => (false, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::OLDER => (true, false, false),
            m if m == <Width<N> as SupportedWidth<N>>::ROTATED_SHA => (true, true, false),
            m if m == <Width<N> as SupportedWidth<N>>::MAGIC => (true, true, true),
            _ => return Err(invalid("bad index magic or version")),
        };
        let rows = u64::from_le_bytes(header[8..16].try_into().unwrap());
        if u64::from_le_bytes(header[16..24].try_into().unwrap()) != BLOCK_ROWS {
            return Err(invalid("bad block size"));
        }
        let blocks = rows.div_ceil(BLOCK_ROWS);
        let entry_size = if !compressed {
            META
        } else if use_crc32c {
            row_bytes(N) + 12
        } else {
            row_bytes(N) + 40
        };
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
        let block_count = usize::try_from(blocks).map_err(|_| invalid("block directory too large"))?;
        let mut last_keys = Vec::with_capacity(block_count);
        let mut entries = Vec::with_capacity(block_count);
        let mut legacy_sha256 = (!use_crc32c).then(|| Vec::with_capacity(block_count));
        let mut data_pos = HEADER;
        for (i, item) in raw.chunks_exact(entry_size as usize).enumerate() {
            let w = row_bytes(N) as usize;
            let last = decode_row::<N>(&item[..w]);
            let checksum = if use_crc32c {
                u32::from_le_bytes(item[w..w + 4].try_into().unwrap())
            } else {
                legacy_sha256
                    .as_mut()
                    .unwrap()
                    .push(item[w..w + 32].try_into().unwrap());
                0
            };
            if last.iter().any(|x| x.0 == 0)
                || last_keys.last().is_some_and(|prev| *prev >= last)
            {
                return Err(invalid("invalid block directory"));
            }
            let len = if !compressed {
                (rows - (i as u64) * BLOCK_ROWS).min(BLOCK_ROWS) * ROW
            } else if use_crc32c {
                u64::from_le_bytes(item[w + 4..w + 12].try_into().unwrap())
            } else {
                u64::from_le_bytes(item[w + 32..w + 40].try_into().unwrap())
            };
            let codec_header = super::block_codec::header_len(N) as u64;
            if compressed && !(codec_header..=codec_header + BLOCK_ROWS * row_bytes(N)).contains(&len) {
                return Err(invalid("invalid compressed block length"));
            }
            let next = data_pos
                .checked_add(len)
                .filter(|n| *n <= offset)
                .ok_or_else(|| invalid("block offset out of range"))?;
            last_keys.push(last);
            entries.push(BlockMeta {
                offset: data_pos,
                length: u32::try_from(len).map_err(|_| invalid("block too large"))?,
                checksum,
            });
            data_pos = next;
        }
        if data_pos != offset {
            return Err(invalid("index data length mismatch"));
        }
        let share_bytes = cache_budget_mb().saturating_mul(1024 * 1024) / shares.max(1);
        Ok(Self {
            instance: NEXT_INSTANCE.fetch_add(1, Ordering::Relaxed),
            epoch: AtomicU64::new(0),
            file,
            rows,
            trace_slot,
            identity: footer,
            last_keys,
            blocks: entries,
            legacy_sha256,
            compressed,
            rotated,
            verification: Mutex::new(()),
            cache: (0..16)
                .map(|_| {
                    RwLock::new(CacheShard {
                        entries: HashMap::with_hasher(BlockIdBuildHasher::default()),
                        clock: VecDeque::new(),
                        generation: 0,
                    })
                })
                .collect(),
            shard_capacity: (share_bytes / (16 * BLOCK_ROWS as usize * row_bytes(N) as usize)).max(1),
        })
    }
    pub fn identity(&self) -> [u8; 32] {
        self.identity
    }
    pub fn clear_cache(&self) -> io::Result<()> {
        for shard in &self.cache {
            let mut cache = shard
                .write()
                .map_err(|_| io::Error::other("index cache lock poisoned"))?;
            cache.entries.clear();
            cache.clock.clear();
            cache.generation += 1;
        }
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
    /// Looks up `(self.instance, epoch, id)` in the per-thread MRU memo. Checks slot 0 with a shared borrow first
    /// so repeated probes to the same block avoid scanning or mutating the memo; promotes hits from slots `1..` to 0.
    fn memo_lookup<R>(
        &self,
        epoch: u64,
        id: u64,
        f: impl FnOnce(&Arc<Vec<[TermId; N]>>) -> R,
    ) -> Option<R> {
        let memo = <Width<N> as SupportedWidth<N>>::memo();
        memo.with(|m| {
            {
                let m = m.borrow();
                if let Some(e) = m[0].as_ref()
                    && e.0 == self.instance
                    && e.1 == epoch
                    && e.2 == id
                {
                    return Some(f(&e.3));
                }
            }
            let mut m = m.borrow_mut();
            let pos = (1..MEMO_SLOTS).find(|&i| {
                m[i].as_ref()
                    .is_some_and(|e| e.0 == self.instance && e.1 == epoch && e.2 == id)
            })?;
            m.swap(0, pos);
            Some(f(&m[0].as_ref().unwrap().3))
        })
    }
    pub(super) fn block(&self, id: u64) -> io::Result<Arc<Vec<[TermId; N]>>> {
        // Per-thread memo of recently used blocks: leapfrog seeks and index nested-loop probes hit the same few
        // blocks back to back from every rayon worker, and taking the shard mutex each time serialized them
        // (mutex waits dominated a disk LUBM-1000 Q2 profile). Blocks are immutable for an index instance, so a
        // memo entry keyed by (instance, block) never goes stale.
        let epoch = self.epoch.load(Ordering::Acquire);
        if let Some(rows) = self.memo_lookup(epoch, id, Arc::clone) {
            return Ok(rows);
        }
        let rows = self.block_shared(id)?;
        let memo = <Width<N> as SupportedWidth<N>>::memo();
        memo.with(|m| {
            let mut m = m.borrow_mut();
            m.rotate_right(1);
            m[0] = Some((self.instance, epoch, id, Arc::clone(&rows)));
        });
        Ok(rows)
    }
    fn block_shared(&self, id: u64) -> io::Result<Arc<Vec<[TermId; N]>>> {
        let shard = &self.cache[(id as usize) % self.cache.len()];
        let poisoned = || io::Error::other("index cache lock poisoned");
        // Hit: shared read lock only, so concurrent readers of hot blocks don't serialize.
        let generation = {
            let cache = shard.read().map_err(|_| poisoned())?;
            if let Some((value, referenced)) = cache.entries.get(&id) {
                if cache_trace_enabled() && let Some(i) = self.trace_slot {
                    HITS[i].fetch_add(1, Ordering::Relaxed);
                }
                if !referenced.load(Ordering::Relaxed) {
                    referenced.store(true, Ordering::Relaxed);
                }
                return Ok(Arc::clone(value));
            }
            cache.generation
        };
        if cache_trace_enabled() && let Some(i) = self.trace_slot {
            MISSES[i].fetch_add(1, Ordering::Relaxed);
        }
        // Miss: read, verify and decode without holding the lock. Concurrent misses on one block may each read and
        // decode it (first insert wins), so decoded blocks can transiently exceed the nominal cache budget.
        let r = Arc::new(self.read_block(id)?);
        #[cfg(test)]
        if let Some(hook) = MISS_HOOK.with(|h| h.borrow_mut().take()) { hook(self as &dyn std::any::Any) }
        let mut cache = shard.write().map_err(|_| poisoned())?;
        if let Some((value, referenced)) = cache.entries.get(&id) {
            if !referenced.load(Ordering::Relaxed) {
                referenced.store(true, Ordering::Relaxed);
            }
            return Ok(Arc::clone(value));
        }
        if cache.generation != generation {
            // A clear_cache ran while we read: don't repopulate the cleared cache with a pre-clear read.
            return Ok(r);
        }
        while cache.entries.len() >= self.shard_capacity {
            let old = cache.clock.pop_front().expect("cache clock consistent");
            let entry = cache.entries.get(&old).expect("cache entry consistent");
            if entry.1.swap(false, Ordering::Relaxed) {
                cache.clock.push_back(old);
            } else {
                cache.entries.remove(&old);
                if cache_trace_enabled() && let Some(i) = self.trace_slot {
                    EVICTIONS[i].fetch_add(1, Ordering::Relaxed);
                }
            }
        }
        cache.entries.insert(id, (Arc::clone(&r), AtomicBool::new(true)));
        cache.clock.push_back(id);
        Ok(r)
    }
    /// Reads, checksums, decodes and validates one block from the file (no caching).
    fn read_block(&self, id: u64) -> io::Result<Vec<[TermId; N]>> {
        let mut rows = Vec::new();
        self.read_block_into(id, &mut rows)?;
        Ok(rows)
    }
    /// Reads, checksums, decodes and validates one block directly into `out`, reusing its allocation (no caching).
    fn read_block_into(&self, id: u64, out: &mut Vec<[TermId; N]>) -> io::Result<()> {
        timed_read(READ_INDEX, || self.read_block_into_untimed(id, out))
    }
    fn read_block_into_untimed(&self, id: u64, out: &mut Vec<[TermId; N]>) -> io::Result<()> {
        let start = id
            .checked_mul(BLOCK_ROWS)
            .ok_or_else(|| invalid("block overflow"))?;
        if start >= self.rows {
            out.clear();
            return Err(invalid("block out of range"));
        }
        let n = (self.rows - start).min(BLOCK_ROWS) as usize;
        let idx = id as usize;
        let meta = self
            .blocks
            .get(idx)
            .ok_or_else(|| {
                out.clear();
                invalid("missing block directory entry")
            })?;
        let res = READ_BUF.with(|buf| {
            let mut buf = buf.borrow_mut();
            let block_len = meta.length as usize;
            if buf.len() < block_len {
                buf.resize(block_len, 0);
            }
            let bytes = &mut buf[..block_len];
            read_exact_at_traced(&self.file, bytes, meta.offset, self.trace_slot)?;
            let checksum_ok = match &self.legacy_sha256 {
                None => super::block_codec::crc32c(&*bytes) == meta.checksum,
                Some(hashes) => Sha256::digest(&*bytes).as_slice() == hashes[idx],
            };
            if !checksum_ok {
                return Err(invalid("index block checksum mismatch"));
            }
            if self.compressed {
                super::block_codec::decode_into::<N>(bytes, n, self.rotated, out)
            } else {
                out.clear();
                out.reserve(n);
                out.extend(bytes.chunks_exact(row_bytes(N) as usize).map(decode_row::<N>));
                Ok(())
            }
        });
        if let Err(e) = res {
            out.clear();
            return Err(e);
        }
        if out.last() != Some(&self.last_keys[idx])
            || (idx > 0 && out[0] <= self.last_keys[idx - 1])
        {
            out.clear();
            return Err(invalid("invalid index block ordering"));
        }
        let mut prev: Option<[TermId; N]> = None;
        for &row in out.iter() {
            if row.iter().any(|id| id.0 == 0) || prev.is_some_and(|p| p >= row) {
                out.clear();
                return Err(invalid("invalid index block ordering"));
            }
            prev = Some(row);
        }
        Ok(())
    }
    fn row(&self, i: u64) -> io::Result<[TermId; N]> {
        if i >= self.rows {
            return Err(io::Error::new(
                ErrorKind::UnexpectedEof,
                "index row out of bounds",
            ));
        }
        Ok(self.block(i / BLOCK_ROWS)?[(i % BLOCK_ROWS) as usize])
    }
    /// The first row `>= key` (`> key` when `upper`), as a position; `hint` is where the previous search landed.
    fn bound_from(&self, hint: &mut Hint<N>, key: [TermId; N], upper: bool) -> io::Result<u64> {
        let out = self.with_block_for(
            hint,
            |m| if upper { row_le(m, &key) } else { row_lt(m, &key) },
            |block, rows, start| {
                let offset = if upper {
                    find_row_from(rows, start, |r| row_le(r, &key))
                } else {
                    find_row_from(rows, start, |r| row_lt(r, &key))
                };
                (block as u64 * BLOCK_ROWS + offset as u64, offset)
            },
        )?;
        Ok(out.unwrap_or(self.rows))
    }
    /// Finds the first block whose last row fails `before` (resuming from `hint`), borrows its rows without
    /// cloning the `Arc` on cursor same-block or thread-local memo hits, and runs `f(block, rows, start_offset)`.
    /// `f` returns `(result, new_offset)` to update `hint.offset` when `hint.keep` is true.
    fn with_block_for<R>(
        &self,
        hint: &mut Hint<N>,
        before: impl Fn(&[TermId; N]) -> bool,
        f: impl Fn(usize, &[[TermId; N]], usize) -> (R, usize),
    ) -> io::Result<Option<R>> {
        let (last_keys, b) = (&self.last_keys, hint.block);
        let past = |i: usize| before(&last_keys[i]);
        let block = if b < last_keys.len() && !past(b) && (b == 0 || past(b - 1)) {
            probe_trace(PROBE_SAME_BLOCK);
            b
        } else if b < last_keys.len() && past(b) {
            // Every block below `lo` is before the key; widen the step until a block that is not.
            probe_trace(PROBE_GALLOP);
            let (mut lo, mut hi, mut step) = (b + 1, b + 1, 1);
            while hi < last_keys.len() && past(hi) { lo = hi + 1; hi = lo + step; step *= 2; }
            let end = hi.min(last_keys.len());
            lo + last_keys[lo..end].partition_point(before)
        } else {
            probe_trace(PROBE_FULL);
            last_keys.partition_point(before)
        };
        if block == last_keys.len() { return Ok(None) }
        let start = if hint.keep && hint.block == block { hint.offset } else { 0 };
        if let Some((id, rows)) = &hint.rows
            && *id == block
        {
            let (out, next_off) = f(block, rows, start);
            hint.block = block;
            if hint.keep { hint.offset = next_off }
            return Ok(Some(out));
        }
        let id = block as u64;
        if !hint.keep {
            let epoch = self.epoch.load(Ordering::Acquire);
            if let Some((out, _)) = self.memo_lookup(epoch, id, |rows| f(block, rows, 0)) {
                hint.block = block;
                return Ok(Some(out));
            }
        }
        let rows = self.block(id)?;
        let (out, next_off) = f(block, &rows, start);
        hint.block = block;
        if hint.keep {
            hint.offset = next_off;
            hint.rows = Some((block, rows));
        }
        Ok(Some(out))
    }
    /// Exact membership check for a full `N`-column key using a single directory and block search.
    pub(super) fn contains(&self, key: &[TermId; N]) -> io::Result<bool> {
        let block = self.last_keys.partition_point(|m| row_lt(m, key));
        if block == self.last_keys.len() {
            return Ok(false);
        }
        let id = block as u64;
        let epoch = self.epoch.load(Ordering::Acquire);
        if let Some(found) = self.memo_lookup(epoch, id, |rows| {
            let at = rows.partition_point(|r| row_lt(r, key));
            rows.get(at) == Some(key)
        }) {
            return Ok(found);
        }
        let rows = self.block(id)?;
        let at = rows.partition_point(|r| row_lt(r, key));
        Ok(rows.get(at) == Some(key))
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
        let last_block = self.last_keys.len();
        let Some(first) = self.with_block_for(hint, |m| row_lt(m, &low), |block, rows, start| {
            let low_off = find_row_from(rows, start, |r| row_lt(r, &low));
            let base = block as u64 * BLOCK_ROWS;
            if block + 1 == last_block || rows.last().is_some_and(|last| !row_le(last, &high)) {
                let high_off = find_row_from(rows, low_off, |r| row_le(r, &high));
                (Ok(base + low_off as u64..base + high_off as u64), high_off)
            } else {
                (Err(base + low_off as u64), low_off)
            }
        })? else {
            return Ok(self.rows..self.rows);
        };
        match first {
            Ok(range) => Ok(range),
            Err(lo) => Ok(lo..self.bound_from(hint, high, true)?),
        }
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
        let mut rows = self.read_block(start / BLOCK_ROWS)?;
        let from = (start % BLOCK_ROWS) as usize;
        let count = (end - start).min(BLOCK_ROWS - start % BLOCK_ROWS) as usize;
        if from > 0 {
            rows.copy_within(from..from + count, 0);
        }
        rows.truncate(count);
        Ok(rows)
    }

    /// Appends rows in `start..end` column-wise into `dst`, populating the shared block cache and per-thread memo on
    /// misses (matching `block_slice` caching semantics without allocating intermediate row slices).
    pub fn scan_range_into(&self, start: u64, end: u64, dst: &mut [Vec<TermId>; N]) -> io::Result<()> {
        self.scan_range_into_inner(start, end, dst, true)
    }

    /// Appends rows in `start..end` column-wise into `dst`. Reads from the per-thread memo or shared block cache
    /// when present; on a cache miss decodes into thread-local scratch without allocating intermediate row slices or
    /// populating/evicting the shared cache. Leaves `dst` unchanged if an error occurs.
    pub fn scan_range_into_uncached(&self, start: u64, end: u64, dst: &mut [Vec<TermId>; N]) -> io::Result<()> {
        self.scan_range_into_inner(start, end, dst, false)
    }

    fn scan_range_into_inner(&self, start: u64, end: u64, dst: &mut [Vec<TermId>; N], cached: bool) -> io::Result<()> {
        if start >= end || end > self.rows {
            return Err(invalid("invalid block slice"));
        }
        let orig_lens: [usize; N] = std::array::from_fn(|i| dst[i].len());
        let total = (end - start) as usize;
        for col in dst.iter_mut() {
            col.reserve(total);
        }
        let poisoned = || io::Error::other("index cache lock poisoned");
        let scratch = <Width<N> as SupportedWidth<N>>::scratch();
        let mut pos = start;
        let result = (|| -> io::Result<()> {
            while pos < end {
                let id = pos / BLOCK_ROWS;
                let from = (pos % BLOCK_ROWS) as usize;
                let count = (end - pos).min(BLOCK_ROWS - pos % BLOCK_ROWS) as usize;
                if cached {
                    let block = self.block(id)?;
                    push_slice(dst, &block[from..from + count]);
                    pos += count as u64;
                    continue;
                }
                let epoch = self.epoch.load(Ordering::Acquire);
                if self
                    .memo_lookup(epoch, id, |rows| push_slice(dst, &rows[from..from + count]))
                    .is_some()
                {
                    pos += count as u64;
                    continue;
                }
                let hit = {
                    let shard = &self.cache[(id as usize) % self.cache.len()];
                    let cache = shard.read().map_err(|_| poisoned())?;
                    if let Some((value, referenced)) = cache.entries.get(&id) {
                        if cache_trace_enabled() && let Some(i) = self.trace_slot {
                            HITS[i].fetch_add(1, Ordering::Relaxed);
                        }
                        if !referenced.load(Ordering::Relaxed) {
                            referenced.store(true, Ordering::Relaxed);
                        }
                        push_slice(dst, &value[from..from + count]);
                        true
                    } else {
                        false
                    }
                };
                if !hit {
                    if cache_trace_enabled() && let Some(i) = self.trace_slot {
                        MISSES[i].fetch_add(1, Ordering::Relaxed);
                    }
                    scratch.with(|buf| -> io::Result<()> {
                        let mut rows = buf.borrow_mut();
                        self.read_block_into(id, &mut rows)?;
                        push_slice(dst, &rows[from..from + count]);
                        Ok(())
                    })?;
                }
                pos += count as u64;
            }
            Ok(())
        })();
        if result.is_err() {
            for (col, len) in dst.iter_mut().zip(orig_lens) {
                col.truncate(len);
            }
        }
        result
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
        let Some(found) = self.with_block_for(hint, |m| row_lt(m, &key), |_, rows, start| {
            let offset = find_row_from(rows, start, |r| row_lt(r, &key));
            let val = rows.get(offset).and_then(|row| {
                (&row[..prefix.len()] == prefix).then_some(row[prefix.len()])
            });
            (val, offset)
        })? else {
            return Ok(None);
        };
        Ok(found)
    }
    pub fn get(&self, i: u64) -> io::Result<[TermId; N]> {
        self.row(i)
    }
    /// The distinct first-column values, ascending: every block is read, verified and decoded as by a scan, in
    /// parallel and without populating the shared cache (like `block_slice_uncached`).
    pub fn first_keys(&self) -> io::Result<Vec<TermId>> {
        use rayon::prelude::*;
        let scratch = <Width<N> as SupportedWidth<N>>::scratch();
        let parts: Vec<Vec<TermId>> = (0..self.blocks.len())
            .into_par_iter()
            .with_min_len(64)
            .map(|id| {
                scratch.with(|buf| {
                    let mut rows = buf.borrow_mut();
                    self.read_block_into(id as u64, &mut rows)?;
                    let mut keys: Vec<TermId> = Vec::new();
                    for r in rows.iter() { if keys.last() != Some(&r[0]) { keys.push(r[0]) } }
                    Ok(keys)
                })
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
    pub(super) fn block_count(&self) -> usize {
        self.blocks.len()
    }
    /// Payload budget left if every block is resident. Blocks distribute round-robin across shards.
    pub(super) fn spare_cache_bytes(&self) -> u64 {
        let capacity = self.shard_capacity * self.cache.len();
        capacity.saturating_sub(self.block_count()) as u64 * BLOCK_ROWS * row_bytes(N)
    }
    /// One verifier may borrow the spare bytes and pin the cache at a time. Never wait
    /// here: a Rayon worker may run another verification while the first is in flight.
    pub(super) fn try_pin_cache(&self) -> Option<MutexGuard<'_, ()>> {
        self.verification.try_lock().ok()
    }
    /// Reread and verify every data block, including blocks cached by previous passes.
    pub fn validate(&self) -> io::Result<()> {
        if let Some(_pin) = self.try_pin_cache() {
            self.clear_cache()?;
            for i in 0..self.blocks.len() {
                self.block(i as u64)?;
            }
        } else {
            // Clearing a pinned cache would leave two complete generations resident.
            let mut rows = Vec::new();
            for i in 0..self.blocks.len() {
                self.read_block_into(i as u64, &mut rows)?;
            }
        }
        Ok(())
    }
}
fn push_slice<const N: usize>(dst: &mut [Vec<TermId>; N], rows: &[[TermId; N]]) {
    for (col_idx, col) in dst.iter_mut().enumerate() {
        col.extend(rows.iter().map(|row| row[col_idx]));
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
    #[test]
    fn fallible_stream_propagates_errors_and_rejects_wrong_count() {
        let row = [TermId(1), TermId(2), TermId(3)];
        let input = vec![Ok(row), Err(io::Error::other("source failed"))];
        let err = write_index_stream(Vec::new(), 2, input.into_iter()).unwrap_err();
        assert!(err.to_string().contains("source failed"));
        assert!(write_index_stream(Vec::new(), 2, [Ok(row)].into_iter()).is_err());
    }
    #[test]
    fn write_index_seekable_is_byte_identical_to_write_index_stream() {
        for n in [0usize, 1, 256, 600] {
            let rows: Vec<[TermId; 3]> = (1..=n as u64)
                .map(|i| [TermId((1 << 60) | i), TermId((1 << 60) | (i % 7 + 1)), TermId((3 << 60) | (i * 13))])
                .collect();
            let mut stream_bytes = Vec::new();
            write_index_stream(&mut stream_bytes, rows.len() as u64, rows.iter().copied().map(Ok)).unwrap();
            let mut seekable_bytes = io::Cursor::new(Vec::new());
            write_index_seekable(&mut seekable_bytes, rows.iter().copied().map(Ok)).unwrap();
            assert_eq!(seekable_bytes.into_inner(), stream_bytes, "triple n={n}");

            let qrows: Vec<[TermId; 4]> = (1..=n as u64)
                .map(|i| [TermId(10 + i / 50), TermId(i), TermId(1), TermId(i * 3)])
                .collect();
            let mut qstream = Vec::new();
            write_index_stream(&mut qstream, qrows.len() as u64, qrows.iter().copied().map(Ok)).unwrap();
            let mut qseekable = io::Cursor::new(Vec::new());
            write_index_seekable(&mut qseekable, qrows.iter().copied().map(Ok)).unwrap();
            assert_eq!(qseekable.into_inner(), qstream, "quad n={n}");
        }
        // Rejects unsorted, duplicate, zero IDs, and propagates source errors.
        assert!(write_index_seekable(io::Cursor::new(Vec::new()), [Ok([TermId(0), TermId(1), TermId(2)])].into_iter()).is_err());
        let dup = [TermId(1), TermId(2), TermId(3)];
        assert!(write_index_seekable(io::Cursor::new(Vec::new()), [Ok(dup), Ok(dup)].into_iter()).is_err());
        let err = write_index_seekable(io::Cursor::new(Vec::new()), [Ok(dup), Err(io::Error::other("boom"))].into_iter()).unwrap_err();
        assert!(err.to_string().contains("boom"));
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
        let cut = index.blocks[2].offset as usize + index.blocks[2].length as usize / 2;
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
        assert!(index.cache.iter().all(|shard| shard.read().unwrap().entries.is_empty()));
        let mut bad = bytes;
        bad[index.blocks[1].offset as usize + 3] ^= 0xff;
        std::fs::write(&path, bad).unwrap();
        assert!(index.block_slice_uncached(256, 512).is_err());
        std::fs::remove_file(path).unwrap();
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
        let shard = index.cache[1 % index.cache.len()].read().unwrap();
        assert!(!shard.entries.contains_key(&1), "pre-clear read must not repopulate the cleared shard");
        drop(shard);
        // Without a concurrent clear, a miss is cached as usual.
        assert!(index.block_shared(2).is_ok());
        assert!(index.cache[2 % index.cache.len()].read().unwrap().entries.contains_key(&2));
        std::fs::remove_file(path).unwrap();
    }
    /// `RDFIDX03` and `RDFIDX04` (SHA-256) stay readable alongside `RDFIDX05` (CRC-32C), and each rejects a flipped
    /// block byte while leaving untouched blocks readable.
    #[test]
    fn older_and_current_formats_read_the_same_rows_and_mixed_tags_shrink() {
        // Objects mix IRIs (tag 1), literals (tag 3) and inline numbers (tag 0xf), as in an SPO order.
        let tag = |t: u64, rank: u64| TermId((t << 60) | rank);
        let rows: Vec<[TermId; 3]> = (0..2000u64)
            .map(|i| [tag(1, 10 + i / 6), tag(1, 3 + i % 6), tag([1, 3, 0xf][(i % 3) as usize], 1 + i * 37)])
            .collect();
        let (mut v5, mut v4, mut v3) = (Vec::new(), Vec::new(), Vec::new());
        write_index_format(&mut v5, rows.len() as u64, rows.iter().copied().map(Ok), IndexVersion::V5).unwrap();
        write_index_format(&mut v4, rows.len() as u64, rows.iter().copied().map(Ok), IndexVersion::V4).unwrap();
        write_index_format(&mut v3, rows.len() as u64, rows.iter().copied().map(Ok), IndexVersion::V3).unwrap();
        assert_eq!(&v5[..8], MAGIC_V5);
        assert_eq!(&v4[..8], MAGIC_V4);
        assert_eq!(&v3[..8], MAGIC_V3);
        let blocks = (rows.len() as u64).div_ceil(BLOCK_ROWS) as usize;
        assert_eq!(v4.len() - v5.len(), blocks * 28, "CRC-32C saves 28 B per directory entry");
        assert!(v5.len() * 3 < v3.len() * 2, "rotated object columns: {} against {} bytes", v5.len(), v3.len());
        assert_eq!(std::mem::size_of::<BlockMeta>(), 16);
        for (name, bytes, expect_legacy) in [("v5", &v5, false), ("v4", &v4, true), ("v3", &v3, true)] {
            let path = std::env::temp_dir().join(format!("rdf-index-format-{name}-{}", std::process::id()));
            std::fs::write(&path, bytes).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            assert_eq!(index.legacy_sha256.is_some(), expect_legacy, "{name}");
            index.validate().unwrap();
            let got: Vec<[TermId; 3]> = (0..index.len()).map(|i| index.get(i).unwrap()).collect();
            assert_eq!(got, rows, "{name}");
            let r = index.range(&[rows[700][0]]).unwrap();
            assert_eq!(r.end - r.start, 6, "{name}");
            // Flip one byte in block 2: block 0 stays readable, block 2 fails checksum validation.
            let mut bad = bytes.clone();
            bad[index.blocks[2].offset as usize + 3] ^= 0xff;
            std::fs::write(&path, &bad).unwrap();
            let corrupt = DiskIndex::<3>::open(&path).unwrap();
            assert!(corrupt.get(0).is_ok(), "{name} block 0 remains readable");
            let err = corrupt.get(BLOCK_ROWS * 2).unwrap_err();
            assert!(err.to_string().contains("checksum mismatch"), "{name}: {err}");
            std::fs::remove_file(&path).unwrap();
        }
    }
    #[test]
    fn cursor_visits_complete_prefixes_across_blocks_and_nested_reads() {
        let path = std::env::temp_dir().join(format!("rdf-index-visit-{}", std::process::id()));
        let mut rows = vec![[TermId(1), TermId(1), TermId(1)]];
        rows.extend((1..=1023).map(|n| [TermId(1), TermId(2), TermId(n)]));
        rows.push([TermId(1), TermId(3), TermId(u64::MAX)]);
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let mut outer = index.cursor();
        let mut inner = index.cursor();
        for s in [2, 3, 1, 0, 4, 2, 2] {
            let prefix = [TermId(1), TermId(s)];
            let mut got = Vec::new();
            outer.visit_tail(&prefix, &mut |id| {
                assert_eq!(inner.count(&[prefix[0], prefix[1], id]).unwrap(), 1);
                got.push(id);
            }).unwrap();
            assert_eq!(got, rows.iter().filter(|r| r[..2] == prefix).map(|r| r[2]).collect::<Vec<_>>());
        }
        let mut values = vec![TermId(99)];
        for s in [2, 1, 2, 0, 3, 4] {
            let prefix = [TermId(1), TermId(s)];
            let expected: Vec<_> = rows.iter().filter(|r| r[..2] == prefix).map(|r| r[2]).collect();
            for limit in [0, 1, 8, 255, 256, 300, 512, 1022, 1023, 1024, usize::MAX] {
                let fits = outer.bounded_tail(&prefix, limit, &mut values).unwrap();
                assert_eq!(fits, expected.len() <= limit);
                assert_eq!(values.as_slice(), if fits { &expected[..] } else { &[] });
            }
        }
        std::fs::remove_file(path).unwrap();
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
    fn cache_share_divisor_cannot_overflow() {
        let path = std::env::temp_dir().join(format!("rdf-index-share-{}", std::process::id()));
        write_index::<3>(File::create(&path).unwrap(), std::iter::empty()).unwrap();
        let index = DiskIndex::<3>::open_with_share(&path, usize::MAX).unwrap();
        assert_eq!(index.shard_capacity(), 1);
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
    #[test]
    fn read_block_into_reuses_buffer_and_clears_on_error() {
        let path = std::env::temp_dir().join(format!("rdf-read-into-{}", std::process::id()));
        let rows: Vec<_> = (1..=600)
            .map(|i| [TermId(i), TermId(i * 3), TermId(i * 7 + 1)])
            .collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let mut buf = Vec::new();
        index.read_block_into(0, &mut buf).unwrap();
        assert_eq!(buf, rows[..256]);
        let cap = buf.capacity();
        index.read_block_into(1, &mut buf).unwrap();
        assert_eq!(buf, rows[256..512]);
        assert_eq!(buf.capacity(), cap, "reuses existing block buffer");
        index.read_block_into(2, &mut buf).unwrap();
        assert_eq!(buf, rows[512..600]);
        assert_eq!(buf.capacity(), cap, "reuses buffer for partial tail block");
        assert!(index.read_block_into(3, &mut buf).is_err());
        assert!(buf.is_empty());

        let mut bad = bytes;
        bad[index.blocks[1].offset as usize + 4] ^= 0xff;
        std::fs::write(&path, &bad).unwrap();
        assert!(index.read_block_into(1, &mut buf).is_err());
        assert!(buf.is_empty());
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn scan_range_into_matches_rows_across_cache_states_and_rolls_back_on_error() {
        let path = std::env::temp_dir().join(format!("rdf-scan-range-{}", std::process::id()));
        let rows: Vec<_> = (1..=700)
            .map(|i| [TermId(i), TermId(i % 11 + 1), TermId(i * 5)])
            .collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();

        let expect_cols = |slice: &[[TermId; 3]]| -> [Vec<TermId>; 3] {
            let mut cols: [Vec<TermId>; 3] = Default::default();
            push_slice(&mut cols, slice);
            cols
        };

        // Cold uncached scan: covers single partial block, multi-block crossing boundary, and full index without polluting cache.
        for (s, e) in [(0, 1), (10, 50), (250, 260), (0, 700), (512, 700)] {
            let mut dst: [Vec<TermId>; 3] = Default::default();
            index.scan_range_into_uncached(s, e, &mut dst).unwrap();
            assert_eq!(dst, expect_cols(&rows[s as usize..e as usize]), "cold {s}..{e}");
        }
        assert!(
            index.cache.iter().all(|shard| shard.read().unwrap().entries.is_empty()),
            "cold scan_range_into_uncached does not pollute the shared cache"
        );
        // Invalid ranges fail cleanly without modifying dst.
        let mut dst = expect_cols(&rows[0..3]);
        let before = dst.clone();
        assert!(index.scan_range_into(5, 5, &mut dst).is_err());
        assert!(index.scan_range_into(10, 5, &mut dst).is_err());
        assert!(index.scan_range_into(0, 701, &mut dst).is_err());
        assert_eq!(dst, before);

        // Append semantics (uncached).
        index.scan_range_into_uncached(3, 6, &mut dst).unwrap();
        assert_eq!(dst, expect_cols(&rows[0..6]));

        // Mixed warm (memo + shared cache) and cold blocks: warm block 0 (memo) and block 1 (shared cache).
        assert_eq!(index.get(300).unwrap(), rows[300]);
        assert_eq!(index.get(10).unwrap(), rows[10]);
        let mut mixed: [Vec<TermId>; 3] = Default::default();
        index.scan_range_into_uncached(200, 600, &mut mixed).unwrap();
        assert_eq!(mixed, expect_cols(&rows[200..600]));

        // Cached scan populates the shared cache for block 2 and matches rows exactly.
        let mut cached_dst: [Vec<TermId>; 3] = Default::default();
        index.scan_range_into(512, 700, &mut cached_dst).unwrap();
        assert_eq!(cached_dst, expect_cols(&rows[512..700]));
        assert!(
            index.cache.iter().any(|shard| shard.read().unwrap().entries.contains_key(&2)),
            "cached scan_range_into must populate the shared cache"
        );

        // Corruption in block 2 (uncached after cache eviction via fresh handle) errors and rolls dst back.
        let fresh = DiskIndex::<3>::open(&path).unwrap();
        let mut bad = bytes;
        bad[index.blocks[2].offset as usize + 3] ^= 0xff;
        std::fs::write(&path, &bad).unwrap();
        let mut dst = expect_cols(&rows[0..2]);
        let before = dst.clone();
        assert!(fresh.scan_range_into_uncached(250, 600, &mut dst).is_err());
        assert_eq!(dst, before, "dst must be rolled back when a later block fails");
        assert!(fresh.scan_range_into(250, 600, &mut dst).is_err());
        assert_eq!(dst, before, "dst must be rolled back when a cached scan fails");
        std::fs::remove_file(path).unwrap();

        // Quad width parity.
        let qpath = std::env::temp_dir().join(format!("rdf-scan-range-quad-{}", std::process::id()));
        let qrows: Vec<[TermId; 4]> = (1..=600)
            .map(|i| [TermId(1 + i / 200), TermId(i), TermId(7), TermId(i * 3)])
            .collect();
        let mut qbytes = Vec::new();
        write_index(&mut qbytes, qrows.clone().into_iter()).unwrap();
        std::fs::write(&qpath, &qbytes).unwrap();
        let qindex = DiskIndex::<4>::open(&qpath).unwrap();
        let mut qdst: [Vec<TermId>; 4] = Default::default();
        qindex.scan_range_into(100, 580, &mut qdst).unwrap();
        let mut qwant: [Vec<TermId>; 4] = Default::default();
        push_slice(&mut qwant, &qrows[100..580]);
        assert_eq!(qdst, qwant);
        std::fs::remove_file(qpath).unwrap();
    }
    #[test]
    fn memo_lookup_promotes_hits_to_mru_slot_zero() {
        let path = std::env::temp_dir().join(format!("rdf-memo-mru-{}", std::process::id()));
        let rows: Vec<_> = (1..=(BLOCK_ROWS * 10))
            .map(|i| [TermId(i), TermId(1), TermId(2)])
            .collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let slot0_id = || {
            BLOCK_MEMO.with(|m| {
                m.borrow()[0]
                    .as_ref()
                    .filter(|e| e.0 == index.instance)
                    .map(|e| e.2)
            })
        };
        // Load blocks 0, 1, 2: last miss lands at slot 0.
        assert_eq!(index.block(0).unwrap()[0], rows[0]);
        assert_eq!(slot0_id(), Some(0));
        assert_eq!(index.block(1).unwrap()[0], rows[BLOCK_ROWS as usize]);
        assert_eq!(slot0_id(), Some(1));
        assert_eq!(index.block(2).unwrap()[0], rows[(BLOCK_ROWS * 2) as usize]);
        assert_eq!(slot0_id(), Some(2));
        // Hitting block 0 (currently at slot 2) promotes it to slot 0.
        assert_eq!(index.block(0).unwrap()[0], rows[0]);
        assert_eq!(slot0_id(), Some(0));
        // Repeat hit stays at slot 0.
        assert_eq!(index.block(0).unwrap()[1], rows[1]);
        assert_eq!(slot0_id(), Some(0));
        // Filling all 8 slots keeps the most recently loaded/hit block at slot 0.
        for id in 3..10u64 {
            let _ = index.block(id).unwrap();
            assert_eq!(slot0_id(), Some(id));
        }
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn row_cmp_find_row_from_and_contains_match_oracle() {
        let rows: Vec<[TermId; 3]> = (0..128u64)
            .map(|i| [TermId(i / 4 + 1), TermId((i % 4) * 3 + 1), TermId(i * 5 + 2)])
            .collect();
        for a in rows.iter().step_by(7) {
            for b in rows.iter().step_by(9) {
                assert_eq!(row_lt(a, b), a < b);
                assert_eq!(row_le(a, b), a <= b);
            }
        }
        for start in [0usize, 1, 15, 16, 40, 127, 128] {
            for target_idx in [0usize, 1, 10, 16, 30, 50, 127] {
                let target = rows[target_idx];
                assert_eq!(find_row_from(&rows, start, |r| row_lt(r, &target)), rows.partition_point(|r| r < &target));
                assert_eq!(find_row_from(&rows, start, |r| row_le(r, &target)), rows.partition_point(|r| r <= &target));
            }
            let beyond = [TermId(999), TermId(999), TermId(999)];
            assert_eq!(find_row_from(&rows, start, |r| row_lt(r, &beyond)), rows.len());
            let before = [TermId(0), TermId(0), TermId(0)];
            assert_eq!(find_row_from(&rows, start, |r| row_lt(r, &before)), 0);
        }

        let path = std::env::temp_dir().join(format!("rdf-contains-{}", std::process::id()));
        let mut bytes = Vec::new();
        let big: Vec<[TermId; 3]> = (1..=600u64)
            .map(|i| [TermId(i / 3 + 1), TermId(i % 3 + 1), TermId(i * 7)])
            .collect();
        write_index(&mut bytes, big.clone().into_iter()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        for row in big.iter().step_by(19) {
            assert!(index.contains(row).unwrap());
            // Repeat hit exercises the memo_lookup fast path.
            assert!(index.contains(row).unwrap());
            assert!(!index.contains(&[row[0], row[1], TermId(row[2].0 + 1)]).unwrap());
        }
        assert!(!index.contains(&[TermId(1), TermId(1), TermId(1)]).unwrap());
        assert!(!index.contains(&[TermId(9999), TermId(1), TermId(1)]).unwrap());
        std::fs::remove_file(path).unwrap();
    }
}

