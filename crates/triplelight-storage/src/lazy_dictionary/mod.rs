//! Immutable on-disk dictionary indexes: the unified dictionary of current bases and the two-file layout of RDFSNAP3 (see docs/lazy-dictionary-design.md).
use super::base_format::MAX_TERM;
use super::term_block_codec::{self, DecodedBlock};
use crate::model::{id_tag, TermId};
use triplelight_rdf::Term;
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    fs::{File, OpenOptions},
    io::{self, ErrorKind, Write},
    os::unix::fs::FileExt,
    path::Path,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, RwLock,
    },
};
const TERM_MAGIC: &[u8; 8] = b"RDFDTM01";
const ID_MAGIC: &[u8; 8] = b"RDFDID01";
/// One file in ID order whose directory also carries each block's last term text, so term lookups can search a
/// kind's run of blocks (inside a kind, ID order is term-text order).
const UNIFIED_MAGIC: &[u8; 8] = b"RDFDID02";
/// The unified layout with lean entry framing (`term_block_codec`, #105). Still read.
const UNIFIED_LEAN_MAGIC: &[u8; 8] = b"RDFDID03";
/// `RDFDID03` blocks behind a codec tag, literal blocks zstd-compressed (`term_block_codec::encode_tagged`, #105).
/// Written by default; `RDFDID03` and `RDFDID02` stay readable.
const UNIFIED_TAGGED_MAGIC: &[u8; 8] = b"RDFDID04";
#[cfg(test)]
thread_local! {
    /// Tests: the unified block format this thread writes, instead of the current one.
    static FORMAT_OVERRIDE: std::cell::Cell<Option<BlockFormat>> = const { std::cell::Cell::new(None) };
}
/// How a dictionary file's blocks are encoded, from its magic.
#[derive(Clone, Copy, PartialEq, Debug)]
enum BlockFormat {
    /// `RDFDID01`/`RDFDTM01`/`RDFDID02`: an 8-byte ID and two 4-byte lengths per entry.
    Fixed,
    /// `RDFDID03`: varint framing.
    Lean,
    /// `RDFDID04`: a codec tag, then a lean block, raw or zstd.
    Tagged,
}
impl BlockFormat {
    fn decode(self, bytes: &[u8], canonical: bool) -> io::Result<DecodedBlock> {
        match self {
            Self::Fixed => term_block_codec::decode_block(bytes, false, canonical),
            Self::Lean => term_block_codec::decode_block(bytes, true, canonical),
            Self::Tagged => term_block_codec::decode_tagged_block(bytes, canonical),
        }
    }
    /// RDFDID04 already permits a compressed payload for any term kind.
    /// Front coding leaves the ID and length pattern of numeric IRIs highly repetitive.
    fn encode(self, block: &[(TermId, Term)], pack_iri: bool) -> io::Result<Vec<u8>> {
        match self {
            Self::Fixed => term_block_codec::encode(block, false),
            Self::Lean => term_block_codec::encode(block, true),
            Self::Tagged => {
                let compress = block.first().is_some_and(|(id, _)| {
                    let kind = id_kind(id.0);
                    kind == id_tag::LITERAL || (pack_iri && kind == id_tag::IRI)
                });
                term_block_codec::encode_tagged(block, compress)
            }
        }
    }
}
/// File name of the unified dictionary inside a snapshot directory.
pub(super) const UNIFIED_FILE: &str = "dictionary.unified";
/// Largest encoded block, and the byte budget a block is filled to: one maximum-length term plus its codec overhead.
const LIMIT: usize = MAX_TERM + 8192;
/// Longest sort record of each dictionary order: the term text plus its 8-byte ID, and for the term order also the
/// zero separator before the ID.
const ID_RECORD_MAX: usize = MAX_TERM + 8;
const TERM_RECORD_MAX: usize = MAX_TERM + 9;
// The values the literals had before they were derived from MAX_TERM; a change here changes sort-record validation.
const _: () = assert!(LIMIT == 16 * 1024 * 1024 + 8192 && ID_RECORD_MAX == 16 * 1024 * 1024 + 8 && TERM_RECORD_MAX == 16 * 1024 * 1024 + 9);
fn bad(s: &'static str) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, s)
}
#[derive(Clone, Copy)]
pub(super) enum Order {
    Term,
    Id,
    Unified,
}
impl Order {
    fn magic(self) -> &'static [u8; 8] {
        match self {
            Self::Term => TERM_MAGIC,
            Self::Id => ID_MAGIC,
            Self::Unified => UNIFIED_TAGGED_MAGIC,
        }
    }
    /// The block format this process writes for the order. Tests can make a thread (and the build's workers) write the
    /// previous unified format, as an older binary would (`disk_index::write_older_format_on_this_thread`).
    fn write_format(self) -> BlockFormat {
        #[cfg(test)]
        if let (Self::Unified, Some(f)) = (self, FORMAT_OVERRIDE.with(|c| c.get())) { return f }
        match self {
            Self::Unified if !super::disk_index::index_format_of_this_thread() => BlockFormat::Tagged,
            _ => BlockFormat::Fixed,
        }
    }
    /// The magic this process writes for the order.
    fn write_magic(self) -> &'static [u8; 8] {
        match (self, self.write_format()) {
            (Self::Unified, BlockFormat::Fixed) => UNIFIED_MAGIC,
            (Self::Unified, BlockFormat::Lean) => UNIFIED_LEAN_MAGIC,
            _ => self.magic(),
        }
    }
    fn key(self, id: TermId, term: &Term) -> Vec<u8> {
        match self {
            Self::Term => term.to_string().into_bytes(),
            Self::Id | Self::Unified => id.0.to_be_bytes().to_vec(),
        }
    }
}
/// Kind tag of a dictionary ID (1 IRI, 2 blank node, 3 literal).
fn id_kind(id: u64) -> u64 {
    id >> 60
}
/// Kind implied by an N-Triples term text, by its first byte (an RDF 1.2 triple term by its `<<(` opening: no IRI
/// starts with `<<`, since `<` cannot occur inside an IRI).
pub(super) fn text_kind(text: &[u8]) -> Option<u64> {
    match text.first()? {
        #[cfg(feature = "rdf-12")]
        b'<' if text.starts_with(b"<<(") => Some(id_tag::TRIPLE_TERM),
        b'<' => Some(id_tag::IRI),
        b'_' => Some(id_tag::BLANK_NODE),
        b'"' => Some(id_tag::LITERAL),
        _ => None,
    }
}
struct Meta {
    last: Vec<u8>,
    /// Unified order only: the block's last term text.
    last_text: Vec<u8>,
    offset: u64,
    length: usize,
    hash: [u8; 32],
}
/// One cached decoded block: its flat-arena block, its charged size, its position in `Cache::keys`, and a reference
/// bit set by hits (atomically under a shared read lock) and cleared by eviction sampling (under the write lock).
struct Entry {
    block: Arc<DecodedBlock>,
    size: usize,
    pos: usize,
    referenced: AtomicBool,
}
/// One cache shard. Eviction is scan-resistant: a miss into a full shard is admitted only with probability
/// 1/`ADMIT_ONE_IN`, and room is made by sampling `EVICTION_SAMPLE` residents and evicting an unreferenced one
/// (clearing the reference bits it passes). FIFO or LRU miss on every access of a repeated pass larger than the
/// shard; this keeps roughly capacity/working-set of such a pass while a hit-protected hot set survives. The
/// generator has a fixed per-shard seed, so a single reader replays the same decisions.
///
/// A rejected miss is remembered in a bounded ghost set (keys only, no rows). A second miss on a ghost key is admitted
/// for certain (#105): a block a query touches twice, such as a repeated query's output terms after earlier queries
/// filled the shard, gets in on its second touch instead of one time in four. A one-shot pass still stays at one in
/// four, so it cannot flush the hot set.
struct Cache {
    entries: HashMap<(usize, usize), Entry>,
    keys: Vec<(usize, usize)>,
    used: usize,
    seed: u64,
    rng: u64,
    /// Bumped by `clear`; a miss that started reading before a clear will not populate the cleared shard.
    generation: u64,
    ghost: std::collections::HashSet<(usize, usize)>,
    ghost_order: std::collections::VecDeque<(usize, usize)>,
}
/// Singleflight waiter state for one cold dictionary block miss.
struct InflightEntry {
    state: std::sync::Mutex<Option<Option<Arc<DecodedBlock>>>>,
    ready: std::sync::Condvar,
}
impl InflightEntry {
    fn new() -> Arc<Self> {
        Arc::new(Self {
            state: std::sync::Mutex::new(None),
            ready: std::sync::Condvar::new(),
        })
    }
    fn finish(&self, block: Option<Arc<DecodedBlock>>) {
        if let Ok(mut guard) = self.state.lock() {
            *guard = Some(block);
        }
        self.ready.notify_all();
    }
    fn wait(&self) -> Option<Arc<DecodedBlock>> {
        let mut guard = self.state.lock().unwrap_or_else(|e| e.into_inner());
        loop {
            if let Some(res) = guard.as_ref() {
                return res.clone();
            }
            guard = self.ready.wait(guard).unwrap_or_else(|e| e.into_inner());
        }
    }
}
struct InflightGuard<'a> {
    map: &'a std::sync::Mutex<HashMap<(usize, usize), Arc<InflightEntry>>>,
    key: (usize, usize),
    entry: Arc<InflightEntry>,
    block: Option<Arc<DecodedBlock>>,
}
impl Drop for InflightGuard<'_> {
    fn drop(&mut self) {
        if let Ok(mut map) = self.map.lock() {
            map.remove(&self.key);
        }
        self.entry.finish(self.block.take());
    }
}
/// The ghost set holds at most this many keys per resident block (and at least `GHOST_MIN`).
const GHOST_PER_RESIDENT: usize = 2;
const GHOST_MIN: usize = 256;
const ADMIT_ONE_IN: u64 = 4;
const EVICTION_SAMPLE: usize = 8;
impl Cache {
    #[cfg(test)]
    fn contains(&self, key: (usize, usize)) -> bool { self.entries.contains_key(&key) }
    fn new(shard: usize) -> Self {
        let seed = (0x9e37_79b9_7f4a_7c15 ^ (shard as u64).wrapping_mul(0xbf58_476d_1ce4_e5b9)) | 1;
        Self { entries: HashMap::new(), keys: Vec::new(), used: 0, seed, rng: seed, generation: 0, ghost: Default::default(), ghost_order: Default::default() }
    }
    /// xorshift64*: cheap, deterministic, and good enough for sampling and admission coin flips.
    fn next(&mut self) -> u64 {
        let mut x = self.rng;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.rng = x;
        x.wrapping_mul(0x2545_f491_4f6c_dd1d)
    }
    fn get(&self, key: (usize, usize)) -> Option<Arc<DecodedBlock>> {
        let entry = self.entries.get(&key)?;
        if !entry.referenced.load(Ordering::Relaxed) {
            entry.referenced.store(true, Ordering::Relaxed);
        }
        Some(Arc::clone(&entry.block))
    }
    // An inconsistent cache is reported as an I/O error, as before B2, rather than panicking under the shard lock
    // (which would poison it and hide the cause behind "lock poisoned").
    fn remove_at(&mut self, pos: usize) -> io::Result<usize> {
        let key = self.keys.swap_remove(pos);
        if let Some(&moved) = self.keys.get(pos) {
            self.entries.get_mut(&moved).ok_or_else(|| bad("dictionary cache invariant"))?.pos = pos;
        }
        Ok(self.entries.remove(&key).ok_or_else(|| bad("dictionary cache invariant"))?.size)
    }
    /// Evicts one block chosen by reference-bit sampling; returns its charged size.
    fn evict_one(&mut self) -> io::Result<usize> {
        let mut victim = None;
        let mut last = 0;
        // A block whose bit this sweep cleared is not eligible again in the same sweep: one sweep costs a referenced
        // block its bit, not its place.
        let mut cleared = [usize::MAX; EVICTION_SAMPLE];
        for n in 0..EVICTION_SAMPLE {
            let pos = (self.next() % self.keys.len() as u64) as usize;
            last = pos;
            let entry = self.entries.get_mut(&self.keys[pos]).ok_or_else(|| bad("dictionary cache invariant"))?;
            if *entry.referenced.get_mut() {
                *entry.referenced.get_mut() = false;
                cleared[n] = pos;
            } else if victim.is_none() && !cleared.contains(&pos) {
                victim = Some(pos);
            }
        }
        self.remove_at(victim.unwrap_or(last))
    }
    /// Caches `block` if admitted; returns the number of evicted blocks. Never exceeds `budget`.
    fn insert(&mut self, key: (usize, usize), block: &Arc<DecodedBlock>, size: usize, budget: usize) -> io::Result<u64> {
        if size > budget || self.entries.contains_key(&key) {
            return Ok(0);
        }
        if self.used + size > budget && !self.ghost.remove(&key) && !self.next().is_multiple_of(ADMIT_ONE_IN) {
            // Rejected: remember the key, so its next miss is admitted.
            if self.ghost.insert(key) { self.ghost_order.push_back(key) }
            // FIFO: the oldest keys go first. An admission removes its key from `ghost` but leaves it in
            // `ghost_order`, so the queue is bounded by its own length (stale fronts are simply dropped).
            let cap = (self.keys.len() * GHOST_PER_RESIDENT).max(GHOST_MIN);
            while self.ghost.len() > cap || self.ghost_order.len() > 2 * cap {
                match self.ghost_order.pop_front() { Some(old) => { self.ghost.remove(&old); } None => break }
            }
            return Ok(0);
        }
        let mut evicted = 0;
        while self.used + size > budget {
            if self.keys.is_empty() { return Err(bad("dictionary cache invariant")); }
            self.used -= self.evict_one()?;
            evicted += 1;
        }
        self.used += size;
        self.entries.insert(key, Entry { block: Arc::clone(block), size, pos: self.keys.len(), referenced: AtomicBool::new(false) });
        self.keys.push(key);
        Ok(evicted)
    }
    fn clear(&mut self) {
        self.entries.clear();
        self.keys.clear();
        self.used = 0;
        self.rng = self.seed;
        self.generation += 1;
        self.ghost.clear();
        self.ghost_order.clear();
    }
}
pub(super) struct DictionaryCache {
    shards: Vec<RwLock<Cache>>,
    inflight: Vec<std::sync::Mutex<HashMap<(usize, usize), Arc<InflightEntry>>>>,
    shard_budget: usize,
}
impl DictionaryCache {
    pub(super) fn new() -> Arc<Self> { Self::with_shares(super::disk_index::DEFAULT_SHARES) }
    /// The dictionary's three of `shares` budget shares (see `DiskIndex::open_with_share`).
    pub(super) fn with_shares(shares: usize) -> Arc<Self> {
        Arc::new(Self {
            shard_budget: super::disk_index::cache_budget_mb().saturating_mul(1024 * 1024).saturating_mul(3) / shares.max(3) / 16,
            shards: (0..16).map(|i| RwLock::new(Cache::new(i))).collect(),
            inflight: (0..16).map(|_| std::sync::Mutex::new(HashMap::new())).collect(),
        })
    }
}
/// Exponential search (galloping) for the first index in `slice` where `pred` is false, assuming `slice` is
/// partitioned by `pred`. Fast when the target is near the start of `slice`.
#[inline]
fn gallop<T>(slice: &[T], mut pred: impl FnMut(&T) -> bool) -> usize {
    if slice.is_empty() || !pred(&slice[0]) {
        return 0;
    }
    let mut lo = 0;
    let mut step = 1;
    while step < slice.len() - lo && pred(&slice[lo + step]) {
        lo += step;
        step <<= 1;
    }
    let hi = lo.saturating_add(step).min(slice.len());
    lo + 1 + slice[lo + 1..hi].partition_point(|x| pred(x))
}
/// Binary search for the first index in `block` where `pred(block.nt_bytes(i))` is false.
#[inline]
fn partition_point_nt(block: &DecodedBlock, mut pred: impl FnMut(&[u8]) -> bool) -> usize {
    let mut lo = 0usize;
    let mut hi = block.len();
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if pred(block.nt_bytes(mid)) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    lo
}
pub(super) struct LazyIndex {
    file: File,
    order: Order,
    entries: Vec<Meta>,
    /// `Order::Id` and `Order::Unified` only: contiguous copy of each block's last ID so binary search and galloping
    /// operate on packed `u64`s without chasing `Meta::last` heap pointers.
    last_ids: Vec<u64>,
    identity: [u8; 32],
    cache: Arc<DictionaryCache>,
    /// How the file's blocks are encoded, from its magic.
    format: BlockFormat,
}
fn exact(file: &File, bytes: &mut [u8], offset: u64) -> io::Result<()> {
    exact_traced(file, bytes, offset, None)
}
fn exact_traced(
    file: &File,
    mut bytes: &mut [u8],
    mut offset: u64,
    slot: Option<usize>,
) -> io::Result<()> {
    while !bytes.is_empty() {
        if let Some(slot) = slot {
            super::disk_index::trace_dictionary(slot, 2, 1);
        }
        match file.read_at(bytes, offset) {
            Ok(0) => {
                return Err(io::Error::new(
                    ErrorKind::UnexpectedEof,
                    "short dictionary read",
                ));
            }
            Ok(n) => {
                if let Some(slot) = slot {
                    super::disk_index::trace_dictionary(slot, 3, n as u64);
                }
                offset += n as u64;
                bytes = &mut bytes[n..];
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(())
}
/// Reads and hashes exactly the declared directory. A malformed length cannot
/// consume the footer or trigger an allocation larger than one block key.
struct DirectoryReader<R> {
    input: io::BufReader<R>,
    remaining: usize,
    hash: Sha256,
}
impl<R: io::Read> DirectoryReader<R> {
    fn new(input: R, len: usize, header: &[u8; 8]) -> Self {
        let mut hash = Sha256::new();
        hash.update(header);
        Self { input: io::BufReader::new(input), remaining: len, hash }
    }
    fn read(&mut self, bytes: &mut [u8], truncated: &'static str) -> io::Result<()> {
        use io::Read;
        self.remaining = self.remaining.checked_sub(bytes.len()).ok_or_else(|| bad(truncated))?;
        self.input.read_exact(bytes)?;
        self.hash.update(bytes);
        Ok(())
    }
    fn field<const N: usize>(&mut self, truncated: &'static str) -> io::Result<[u8; N]> {
        let mut bytes = [0u8; N];
        self.read(&mut bytes, truncated)?;
        Ok(bytes)
    }
    fn key(&mut self, len: usize, truncated: &'static str) -> io::Result<Vec<u8>> {
        if !(1..=LIMIT).contains(&len) {
            return Err(bad("invalid dictionary block metadata"));
        }
        if len > self.remaining {
            return Err(bad(truncated));
        }
        let mut bytes = vec![0; len];
        self.read(&mut bytes, truncated)?;
        Ok(bytes)
    }
    /// Keep one preceding boundary for both order checks. During conversion
    /// only the identity is needed, so validated entries can be discarded.
    fn validate(
        mut self,
        order: Order,
        start: u64,
        identity: [u8; 32],
        mut emit: impl FnMut(Meta),
    ) -> io::Result<()> {
        let count = u32::from_le_bytes(self.field("truncated dictionary directory")?) as usize;
        if count > self.remaining / 48 {
            return Err(bad("invalid dictionary block count"));
        }
        let mut previous: Option<Meta> = None;
        let mut next = 8u64;
        for _ in 0..count {
            let header = self.field::<16>("truncated dictionary directory entry")?;
            let offset = u64::from_le_bytes(header[..8].try_into().unwrap());
            let length = u32::from_le_bytes(header[8..12].try_into().unwrap()) as usize;
            let keylen = u32::from_le_bytes(header[12..].try_into().unwrap()) as usize;
            if offset != next
                || !(2..=LIMIT).contains(&length)
                || (matches!(order, Order::Id | Order::Unified) && keylen != 8)
            {
                return Err(bad("invalid dictionary block metadata"));
            }
            next = next
                .checked_add(length as u64)
                .filter(|v| *v <= start)
                .ok_or_else(|| bad("dictionary block bounds"))?;
            let last = self.key(keylen, "truncated dictionary key")?;
            if previous.as_ref().is_some_and(|e| e.last >= last) {
                return Err(bad("unsorted dictionary directory"));
            }
            let last_text = if matches!(order, Order::Unified) {
                let len = u32::from_le_bytes(self.field("truncated dictionary text length")?) as usize;
                let text = self.key(len, "truncated dictionary text")?;
                let kind = id_kind(u64::from_be_bytes(last.as_slice().try_into().unwrap()));
                if text_kind(&text) != Some(kind) {
                    return Err(bad("dictionary block kind disagrees with its last term"));
                }
                if let Some(prev) = &previous
                    && text_kind(&prev.last_text) == Some(kind)
                    && prev.last_text >= text
                {
                    return Err(bad("unsorted dictionary directory"));
                }
                text
            } else {
                Vec::new()
            };
            let hash = self.field("truncated dictionary checksum")?;
            if let Some(entry) = previous.replace(Meta { last, last_text, offset, length, hash }) {
                emit(entry);
            }
        }
        if self.remaining != 0 || next != start {
            return Err(bad("dictionary directory trailing bytes or gaps"));
        }
        let actual: [u8; 32] = self.hash.finalize().into();
        if actual != identity {
            return Err(bad("dictionary directory checksum mismatch"));
        }
        if let Some(entry) = previous {
            emit(entry);
        }
        Ok(())
    }
}
fn read_directory(
    file: &mut File, order: Order, emit: impl FnMut(Meta),
) -> io::Result<([u8; 32], BlockFormat)> {
    use io::{Read, Seek, SeekFrom};
    let len = file.metadata()?.len();
    if len < 52 {
        return Err(bad("truncated dictionary index"));
    }
    let mut header = [0; 8];
    exact(file, &mut header, 0)?;
    let format = match (order, &header) {
        (Order::Unified, h) if h == UNIFIED_TAGGED_MAGIC => BlockFormat::Tagged,
        (Order::Unified, h) if h == UNIFIED_LEAN_MAGIC => BlockFormat::Lean,
        (Order::Unified, h) if h == UNIFIED_MAGIC => BlockFormat::Fixed,
        (Order::Term | Order::Id, h) if h == order.magic() => BlockFormat::Fixed,
        _ => return Err(bad("bad dictionary index magic")),
    };
    let mut footer = [0; 40];
    exact(file, &mut footer, len - 40)?;
    let dlen = u64::from_le_bytes(footer[..8].try_into().unwrap());
    let start = len
        .checked_sub(40)
        .and_then(|v| v.checked_sub(dlen))
        .filter(|v| *v >= 8)
        .ok_or_else(|| bad("invalid dictionary directory length"))?;
    let identity = footer[8..].try_into().unwrap();
    let size = usize::try_from(dlen).map_err(|_| bad("dictionary directory too large"))?;
    file.seek(SeekFrom::Start(start))?;
    DirectoryReader::new(file.take(dlen), size, &header).validate(order, start, identity, emit)?;
    Ok((identity, format))
}
fn checked_identity(path: &Path, order: Order) -> io::Result<[u8; 32]> {
    Ok(read_directory(&mut File::open(path)?, order, drop)?.0)
}
impl LazyIndex {
    #[cfg(any(test, feature = "rdf-12"))]
    pub(super) fn open(path: &Path, order: Order) -> io::Result<Self> {
        Self::open_shared(path, order, DictionaryCache::new())
    }
    pub(super) fn open_shared(path: &Path, order: Order, cache: Arc<DictionaryCache>) -> io::Result<Self> {
        let mut file = File::open(path)?;
        // Grow only as entries are parsed. The directory size and count can
        // both be forged, even in a sparse file with a plausible footer.
        let mut entries = Vec::new();
        let mut last_ids = Vec::new();
        let (identity, format) = read_directory(&mut file, order, |entry| {
            if matches!(order, Order::Id | Order::Unified) {
                last_ids.push(u64::from_be_bytes(entry.last.as_slice().try_into().unwrap()));
            }
            entries.push(entry);
        })?;
        Ok(Self { file, order, entries, last_ids, identity, format, cache })
    }
    pub(super) fn identity(&self) -> [u8; 32] {
        self.identity
    }
    fn block(&self, index: usize) -> io::Result<Arc<DecodedBlock>> {
        self.block_traced(index, match self.order {
            Order::Term => 6,
            Order::Id | Order::Unified => 7,
        })
    }
    /// `trace_slot` only labels the counters (6 = looked up by term, 7 = by ID). Both lookup paths of a unified
    /// dictionary read the same blocks, so they share one cache entry.
    fn block_traced(&self, index: usize, trace_slot: usize) -> io::Result<Arc<DecodedBlock>> {
        let shard_idx = index % self.cache.shards.len();
        let shard = &self.cache.shards[shard_idx];
        let inflight_map = &self.cache.inflight[shard_idx];
        let poisoned = || io::Error::other("dictionary cache lock poisoned");
        let cache_slot = match self.order {
            Order::Term => 6,
            Order::Id | Order::Unified => 7,
        };
        let key = (cache_slot, index);
        if let Some(value) = shard.read().map_err(|_| poisoned())?.get(key) {
            super::disk_index::trace_dictionary(trace_slot, 0, 1);
            return Ok(value);
        }
        // Singleflight on cold misses: only one thread reads, checksums, and decodes a given block while concurrent
        // misses wait on its Condvar and share the decoded block (preserving scan-resistance admission semantics).
        loop {
            let (leader, generation) = {
                let mut inflight = inflight_map.lock().map_err(|_| poisoned())?;
                let generation = {
                    let cache = shard.read().map_err(|_| poisoned())?;
                    if let Some(value) = cache.get(key) {
                        super::disk_index::trace_dictionary(trace_slot, 0, 1);
                        return Ok(value);
                    }
                    cache.generation
                };
                let leader = if let Some(existing) = inflight.get(&key) {
                    Err(Arc::clone(existing))
                } else {
                    let entry = InflightEntry::new();
                    inflight.insert(key, Arc::clone(&entry));
                    Ok(entry)
                };
                (leader, generation)
            };
            match leader {
                Err(waiter) => {
                    if let Some(block) = waiter.wait() {
                        super::disk_index::trace_dictionary(trace_slot, 0, 1);
                        return Ok(block);
                    }
                    // Leader failed or panicked; retry so errors surface cleanly.
                }
                Ok(entry) => {
                    let mut guard = InflightGuard {
                        map: inflight_map,
                        key,
                        entry,
                        block: None,
                    };
                    super::disk_index::trace_dictionary(trace_slot, 1, 1);
                    let block = Arc::new(self.read_block(index, Some(trace_slot))?);
                    let size = block.heap_bytes();
                    let mut cache = shard.write().map_err(|_| poisoned())?;
                    if cache.generation == generation && cache.get(key).is_none() {
                        let evicted = cache.insert(key, &block, size, self.cache.shard_budget)?;
                        if evicted > 0 {
                            super::disk_index::trace_dictionary(trace_slot, 4, evicted);
                        }
                    }
                    guard.block = Some(Arc::clone(&block));
                    return Ok(block);
                }
            }
        }
    }
    /// Reads one verified block without admitting it to the query cache.
    fn read_block(&self, index: usize, trace_slot: Option<usize>) -> io::Result<DecodedBlock> {
        super::disk_index::timed_read(super::disk_index::READ_DICTIONARY, || self.read_block_untimed(index, trace_slot))
    }
    fn read_block_untimed(&self, index: usize, trace_slot: Option<usize>) -> io::Result<DecodedBlock> {
        let meta = self
            .entries
            .get(index)
            .ok_or_else(|| bad("dictionary block absent"))?;
        let mut bytes = vec![0; meta.length];
        exact_traced(&self.file, &mut bytes, meta.offset, trace_slot)?;
        if Sha256::digest(&bytes).as_slice() != meta.hash {
            return Err(bad("dictionary block checksum mismatch"));
        }
        let block = self.format.decode(&bytes, false)?;
        match self.order {
            Order::Id | Order::Unified => {
                let ids = block.ids();
                if ids.windows(2).any(|w| w[0] >= w[1])
                    || ids.last().map(|id| id.0) != Some(self.last_ids[index])
                    || (index > 0 && ids[0].0 <= self.last_ids[index - 1])
                {
                    return Err(bad("invalid dictionary block order"));
                }
            }
            Order::Term => {
                let mut prev: Option<&[u8]> = None;
                for i in 0..block.len() {
                    let key = block.nt_bytes(i);
                    if let Some(p) = prev {
                        if p >= key {
                            return Err(bad("invalid dictionary block order"));
                        }
                    } else if index > 0 && key <= self.entries[index - 1].last.as_slice() {
                        return Err(bad("invalid dictionary block order"));
                    }
                    prev = Some(key);
                }
                if prev != Some(meta.last.as_slice()) {
                    return Err(bad("invalid dictionary block order"));
                }
            }
        }
        if matches!(self.order, Order::Unified) {
            self.check_unified_block(index, meta, &block)?;
        }
        Ok(block)
    }

    /// Block index range `[lo, hi)` for `kind` in `Order::Unified` / `Order::Id`.
    fn kind_range(&self, kind: u64) -> (usize, usize) {
        let lo = self.last_ids.partition_point(|&id| id_kind(id) < kind);
        let hi = self.last_ids.partition_point(|&id| id_kind(id) <= kind);
        (lo, hi)
    }

    /// Walks unified literal blocks without evicting cached query data.
    pub(super) fn for_each_literal_uncached(&self, f: &mut dyn FnMut(TermId, &triplelight_rdf::Literal) -> io::Result<()>) -> io::Result<()> {
        let (first, end) = self.kind_range(id_tag::LITERAL);
        for index in first..end {
            let block = self.read_block(index, None)?;
            for (i, &id) in block.ids().iter().enumerate() {
                let triplelight_rdf::TermRef::Literal(lit) = block.term_ref(i) else {
                    return Err(bad("non-literal in literal block"));
                };
                let literal = lit.into_owned();
                f(id, &literal)?;
            }
        }
        Ok(())
    }

    /// Cheap checks on every unified block load: one kind, the last term equal to the directory's last text, and
    /// continuation of the previous block of the same kind. The strictly increasing text order inside a block is
    /// checked exhaustively by `check_text_order` (used by `verify`), not on every load.
    fn check_unified_block(&self, index: usize, meta: &Meta, block: &DecodedBlock) -> io::Result<()> {
        let ids = block.ids();
        let kind = id_kind(ids[0].0);
        for (i, id) in ids.iter().enumerate() {
            if id_kind(id.0) != kind || block.kind(i) != kind {
                return Err(bad("dictionary block mixes kinds or a term disagrees with its kind"));
            }
        }
        if block.nt_bytes(block.len() - 1) != meta.last_text.as_slice() {
            return Err(bad("invalid dictionary block order"));
        }
        if index > 0
            && id_kind(self.last_ids[index - 1]) == kind
            && block.nt_bytes(0) <= self.entries[index - 1].last_text.as_slice()
        {
            return Err(bad("invalid dictionary block order"));
        }
        Ok(())
    }
    /// Unified order only: every term's text must be strictly greater than the previous term's of the same kind and
    /// start with that kind's byte. Together with the per-load checks this makes `find_term` exact.
    #[cfg(test)]
    pub(super) fn check_text_order(&self) -> io::Result<u64> {
        Ok(self.check_text_order_with_ranges()?.0)
    }
    /// Parallel bounded-batch version of `check_text_order` that also reports, for each term kind `1..=4`,
    /// `Some((min_id, max_id))` when every ID of that kind forms one dense contiguous interval with no gaps.
    pub(super) fn check_text_order_with_ranges(&self) -> io::Result<(u64, [Option<(u64, u64)>; 5])> {
        use rayon::prelude::*;
        if !matches!(self.order, Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        struct BlockSummary {
            count: u64,
            first_id: u64,
            last_id: u64,
            kind: u64,
            contiguous: bool,
        }
        const BATCH: usize = 64;
        const READ_BYTES: usize = 256 << 10;
        let mut count = 0u64;
        // Track per-kind contiguous ID interval: None = unseen, Some(Some((lo, hi))) = contiguous, Some(None) = has gap.
        let mut kind_state: [Option<Option<(u64, u64)>>; 5] = [None; 5];
        for (batch, entries) in self.entries.chunks(BATCH).enumerate() {
            // The directory validator guarantees adjacency. Coalesce small
            // blocks and keep parallel reads for batches with large terms.
            let offset = entries[0].offset;
            let len: usize = entries.iter().map(|meta| meta.length).sum();
            let shared = if len <= READ_BYTES {
                let mut bytes = vec![0; len];
                exact(&self.file, &mut bytes, offset)?;
                Some(bytes)
            } else {
                None
            };
            let summaries: Vec<BlockSummary> = entries
                .par_iter()
                .enumerate()
                .map(|(position, meta)| {
                    let index = batch * BATCH + position;
                    let mut local;
                    let data: &[u8] = if let Some(bytes) = &shared {
                        let start = (meta.offset - offset) as usize;
                        &bytes[start..start + meta.length]
                    } else {
                        local = vec![0; meta.length];
                        exact(&self.file, &mut local, meta.offset)?;
                        &local
                    };
                    if Sha256::digest(data).as_slice() != meta.hash {
                        return Err(bad("dictionary block checksum mismatch"));
                    }
                    let block = self.format.decode(data, true)?;
                    let ids = block.ids();
                    if ids.is_empty()
                        || ids.windows(2).any(|w| w[0] >= w[1])
                        || ids.last().map(|id| id.0) != Some(self.last_ids[index])
                        || (index > 0 && ids[0].0 <= self.last_ids[index - 1])
                    {
                        return Err(bad("invalid dictionary block order"));
                    }
                    // This binds the block's last text to the directory
                    // and checks the first against the previous boundary,
                    // including across batches. No text copies need to survive.
                    self.check_unified_block(index, meta, &block)?;
                    let kind = id_kind(ids[0].0);
                    let mut prev_text: Option<&[u8]> = None;
                    let mut prev_id = ids[0].0;
                    let mut contiguous = true;
                    for (i, &id) in ids.iter().enumerate() {
                        let text = block.nt_bytes(i);
                        if text_kind(text) != Some(kind) || block.kind(i) != kind {
                            return Err(bad("dictionary term disagrees with its kind"));
                        }
                        if i > 0 {
                            if id.0 != prev_id + 1 {
                                contiguous = false;
                            }
                            prev_id = id.0;
                        }
                        if let Some(pt) = prev_text
                            && pt >= text
                        {
                            return Err(bad("dictionary terms not strictly sorted inside a kind"));
                        }
                        prev_text = Some(text);
                    }
                    Ok(BlockSummary {
                        count: ids.len() as u64,
                        first_id: ids[0].0,
                        last_id: ids[ids.len() - 1].0,
                        kind,
                        contiguous,
                    })
                })
                .collect::<io::Result<_>>()?;
            for s in summaries {
                if s.kind < 5 {
                    let slot = &mut kind_state[s.kind as usize];
                    *slot = Some(match *slot {
                        None => s.contiguous.then_some((s.first_id, s.last_id)),
                        Some(Some((lo, hi))) if s.contiguous && s.first_id == hi + 1 => {
                            Some((lo, s.last_id))
                        }
                        _ => None,
                    });
                }
                count += s.count;
            }
        }
        let ranges = std::array::from_fn(|k| kind_state[k].flatten());
        Ok((count, ranges))
    }
    pub(super) fn clear_cache(&self) -> io::Result<()> {
        for shard in &self.cache.shards {
            let mut cache = shard
                .write()
                .map_err(|_| io::Error::other("dictionary cache lock poisoned"))?;
            cache.clear();
        }
        Ok(())
    }
    pub(super) fn for_each(
        &self,
        f: &mut dyn FnMut(TermId, &Term) -> io::Result<()>,
    ) -> io::Result<()> {
        for index in 0..self.entries.len() {
            let block = self.block(index)?;
            for (i, &id) in block.ids().iter().enumerate() {
                let term = block.term_ref(i).into_owned();
                f(id, &term)?;
            }
        }
        Ok(())
    }
    /// Unified order only: every entry of `kind`, in ID order. A kind's blocks are one contiguous run, so only those
    /// blocks are read.
    #[cfg(feature = "rdf-12")]
    pub(super) fn for_each_of_kind(&self, kind: u64, f: &mut dyn FnMut(TermId, &Term) -> io::Result<()>) -> io::Result<()> {
        let (lo, hi) = self.kind_range(kind);
        for index in lo..hi {
            let block = self.block(index)?;
            for (i, &id) in block.ids().iter().enumerate() {
                let term = block.term_ref(i).into_owned();
                f(id, &term)?;
            }
        }
        Ok(())
    }
    pub(super) fn find(&self, key: &[u8]) -> io::Result<Option<(TermId, Term)>> {
        let i = self.entries.partition_point(|e| e.last.as_slice() < key);
        if i == self.entries.len() {
            return Ok(None);
        }
        let block = self.block(i)?;
        match self.order {
            Order::Term => {
                let at = partition_point_nt(&block, |t| t < key);
                if at < block.len() && block.nt_bytes(at) == key {
                    Ok(Some((block.ids()[at], block.term_ref(at).into_owned())))
                } else {
                    Ok(None)
                }
            }
            Order::Id | Order::Unified => {
                let ids = block.ids();
                let at = ids.partition_point(|id| id.0.to_be_bytes().as_slice() < key);
                if at < ids.len() && ids[at].0.to_be_bytes().as_slice() == key {
                    Ok(Some((ids[at], block.term_ref(at).into_owned())))
                } else {
                    Ok(None)
                }
            }
        }
    }
    /// Unified order only: look a term up by its N-Triples text. The first byte gives the kind, whose blocks are a
    /// contiguous run; inside it ID order is text order, so the per-block last text locates the one block to read.
    pub(super) fn find_term(&self, text: &[u8]) -> io::Result<Option<(TermId, Term)>> {
        if !matches!(self.order, Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        let Some(kind) = text_kind(text) else { return Ok(None) };
        let (lo, hi) = self.kind_range(kind);
        let i = lo + self.entries[lo..hi].partition_point(|e| e.last_text.as_slice() < text);
        if i == hi {
            return Ok(None);
        }
        let block = self.block_traced(i, 6)?;
        let at = partition_point_nt(&block, |t| t < text);
        if at < block.len() && block.nt_bytes(at) == text {
            Ok(Some((block.ids()[at], block.term_ref(at).into_owned())))
        } else {
            Ok(None)
        }
    }
    /// Unified order only: the smallest ID of `kind` whose term text is `>= text` (`> text` if `strict`), or `None`
    /// when every term of that kind is smaller. Inside a kind, ID order is text order, so this is the same block
    /// search as `find_term`, returning the position instead of requiring an exact match.
    pub(super) fn text_lower_bound(&self, kind: u64, text: &[u8], strict: bool) -> io::Result<Option<TermId>> {
        if !matches!(self.order, Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        let (lo, hi) = self.kind_range(kind);
        let below = |t: &[u8]| if strict { t <= text } else { t < text };
        // The first block of the kind whose last text qualifies holds the answer: every earlier block is below.
        let i = lo + self.entries[lo..hi].partition_point(|e| below(e.last_text.as_slice()));
        if i == hi {
            return Ok(None);
        }
        let block = self.block_traced(i, 6)?;
        let at = partition_point_nt(&block, below);
        block.ids().get(at).copied().map(Some).ok_or_else(|| bad("invalid dictionary block order"))
    }
    /// Group requests by on-disk block. Callback positions are original input indices.
    pub(super) fn with_ids(
        &self,
        ids: &[TermId],
        f: &mut dyn FnMut(usize, triplelight_rdf::TermRef<'_>),
    ) -> io::Result<()> {
        if !matches!(self.order, Order::Id | Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        if ids.is_empty() {
            return Ok(());
        }
        // Fast path when input IDs are already sorted ascending (the common case from sorted result streams / Arrow):
        // skip allocating and sorting a request buffer, galloping across blocks and within each block's entries.
        if ids.windows(2).all(|w| w[0] <= w[1]) {
            let mut block_id = 0usize;
            let mut pos = 0usize;
            while pos < ids.len() {
                let first_id = ids[pos];
                block_id += gallop(&self.last_ids[block_id..], |&last| last < first_id.0);
                if block_id == self.last_ids.len() {
                    return Err(bad("unknown term ID"));
                }
                let block_last = self.last_ids[block_id];
                let block = self.block(block_id)?;
                let block_ids = block.ids();
                let mut at = 0usize;
                while pos < ids.len() && ids[pos].0 <= block_last {
                    let id = ids[pos];
                    at += gallop(&block_ids[at..], |candidate| candidate.0 < id.0);
                    if block_ids.get(at) != Some(&id) {
                        return Err(bad("unknown term ID"));
                    }
                    f(pos, block.term_ref(at));
                    pos += 1;
                }
                block_id += 1;
            }
            return Ok(());
        }
        let mut requests = Vec::with_capacity(ids.len());
        for (position, &id) in ids.iter().enumerate() {
            let block = self.last_ids.partition_point(|&last| last < id.0);
            if block == self.last_ids.len() {
                return Err(bad("unknown term ID"));
            }
            requests.push((block, position, id));
        }
        requests.sort_unstable_by_key(|&(block, _, id)| (block, id.0));
        let mut start = 0;
        while start < requests.len() {
            let block_id = requests[start].0;
            let end = start + requests[start..].partition_point(|r| r.0 == block_id);
            let block = self.block(block_id)?;
            let block_ids = block.ids();
            let mut at = 0usize;
            for &(_, position, id) in &requests[start..end] {
                at += gallop(&block_ids[at..], |candidate| candidate.0 < id.0);
                if block_ids.get(at) != Some(&id) {
                    return Err(bad("unknown term ID"));
                }
                f(position, block.term_ref(at));
            }
            start = end;
        }
        Ok(())
    }
    pub(super) fn with_id(
        &self,
        id: TermId,
        f: &mut dyn FnMut(triplelight_rdf::TermRef<'_>),
    ) -> io::Result<()> {
        if !matches!(self.order, Order::Id | Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        let i = self.last_ids.partition_point(|&last| last < id.0);
        if i == self.last_ids.len() {
            return Err(bad("unknown term ID"));
        }
        let block = self.block(i)?;
        let block_ids = block.ids();
        let at = block_ids.partition_point(|v| v.0 < id.0);
        if block_ids.get(at) != Some(&id) {
            return Err(bad("unknown term ID"));
        }
        f(block.term_ref(at));
        Ok(())
    }
}
/// Write a new ordered index. Does not fsync or publish a manifest; caller owns durability.
pub(super) fn write_index(
    path: &Path,
    order: Order,
    rows: impl Iterator<Item = io::Result<(TermId, Term)>>,
) -> io::Result<()> {
    write_index_checked(path, order, rows, true)
}
/// Directory entry of one written block.
struct BlockEntry {
    /// Order key of the block's last term (its ID for the ID orders, its text for the term order).
    key: Vec<u8>,
    /// Text of the block's last term; recorded for the unified order only.
    last_text: Vec<u8>,
    offset: u64,
    len: usize,
    hash: [u8; 32],
}
/// Accumulates blocks of rows, encodes and hashes them in bounded parallel batches, and appends them in order.
struct BlockWriter<W: Write> {
    out: W,
    order: Order,
    block: Vec<(TermId, Term)>,
    block_bytes: usize,
    pending: Vec<Vec<(TermId, Term)>>,
    pending_bytes: usize,
    pack_iri: bool,
    entries: Vec<BlockEntry>,
    offset: u64,
}
const ENCODE_BATCH_BLOCKS: usize = 32;
impl<W: Write> BlockWriter<W> {
    fn new(out: W, order: Order) -> Self {
        Self {
            out,
            order,
            block: Vec::new(),
            block_bytes: 0,
            pending: Vec::new(),
            pending_bytes: 0,
            pack_iri: std::env::var("TL_TERM_PACK").as_deref() == Ok("iri"),
            entries: Vec::new(),
            offset: 8,
        }
    }
    fn push(&mut self, id: TermId, term: Term, text_len: usize) -> io::Result<()> {
        if text_len > MAX_TERM {
            return Err(bad("term too large"));
        }
        let estimate = text_len + 16;
        let new_kind = matches!(self.order, Order::Unified)
            && self.block.first().is_some_and(|(first, _)| id_kind(first.0) != id_kind(id.0));
        if new_kind || self.block.len() == 256 || self.block_bytes + estimate > LIMIT {
            self.flush()?;
        }
        // Preserve on-disk block boundaries. Encoding 32 blocks of large
        // literals at once can retain 512 MiB before codec scratch. Keep
        // the active and queued blocks within one block's byte estimate.
        self.block_bytes += estimate;
        if self.pending_bytes + self.block_bytes > LIMIT {
            self.drain_pending()?;
        }
        self.block.push((id, term));
        Ok(())
    }
    fn flush(&mut self) -> io::Result<()> {
        if self.block.is_empty() {
            return Ok(());
        }
        self.pending.push(std::mem::take(&mut self.block));
        self.pending_bytes += std::mem::take(&mut self.block_bytes);
        if self.pending.len() >= ENCODE_BATCH_BLOCKS || self.pending_bytes >= MAX_TERM {
            self.drain_pending()?;
        }
        Ok(())
    }
    fn drain_pending(&mut self) -> io::Result<()> {
        use rayon::prelude::*;
        if self.pending.is_empty() {
            return Ok(());
        }
        let order = self.order;
        let format = order.write_format();
        let pack_iri = self.pack_iri;
        let encoded: Vec<(Vec<u8>, Vec<u8>, Vec<u8>, [u8; 32])> = self
            .pending
            .par_iter()
            .map(|block| {
                let bytes = format.encode(block, pack_iri)?;
                let (id, t) = block.last().unwrap();
                let key = order.key(*id, t);
                let last_text = if matches!(order, Order::Unified) {
                    t.to_string().into_bytes()
                } else {
                    Vec::new()
                };
                let hash: [u8; 32] = Sha256::digest(&bytes).into();
                Ok((bytes, key, last_text, hash))
            })
            .collect::<io::Result<_>>()?;
        for (bytes, key, last_text, hash) in encoded {
            self.out.write_all(&bytes)?;
            self.entries.push(BlockEntry {
                key,
                last_text,
                offset: self.offset,
                len: bytes.len(),
                hash,
            });
            self.offset = self
                .offset
                .checked_add(bytes.len() as u64)
                .ok_or_else(|| bad("dictionary size overflow"))?;
        }
        self.pending.clear();
        self.pending_bytes = 0;
        Ok(())
    }
    fn finish(mut self, header: &[u8]) -> io::Result<W> {
        self.flush()?;
        self.drain_pending()?;
        let Self { mut out, order, entries, .. } = self;
        // Hash each field as it is written. Unified directories carry the last
        // text of every block, which can itself be a maximum-size literal.
        let count = u32::try_from(entries.len()).map_err(|_| bad("too many dictionary blocks"))?;
        let mut hash = Sha256::new();
        hash.update(header);
        let mut dir_len = 0u64;
        let mut append = |bytes: &[u8]| -> io::Result<()> {
            dir_len = dir_len.checked_add(bytes.len() as u64).ok_or_else(|| bad("dictionary size overflow"))?;
            out.write_all(bytes)?;
            hash.update(bytes);
            Ok(())
        };
        append(&count.to_le_bytes())?;
        for e in entries {
            append(&e.offset.to_le_bytes())?;
            append(&(e.len as u32).to_le_bytes())?;
            append(&(e.key.len() as u32).to_le_bytes())?;
            append(&e.key)?;
            if matches!(order, Order::Unified) {
                append(&(e.last_text.len() as u32).to_le_bytes())?;
                append(&e.last_text)?;
            }
            append(&e.hash)?;
        }
        out.write_all(&dir_len.to_le_bytes())?;
        out.write_all(&hash.finalize())?;
        Ok(out)
    }
}
/// `check_text` is false only in tests that need a unified file whose text order is broken.
fn write_index_checked(
    path: &Path,
    order: Order,
    mut rows: impl Iterator<Item = io::Result<(TermId, Term)>>,
    check_text: bool,
) -> io::Result<()> {
    write_canonical_rows(path, order, check_text, |text| {
        let Some(row) = rows.next() else { return Ok(None) };
        let (id, term) = row?;
        write!(text, "{term}").map_err(|_| bad("invalid dictionary term"))?;
        Ok(Some((id, term)))
    })
}

/// Both sources supply the exact canonical bytes in `text`. Staged terms
/// have just passed canonical validation, so reuse the bytes read from disk.
fn write_canonical_rows(
    path: &Path,
    order: Order,
    check_text: bool,
    mut next: impl FnMut(&mut Vec<u8>) -> io::Result<Option<(TermId, Term)>>,
) -> io::Result<()> {
    let mut out = std::io::BufWriter::with_capacity(
        256 * 1024,
        OpenOptions::new().write(true).create_new(true).open(path)?,
    );
    let header = order.write_magic();
    out.write_all(header)?;
    let mut writer = BlockWriter::new(out, order);
    // Compare numeric IDs directly. For text order, swap two reusable buffers instead of
    // allocating and formatting a fresh key for every row. Zero denotes no previous row.
    let mut previous_id = TermId(0);
    let mut previous_text = Vec::new();
    let mut text = Vec::new();
    loop {
        text.clear();
        let Some((id, t)) = next(&mut text)? else { break };
        let sorted = match order {
            Order::Term => previous_id.0 == 0 || previous_text < text,
            Order::Id | Order::Unified => previous_id < id,
        };
        if id.0 == 0 || !sorted {
            return Err(bad("dictionary keys not unique and sorted"));
        }
        if matches!(order, Order::Unified) {
            // A block holds one kind, and inside a kind the text is strictly increasing.
            if text_kind(&text) != Some(id_kind(id.0)) {
                return Err(bad("dictionary term disagrees with its kind"));
            }
            if check_text && id_kind(previous_id.0) == id_kind(id.0) && previous_text >= text {
                return Err(bad("dictionary keys not unique and sorted"));
            }
        }
        writer.push(id, t, text.len())?;
        previous_id = id;
        std::mem::swap(&mut previous_text, &mut text);
    }
    drop((previous_text, text));
    let mut out = writer.finish(header)?;
    out.flush()?;
    out.get_ref().sync_all()
}

/// Test-only: writes a unified dictionary without checking the text order inside a kind.
#[cfg(test)]
pub(super) fn write_unified_without_text_check(path: &Path, rows: impl Iterator<Item = io::Result<(TermId, Term)>>) -> io::Result<()> {
    write_index_checked(path, Order::Unified, rows, false)
}
/// Sorted-run reader that decodes `(id, term)` rows from an external sorter's output.
struct Rows {
    input: std::io::BufReader<File>,
    order: Order,
    done: bool,
}
impl Iterator for Rows {
    type Item = io::Result<(TermId, Term)>;
    fn next(&mut self) -> Option<Self::Item> {
        if self.done {
            return None;
        }
        let value = match super::external_sort::read_record(&mut self.input, TERM_RECORD_MAX) {
            Ok(Some(v)) => v,
            Ok(None) => {
                self.done = true;
                return None;
            }
            Err(e) => {
                self.done = true;
                return Some(Err(e));
            }
        };
        let parsed = (|| {
            let (id, text) = match self.order {
                Order::Id | Order::Unified => {
                    if value.len() < 8 {
                        return Err(bad("short ID sort record"));
                    }
                    (
                        u64::from_be_bytes(value[..8].try_into().unwrap()),
                        &value[8..],
                    )
                }
                Order::Term => {
                    if value.len() < 9 || value[value.len() - 9] != 0 {
                        return Err(bad("short term sort record"));
                    }
                    (
                        u64::from_be_bytes(value[value.len() - 8..].try_into().unwrap()),
                        &value[..value.len() - 9],
                    )
                }
            };
            let term = std::str::from_utf8(text)
                .map_err(|_| bad("invalid term UTF-8"))?
                .parse()
                .map_err(|_| bad("invalid RDF term"))?;
            Ok((TermId(id), term))
        })();
        if parsed.is_err() {
            self.done = true;
        }
        Some(parsed)
    }
}


/// Both writers stage their records in RDFDIC01. The header count is untrusted.
fn read_legacy_header(path: &Path) -> io::Result<(std::io::BufReader<File>, u64)> {
    use std::io::Read;
    let mut input = std::io::BufReader::with_capacity(256 * 1024, File::open(path)?);
    let mut header = [0u8; 8];
    input.read_exact(&mut header)?;
    if &header != b"RDFDIC01" {
        return Err(bad("invalid legacy dictionary"));
    }
    input.read_exact(&mut header)?;
    Ok((input, u64::from_le_bytes(header)))
}
/// One decoded legacy record. Reuse both buffers across reads, retaining the canonical
/// bytes in `text` for the two-file builder.
fn read_legacy_record(
    input: &mut std::io::BufReader<File>,
    text: &mut Vec<u8>,
    canonical: &mut String,
) -> io::Result<(u64, Term)> {
    use std::io::Read;
    let mut header = [0u8; 8];
    input.read_exact(&mut header)?;
    let id = u64::from_le_bytes(header);
    if id == 0 {
        return Err(bad("zero dictionary ID"));
    }
    input.read_exact(&mut header)?;
    let len = usize::try_from(u64::from_le_bytes(header)).map_err(|_| bad("dictionary term length"))?;
    if len > MAX_TERM {
        return Err(bad("dictionary term too long"));
    }
    text.resize(len, 0);
    input.read_exact(text)?;
    Ok((id, parse_canonical(text, canonical)?))
}

fn parse_canonical(text: &[u8], canonical: &mut String) -> io::Result<Term> {
    use std::fmt::Write as _;
    if text.contains(&0) {
        return Err(bad("invalid dictionary text"));
    }
    let raw = std::str::from_utf8(text).map_err(|_| bad("invalid dictionary UTF-8"))?;
    if let Some(iri) = term_block_codec::canonical_iri(raw) {
        return Ok(iri.into_owned().into());
    }
    let term: Term = raw.parse().map_err(|_| bad("invalid dictionary term"))?;
    canonical.clear();
    write!(canonical, "{term}").map_err(|_| bad("invalid dictionary term"))?;
    if canonical.as_bytes() != text {
        return Err(bad("noncanonical dictionary term"));
    }
    Ok(term)
}

/// A checked, ID-ordered producer may bypass the uncompressed RDFDIC01
/// staging file. It still uses identical term validation, block boundaries,
/// canonical sort checks and directory identity verification.
pub(super) fn write_coded_terms(
    dir: &Path,
    mut next: impl FnMut(&mut Vec<u8>) -> io::Result<Option<TermId>>,
) -> io::Result<([u8; 32], bool)> {
    let mut canonical = String::new();
    write_unified_terms(dir, |text| {
        let Some(id) = next(text)? else { return Ok(None) };
        if text.len() > MAX_TERM { return Err(bad("dictionary term too long")); }
        Ok(Some((id, parse_canonical(text, &mut canonical)?)))
    })
}

fn write_unified_terms(
    dir: &Path,
    mut next: impl FnMut(&mut Vec<u8>) -> io::Result<Option<(TermId, Term)>>,
) -> io::Result<([u8; 32], bool)> {
    let path = dir.join(UNIFIED_FILE);
    #[cfg_attr(not(feature = "rdf-12"), allow(unused_mut))]
    let mut rdf12 = false;
    write_canonical_rows(&path, Order::Unified, true, |text| {
        let row = next(text)?;
        #[cfg(feature = "rdf-12")]
        if let Some((_, term)) = &row {
            rdf12 |= matches!(term, Term::Triple(_)) || matches!(term, Term::Literal(l) if l.direction().is_some());
        }
        Ok(row)
    })?;
    Ok((checked_identity(&path, Order::Unified)?, rdf12))
}
/// Validate the external writer's staging file against its independently counted
/// distinct terms. Each record has an ID, a length and nonempty text.
fn check_staging_count(count: u64, expected: u64, bytes: u64) -> io::Result<()> {
    if count != expected || count > 1 << 60 || bytes < 16 || count > (bytes - 16) / 17 {
        return Err(bad("invalid staged dictionary count"));
    }
    Ok(())
}

/// In canonical text order each term kind occupies one contiguous range.
/// Remember its exact extent while writing the scratch records. This avoids
/// rereading the whole file just to discover where the four kinds start.
pub(super) struct StagedRuns {
    bytes: u64,
    runs: Vec<KindRun>,
}

struct KindRun {
    // Assignment gives consecutive ordinals within each kind. Check the
    // exact ID on replay, including the last ordinal where a gap can still
    // satisfy strict ordering while breaking references in the triple file.
    next_id: u64,
    start: u64,
    bytes: u64,
    records: u64,
}

impl StagedRuns {
    pub(super) fn new() -> Self {
        Self { bytes: 16, runs: Vec::new() }
    }

    pub(super) fn write(&mut self, out: &mut impl Write, id: TermId, text: &[u8]) -> io::Result<()> {
        let kind = id_kind(id.0);
        let size = 16 + text.len() as u64;
        let next = self.bytes.checked_add(size).ok_or_else(|| bad("dictionary offset overflow"))?;
        match self.runs.last_mut() {
            Some(run) if id_kind(run.next_id) == kind => {
                run.bytes += size;
                run.records += 1;
            }
            _ => {
                if self.runs.len() == 4 {
                    return Err(bad("too many staged term ranges"));
                }
                self.runs.push(KindRun { next_id: id.0, start: self.bytes, bytes: size, records: 1 });
            }
        }
        self.bytes = next;
        out.write_all(&id.0.to_le_bytes())?;
        out.write_all(&(text.len() as u64).to_le_bytes())?;
        out.write_all(text)
    }

    pub(super) fn publish(mut self, legacy: &Path, dir: &Path) -> io::Result<([u8; 32], bool)> {
        let (input, count) = read_legacy_header(legacy)?;
        let bytes = input.get_ref().metadata()?.len();
        check_staging_count(count, self.runs.iter().map(|r| r.records).sum(), bytes)?;
        if bytes < self.bytes {
            return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "truncated dictionary term"));
        }
        if bytes != self.bytes { return Err(bad("dictionary trailing bytes")) }
        self.runs.sort_unstable_by_key(|run| run.next_id);
        if self.runs.windows(2).any(|pair| id_kind(pair[0].next_id) == id_kind(pair[1].next_id)) {
            return Err(bad("dictionary kinds are not contiguous"));
        }
        let mut rows = StagedTerms {
            input, runs: self.runs.into_iter(), active: None, canonical: String::new(),
        };
        let identity = write_unified_terms(dir, |text| rows.read(text))?;
        std::fs::remove_file(legacy)?;
        Ok(identity)
    }
}

/// Read the recorded byte ranges in ID order. A damaged length must never
/// silently move a record between runs, even when the file size is unchanged.
struct StagedTerms {
    input: std::io::BufReader<File>,
    runs: std::vec::IntoIter<KindRun>,
    active: Option<KindRun>,
    canonical: String,
}

impl StagedTerms {
    fn read(&mut self, text: &mut Vec<u8>) -> io::Result<Option<(TermId, Term)>> {
        use std::io::{Seek, SeekFrom};
        let mut run = match self.active.take() {
            Some(run) => run,
            None => {
                let Some(run) = self.runs.next() else { return Ok(None) };
                self.input.seek(SeekFrom::Start(run.start))?;
                run
            }
        };
        let (id, term) = read_legacy_record(&mut self.input, text, &mut self.canonical)?;
        let consumed = 16 + text.len() as u64;
        if run.next_id != id || consumed > run.bytes {
            return Err(bad("record outside its staged kind range"));
        }
        run.records -= 1;
        run.bytes -= consumed;
        if run.records == 0 {
            if run.bytes != 0 { return Err(bad("staged dictionary range length mismatch")) }
        } else {
            let Some(next) = id.checked_add(1).filter(|n| id_kind(*n) == id_kind(id)) else {
                return Err(bad("staged dictionary ordinal overflow"));
            };
            run.next_id = next;
            self.active = Some(run);
        }
        Ok(Some((TermId(id), term)))
    }
}

/// Convert a freshly written legacy dictionary into two immutable indexes.
/// Caller owns manifest publication and scratch directory durability.
pub(super) fn convert_legacy(dir: &Path) -> io::Result<([u8; 32], [u8; 32])> {
    use super::external_sort::ExternalSort;
    use std::io::Read;
    let (mut input, count) = read_legacy_header(&dir.join("dictionary"))?;
    if count > 100_000_000 {
        return Err(bad("dictionary count too large"));
    }
    let mut by_term = ExternalSort::new(dir, 128 * 1024 * 1024, TERM_RECORD_MAX)?;
    let mut by_id = ExternalSort::new(dir, 128 * 1024 * 1024, ID_RECORD_MAX)?;
    let mut canonical = String::new();
    let mut text = Vec::new();
    for _ in 0..count {
        let (id, _) = read_legacy_record(&mut input, &mut text, &mut canonical)?;
        let mut term_key = Vec::with_capacity(text.len() + 9);
        term_key.extend_from_slice(&text);
        term_key.push(0);
        term_key.extend_from_slice(&id.to_be_bytes());
        by_term.push(term_key)?;
        let mut id_key = Vec::with_capacity(text.len() + 8);
        id_key.extend_from_slice(&id.to_be_bytes());
        id_key.extend_from_slice(&text);
        by_id.push(id_key)?;
    }
    let mut extra = [0u8; 1];
    if input.read(&mut extra)? != 0 {
        return Err(bad("dictionary trailing bytes"));
    }
    drop(input);
    let term_run = by_term.finish()?;
    let id_run = by_id.finish()?;
    let term_path = dir.join("dictionary.term");
    let id_path = dir.join("dictionary.id");
    write_index(
        &term_path,
        Order::Term,
        Rows {
            input: std::io::BufReader::new(File::open(&term_run)?),
            order: Order::Term,
            done: false,
        },
    )?;
    std::fs::remove_file(&term_run)?;
    write_index(
        &id_path,
        Order::Id,
        Rows {
            input: std::io::BufReader::new(File::open(&id_run)?),
            order: Order::Id,
            done: false,
        },
    )?;
    std::fs::remove_file(&id_run)?;
    let identities = (
        checked_identity(&term_path, Order::Term)?,
        checked_identity(&id_path, Order::Id)?,
    );
    drop(by_term);
    drop(by_id);
    std::fs::remove_file(dir.join("dictionary"))?;
    Ok(identities)
}

#[cfg(test)]
mod tests;

#[cfg(test)]
mod admission_cache_tests {
    use super::*;
    fn rows() -> Arc<DecodedBlock> { Arc::new(DecodedBlock::empty()) }

    #[test]
    fn budget_is_never_exceeded_and_full_shards_admit_about_one_in_four() {
        let mut c = Cache::new(3);
        let r = rows();
        for i in 0..10 { c.insert((7, i), &r, 10, 100).unwrap(); }
        assert_eq!((c.used, c.keys.len()), (100, 10), "a shard with room admits every miss");
        let mut admitted = 0;
        for i in 10..4010 {
            let before = c.entries.contains_key(&(7, i));
            assert!(!before);
            c.insert((7, i), &r, 10, 100).unwrap();
            admitted += u32::from(c.entries.contains_key(&(7, i)));
            assert!(c.used <= 100 && c.keys.len() == c.entries.len());
            for (pos, key) in c.keys.iter().enumerate() { assert_eq!(c.entries[key].pos, pos) }
        }
        assert!((850..=1150).contains(&admitted), "admitted {admitted} of 4000, expected about 1000");
        assert_eq!(c.insert((7, 99_999), &r, 101, 100).unwrap(), 0, "a block larger than the shard is never cached");
    }

    #[test]
    fn a_second_miss_on_a_rejected_block_is_admitted_and_one_shot_passes_stay_at_one_in_four() {
        let mut c = Cache::new(5);
        let r = rows();
        for i in 0..10 { c.insert((7, i), &r, 10, 100).unwrap(); }
        // A repeated set of 40 blocks into a full shard: every block is resident after its second miss at the latest.
        for _ in 0..2 { for i in 100..140 { c.insert((7, i), &r, 10, 100).unwrap(); } }
        let resident = (100..140).filter(|i| c.entries.contains_key(&(7, *i))).count();
        assert!(resident >= 10 - 1, "the shard holds 10 blocks and they are now the repeated ones: {resident}");
        // Single misses on fresh keys are still admitted about one time in four.
        let mut admitted = 0;
        for i in 1000..5000 { c.insert((7, i), &r, 10, 100).unwrap(); admitted += u32::from(c.entries.contains_key(&(7, i))); }
        assert!((850..=1150).contains(&admitted), "admitted {admitted} of 4000");
        assert!(c.ghost.len() <= GHOST_MIN.max(c.keys.len() * GHOST_PER_RESIDENT));
        assert!(c.ghost_order.len() <= 4 * GHOST_MIN, "ghost queue stays bounded: {}", c.ghost_order.len());
        c.clear();
        assert!(c.ghost.is_empty() && c.ghost_order.is_empty());
    }

    #[test]
    fn a_referenced_block_survives_an_eviction_sample_sweep() {
        let mut c = Cache::new(0);
        let r = rows();
        for i in 0..8 { c.insert((7, i), &r, 10, 80).unwrap(); }
        assert!(c.get((7, 0)).is_some());
        // Every resident except block 0 is unreferenced, so one eviction never picks block 0 unless all eight
        // samples land on it, in which case its bit is cleared and it is the fallback victim.
        let mut survived = 0;
        for trial in 0..200 {
            let mut d = Cache::new(trial);
            for i in 0..8 { d.insert((7, i), &r, 10, 80).unwrap(); }
            d.get((7, 0));
            d.used -= d.evict_one().unwrap();
            survived += u32::from(d.entries.contains_key(&(7, 0)));
        }
        assert!(survived >= 199, "referenced block evicted in {} of 200 sweeps", 200 - survived);
    }

    #[test]
    fn clear_resets_contents_and_the_generator() {
        let mut c = Cache::new(5);
        let r = rows();
        for i in 0..50 { c.insert((6, i), &r, 10, 100).unwrap(); }
        let first: Vec<_> = (0..20).map(|_| c.next()).collect();
        c.clear();
        assert!(c.entries.is_empty() && c.keys.is_empty() && c.used == 0);
        let again: Vec<_> = (0..20).map(|_| c.next()).collect();
        assert_ne!(first, again, "the generator advanced before the first sample");
        c.clear();
        let mut fresh = Cache::new(5);
        assert_eq!((0..20).map(|_| c.next()).collect::<Vec<_>>(), (0..20).map(|_| fresh.next()).collect::<Vec<_>>());
    }
}

/// B2 hit-path microbenchmark (ignored; run with
/// `cargo test --release -p triplelight-storage b2_hit_path -- --ignored --nocapture`). Same process, same keys, same
/// resident set, interleaved old/new rounds: the pre-B2 FIFO shard (copied verbatim from main dda13fb5) against the
/// reference-bit shard, timing only `get` on blocks that are all resident (the all-hit case).
#[cfg(test)]
mod b2_hit_bench {
    use super::*;
    use std::collections::VecDeque;
    struct OldCache {
        entries: HashMap<(usize, usize), (Arc<DecodedBlock>, usize)>,
        order: VecDeque<(usize, usize)>,
        used: usize,
    }
    impl OldCache {
        fn get(&self, key: (usize, usize)) -> Option<Arc<DecodedBlock>> {
            self.entries.get(&key).map(|(v, _)| Arc::clone(v))
        }
    }
    #[test]
    #[ignore]
    fn b2_hit_path() {
        const BLOCKS: usize = 3_400; // ~54,231 Q9 blocks / 16 shards
        const LOOKUPS: usize = 2_000_000;
        let rows = Arc::new(DecodedBlock::empty());
        let mut old = OldCache { entries: HashMap::new(), order: VecDeque::new(), used: 0 };
        let mut new = Cache::new(7);
        for i in 0..BLOCKS {
            old.entries.insert((7, i), (Arc::clone(&rows), 10));
            old.order.push_back((7, i));
            old.used += 10;
            new.insert((7, i), &rows, 10, usize::MAX).unwrap();
        }
        // Fixed pseudo-random key sequence shared by both.
        let mut x = 0x2545_f491_4f6c_dd1du64;
        let keys: Vec<(usize, usize)> = (0..LOOKUPS).map(|_| { x ^= x << 13; x ^= x >> 7; x ^= x << 17; (7, (x % BLOCKS as u64) as usize) }).collect();
        let mut times = (Vec::new(), Vec::new());
        let mut sink = 0usize;
        for round in 0..20 {
            for which in if round % 2 == 0 { [0, 1] } else { [1, 0] } {
                let t = std::time::Instant::now();
                for &k in &keys {
                    let v = if which == 0 { old.get(k) } else { new.get(k) };
                    sink = sink.wrapping_add(v.map_or(0, |r| Arc::strong_count(&r)));
                }
                let ns = t.elapsed().as_nanos() as f64 / LOOKUPS as f64;
                if which == 0 { times.0.push(ns) } else { times.1.push(ns) }
            }
        }
        let med = |v: &mut Vec<f64>| { v.sort_by(|a, b| a.partial_cmp(b).unwrap()); v[v.len() / 2] };
        let (o, n) = (med(&mut times.0), med(&mut times.1));
        println!("b2 hit path: old FIFO get {o:.2} ns/lookup, new ref-bit get {n:.2} ns/lookup, delta {:+.2} ns ({:+.1}%), sink {sink}", n - o, 100.0 * (n - o) / o);
    }

    /// Gate D item 3 (review 33733518): the miss path into a full shard. Old: FIFO pop_front + remove + insert (the
    /// pre-B2 code path). New: `Cache::insert` with admission coin and 8-sample reference-bit sweep. Every lookup is a
    /// miss on a key not resident; both shards are full at the same capacity. Reports ns per miss (cache bookkeeping
    /// only; the decode a miss also pays is excluded and measured separately in a38).
    #[test]
    #[ignore]
    fn b2_miss_path() {
        const CAP: usize = 3_400;
        const MISSES: usize = 1_000_000;
        let rows = Arc::new(DecodedBlock::empty());
        let budget = CAP * 10;
        let mut old = OldCache { entries: HashMap::new(), order: VecDeque::new(), used: 0 };
        let mut new = Cache::new(7);
        for i in 0..CAP {
            old.entries.insert((7, i), (Arc::clone(&rows), 10)); old.order.push_back((7, i)); old.used += 10;
            new.insert((7, i), &rows, 10, budget).unwrap();
        }
        // Half the residents referenced, so the sweep does real bit clearing.
        for i in (0..CAP).step_by(2) { new.get((7, i)); }
        let mut times = (Vec::new(), Vec::new());
        let mut next_key = CAP;
        let mut admitted_r0 = 0u64;
        for round in 0..10 {
            for which in if round % 2 == 0 { [0, 1] } else { [1, 0] } {
                let t = std::time::Instant::now();
                for _ in 0..MISSES {
                    let key = (7, next_key); next_key += 1;
                    if which == 0 {
                        // Verbatim pre-B2 insertion: evict FIFO until it fits, then insert.
                        while old.used + 10 > budget {
                            let k = old.order.pop_front().unwrap();
                            if let Some((_, n)) = old.entries.remove(&k) { old.used -= n; }
                        }
                        old.used += 10; old.entries.insert(key, (Arc::clone(&rows), 10)); old.order.push_back(key);
                    } else {
                        new.insert(key, &rows, 10, budget).unwrap();
                        if which == 1 && round == 0 && new.contains(key) { admitted_r0 += 1; }
                    }
                }
                let ns = t.elapsed().as_nanos() as f64 / MISSES as f64;
                if which == 0 { times.0.push(ns) } else { times.1.push(ns) }
            }
        }
        let med = |v: &mut Vec<f64>| { v.sort_by(|a, b| a.partial_cmp(b).unwrap()); v[v.len() / 2] };
        let (o, n) = (med(&mut times.0), med(&mut times.1));
        // Equal block sizes: each admission into a full shard evicts exactly one block; old samples nothing, new
        // samples EVICTION_SAMPLE residents per eviction. Old admits every miss; new about 1 in ADMIT_ONE_IN.
        let new_admit_frac = admitted_r0 as f64 / MISSES as f64;
        let per_admission_new = if new_admit_frac > 0.0 { n / new_admit_frac } else { f64::NAN };
        println!("b2 miss path (full shard, {MISSES} misses/round, 10 interleaved rounds): old FIFO {o:.1} ns/miss = {o:.1} ns/admission (admits 1.000, sweep steps 0); new {n:.1} ns/miss, admits {new_admit_frac:.3} -> {per_admission_new:.1} ns/admission, sweep steps {} per admission; added cost per miss {:+.1} ns = {:.4}% of ~180,000 ns decode per miss (a38 scope: conversion-window decode_ms / slot-7 misses, Q9 and Q14 at 1x); frozen ceiling 9,000 ns/miss", EVICTION_SAMPLE, n - o, 100.0 * (n - o).max(0.0) / 180_000.0);
    }
}

#[cfg(test)]
mod format_tests {
    use super::*;
    use triplelight_rdf::{Literal, NamedNode};
    /// Every unified format still in use reads back the same entries, and `RDFDID04` compresses literal blocks only.
    #[test]
    fn all_unified_formats_read_back_the_same_entries() {
        let mut rows: Vec<(TermId, Term)> = (0..700u64).map(|i| (TermId((1 << 60) | (i + 1)), NamedNode::new(format!("http://example.org/r/{i:05}")).unwrap().into())).collect();
        let words = ["red", "green", "blue", "cyan", "magenta", "yellow"];
        let mut lits: Vec<String> = (0..700u64).map(|i| (0..30).map(|k| words[((i + k * 5) % 6) as usize]).collect::<Vec<_>>().join(" ") + &format!(" {i:05}")).collect();
        lits.sort();
        rows.extend(lits.into_iter().enumerate().map(|(i, t)| (TermId((3 << 60) | (i as u64 + 1)), Literal::new_simple_literal(t).into())));
        let dir = std::env::temp_dir().join(format!("rdf-dict-formats-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        let mut sizes = Vec::new();
        for (format, magic) in [(BlockFormat::Fixed, b"RDFDID02"), (BlockFormat::Lean, b"RDFDID03"), (BlockFormat::Tagged, b"RDFDID04")] {
            let path = dir.join(format!("{format:?}"));
            FORMAT_OVERRIDE.with(|c| c.set(Some(format)));
            write_index(&path, Order::Unified, rows.iter().cloned().map(Ok)).unwrap();
            FORMAT_OVERRIDE.with(|c| c.set(None));
            assert_eq!(&std::fs::read(&path).unwrap()[..8], magic);
            let index = LazyIndex::open(&path, Order::Unified).unwrap();
            assert_eq!(index.format, format);
            let mut got = Vec::new();
            index.for_each(&mut |id, t| { got.push((id, t.clone())); Ok(()) }).unwrap();
            assert_eq!(got, rows, "{format:?}");
            assert_eq!(index.check_text_order().unwrap(), rows.len() as u64);
            sizes.push(std::fs::metadata(&path).unwrap().len());
        }
        assert!(sizes[1] < sizes[0] && sizes[2] < sizes[1], "each format is smaller than the last: {sizes:?}");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn with_ids_unsorted_handles_duplicates_out_of_order_and_missing() {
        // Odd IDs across 3 blocks (> 512 entries) so even IDs test in-block and inter-block gaps.
        let rows: Vec<(TermId, Term)> = (0..600u64)
            .map(|i| (TermId((1 << 60) | (i * 2 + 1)), NamedNode::new(format!("http://example.org/u/{i:05}")).unwrap().into()))
            .collect();
        let expected: std::collections::HashMap<TermId, Term> = rows.iter().cloned().collect();
        let dir = std::env::temp_dir().join(format!("rdf-dict-unsorted-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("dict");
        write_index(&path, Order::Unified, rows.iter().cloned().map(Ok)).unwrap();
        let index = LazyIndex::open(&path, Order::Unified).unwrap();
        assert!(index.entries.len() >= 3, "expected multiple blocks");

        let pick = |i: u64| TermId((1 << 60) | (i * 2 + 1));
        let query = vec![
            pick(599), pick(0), pick(300), pick(599), pick(12), pick(255), pick(256),
            pick(0), pick(511), pick(512), pick(256), pick(12), pick(400), pick(1),
        ];
        let mut seen = vec![None; query.len()];
        index.with_ids(&query, &mut |pos, t| {
            assert!(seen[pos].is_none(), "duplicate callback for position {pos}");
            seen[pos] = Some(t.into_owned());
        }).unwrap();
        for (pos, id) in query.iter().enumerate() {
            assert_eq!(seen[pos].as_ref(), expected.get(id), "mismatch at pos {pos}");
        }

        // Missing IDs: in-block gap, between-block gap, below min, above max.
        for missing in [
            TermId((1 << 60) | 2),
            TermId((1 << 60) | 512),
            TermId(1 << 60),
            TermId((1 << 60) | 9999),
        ] {
            let mut bad_query = vec![pick(300), pick(0), missing];
            assert!(index.with_ids(&bad_query, &mut |_, _| {}).is_err(), "expected error for {missing:?}");
            bad_query.reverse();
            assert!(index.with_ids(&bad_query, &mut |_, _| {}).is_err(), "expected error for reversed {missing:?}");
        }

        std::fs::remove_dir_all(&dir).unwrap();
    }
}
