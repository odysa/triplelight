//! Immutable on-disk dictionary indexes: the unified dictionary of current bases and the two-file layout of RDFSNAP3 (see docs/lazy-dictionary-design.md).
use super::base_format::MAX_TERM;
use super::term_block_codec;
use crate::model::{id_tag, TermId};
use triplelight_rdf::Term;
use sha2::{Digest, Sha256};
use std::{
    borrow::Cow,
    collections::HashMap,
    fs::{File, OpenOptions},
    io::{self, ErrorKind, Write},
    os::unix::fs::FileExt,
    path::Path,
    sync::{Arc, Mutex},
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
    fn decode(self, bytes: &[u8], canonical: bool) -> io::Result<Vec<(TermId, Term)>> {
        match self {
            Self::Fixed => term_block_codec::decode(bytes, false, canonical),
            Self::Lean => term_block_codec::decode(bytes, true, canonical),
            Self::Tagged => term_block_codec::decode_tagged(bytes, canonical),
        }
    }
    /// A verified block's front-coded entries (`term_block_codec::walk` input): the block itself, or for `RDFDID04`
    /// the lean block behind its codec tag. Returns them with their framing (`lean`).
    fn entries<'b>(self, bytes: &'b [u8]) -> io::Result<(std::borrow::Cow<'b, [u8]>, bool)> {
        match self {
            Self::Fixed => Ok((std::borrow::Cow::Borrowed(bytes), false)),
            Self::Lean => Ok((std::borrow::Cow::Borrowed(bytes), true)),
            Self::Tagged => Ok((term_block_codec::untag(bytes)?, true)),
        }
    }
    /// `encode` for a block of canonical texts, in ID order. Byte-identical to encoding the parsed terms.
    fn encode_texts(self, block: &[(u64, Vec<u8>)]) -> io::Result<Vec<u8>> {
        match self {
            Self::Fixed => term_block_codec::encode_texts(block, false),
            Self::Lean => term_block_codec::encode_texts(block, true),
            Self::Tagged => term_block_codec::encode_tagged_texts(block, block.first().is_some_and(|(id, _)| id_kind(*id) == 3)),
        }
    }
    /// Literal blocks are compressed: their text is most of a dictionary and front coding barely shrinks it.
    fn encode(self, block: &[(TermId, Term)]) -> io::Result<Vec<u8>> {
        match self {
            Self::Fixed => term_block_codec::encode(block, false),
            Self::Lean => term_block_codec::encode(block, true),
            Self::Tagged => term_block_codec::encode_tagged(block, block.first().is_some_and(|(id, _)| id_kind(id.0) == 3)),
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
/// Kind tag of a parsed term's variant, as `id_kind` reads an ID's.
fn term_kind(term: triplelight_rdf::TermRef<'_>) -> u64 {
    match term {
        triplelight_rdf::TermRef::NamedNode(_) => id_tag::IRI,
        triplelight_rdf::TermRef::BlankNode(_) => id_tag::BLANK_NODE,
        triplelight_rdf::TermRef::Literal(_) => id_tag::LITERAL,
        #[cfg(feature = "rdf-12")]
        triplelight_rdf::TermRef::Triple(_) => id_tag::TRIPLE_TERM,
    }
}
/// Kind implied by an N-Triples term text, by its first byte (an RDF 1.2 triple term by its `<<(` opening: no IRI
/// starts with `<<`, since `<` cannot occur inside an IRI).
fn text_kind(text: &[u8]) -> Option<u64> {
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
/// One on-disk directory entry, borrowed from the directory bytes. The directory sits between the last block and the
/// 40-byte footer (its length, then SHA-256 of magic + directory, the identity): a u32 count, then per block
/// `offset u64, length u32, key length u32, key, [text length u32, text,] SHA-256 of the block` (little-endian; the
/// text in the unified order only). Entries are back to back, so any run of them is a self-contained byte range.
struct RawEntry<'r> {
    offset: u64,
    length: usize,
    last: &'r [u8],
    last_text: &'r [u8],
    hash: &'r [u8; 32],
}
/// The entry at `pos` of `raw` and where the next one starts. Bounds only; `open_shared` checks the values.
fn parse_entry(raw: &[u8], pos: usize, unified: bool) -> io::Result<(RawEntry<'_>, usize)> {
    let take = |at: usize, n: usize, what: &'static str| at.checked_add(n).filter(|v| *v <= raw.len()).ok_or_else(|| bad(what));
    let end = take(pos, 16, "truncated dictionary directory entry")?;
    let offset = u64::from_le_bytes(raw[pos..pos + 8].try_into().unwrap());
    let length = u32::from_le_bytes(raw[pos + 8..pos + 12].try_into().unwrap()) as usize;
    let keylen = u32::from_le_bytes(raw[pos + 12..end].try_into().unwrap()) as usize;
    let keyend = take(end, keylen, "truncated dictionary key")?;
    // Unified order: each entry carries the block's last term text between the key and the checksum.
    let (last_text, textend) = if unified {
        let lenend = take(keyend, 4, "truncated dictionary text length")?;
        let textend = take(lenend, u32::from_le_bytes(raw[keyend..lenend].try_into().unwrap()) as usize, "truncated dictionary text")?;
        (&raw[lenend..textend], textend)
    } else {
        (&raw[keyend..keyend], keyend)
    };
    let hashend = take(textend, 32, "truncated dictionary checksum")?;
    let hash: &[u8; 32] = raw[textend..hashend].try_into().unwrap();
    Ok((RawEntry { offset, length, last: &raw[end..keyend], last_text, hash }, hashend))
}
/// Kind of a unified directory key (an 8-byte big-endian ID; open checked the length). 0 for any other key.
fn key_kind(last: &[u8]) -> u64 {
    <[u8; 8]>::try_from(last).map_or(0, |b| id_kind(u64::from_be_bytes(b)))
}
/// Block `index`'s last key and last text, and its predecessor's: borrowed from a flat directory, copied out of a
/// paged leaf (the previous leaf's last entry from its fence).
struct Bounds<'a> {
    last: Cow<'a, [u8]>,
    last_text: Cow<'a, [u8]>,
    prev: Option<(Cow<'a, [u8]>, Cow<'a, [u8]>)>,
}
/// The block directory. `Flat` keeps every entry resident for the store's life, as always (about 31.5 MB on
/// BSBM-100: two heap keys and a digest per block). `Paged` keeps one fence per leaf of `leaf_entries` consecutive
/// entries and reads leaves from the file's own directory on demand into a small bounded cache. The file is
/// byte-identical either way.
enum Directory {
    Flat(Vec<Meta>),
    Paged(Paged),
}
/// Bytes a flat directory keeps resident: each entry plus the heap buffers of its last key and last text (#162).
fn flat_bytes(entries: &Vec<Meta>) -> usize {
    entries.capacity() * std::mem::size_of::<Meta>() + entries.iter().map(|m| m.last.capacity() + m.last_text.capacity()).sum::<usize>()
}
/// A paged directory's resident summary of one leaf. Leaves hold a fixed count of entries (the index's
/// `paged_leaf_entries`), not a byte budget: block `i` is in leaf `i / leaf_entries` by arithmetic (so the leaf's first
/// block is `l * leaf_entries`, not stored), as `span` and `bounds` need on every block read, and a fence search
/// lands on its leaf's first block the same way. Leaf sizes vary with the keys; the cache is charged at the largest.
struct Fence {
    /// File offset and byte length of the leaf's raw directory entries.
    at: u64,
    len: usize,
    /// CRC-32C of those bytes, taken at open after the identity hash verified them: a leaf read later is checked
    /// against it, so a file changed under an open dictionary reads as an error, never as a wrong directory.
    crc: u32,
    /// The leaf's last entry's key and last text in `Paged::fence_keys`: `key_start..last_end`, `last_end..text_end`.
    key_start: usize,
    last_end: usize,
    text_end: usize,
}
/// One entry of a parsed leaf; its keys sit in `Leaf::keys` (`key_start..last_end` the key, `last_end..text_end` the
/// last text). `u32` positions: open pages only directories whose leaves are under 4 GiB of raw bytes.
#[derive(Clone, Copy)]
struct LeafEntry {
    offset: u64,
    length: u32,
    key_start: u32,
    last_end: u32,
    text_end: u32,
    hash: [u8; 32],
}
/// One leaf of a paged directory: every key in one arena, no per-entry allocation.
struct Leaf {
    keys: Box<[u8]>,
    entries: Box<[LeafEntry]>,
}
impl Leaf {
    fn last(&self, e: &LeafEntry) -> &[u8] { &self.keys[e.key_start as usize..e.last_end as usize] }
    fn last_text(&self, e: &LeafEntry) -> &[u8] { &self.keys[e.last_end as usize..e.text_end as usize] }
}
/// Bytes a cached leaf of `n` entries and `keys` key bytes counts: its entries, its arena, the map slot, the `Arc` and
/// box headers.
fn leaf_bytes(n: usize, keys: usize) -> usize { n * std::mem::size_of::<LeafEntry>() + keys + 64 }
/// Paged dictionaries, to key the thread leaf memo.
static NEXT_INSTANCE: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
const LEAF_MEMO_SLOTS: usize = 4;
thread_local! {
    /// (dictionary instance, leaf, the leaf) of this thread's last few leaves: leaves are immutable for an instance,
    /// so no epoch. Up to `LEAF_MEMO_SLOTS` leaves per thread stay pinned outside `directory_bytes` until reused.
    static LEAF_MEMO: std::cell::RefCell<[Option<(u64, usize, Arc<Leaf>)>; LEAF_MEMO_SLOTS]> = const { std::cell::RefCell::new([const { None }; LEAF_MEMO_SLOTS]) };
}
struct Paged {
    fences: Box<[Fence]>,
    /// Every fence's key and last text, back to back.
    fence_keys: Box<[u8]>,
    blocks: usize,
    leaf_entries: usize,
    unified: bool,
    file: Arc<File>,
    instance: u64,
    /// Leaves read so far, under CLOCK, at most `capacity`. Charged in full: `directory_bytes` counts `capacity`
    /// leaves of `leaf_charge` bytes, and a base charges that to its Resident pool at open.
    leaves: Mutex<LeafCache>,
    capacity: usize,
    /// The largest leaf's `leaf_bytes`.
    leaf_charge: usize,
}
struct LeafCache {
    leaves: HashMap<usize, (Arc<Leaf>, bool)>,
    clock: std::collections::VecDeque<usize>,
}
impl Directory {
    fn len(&self) -> usize {
        match self { Directory::Flat(e) => e.len(), Directory::Paged(p) => p.blocks }
    }
    /// The first block whose (last key, last text) fails `before` (the directory is partitioned by it); `len()` for
    /// none.
    #[inline]
    fn partition_point(&self, before: impl Fn(&[u8], &[u8]) -> bool) -> io::Result<usize> {
        match self {
            Directory::Flat(e) => Ok(e.partition_point(|m| before(m.last.as_slice(), m.last_text.as_slice()))),
            Directory::Paged(p) => p.partition_point(before),
        }
    }
    /// Block `i`'s offset, length and SHA-256.
    fn span(&self, i: usize) -> io::Result<(u64, usize, [u8; 32])> {
        match self {
            Directory::Flat(e) => e.get(i).map(|m| (m.offset, m.length, m.hash)).ok_or_else(|| bad("dictionary block absent")),
            Directory::Paged(p) => p.span(i),
        }
    }
    fn bounds(&self, i: usize) -> io::Result<Bounds<'_>> {
        match self {
            Directory::Flat(e) => {
                let m = e.get(i).ok_or_else(|| bad("dictionary block absent"))?;
                let prev = i.checked_sub(1).map(|p| (Cow::Borrowed(e[p].last.as_slice()), Cow::Borrowed(e[p].last_text.as_slice())));
                Ok(Bounds { last: Cow::Borrowed(m.last.as_slice()), last_text: Cow::Borrowed(m.last_text.as_slice()), prev })
            }
            Directory::Paged(p) => p.bounds(i),
        }
    }
    /// Bytes resident for the store's life outside the cache: every entry, or the fences and the leaf cache.
    fn resident_bytes(&self) -> usize {
        match self {
            Directory::Flat(e) => flat_bytes(e),
            // The leaf cache at its full capacity, not what it holds now: a base charges this once at open (Resident
            // pool) and gives the same amount back on drop, so the figure must not move while leaves come and go.
            Directory::Paged(p) => p.fences.len() * std::mem::size_of::<Fence>() + p.fence_keys.len() + p.capacity * p.leaf_charge,
        }
    }
}
impl Paged {
    /// Fences over the directory `raw` (starting at file offset `start`) that open has just verified and parsed into
    /// `entries`; `cuts` are the byte positions in `raw` of every leaf's first entry. `None` when there is nothing to
    /// page or a leaf is too large for `LeafEntry`'s positions.
    fn new(raw: &[u8], start: u64, entries: &[Meta], cuts: &[usize], leaf_entries: usize, unified: bool, file: Arc<File>) -> Option<Self> {
        if entries.is_empty() || cuts.len() != entries.len().div_ceil(leaf_entries) { return None }
        let (mut fences, mut fence_keys, mut leaf_charge): (Vec<Fence>, Vec<u8>, usize) = (Vec::with_capacity(cuts.len()), Vec::new(), 0);
        for (l, leaf) in entries.chunks(leaf_entries).enumerate() {
            let (from, to) = (cuts[l], cuts.get(l + 1).copied().unwrap_or(raw.len()));
            if to - from > u32::MAX as usize { return None }
            let last = &leaf[leaf.len() - 1];
            let key_start = fence_keys.len();
            fence_keys.extend_from_slice(&last.last);
            let last_end = fence_keys.len();
            fence_keys.extend_from_slice(&last.last_text);
            fences.push(Fence { at: start + from as u64, len: to - from, crc: super::block_codec::crc32c::crc32c(&raw[from..to]), key_start, last_end, text_end: fence_keys.len() });
            leaf_charge = leaf_charge.max(leaf_bytes(leaf.len(), leaf.iter().map(|m| m.last.len() + m.last_text.len()).sum()));
        }
        // Never more leaves than the file has: the capacity is what open charges (`resident_bytes`).
        let capacity = super::disk_index::leaf_cache_capacity(leaf_charge).min(fences.len()).max(1);
        Some(Paged {
            fences: fences.into_boxed_slice(),
            fence_keys: fence_keys.into_boxed_slice(),
            blocks: entries.len(),
            leaf_entries,
            unified,
            file,
            instance: NEXT_INSTANCE.fetch_add(1, std::sync::atomic::Ordering::Relaxed),
            leaves: Mutex::new(LeafCache { leaves: HashMap::new(), clock: Default::default() }),
            capacity,
            leaf_charge,
        })
    }
    /// Fence `l`'s key and last text.
    fn fence(&self, l: usize) -> (&[u8], &[u8]) {
        let f = &self.fences[l];
        (&self.fence_keys[f.key_start..f.last_end], &self.fence_keys[f.last_end..f.text_end])
    }
    /// `f` over leaf `l`: from this thread's memo without touching the leaf's shared count, else from the cache or the
    /// file, then memoized. `f` must not reach another paged directory's leaves (the memo is borrowed meanwhile).
    fn with_leaf<R>(&self, l: usize, f: impl FnOnce(&Leaf) -> R) -> io::Result<R> {
        let mut f = Some(f);
        let hit = LEAF_MEMO.with(|m| m.borrow().iter().flatten().find(|e| e.0 == self.instance && e.1 == l).map(|e| (f.take().unwrap())(&*e.2)));
        if let Some(out) = hit { return Ok(out) }
        let leaf = self.leaf_shared(l)?;
        LEAF_MEMO.with(|m| {
            let mut m = m.borrow_mut();
            let slot = m.iter().position(Option::is_none).unwrap_or_else(|| { m.rotate_left(1); LEAF_MEMO_SLOTS - 1 });
            m[slot] = Some((self.instance, l, Arc::clone(&leaf)));
        });
        Ok((f.take().unwrap())(&*leaf))
    }
    /// Leaf `l` from the cache, or read on a miss (outside the lock; concurrent misses may each read it, the first
    /// insert wins).
    fn leaf_shared(&self, l: usize) -> io::Result<Arc<Leaf>> {
        let poisoned = || io::Error::other("dictionary directory leaf cache lock poisoned");
        if let Some((leaf, referenced)) = self.leaves.lock().map_err(|_| poisoned())?.leaves.get_mut(&l) {
            *referenced = true;
            return Ok(Arc::clone(leaf));
        }
        let leaf = Arc::new(self.read_leaf(l)?);
        let mut guard = self.leaves.lock().map_err(|_| poisoned())?;
        let cache = &mut *guard;
        if let Some((cached, _)) = cache.leaves.get(&l) { return Ok(Arc::clone(cached)) }
        while cache.leaves.len() >= self.capacity {
            let Some(old) = cache.clock.pop_front() else { break };
            let Some((_, referenced)) = cache.leaves.get_mut(&old) else { continue };
            if std::mem::take(referenced) { cache.clock.push_back(old); continue }
            cache.leaves.remove(&old);
        }
        cache.leaves.insert(l, (Arc::clone(&leaf), true));
        cache.clock.push_back(l);
        Ok(leaf)
    }
    /// Reads leaf `l` from the file, checks it against its fence's CRC-32C, and parses its entries into one arena.
    fn read_leaf(&self, l: usize) -> io::Result<Leaf> {
        let fence = self.fences.get(l).ok_or_else(|| bad("missing dictionary directory leaf"))?;
        let mut raw = vec![0u8; fence.len];
        exact(&self.file, &mut raw, fence.at)?;
        if super::block_codec::crc32c::crc32c(&raw) != fence.crc {
            return Err(bad("dictionary directory leaf checksum mismatch"));
        }
        let n = (self.blocks - l * self.leaf_entries).min(self.leaf_entries);
        let (mut keys, mut entries, mut pos): (Vec<u8>, Vec<LeafEntry>, usize) = (Vec::with_capacity(raw.len()), Vec::with_capacity(n), 0);
        // The bytes are those open verified, so only the framing is re-parsed.
        while pos < raw.len() {
            let (e, next) = parse_entry(&raw, pos, self.unified)?;
            let key_start = keys.len() as u32;
            keys.extend_from_slice(e.last);
            let last_end = keys.len() as u32;
            keys.extend_from_slice(e.last_text);
            entries.push(LeafEntry { offset: e.offset, length: e.length as u32, key_start, last_end, text_end: keys.len() as u32, hash: *e.hash });
            pos = next;
        }
        if entries.len() != n { return Err(bad("invalid dictionary directory leaf")) }
        Ok(Leaf { keys: keys.into_boxed_slice(), entries: entries.into_boxed_slice() })
    }
    /// Block `i`'s leaf and position in it.
    fn locate(&self, i: usize) -> io::Result<(usize, usize)> {
        if i >= self.blocks { return Err(bad("dictionary block absent")) }
        Ok((i / self.leaf_entries, i % self.leaf_entries))
    }
    /// A fence search, then one leaf search.
    fn partition_point(&self, before: impl Fn(&[u8], &[u8]) -> bool) -> io::Result<usize> {
        let l = self.fences.partition_point(|f| before(&self.fence_keys[f.key_start..f.last_end], &self.fence_keys[f.last_end..f.text_end]));
        if l == self.fences.len() { return Ok(self.blocks) }
        self.with_leaf(l, |leaf| l * self.leaf_entries + leaf.entries.partition_point(|e| before(leaf.last(e), leaf.last_text(e))))
    }
    fn span(&self, i: usize) -> io::Result<(u64, usize, [u8; 32])> {
        let (l, j) = self.locate(i)?;
        self.with_leaf(l, |leaf| leaf.entries.get(j).map(|e| (e.offset, e.length as usize, e.hash)))?.ok_or_else(|| bad("dictionary block absent"))
    }
    fn bounds(&self, i: usize) -> io::Result<Bounds<'_>> {
        let (l, j) = self.locate(i)?;
        let (cur, prev) = self.with_leaf(l, |leaf| {
            let keys = |e: &LeafEntry| (leaf.last(e).to_vec(), leaf.last_text(e).to_vec());
            (leaf.entries.get(j).map(keys), j.checked_sub(1).and_then(|p| leaf.entries.get(p)).map(keys))
        })?;
        let (last, last_text) = cur.ok_or_else(|| bad("dictionary block absent"))?;
        let prev = match prev {
            Some((key, text)) => Some((Cow::Owned(key), Cow::Owned(text))),
            // A leaf's first block follows the previous leaf's last, whose keys its fence holds.
            None => l.checked_sub(1).map(|p| { let (key, text) = self.fence(p); (Cow::Borrowed(key), Cow::Borrowed(text)) }),
        };
        Ok(Bounds { last: Cow::Owned(last), last_text: Cow::Owned(last_text), prev })
    }
}
/// One cached decoded block: its rows, its charged size, its position in `Cache::keys`, and a reference bit set by
/// hits and cleared by eviction sampling.
struct Entry {
    rows: Arc<Vec<(TermId, Term)>>,
    size: usize,
    pos: usize,
    referenced: bool,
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
    ghost: std::collections::HashSet<(usize, usize)>,
    ghost_order: std::collections::VecDeque<(usize, usize)>,
}
/// The ghost set holds at most this many keys per resident block (and at least `GHOST_MIN`).
const GHOST_PER_RESIDENT: usize = 2;
const GHOST_MIN: usize = 256;
const ADMIT_ONE_IN: u64 = 4;
const EVICTION_SAMPLE: usize = 8;
impl Cache {
    fn contains(&self, key: (usize, usize)) -> bool { self.entries.contains_key(&key) }
    fn new(shard: usize) -> Self {
        let seed = (0x9e37_79b9_7f4a_7c15 ^ (shard as u64).wrapping_mul(0xbf58_476d_1ce4_e5b9)) | 1;
        Self { entries: HashMap::new(), keys: Vec::new(), used: 0, seed, rng: seed, ghost: Default::default(), ghost_order: Default::default() }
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
    fn get(&mut self, key: (usize, usize)) -> Option<Arc<Vec<(TermId, Term)>>> {
        let entry = self.entries.get_mut(&key)?;
        entry.referenced = true;
        Some(Arc::clone(&entry.rows))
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
    /// Evicts one block chosen by reference-bit sampling; returns its charged size. Every dictionary eviction (an
    /// insert making room, or the pool reclaiming through `release`/`repay`) comes through here and is counted.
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
            if entry.referenced {
                entry.referenced = false;
                cleared[n] = pos;
            } else if victim.is_none() && !cleared.contains(&pos) && Arc::strong_count(&entry.rows) == 1 {
                victim = Some(pos);
            }
        }
        // Never a block a reader still holds: its charge must follow its bytes until the last reader drops it. With
        // every sampled block pinned, the first unpinned one; none at all frees nothing (`Ok(0)`).
        let unpinned = |c: &Self, pos: usize| c.entries.get(&c.keys[pos]).is_some_and(|e| Arc::strong_count(&e.rows) == 1);
        let victim = match victim.or_else(|| unpinned(self, last).then_some(last)) {
            Some(pos) => pos,
            None => match (0..self.keys.len()).find(|&pos| unpinned(self, pos)) { Some(pos) => pos, None => return Ok(0) },
        };
        let size = self.remove_at(victim)?;
        super::disk_index::io_total(super::disk_index::IO_EVICTIONS, 1);
        Ok(size)
    }
    /// Caches `rows` if admitted; returns the number of evicted blocks. Never exceeds `budget`.
    fn insert(&mut self, key: (usize, usize), rows: &Arc<Vec<(TermId, Term)>>, size: usize, budget: usize) -> io::Result<u64> {
        if !self.admits(key, size, budget) { return Ok(0) }
        self.place(key, rows, size, budget)
    }
    /// The admission decision for a block of `size` bytes, made before it is decoded (a rejected miss is never
    /// decoded into rows). A rejection is remembered as a ghost.
    fn admits(&mut self, key: (usize, usize), size: usize, budget: usize) -> bool {
        if size > budget || self.entries.contains_key(&key) {
            return false;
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
            return false;
        }
        true
    }
    /// Caches an admitted block, evicting until it fits; returns the number of evicted blocks. A block another reader
    /// placed meanwhile, or one that no longer fits the budget, is not placed.
    fn place(&mut self, key: (usize, usize), rows: &Arc<Vec<(TermId, Term)>>, size: usize, budget: usize) -> io::Result<u64> {
        if size > budget || self.entries.contains_key(&key) {
            return Ok(0);
        }
        let mut evicted = 0;
        while self.used + size > budget {
            if self.keys.is_empty() { return Err(bad("dictionary cache invariant")); }
            // Every resident block pinned by a reader: nothing can make room, so the block is not placed.
            let freed = self.evict_one()?;
            if freed == 0 { return Ok(evicted) }
            self.used -= freed;
            evicted += 1;
        }
        self.used += size;
        self.entries.insert(key, Entry { rows: Arc::clone(rows), size, pos: self.keys.len(), referenced: false });
        self.keys.push(key);
        Ok(evicted)
    }
    /// Evicts sampled blocks until at least `want` bytes are freed or the shard is empty; returns the bytes freed.
    fn release(&mut self, want: usize) -> usize {
        let mut freed = 0;
        while freed < want && !self.keys.is_empty() {
            let Ok(size) = self.evict_one() else { break };
            if size == 0 { break } // every resident block pinned by a reader
            self.used -= size;
            freed += size;
        }
        freed
    }
    fn clear(&mut self) {
        self.entries.clear();
        self.keys.clear();
        self.used = 0;
        self.rng = self.seed;
        self.ghost.clear();
        self.ghost_order.clear();
    }
}
pub(super) struct DictionaryCache {
    shards: Vec<Mutex<Cache>>,
    /// Each shard's floor: its sixteenth of the dictionary's three shares.
    shard_budget: usize,
    /// The whole cache budget (`--cache-mb`), shared with the index files' block caches.
    cache_bytes: usize,
    /// Bytes all shards hold, kept beside the shards so the borrow checks read one number, not sixteen locks.
    held_total: std::sync::atomic::AtomicUsize,
    /// What the same base's index files hold (their block budget), set once the base has opened them: with it,
    /// borrowing and repaying weigh this base's own use against `cache_bytes`, never other bases' caches.
    base_indexes: std::sync::OnceLock<Box<dyn Fn() -> usize + Send + Sync>>,
    /// The process's one memory budget (L3): every cached block is charged to it, and a shard admits a block only
    /// into what it holds plus what the budget has free, so the dictionary never takes bytes another pool holds.
    memory: Arc<crate::memory_manager::MemoryManager>,
    /// The I/O headroom of the bases sharing `memory` (set when the base opens): a miss the limit refuses reads within
    /// its thread's slot.
    headroom: std::sync::OnceLock<Arc<crate::memory_manager::ReadHeadroom>>,
}
/// The largest amount by which a block's decoded rows outweighed `rows_bound` (0 when the bound always held), for
/// receipts; such a block is never cached.
pub(crate) static BOUND_SHORTFALL_MAX: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
fn note_bound_shortfall(by: usize) {
    BOUND_SHORTFALL_MAX.fetch_max(by, std::sync::atomic::Ordering::Relaxed);
    debug_assert!(false, "decoded dictionary rows outweighed their bound by {by} bytes");
}
/// What a dictionary miss holds while it reads, verifies, decompresses and decodes a block: a reservation in the
/// process limit, bytes of this thread's I/O headroom slot (when the limit refused one), or nothing before the base
/// has opened (no headroom yet, nothing cached).
pub(super) enum ReadHold {
    Reserved(crate::memory_manager::Reservation),
    Slot(super::disk_index::SlotLease),
    Unheld,
}
/// A block's rows with what holds their bytes in the limit while a caller reads them: nothing for a cached block (the
/// cache's charge does, and eviction skips a block a reader holds), the miss's hold for one that was not cached.
pub(super) struct Held {
    rows: Arc<Vec<(TermId, Term)>>,
    _hold: Option<ReadHold>,
}
impl Held {
    fn cached(rows: Arc<Vec<(TermId, Term)>>) -> Self { Held { rows, _hold: None } }
}
impl std::ops::Deref for Held {
    type Target = Vec<(TermId, Term)>;
    fn deref(&self) -> &Self::Target { &self.rows }
}
impl DictionaryCache {
    /// Sets the I/O headroom (once; later calls are ignored).
    pub(super) fn use_headroom(&self, headroom: Arc<crate::memory_manager::ReadHeadroom>) { let _ = self.headroom.set(headroom); }
    /// Holds `bytes` for a miss: reserved (evicting caches only when they can cover it all), else after this cache
    /// gave back its own unpinned blocks, else within this thread's headroom slot. Past the slot, refused: the read
    /// fails rather than pass the limit.
    fn hold_read(&self, bytes: usize) -> io::Result<ReadHold> {
        use crate::memory_manager::Pool;
        let Some(headroom) = self.headroom.get() else { return Ok(ReadHold::Unheld) };
        // Under `Policy::Fixed` the caches keep to their own share, as before.
        if self.memory.policy() == crate::memory_manager::Policy::Fixed { return Ok(ReadHold::Unheld) }
        if let Ok(r) = self.memory.reserve(Pool::Pipeline, bytes) { return Ok(ReadHold::Reserved(r)) }
        crate::memory_manager::Evictable::release(self, bytes);
        match self.memory.reserve(Pool::Pipeline, bytes) {
            Ok(r) => Ok(ReadHold::Reserved(r)),
            Err(need) => {
                let lease = super::disk_index::SlotLease::take(headroom, super::disk_index::SlotClass::Dictionary, bytes).map_err(|e| io::Error::new(io::ErrorKind::OutOfMemory,
                    format!("dictionary block read of {bytes} bytes refused by the memory limit ({need:?}): {e}")))?;
                Ok(ReadHold::Slot(lease))
            }
        }
    }
    /// Grows `hold` by `more` (a compressed block's unpacked bytes, then its decoded rows): within the reservation,
    /// else the whole hold moves into this thread's slot when it fits there; else refused.
    fn grow_read(&self, hold: &mut ReadHold, more: usize) -> io::Result<()> {
        match hold {
            ReadHold::Unheld => Ok(()),
            ReadHold::Slot(lease) => lease.grow(more).map_err(|e| io::Error::new(io::ErrorKind::OutOfMemory, e)),
            ReadHold::Reserved(r) => {
                if r.try_grow(more).is_ok() { return Ok(()) }
                let total = r.bytes() + more;
                let headroom = self.headroom.get().ok_or_else(|| io::Error::new(io::ErrorKind::OutOfMemory, "dictionary block refused by the memory limit"))?;
                let lease = super::disk_index::SlotLease::take(headroom, super::disk_index::SlotClass::Dictionary, total).map_err(|e| io::Error::new(io::ErrorKind::OutOfMemory,
                    format!("dictionary block of {total} bytes refused by the memory limit: {e}")))?;
                *hold = ReadHold::Slot(lease); // the reservation drops here, after the slot took the bytes
                Ok(())
            }
        }
    }
    /// Caches a block's charge from a miss's reservation of exactly `size` bytes (`hold` shrunk to it), in one step,
    /// then mirrors the shard's change (`before` -> `after`: `size` placed, less what placing it evicted).
    fn charge_claimed(&self, hold: crate::memory_manager::Reservation, size: usize, before: usize, after: usize) {
        use std::sync::atomic::Ordering::Relaxed;
        let mut hold = hold;
        let held = hold.bytes();
        if held > size { hold.shrink(held - size) }
        match hold.into_cache() {
            // `claimed` bytes are cache now (the hold, at most `size`: the decoded rows may weigh more than the hold's
            // estimate); the shard moved from `before` to `after` (placing less what that evicted). Settle the rest.
            Ok(claimed) => {
                let (moved_up, moved) = if after >= before { (true, after - before) } else { (false, before - after) };
                if moved_up { self.held_total.fetch_add(moved, Relaxed); } else { self.held_total.fetch_sub(moved, Relaxed); }
                let target = if moved_up { claimed as i128 - moved as i128 } else { claimed as i128 + moved as i128 };
                // target > 0: more is charged than the shard holds; < 0: the shard holds more than is charged.
                if target > 0 { self.memory.uncharge_cache(target as usize) } else if target < 0 { self.memory.charge_cache_admitted((-target) as usize) }
            }
            // A fixed cache share refused the move: account as before (the shard already admitted within its budget).
            Err(hold) => { drop(hold); self.charge(before, after) }
        }
    }
    pub(super) fn new() -> Arc<Self> {
        Self::with_shares(super::disk_index::cache_budget_bytes(), super::disk_index::DEFAULT_SHARES, crate::process_memory())
    }
    /// The dictionary's three of `shares` shares of `cache_bytes` (the base's split, see `DiskSnapshot::open`), charged
    /// to `memory`. It registers with `memory`, so a reservation that finds no free bytes can take dictionary blocks
    /// back.
    pub(super) fn with_shares(cache_bytes: usize, shares: usize, memory: Arc<crate::memory_manager::MemoryManager>) -> Arc<Self> {
        let cache = Arc::new(Self {
            shard_budget: cache_bytes.saturating_mul(3) / shares.max(3) / 16,
            cache_bytes,
            held_total: Default::default(),
            base_indexes: std::sync::OnceLock::new(),
            shards: (0..16).map(|i| Mutex::new(Cache::new(i))).collect(),
            memory,
            headroom: std::sync::OnceLock::new(),
        });
        let evictable: Arc<dyn crate::memory_manager::Evictable> = cache.clone();
        cache.memory.register(&evictable);
        cache
    }
    /// Counts the base's index files in (`base_use`); set once, when the base has opened them.
    pub(super) fn count_base_indexes(&self, held: Box<dyn Fn() -> usize + Send + Sync>) { let _ = self.base_indexes.set(held); }
    /// This base's own cache use: the dictionary plus its index files. Other bases sharing the process budget (an
    /// old base during a compaction, a second store) are not counted; the process budget bounds them all together.
    fn base_use(&self) -> usize {
        self.held_total.load(std::sync::atomic::Ordering::Relaxed) + self.base_indexes.get().map_or(0, |held| held())
    }
    /// What a shard holding `used` bytes may hold now. Above its share it may use the part of this base's cache budget
    /// its index files leave unclaimed (they rarely fill theirs), and it shrinks back toward its share as they grow;
    /// either way it is capped by what the process budget leaves it. A policy that keeps the dictionary to its share
    /// (`Policy::dictionary_borrows`) stops at the share.
    fn budget(&self, used: usize) -> usize {
        if !self.memory.policy().dictionary_borrows() { return self.shard_budget.min(used + self.memory.free()) }
        let unclaimed = (used + self.cache_bytes).saturating_sub(self.base_use());
        self.shard_budget.max(unclaimed).min(used + self.memory.free())
    }
    /// The shard that caches block `index`.
    fn shard(&self, index: usize) -> &Mutex<Cache> { &self.shards[index % self.shards.len()] }
    /// Gives back borrowed bytes so `need` more cache bytes fit both the cache budget and the process budget. The
    /// floor is per shard: each shard repays only what it holds above its sixteenth of the share, and eviction frees
    /// whole blocks, so the dictionary keeps its share less at most one block per shard. Returns the bytes freed.
    fn repay(&self, need: usize) -> usize {
        let over_cache = (self.base_use() + need).saturating_sub(self.cache_bytes);
        let over_process = (self.memory.total() + need).saturating_sub(self.memory.limit());
        let mut want = over_cache.max(over_process);
        let mut freed = 0;
        for shard in &self.shards {
            if want == 0 { break }
            // Never wait: an index file asks while holding its own shard, and a busy dictionary shard is skipped.
            let Ok(mut cache) = shard.try_lock() else { continue };
            let borrowed = cache.used.saturating_sub(self.shard_budget);
            if borrowed == 0 { continue }
            let before = cache.used;
            cache.release(want.min(borrowed));
            // Eviction frees whole blocks, so a shard can end up to one block under its share.
            self.charge(before, cache.used);
            let given = before - cache.used;
            freed += given;
            want = want.saturating_sub(given);
        }
        freed
    }
    /// Empties every shard and gives their bytes back to the shared budget.
    fn clear(&self) -> io::Result<()> {
        for shard in &self.shards {
            let mut cache = shard.lock().map_err(|_| io::Error::other("dictionary cache lock poisoned"))?;
            self.charge(cache.used, 0);
            cache.clear();
        }
        Ok(())
    }
    /// Bytes the shards hold now.
    fn held(&self) -> usize { self.shards.iter().map(|s| s.lock().map_or(0, |c| c.used)).sum() }
    /// Mirrors a shard's change in held bytes into the shared budget.
    fn charge(&self, before: usize, after: usize) {
        use std::sync::atomic::Ordering::Relaxed;
        if after > before {
            self.held_total.fetch_add(after - before, Relaxed);
            self.memory.charge_cache_admitted(after - before)
        } else {
            self.held_total.fetch_sub(before - after, Relaxed);
            self.memory.uncharge_cache(before - after)
        }
    }
}
/// Under pressure (an operator or another store's reservation), the dictionary gives back blocks chosen by each
/// shard's own eviction sampling, shard by shard, until `target` bytes are freed or it is empty. The manager keeps
/// the caches above their floor.
impl crate::memory_manager::Evictable for DictionaryCache {
    fn release(&self, target: usize) -> usize {
        let mut freed = 0;
        for shard in &self.shards {
            if freed >= target { break }
            let Ok(mut cache) = shard.lock() else { continue };
            let before = cache.used;
            cache.release(target - freed);
            self.charge(before, cache.used);
            freed += before - cache.used;
        }
        freed
    }
    fn held(&self) -> usize { DictionaryCache::held(self) }
}
/// The index files' shared budget asks the dictionary to repay what it borrowed before admitting a block.
impl crate::disk_index::Lender for DictionaryCache {
    fn repay(&self, need: u64) -> u64 { DictionaryCache::repay(self, need as usize) as u64 }
}
/// The heap a decoded block holds once cached, in requested bytes: the row vector (its capacity), every term's
/// string buffers, and the `Arc` it is shared through. Only what stays cached is counted; the encoded bytes and the
/// order-check keys are dropped after decoding.
fn block_heap_bytes(rows: &Vec<(TermId, Term)>) -> usize {
    let arc_header = 2 * std::mem::size_of::<usize>() + std::mem::size_of::<Vec<(TermId, Term)>>();
    arc_header + rows.capacity() * std::mem::size_of::<(TermId, Term)>() + rows.iter().map(|(_, term)| term.heap_bytes()).sum::<usize>()
}
impl Drop for DictionaryCache {
    fn drop(&mut self) { self.memory.uncharge_cache(self.held()) }
}
pub(super) struct LazyIndex {
    /// Shared with a paged directory, which reads its leaves from it.
    file: Arc<File>,
    order: Order,
    /// The block directory, flat or paged (`Directory`).
    dir: Directory,
    /// The longest block on disk, taken at open so a paged directory need not read every leaf for it.
    widest: usize,
    identity: [u8; 32],
    cache: Arc<DictionaryCache>,
    /// How the file's blocks are encoded, from its magic.
    format: BlockFormat,
    /// Set by `set_sealed` when the base's manifest carries a seal over exactly this dictionary (`RDFSNAP9`): every
    /// block passed the full per-term check before the base was published, so a refused miss may walk a block with
    /// structural checks and parse only the terms it returns (#177, the #167 guard moved to the seal).
    sealed: std::sync::atomic::AtomicBool,
}
/// The version of the full per-term check a seal certifies (`LazyIndex::seal_verify`): a reader accepts a seal only
/// of its own version. Bump it whenever that check changes.
pub(super) const VERIFIER_VERSION: u32 = 1;
/// What a seal certifies: every block decoded with the order, kind and last-text checks of `rows_of`, plus the
/// whole-dictionary canonical text and order check of `check_text_order`.
pub(super) const SEAL_SCOPE: u32 = 1;
/// `TRIPLELIGHT_DICT_FAST_WALK=off` keeps a sealed base on the fully validating read path (the A/B control arm).
fn fast_walk_allowed() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| std::env::var("TRIPLELIGHT_DICT_FAST_WALK").as_deref() != Ok("off"))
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
        super::disk_index::io_total(super::disk_index::IO_PREADS, 1);
        match file.read_at(bytes, offset) {
            Ok(0) => {
                return Err(io::Error::new(
                    ErrorKind::UnexpectedEof,
                    "short dictionary read",
                ));
            }
            Ok(n) => {
                super::disk_index::io_total(super::disk_index::IO_PREAD_BYTES, n as u64);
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
impl LazyIndex {
    pub(super) fn open(path: &Path, order: Order) -> io::Result<Self> {
        Self::open_shared(path, order, DictionaryCache::new())
    }
    /// Bytes its cache holds (tests).
    #[cfg(test)]
    pub(super) fn cached_bytes(&self) -> usize { self.cache.held() }
    /// Bytes its cache has charged to the memory budget, read without taking the shard locks.
    pub(super) fn cache_held(&self) -> usize { self.cache.held_total.load(std::sync::atomic::Ordering::Relaxed) }
    pub(super) fn open_shared(path: &Path, order: Order, cache: Arc<DictionaryCache>) -> io::Result<Self> {
        let file = super::disk_index::open_data_file(path)?;
        let len = file.metadata()?.len();
        if len < 52 {
            return Err(bad("truncated dictionary index"));
        }
        let mut header = [0; 8];
        exact(&file, &mut header, 0)?;
        let format = match (order, &header) {
            (Order::Unified, h) if h == UNIFIED_TAGGED_MAGIC => BlockFormat::Tagged,
            (Order::Unified, h) if h == UNIFIED_LEAN_MAGIC => BlockFormat::Lean,
            (Order::Unified, h) if h == UNIFIED_MAGIC => BlockFormat::Fixed,
            (Order::Term | Order::Id, h) if h == order.magic() => BlockFormat::Fixed,
            _ => return Err(bad("bad dictionary index magic")),
        };
        let mut footer = [0; 40];
        exact(&file, &mut footer, len - 40)?;
        let dlen = u64::from_le_bytes(footer[..8].try_into().unwrap());
        let start = len
            .checked_sub(40)
            .and_then(|v| v.checked_sub(dlen))
            .filter(|v| *v >= 8)
            .ok_or_else(|| bad("invalid dictionary directory length"))?;
        let mut raw =
            vec![0; usize::try_from(dlen).map_err(|_| bad("dictionary directory too large"))?];
        exact(&file, &mut raw, start)?;
        let mut hash = Sha256::new();
        hash.update(header);
        hash.update(&raw);
        let identity: [u8; 32] = hash.finalize().into();
        if identity != footer[8..] {
            return Err(bad("dictionary directory checksum mismatch"));
        }
        if raw.len() < 4 {
            return Err(bad("truncated dictionary directory"));
        }
        let count = u32::from_le_bytes(raw[..4].try_into().unwrap()) as usize;
        if count > (raw.len() - 4) / 48 {
            return Err(bad("invalid dictionary block count"));
        }
        let mut pos = 4usize;
        let mut next = 8u64;
        let unified = matches!(order, Order::Unified);
        // Paged (`TRIPLELIGHT_DIRECTORY_PAGED=1`): where each leaf's first entry starts in `raw`.
        let leaf_entries = super::disk_index::paged_leaf_entries();
        let mut cuts = Vec::new();
        let mut entries: Vec<Meta> = Vec::with_capacity(count);
        for i in 0..count {
            if leaf_entries.is_some_and(|k| i % k == 0) { cuts.push(pos) }
            let (e, hashend) = parse_entry(&raw, pos, unified)?;
            if e.offset != next
                || !(2..=LIMIT).contains(&e.length)
                || !(1..=LIMIT).contains(&e.last.len())
                || (unified && !(1..=LIMIT).contains(&e.last_text.len()))
                || (matches!(order, Order::Id | Order::Unified) && e.last.len() != 8)
            {
                return Err(bad("invalid dictionary block metadata"));
            }
            if entries.last().is_some_and(|p| p.last.as_slice() >= e.last) {
                return Err(bad("unsorted dictionary directory"));
            }
            if unified {
                let kind = key_kind(e.last);
                if text_kind(e.last_text) != Some(kind) {
                    return Err(bad("dictionary block kind disagrees with its last term"));
                }
                // Inside one kind, block order is term-text order.
                if let Some(prev) = entries.last() && key_kind(&prev.last) == kind && prev.last_text.as_slice() >= e.last_text {
                    return Err(bad("unsorted dictionary directory"));
                }
            }
            next = next
                .checked_add(e.length as u64)
                .filter(|v| *v <= start)
                .ok_or_else(|| bad("dictionary block bounds"))?;
            entries.push(Meta { last: e.last.to_vec(), last_text: e.last_text.to_vec(), offset: e.offset, length: e.length, hash: *e.hash });
            pos = hashend;
        }
        if pos != raw.len() || next != start {
            return Err(bad("dictionary directory trailing bytes or gaps"));
        }
        let file = Arc::new(file);
        // Paged: fences over the directory just verified, then the entries are dropped; kept flat where paging would
        // charge more.
        let flat = flat_bytes(&entries);
        let widest = entries.iter().map(|m| m.length).max().unwrap_or(0);
        let paged = leaf_entries.and_then(|k| Paged::new(&raw, start, &entries, &cuts, k, unified, Arc::clone(&file))).map(Directory::Paged);
        let dir = match paged {
            Some(paged) if paged.resident_bytes() < flat => paged,
            _ => Directory::Flat(entries),
        };
        Ok(Self {
            file,
            order,
            dir,
            widest,
            identity,
            format,
            cache,
            sealed: std::sync::atomic::AtomicBool::new(false),
        })
    }
    /// The full per-term check a seal certifies (`SEAL_SCOPE`), over every block, in parallel: read, checksum, decode
    /// with the order, kind and last-text checks (`rows_of`), then the canonical-text and order check of the whole
    /// dictionary (`check_text_order`). Returns the number of blocks checked. Unified order only.
    pub(super) fn seal_verify(&self) -> io::Result<u64> {
        use rayon::prelude::*;
        if !matches!(self.order, Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        (0..self.dir.len()).into_par_iter().try_for_each(|index| -> io::Result<()> {
            let bytes = self.read_verified(index, None)?;
            self.rows_of(index, &bytes).map(|_| ())
        })?;
        self.check_text_order()?;
        Ok(self.dir.len() as u64)
    }
    /// Number of blocks (a seal records it).
    pub(super) fn block_count(&self) -> u64 { self.dir.len() as u64 }
    /// Marks this dictionary sealed; `disk_snapshot` calls it only after the seal matched (version, scope, block count,
    /// dictionary identity and base core).
    pub(super) fn set_sealed(&self) { self.sealed.store(true, std::sync::atomic::Ordering::Relaxed) }
    /// Whether a refused miss walks with structural checks only.
    fn fast(&self) -> bool { self.sealed.load(std::sync::atomic::Ordering::Relaxed) && fast_walk_allowed() }
    /// Bytes this dictionary index keeps resident outside its cache: its block directory, each entry plus the heap
    /// buffers holding the block's last key and last term text (#162), or for a paged directory its fences and its
    /// leaf cache at capacity. Constant for the index's life: a base charges it once at open.
    pub(super) fn directory_bytes(&self) -> usize { self.dir.resident_bytes() }
    pub(super) fn identity(&self) -> [u8; 32] {
        self.identity
    }
    fn block(&self, index: usize) -> io::Result<Held> {
        self.block_traced(index, match self.order {
            Order::Term => 6,
            Order::Id | Order::Unified => 7,
        })
    }
    /// `trace_slot` only labels the counters (6 = looked up by term, 7 = by ID). Both lookup paths of a unified
    /// dictionary read the same blocks, so they share one cache entry.
    fn block_traced(&self, index: usize, trace_slot: usize) -> io::Result<Held> {
        let shard = self.cache.shard(index);
        let lock = || shard.lock().map_err(|_| io::Error::other("dictionary cache lock poisoned"));
        let cache_slot = match self.order {
            Order::Term => 6,
            Order::Id | Order::Unified => 7,
        };
        if let Some(value) = lock()?.get((cache_slot, index)) {
            super::disk_index::trace_dictionary(trace_slot, 0, 1);
            return Ok(Held::cached(value));
        }
        super::disk_index::trace_dictionary(trace_slot, 1, 1);
        // A miss reads, checks and decodes without the shard lock (#105), so parallel output decoding does not queue
        // behind one shard's disk read and decode. Two threads missing the same block may both decode it; blocks are
        // immutable, the first insert wins, and the other's rows are returned without being cached. Everything it
        // holds is inside the limit: the read and unpacked bytes, then the decoded rows (`read_held`, `grow_read`).
        let (bytes, mut hold) = super::disk_index::timed_read(super::disk_index::READ_DICTIONARY, || self.read_held(index, Some(trace_slot)))?;
        let bound = self.rows_bound(&bytes)?;
        self.cache.grow_read(&mut hold, bound)?;
        let (rows, size) = super::disk_index::timed_read(super::disk_index::READ_DICTIONARY, || self.rows_of(index, &bytes))?;
        drop(bytes);
        let rows = Arc::new(rows);
        // A block read within the headroom slot, or (never, by the bound; counted if so) one whose rows outweigh what
        // was held for them, is not cached.
        if size > bound { note_bound_shortfall(size - bound) }
        if matches!(hold, ReadHold::Slot(_)) || size > bound { return Ok(Held { rows, _hold: Some(hold) }) }
        let mut cache = lock()?;
        if let Some(value) = cache.get((cache_slot, index)) {
            return Ok(Held::cached(value));
        }
        let before = cache.used;
        let evicted = cache.insert((cache_slot, index), &rows, size, self.cache.budget(before))?;
        let after = cache.used;
        let hold = match hold {
            ReadHold::Reserved(r) if cache.contains((cache_slot, index)) => { self.cache.charge_claimed(r, size, before, after); None }
            hold => { self.cache.charge(before, after); Some(hold) }
        };
        drop(cache);
        if evicted > 0 {
            super::disk_index::trace_dictionary(trace_slot, 4, evicted);
        }
        Ok(Held { rows, _hold: hold })
    }
    /// Reads one verified block without admitting it to the query cache.
    #[cfg(test)]
    fn read_block_untimed(&self, index: usize, trace_slot: Option<usize>) -> io::Result<(Vec<(TermId, Term)>, usize)> {
        let bytes = self.read_verified(index, trace_slot)?;
        self.rows_of(index, &bytes)
    }
    /// `read_verified` under a hold covering the bytes read and, for a compressed block, the bytes `untag` unpacks it
    /// into (from the frame header, before decompressing). The caller grows the hold for decoded rows it keeps.
    fn read_held(&self, index: usize, trace_slot: Option<usize>) -> io::Result<(Vec<u8>, ReadHold)> {
        let (_, length, _) = self.dir.span(index)?;
        let mut hold = self.cache.hold_read(length)?;
        let bytes = self.read_verified(index, trace_slot)?;
        if self.format == BlockFormat::Tagged && let Some(unpacked) = term_block_codec::unpacked_len(&bytes)? {
            // The unpacked bytes and the decode's static zstd context, both held before decompressing.
            self.cache.grow_read(&mut hold, unpacked + term_block_codec::decompressor_bytes())?;
        }
        Ok((bytes, hold))
    }
    /// An upper bound on the heap a verified block's decoded rows take (`block_heap_bytes`), from its framing alone,
    /// known before decoding:
    /// - the row vector at the capacity pushing `count` rows can reach (a power of two, at least 4);
    /// - twice each term's text: a parsed term's strings hold at most its text, and a string built by pushing
    ///   reaches at most twice its length;
    /// - 32 bytes per term for the smallest allocations (a pushed string starts at 8 bytes, a term has at most two);
    /// - with RDF 1.2, one `Triple` box per nesting level, and a level takes at least 8 bytes of text (`<<( `…`)>>`).
    ///
    /// A miss holds this much for the rows before it decodes them.
    fn rows_bound(&self, bytes: &[u8]) -> io::Result<usize> {
        let (entries, lean) = self.format.entries(bytes)?;
        let (count, text) = term_block_codec::text_len(&entries, lean)?;
        let arc_header = 2 * std::mem::size_of::<usize>() + std::mem::size_of::<Vec<(TermId, Term)>>();
        let rows = count.next_power_of_two().max(4) * std::mem::size_of::<(TermId, Term)>();
        #[cfg(feature = "rdf-12")]
        let boxes = (text / 8) * std::mem::size_of::<triplelight_rdf::Triple>();
        #[cfg(not(feature = "rdf-12"))]
        let boxes = 0;
        Ok(arc_header + rows + 2 * text + 32 * count + boxes)
    }
    /// The widest block on disk, and the most a compressed one can unpack to (`MAX_BLOCK` bound aside, the writer's
    /// own limit): for the I/O headroom slot. Raw blocks unpack to themselves.
    pub(super) fn widest_block(&self) -> usize { self.widest }
    /// Sets the I/O headroom this dictionary's misses fall back to.
    pub(super) fn use_headroom(&self, headroom: Arc<crate::memory_manager::ReadHeadroom>) { self.cache.use_headroom(headroom) }
    /// One block's bytes, read and checked against the directory's SHA-256.
    fn read_verified(&self, index: usize, trace_slot: Option<usize>) -> io::Result<Vec<u8>> {
        let (offset, length, hash) = self.dir.span(index)?;
        let mut bytes = vec![0; length];
        exact_traced(&self.file, &mut bytes, offset, trace_slot)?;
        if Sha256::digest(&bytes).as_slice() != hash {
            return Err(bad("dictionary block checksum mismatch"));
        }
        Ok(bytes)
    }
    /// A verified block decoded and order-checked, with its cache charge.
    fn rows_of(&self, index: usize, bytes: &[u8]) -> io::Result<(Vec<(TermId, Term)>, usize)> {
        let b = self.dir.bounds(index)?;
        let rows = self.format.decode(bytes, false)?;
        let keys: Vec<_> = rows.iter().map(|(id, t)| self.order.key(*id, t)).collect();
        if keys.windows(2).any(|w| w[0] >= w[1])
            || keys.last().map(Vec::as_slice) != Some(&*b.last)
            || b.prev.as_ref().is_some_and(|(p, _)| keys[0].as_slice() <= &**p)
        {
            return Err(bad("invalid dictionary block order"));
        }
        if matches!(self.order, Order::Unified) {
            Self::check_unified_block(&b, &rows)?;
        }
        let size = block_heap_bytes(&rows);
        Ok((rows, size))
    }

    /// Walks unified literal blocks without evicting cached query data.
    pub(super) fn for_each_literal_uncached(&self, f: &mut dyn FnMut(TermId, &triplelight_rdf::Literal) -> io::Result<()>) -> io::Result<()> {
        let first = self.dir.partition_point(|last, _| key_kind(last) < id_tag::LITERAL)?;
        let end = self.dir.partition_point(|last, _| key_kind(last) <= id_tag::LITERAL)?;
        for index in first..end {
            // Held like any miss (read, unpacked and decoded bytes inside the limit), for this block only.
            let (bytes, mut hold) = self.read_held(index, None)?;
            let bound = self.rows_bound(&bytes)?;
            self.cache.grow_read(&mut hold, bound)?;
            let (rows, _) = self.rows_of(index, &bytes)?;
            drop(bytes);
            for (id, term) in rows {
                let Term::Literal(literal) = term else { return Err(bad("non-literal in literal block")); };
                f(id, &literal)?;
            }
        }
        Ok(())
    }

    /// Cheap checks on every unified block load: one kind (by the term variant, no text rendering), the last term
    /// equal to the directory's last text, and continuation of the previous block of the same kind. The strictly
    /// increasing text order inside a block is checked exhaustively by `check_text_order` (used by `verify`), not on
    /// every load, so the ID lookup path does not render each term back to text.
    fn check_unified_block(b: &Bounds<'_>, rows: &[(TermId, Term)]) -> io::Result<()> {
        let kind = id_kind(rows[0].0 .0);
        for (id, term) in rows {
            if id_kind(id.0) != kind || term_kind(term.as_ref()) != kind {
                return Err(bad("dictionary block mixes kinds or a term disagrees with its kind"));
            }
        }
        if rows.last().map(|(_, t)| t.to_string().into_bytes()).as_deref() != Some(&*b.last_text) {
            return Err(bad("invalid dictionary block order"));
        }
        if let Some((prev, prev_text)) = &b.prev
            && key_kind(prev) == kind
            && rows[0].1.to_string().as_bytes() <= &**prev_text
        {
            return Err(bad("invalid dictionary block order"));
        }
        Ok(())
    }
    /// Unified order only: every term's text must be strictly greater than the previous term's of the same kind and
    /// start with that kind's byte. Together with the per-load checks this makes `find_term` exact.
    pub(super) fn check_text_order(&self) -> io::Result<u64> {
        if !matches!(self.order, Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        // Canonical text, which the read path does not re-check (`term_block_codec::decode`): every block, read
        // directly (not through the cache) and decoded with the full check.
        for index in 0..self.dir.len() {
            self.format.decode(&self.read_verified(index, None)?, true)?;
        }
        let mut previous: Option<(u64, String)> = None;
        let mut count = 0u64;
        self.for_each(&mut |id, term| {
            count += 1;
            let text = term.to_string();
            let kind = id_kind(id.0);
            if text_kind(text.as_bytes()) != Some(kind) {
                return Err(bad("dictionary term disagrees with its kind"));
            }
            if let Some((pk, ptext)) = &previous
                && *pk == kind
                && *ptext >= text
            {
                return Err(bad("dictionary terms not strictly sorted inside a kind"));
            }
            previous = Some((kind, text));
            Ok(())
        })?;
        Ok(count)
    }
    pub(super) fn clear_cache(&self) -> io::Result<()> {
        self.cache.clear()
    }
    pub(super) fn for_each(
        &self,
        f: &mut dyn FnMut(TermId, &Term) -> io::Result<()>,
    ) -> io::Result<()> {
        for index in 0..self.dir.len() {
            let rows = self.block(index)?;
            for (id, term) in rows.iter() {
                f(*id, term)?;
            }
        }
        Ok(())
    }
    /// Unified order only: every entry of `kind`, in ID order. A kind's blocks are one contiguous run, so only those
    /// blocks are read.
    #[cfg(feature = "rdf-12")]
    pub(super) fn for_each_of_kind(&self, kind: u64, f: &mut dyn FnMut(TermId, &Term) -> io::Result<()>) -> io::Result<()> {
        let lo = self.dir.partition_point(|last, _| key_kind(last) < kind)?;
        let hi = self.dir.partition_point(|last, _| key_kind(last) <= kind)?;
        for index in lo..hi {
            for (id, term) in self.block(index)?.iter() {
                f(*id, term)?;
            }
        }
        Ok(())
    }
    pub(super) fn find(&self, key: &[u8]) -> io::Result<Option<(TermId, Term)>> {
        let i = self.dir.partition_point(|last, _| last < key)?;
        if i == self.dir.len() {
            return Ok(None);
        }
        let rows = self.block(i)?;
        let at = rows.partition_point(|(id, t)| self.order.key(*id, t).as_slice() < key);
        Ok(rows
            .get(at)
            .filter(|(id, t)| self.order.key(*id, t) == key)
            .cloned())
    }
    /// Unified order: `(i, hi)` where `hi` ends `kind`'s run of blocks and `i` is its first block whose last text fails
    /// `below` (`hi` for none). Inside a kind, block order is text order, so one search over the whole directory finds
    /// `i`: blocks of a lower kind, then this kind's blocks whose last text is below, pass.
    fn kind_search(&self, kind: u64, below: impl Fn(&[u8]) -> bool) -> io::Result<(usize, usize)> {
        let hi = self.dir.partition_point(|last, _| key_kind(last) <= kind)?;
        let i = self.dir.partition_point(|last, text| { let k = key_kind(last); k < kind || (k == kind && below(text)) })?;
        Ok((i.min(hi), hi))
    }
    /// Unified order only: look a term up by its N-Triples text. The first byte gives the kind, whose blocks are a
    /// contiguous run; inside it ID order is text order, so the per-block last text locates the one block to read.
    pub(super) fn find_term(&self, text: &[u8]) -> io::Result<Option<(TermId, Term)>> {
        if !matches!(self.order, Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        let Some(kind) = text_kind(text) else { return Ok(None) };
        let (i, hi) = self.kind_search(kind, |t| t < text)?;
        if i == hi {
            return Ok(None);
        }
        let rows = self.block_traced(i, 6)?;
        let at = rows.partition_point(|(_, t)| t.to_string().as_bytes() < text);
        Ok(rows.get(at).filter(|(_, t)| t.to_string().as_bytes() == text).cloned())
    }
    /// Unified order only: the smallest ID of `kind` whose term text is `>= text` (`> text` if `strict`), or `None`
    /// when every term of that kind is smaller. Inside a kind, ID order is text order, so this is the same block
    /// search as `find_term`, returning the position instead of requiring an exact match.
    pub(super) fn text_lower_bound(&self, kind: u64, text: &[u8], strict: bool) -> io::Result<Option<TermId>> {
        if !matches!(self.order, Order::Unified) {
            return Err(bad("wrong dictionary index"));
        }
        let below = |t: &[u8]| if strict { t <= text } else { t < text };
        // The first block of the kind whose last text qualifies holds the answer: every earlier block is below.
        let (i, hi) = self.kind_search(kind, below)?;
        if i == hi {
            return Ok(None);
        }
        let rows = self.block_traced(i, 6)?;
        let at = rows.partition_point(|(_, t)| below(t.to_string().as_bytes()));
        rows.get(at).map(|(id, _)| Some(*id)).ok_or_else(|| bad("invalid dictionary block order"))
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
        // Sort once (skipped when the batch already ascends, as output in an index order often does), then merge: the
        // directory is searched once per block the batch touches, not once per ID, and the requests come out ordered
        // by (block, ID) for the walks below.
        let mut sorted: Vec<(TermId, usize)> = ids.iter().copied().zip(0..).collect();
        if !sorted.windows(2).all(|w| w[0].0 .0 <= w[1].0 .0) { sorted.sort_unstable_by_key(|r| r.0 .0) }
        let mut requests = Vec::with_capacity(ids.len());
        let (mut block, mut last) = (usize::MAX, 0u64);
        for (id, position) in sorted {
            if block == usize::MAX || id.0 > last {
                let key = id.0.to_be_bytes();
                block = self.dir.partition_point(|l, _| l < key.as_slice())?;
                if block == self.dir.len() {
                    return Err(bad("unknown term ID"));
                }
                let bounds = self.dir.bounds(block)?;
                last = u64::from_be_bytes(bounds.last.as_ref().try_into().map_err(|_| bad("invalid dictionary block order"))?);
            }
            requests.push((block, position, id));
        }
        let mut start = 0;
        while start < requests.len() {
            let block_id = requests[start].0;
            let end = start + requests[start..].partition_point(|r| r.0 == block_id);
            match self.block_or_bytes(block_id)? {
                Ok(block) => {
                    // Requests ascend by ID within a block, so each search starts where the previous one ended.
                    let mut at = 0;
                    for &(_, position, id) in &requests[start..end] {
                        at += block[at..].partition_point(|(candidate, _)| candidate.0 < id.0);
                        let term = &block
                            .get(at)
                            .filter(|(candidate, _)| *candidate == id)
                            .ok_or_else(|| bad("unknown term ID"))?
                            .1;
                        f(position, term.as_ref());
                    }
                }
                Err((bytes, _hold)) => super::disk_index::timed_read(super::disk_index::READ_DICTIONARY, || {
                    if self.fast() { self.walk_sealed(block_id, &bytes, &requests[start..end], f) }
                    else { self.walk_block(block_id, &bytes, &requests[start..end], f) }
                })?,
            }
            start = end;
        }
        Ok(())
    }
    /// For output (#167): a cached block's rows, or on a miss the cache's admission decision made before decoding.
    /// An admitted block is decoded and cached as `block` does; a rejected one is returned as its verified bytes, to
    /// be walked in place without building rows it would only drop.
    fn block_or_bytes(&self, index: usize) -> io::Result<Result<Held, (Vec<u8>, ReadHold)>> {
        const SLOT: usize = 7;
        let key = (SLOT, index);
        let shard = self.cache.shard(index);
        let lock = || shard.lock().map_err(|_| io::Error::other("dictionary cache lock poisoned"));
        if let Some(value) = lock()?.get(key) {
            super::disk_index::trace_dictionary(SLOT, 0, 1);
            return Ok(Ok(Held::cached(value)));
        }
        super::disk_index::trace_dictionary(SLOT, 1, 1);
        let (bytes, mut hold) = super::disk_index::timed_read(super::disk_index::READ_DICTIONARY, || self.read_held(index, Some(SLOT)))?;
        // An upper bound on the charge `rows_of` computes, known before decoding (`rows_bound`).
        let size = self.rows_bound(&bytes)?;
        let admitted = {
            let mut cache = lock()?;
            if let Some(value) = cache.get(key) {
                return Ok(Ok(Held::cached(value)));
            }
            let budget = self.cache.budget(cache.used);
            cache.admits(key, size, budget)
        };
        // Rows to cache are decoded only within the limit: the hold grows by their charge first. A block read within
        // the headroom slot is never cached; it, and a block the limit cannot hold rows for, is walked in place.
        if !admitted || matches!(hold, ReadHold::Slot(_)) || self.cache.grow_read(&mut hold, size).is_err() || matches!(hold, ReadHold::Slot(_)) {
            return Ok(Err((bytes, hold)));
        }
        let bound = size;
        let (rows, size) = super::disk_index::timed_read(super::disk_index::READ_DICTIONARY, || self.rows_of(index, &bytes))?;
        drop(bytes);
        let rows = Arc::new(rows);
        if size > bound {
            // Never, by the bound; counted, and the rows stay uncached with their hold.
            note_bound_shortfall(size - bound);
            return Ok(Ok(Held { rows, _hold: Some(hold) }));
        }
        let mut cache = lock()?;
        let before = cache.used;
        let had = cache.contains(key);
        let evicted = cache.place(key, &rows, size, self.cache.budget(before))?;
        let after = cache.used;
        // Placed: the hold becomes the entry's charge in one step; not placed (another reader's, or every resident
        // pinned): the rows are only returned, and the hold goes with them so it covers them while they are read.
        let hold = match hold {
            ReadHold::Reserved(r) if !had && cache.contains(key) => { self.cache.charge_claimed(r, size, before, after); None }
            hold => { self.cache.charge(before, after); Some(hold) }
        };
        drop(cache);
        if evicted > 0 {
            super::disk_index::trace_dictionary(SLOT, 4, evicted);
        }
        Ok(Ok(Held { rows, _hold: hold }))
    }
    /// A verified block the cache did not admit, walked in place: every entry parsed and validated and every order
    /// and kind check `rows_of` makes, with the requested terms (`requests`, sorted by ID) handed to `f` borrowed
    /// from the walk's buffer. No rows are built.
    fn walk_block(
        &self,
        index: usize,
        bytes: &[u8],
        requests: &[(usize, usize, TermId)],
        f: &mut dyn FnMut(usize, triplelight_rdf::TermRef<'_>),
    ) -> io::Result<()> {
        let b = self.dir.bounds(index)?;
        let id_of = |key: &[u8]| -> io::Result<u64> {
            Ok(u64::from_be_bytes(key.try_into().map_err(|_| bad("invalid dictionary block order"))?))
        };
        let last = id_of(&b.last)?;
        let before = b.prev.as_ref();
        let before_last = before.map(|(p, _)| id_of(p)).transpose()?;
        let unified = matches!(self.order, Order::Unified);
        let (entries, lean) = self.format.entries(bytes)?;
        let (mut previous, mut kind, mut last_text_matches, mut next, mut missing) = (None::<u64>, None, false, 0, false);
        term_block_codec::walk(&entries, lean, &mut |id, text| {
            let mut scratch = None;
            let term = triplelight_rdf::TermRef::parse(text, &mut scratch).map_err(|_| bad("invalid RDF term"))?;
            let first = previous.is_none();
            if previous.is_some_and(|p| p >= id.0) || (first && before_last.is_some_and(|p| id.0 <= p)) {
                return Err(bad("invalid dictionary block order"));
            }
            previous = Some(id.0);
            if unified {
                let block_kind = *kind.get_or_insert(id_kind(id.0));
                if id_kind(id.0) != block_kind || term_kind(term) != block_kind {
                    return Err(bad("dictionary block mixes kinds or a term disagrees with its kind"));
                }
                if first
                    && let Some((_, prev_text)) = before.filter(|(p, _)| id_of(p).is_ok_and(|v| id_kind(v) == block_kind))
                    && term.to_string().as_bytes() <= &**prev_text
                {
                    return Err(bad("invalid dictionary block order"));
                }
                if id.0 == last {
                    last_text_matches = term.to_string().as_bytes() == &*b.last_text;
                }
            }
            while next < requests.len() && requests[next].2 .0 <= id.0 {
                if requests[next].2 == id { f(requests[next].1, term) } else { missing = true }
                next += 1;
            }
            Ok(())
        })?;
        if previous != Some(last) || (unified && !last_text_matches) {
            return Err(bad("invalid dictionary block order"));
        }
        if missing || next < requests.len() {
            return Err(bad("unknown term ID"));
        }
        Ok(())
    }
    /// `walk_block` for a sealed dictionary (`fast`): the same requests, order and errors for a malformed or
    /// truncated block (the walk's framing checks, ID order against the block and its predecessor, one kind per block
    /// with every text's first byte agreeing, the block's last ID and last text against the directory, and the first
    /// text against the previous block's of the same kind), but only the requested terms are parsed: the seal already
    /// certified every term of every block (`seal_verify`), and the block's checksum ties these bytes to it.
    fn walk_sealed(
        &self,
        index: usize,
        bytes: &[u8],
        requests: &[(usize, usize, TermId)],
        f: &mut dyn FnMut(usize, triplelight_rdf::TermRef<'_>),
    ) -> io::Result<()> {
        let b = self.dir.bounds(index)?;
        let id_of = |key: &[u8]| -> io::Result<u64> {
            Ok(u64::from_be_bytes(key.try_into().map_err(|_| bad("invalid dictionary block order"))?))
        };
        let last = id_of(&b.last)?;
        let before = b.prev.as_ref();
        let before_last = before.map(|(p, _)| id_of(p)).transpose()?;
        let (entries, lean) = self.format.entries(bytes)?;
        let (mut previous, mut kind, mut last_text_matches, mut next, mut missing) = (None::<u64>, None, false, 0, false);
        term_block_codec::walk(&entries, lean, &mut |id, text| {
            let first = previous.is_none();
            if previous.is_some_and(|p| p >= id.0) || (first && before_last.is_some_and(|p| id.0 <= p)) {
                return Err(bad("invalid dictionary block order"));
            }
            previous = Some(id.0);
            let block_kind = *kind.get_or_insert(id_kind(id.0));
            if id_kind(id.0) != block_kind || text_kind(text.as_bytes()) != Some(block_kind) {
                return Err(bad("dictionary block mixes kinds or a term disagrees with its kind"));
            }
            if first
                && let Some((_, prev_text)) = before.filter(|(p, _)| id_of(p).is_ok_and(|v| id_kind(v) == block_kind))
                && text.as_bytes() <= &**prev_text
            {
                return Err(bad("invalid dictionary block order"));
            }
            if id.0 == last {
                last_text_matches = text.as_bytes() == &*b.last_text;
            }
            while next < requests.len() && requests[next].2 .0 <= id.0 {
                if requests[next].2 == id {
                    let mut scratch = None;
                    let term = triplelight_rdf::TermRef::parse(text, &mut scratch).map_err(|_| bad("invalid RDF term"))?;
                    if term_kind(term) != block_kind {
                        return Err(bad("dictionary block mixes kinds or a term disagrees with its kind"));
                    }
                    f(requests[next].1, term)
                } else {
                    missing = true
                }
                next += 1;
            }
            Ok(())
        })?;
        if previous != Some(last) || !last_text_matches {
            return Err(bad("invalid dictionary block order"));
        }
        if missing || next < requests.len() {
            return Err(bad("unknown term ID"));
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
        let key = id.0.to_be_bytes();
        let i = self.dir.partition_point(|last, _| last < key.as_slice())?;
        if i == self.dir.len() {
            return Err(bad("unknown term ID"));
        }
        // The cache's admission decision is taken before decoding, as `with_ids` does: a cached or admitted block
        // answers from its rows; a refused one (or one whose rows the memory limit cannot hold) is walked to the one
        // term within its read's hold, so the lookup never needs more than the block's bytes.
        match self.block_or_bytes(i)? {
            Ok(rows) => {
                let at = rows.partition_point(|(v, _)| v.0 < id.0);
                f(rows.get(at).filter(|(v, _)| *v == id).ok_or_else(|| bad("unknown term ID"))?.1.as_ref());
                Ok(())
            }
            Err((bytes, _hold)) => super::disk_index::timed_read(super::disk_index::READ_DICTIONARY, || {
                if self.fast() { self.walk_sealed(i, &bytes, &[(i, 0, id)], &mut |_, term| f(term)) }
                else { self.walk_block(i, &bytes, &[(i, 0, id)], &mut |_, term| f(term)) }
            }),
        }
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
/// Accumulates one block of rows and appends it to the file when it is full.
struct BlockWriter<W: Write> {
    out: W,
    order: Order,
    block: Vec<(TermId, Term)>,
    entries: Vec<BlockEntry>,
    offset: u64,
}
impl<W: Write> BlockWriter<W> {
    fn flush(&mut self) -> io::Result<()> {
        if self.block.is_empty() {
            return Ok(());
        }
        let bytes = self.order.write_format().encode(&self.block)?;
        let (id, t) = self.block.last().unwrap();
        let key = self.order.key(*id, t);
        self.out.write_all(&bytes)?;
        let last_text = if matches!(self.order, Order::Unified) { t.to_string().into_bytes() } else { Vec::new() };
        self.entries.push(BlockEntry { key, last_text, offset: self.offset, len: bytes.len(), hash: Sha256::digest(&bytes).into() });
        self.offset = self
            .offset
            .checked_add(bytes.len() as u64)
            .ok_or_else(|| bad("dictionary size overflow"))?;
        self.block.clear();
        Ok(())
    }
}
/// `check_text` is false only in tests that need a unified file whose text order is broken.
fn write_index_checked(
    path: &Path,
    order: Order,
    rows: impl Iterator<Item = io::Result<(TermId, Term)>>,
    check_text: bool,
) -> io::Result<()> {
    let mut out =
        std::io::BufWriter::new(OpenOptions::new().write(true).create_new(true).open(path)?);
    let header = order.write_magic();
    out.write_all(header)?;
    let mut writer = BlockWriter { out, order, block: Vec::new(), entries: Vec::new(), offset: 8 };
    let mut previous_key: Option<Vec<u8>> = None;
    // Unified order only: the previous row's ID and text, to start a block at a kind change and check the text order.
    let mut previous_unified: Option<(TermId, Vec<u8>)> = None;
    let mut bytes_estimate = 0usize;
    for row in rows {
        let (id, t) = row?;
        let key = order.key(id, &t);
        if id.0 == 0 || previous_key.as_ref().is_some_and(|v| *v >= key) {
            return Err(bad("dictionary keys not unique and sorted"));
        }
        let text_len = if matches!(order, Order::Unified) {
            // A block holds one kind, and inside a kind the text is strictly increasing.
            let text = t.to_string().into_bytes();
            if text_kind(&text) != Some(id_kind(id.0)) {
                return Err(bad("dictionary term disagrees with its kind"));
            }
            if let Some((pid, ptext)) = previous_unified.as_ref() {
                if id_kind(pid.0) != id_kind(id.0) {
                    writer.flush()?;
                    bytes_estimate = 0;
                } else if check_text && *ptext >= text {
                    return Err(bad("dictionary keys not unique and sorted"));
                }
            }
            let len = text.len();
            previous_unified = Some((id, text));
            len
        } else {
            t.to_string().len()
        };
        let estimate = text_len.saturating_add(16);
        if !writer.block.is_empty()
            && (writer.block.len() == 256 || bytes_estimate.saturating_add(estimate) > LIMIT)
        {
            writer.flush()?;
            bytes_estimate = 0;
        }
        bytes_estimate = bytes_estimate.saturating_add(estimate);
        previous_key = Some(key);
        writer.block.push((id, t));
    }
    writer.flush()?;
    let BlockWriter { out, entries, .. } = writer;
    finish_index(out, header, entries, order)
}
/// Directory, its length and the identity hash after the last block; syncs the file.
fn finish_index(mut out: std::io::BufWriter<File>, header: &[u8; 8], entries: Vec<BlockEntry>, order: Order) -> io::Result<()> {
    let mut dir = Vec::new();
    let count = u32::try_from(entries.len()).map_err(|_| bad("too many dictionary blocks"))?;
    dir.extend_from_slice(&count.to_le_bytes());
    for e in entries {
        dir.extend_from_slice(&e.offset.to_le_bytes());
        dir.extend_from_slice(&(e.len as u32).to_le_bytes());
        dir.extend_from_slice(&(e.key.len() as u32).to_le_bytes());
        dir.extend_from_slice(&e.key);
        if matches!(order, Order::Unified) {
            dir.extend_from_slice(&(e.last_text.len() as u32).to_le_bytes());
            dir.extend_from_slice(&e.last_text);
        }
        dir.extend_from_slice(&e.hash);
    }
    out.write_all(&dir)?;
    out.write_all(&(dir.len() as u64).to_le_bytes())?;
    let mut hash = Sha256::new();
    hash.update(header);
    hash.update(&dir);
    out.write_all(&hash.finalize())?;
    out.flush()?;
    out.get_ref().sync_all()
}

/// `write_index_checked` for the unified order over canonical term texts in ID order, with no `Term` in between.
/// Output is byte-identical (same block boundaries, directory and hashes); the same key, kind and text-order checks run.
fn write_unified_texts(path: &Path, rows: impl Iterator<Item = io::Result<(u64, Vec<u8>)>>) -> io::Result<()> {
    let order = Order::Unified;
    let format = order.write_format();
    let mut out = std::io::BufWriter::new(OpenOptions::new().write(true).create_new(true).open(path)?);
    let header = order.write_magic();
    out.write_all(header)?;
    let mut entries: Vec<BlockEntry> = Vec::new();
    let mut offset = 8u64;
    let mut block: Vec<(u64, Vec<u8>)> = Vec::new();
    let mut flush = |block: &mut Vec<(u64, Vec<u8>)>, out: &mut std::io::BufWriter<File>| -> io::Result<()> {
        if block.is_empty() {
            return Ok(());
        }
        let bytes = format.encode_texts(block)?;
        let (id, text) = block.last().unwrap();
        out.write_all(&bytes)?;
        entries.push(BlockEntry { key: id.to_be_bytes().to_vec(), last_text: text.clone(), offset, len: bytes.len(), hash: Sha256::digest(&bytes).into() });
        offset = offset.checked_add(bytes.len() as u64).ok_or_else(|| bad("dictionary size overflow"))?;
        block.clear();
        Ok(())
    };
    let mut previous_id = 0u64;
    let mut previous_text: Vec<u8> = Vec::new();
    let mut bytes_estimate = 0usize;
    for row in rows {
        let (id, text) = row?;
        if id == 0 || previous_id >= id {
            return Err(bad("dictionary keys not unique and sorted"));
        }
        if text_kind(&text) != Some(id_kind(id)) {
            return Err(bad("dictionary term disagrees with its kind"));
        }
        if previous_id != 0 {
            if id_kind(previous_id) != id_kind(id) {
                flush(&mut block, &mut out)?;
                bytes_estimate = 0;
            } else if previous_text >= text {
                return Err(bad("dictionary keys not unique and sorted"));
            }
        }
        let estimate = text.len().saturating_add(16);
        if !block.is_empty() && (block.len() == 256 || bytes_estimate.saturating_add(estimate) > LIMIT) {
            flush(&mut block, &mut out)?;
            bytes_estimate = 0;
        }
        bytes_estimate = bytes_estimate.saturating_add(estimate);
        previous_id = id;
        previous_text.clear();
        previous_text.extend_from_slice(&text);
        block.push((id, text));
    }
    flush(&mut block, &mut out)?;
    finish_index(out, header, entries, order)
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


/// Opens a legacy `RDFDIC01` dictionary (the external build's term file) and returns it with its record count.
fn open_legacy(path: &Path) -> io::Result<(std::io::BufReader<File>, u64)> {
    use std::io::Read;
    let mut input = std::io::BufReader::new(File::open(path)?);
    let mut header = [0u8; 8];
    input.read_exact(&mut header)?;
    if &header != b"RDFDIC01" {
        return Err(bad("invalid legacy dictionary"));
    }
    input.read_exact(&mut header)?;
    let count = u64::from_le_bytes(header);
    if count > 100_000_000 {
        return Err(bad("dictionary count too large"));
    }
    Ok((input, count))
}
/// One decoded legacy record: its ID, canonical text and term.
fn read_legacy_record(input: &mut std::io::BufReader<File>) -> io::Result<(u64, Vec<u8>, Term)> {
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
    let mut text = vec![0; len];
    input.read_exact(&mut text)?;
    if text.contains(&0) {
        return Err(bad("invalid dictionary text"));
    }
    let term: Term = std::str::from_utf8(&text)
        .map_err(|_| bad("invalid dictionary UTF-8"))?
        .parse()
        .map_err(|_| bad("invalid dictionary term"))?;
    if term.to_string().as_bytes() != text {
        return Err(bad("noncanonical dictionary term"));
    }
    Ok((id, text, term))
}
/// Whether record `index` gets the full `Term` parse and print-back check.
fn needs_full_parse(validated_input: bool, index: u64, test_build: bool) -> bool { !validated_input || test_build || index.is_multiple_of(4096) }
/// One legacy record as bytes: ID and text, checked for length, NUL and UTF-8. When `validated_input` is set (every term
/// came from the N-Triples/Turtle reader and was written as `Term::to_string` of the term it parsed), the per-term parse and
/// print-back are skipped except for every 4096th record (every record in tests) to catch a writer regression. When it is
/// not set (SPARQL update, quads, graph names, a snapshot copy), every record gets the full `Term` check, in release too.
fn read_legacy_raw(input: &mut std::io::BufReader<File>, text: &mut Vec<u8>, index: u64, validated_input: bool) -> io::Result<u64> {
    use std::io::Read;
    let mut header = [0u8; 16];
    input.read_exact(&mut header)?;
    let id = u64::from_le_bytes(header[..8].try_into().unwrap());
    if id == 0 {
        return Err(bad("zero dictionary ID"));
    }
    let len = usize::try_from(u64::from_le_bytes(header[8..].try_into().unwrap())).map_err(|_| bad("dictionary term length"))?;
    if len > MAX_TERM {
        return Err(bad("dictionary term too long"));
    }
    text.resize(len, 0);
    input.read_exact(text)?;
    if text.contains(&0) {
        return Err(bad("invalid dictionary text"));
    }
    let str_text = std::str::from_utf8(text).map_err(|_| bad("invalid dictionary UTF-8"))?;
    if needs_full_parse(validated_input, index, cfg!(test)) {
        let term: Term = str_text.parse().map_err(|_| bad("invalid dictionary term"))?;
        if term.to_string().as_bytes() != &text[..] {
            return Err(bad("noncanonical dictionary term"));
        }
    }
    Ok(id)
}
/// Unified conversion for a legacy dictionary already in strictly increasing term-text order (the external build
/// writes it that way). Term text starts with `"` (literal), `<` (IRI) or `_` (blank node), so each kind is one
/// contiguous run of the file. The unified file wants ID order, which is kind 1, 2, 3 and, inside a kind, the same
/// text order: the runs are read back in that order. No sort is involved; `write_index` rejects any term that
/// breaks the order or its kind.
pub(super) fn convert_unified(dir: &Path, validated_input: bool) -> io::Result<[u8; 32]> {
    use std::io::{BufReader, Read, Seek, SeekFrom};
    let legacy = dir.join("dictionary");
    let (mut input, count) = open_legacy(&legacy)?;
    // Pass 1: where each kind's run starts and how many records it holds; every kind must be one run.
    let mut runs: Vec<(u64, u64, u64)> = Vec::new(); // (kind, byte offset, records)
    let mut offset = 16u64;
    let mut text = Vec::new();
    for n in 0..count {
        let at = offset;
        let id = read_legacy_raw(&mut input, &mut text, n, validated_input)?;
        offset += 16 + text.len() as u64;
        let kind = id_kind(id);
        if text_kind(&text) != Some(kind) {
            return Err(bad("dictionary term disagrees with its kind"));
        }
        match runs.last_mut() {
            Some(run) if run.0 == kind => run.2 += 1,
            _ => {
                if runs.iter().any(|r| r.0 == kind) {
                    return Err(bad("dictionary kinds are not contiguous"));
                }
                runs.push((kind, at, 1));
            }
        }
    }
    let mut extra = [0u8; 1];
    if input.read(&mut extra)? != 0 {
        return Err(bad("dictionary trailing bytes"));
    }
    runs.sort_by_key(|r| r.0);
    // Pass 2: the runs in kind (ID) order.
    struct Unified {
        input: BufReader<File>,
        runs: std::vec::IntoIter<(u64, u64, u64)>,
        left: u64,
        failed: bool,
    }
    impl Iterator for Unified {
        type Item = io::Result<(u64, Vec<u8>)>;
        fn next(&mut self) -> Option<Self::Item> {
            if self.failed {
                return None;
            }
            while self.left == 0 {
                let (_, at, n) = self.runs.next()?;
                if let Err(e) = self.input.seek(SeekFrom::Start(at)) {
                    self.failed = true;
                    return Some(Err(e));
                }
                self.left = n;
            }
            self.left -= 1;
            let mut text = Vec::new();
            // Pass 1 already checked every record (fully when the input was not validated, sampled otherwise), so pass 2
            // passes a constant index and `true`: it re-reads for the unified writer, not to validate.
            match read_legacy_raw(&mut self.input, &mut text, 1, true) {
                Ok(id) => Some(Ok((id, text))),
                Err(e) => {
                    self.failed = true;
                    Some(Err(e))
                }
            }
        }
    }
    let path = dir.join(UNIFIED_FILE);
    write_unified_texts(&path, Unified { input, runs: runs.into_iter(), left: 0, failed: false })?;
    let identity = LazyIndex::open(&path, Order::Unified)?.identity();
    std::fs::remove_file(&legacy)?;
    Ok(identity)
}

/// Convert a freshly written legacy dictionary into two immutable indexes.
/// Caller owns manifest publication and scratch directory durability.
pub(super) fn convert_legacy(dir: &Path) -> io::Result<([u8; 32], [u8; 32])> {
    use super::external_sort::ExternalSort;
    use std::io::Read;
    let (mut input, count) = open_legacy(&dir.join("dictionary"))?;
    let mut by_term = ExternalSort::new(dir, 128 * 1024 * 1024, TERM_RECORD_MAX)?;
    let mut by_id = ExternalSort::new(dir, 128 * 1024 * 1024, ID_RECORD_MAX)?;
    for _ in 0..count {
        let (id, text, _) = read_legacy_record(&mut input)?;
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
        LazyIndex::open(&term_path, Order::Term)?.identity(),
        LazyIndex::open(&id_path, Order::Id)?.identity(),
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
    fn rows() -> Arc<Vec<(TermId, Term)>> { Arc::new(Vec::new()) }

    #[test]
    fn budget_is_never_exceeded_and_full_shards_admit_about_one_in_four() {
        let mut c = Cache::new(3);
        for i in 0..10 { c.insert((7, i), &rows(), 10, 100).unwrap(); }
        assert_eq!((c.used, c.keys.len()), (100, 10), "a shard with room admits every miss");
        let mut admitted = 0;
        for i in 10..4010 {
            let before = c.entries.contains_key(&(7, i));
            assert!(!before);
            c.insert((7, i), &rows(), 10, 100).unwrap();
            admitted += u32::from(c.entries.contains_key(&(7, i)));
            assert!(c.used <= 100 && c.keys.len() == c.entries.len());
            for (pos, key) in c.keys.iter().enumerate() { assert_eq!(c.entries[key].pos, pos) }
        }
        assert!((850..=1150).contains(&admitted), "admitted {admitted} of 4000, expected about 1000");
        assert_eq!(c.insert((7, 99_999), &rows(), 101, 100).unwrap(), 0, "a block larger than the shard is never cached");
    }

    #[test]
    fn a_second_miss_on_a_rejected_block_is_admitted_and_one_shot_passes_stay_at_one_in_four() {
        let mut c = Cache::new(5);
        for i in 0..10 { c.insert((7, i), &rows(), 10, 100).unwrap(); }
        // A repeated set of 40 blocks into a full shard: every block is resident after its second miss at the latest.
        for _ in 0..2 { for i in 100..140 { c.insert((7, i), &rows(), 10, 100).unwrap(); } }
        let resident = (100..140).filter(|i| c.entries.contains_key(&(7, *i))).count();
        assert!(resident >= 10 - 1, "the shard holds 10 blocks and they are now the repeated ones: {resident}");
        // Single misses on fresh keys are still admitted about one time in four.
        let mut admitted = 0;
        for i in 1000..5000 { c.insert((7, i), &rows(), 10, 100).unwrap(); admitted += u32::from(c.entries.contains_key(&(7, i))); }
        assert!((850..=1150).contains(&admitted), "admitted {admitted} of 4000");
        assert!(c.ghost.len() <= GHOST_MIN.max(c.keys.len() * GHOST_PER_RESIDENT));
        assert!(c.ghost_order.len() <= 4 * GHOST_MIN, "ghost queue stays bounded: {}", c.ghost_order.len());
        c.clear();
        assert!(c.ghost.is_empty() && c.ghost_order.is_empty());
    }

    #[test]
    fn a_referenced_block_survives_an_eviction_sample_sweep() {
        let mut c = Cache::new(0);
        for i in 0..8 { c.insert((7, i), &rows(), 10, 80).unwrap(); }
        assert!(c.get((7, 0)).is_some());
        // Every resident except block 0 is unreferenced, so one eviction never picks block 0 unless all eight
        // samples land on it, in which case its bit is cleared and it is the fallback victim.
        let mut survived = 0;
        for trial in 0..200 {
            let mut d = Cache::new(trial);
            for i in 0..8 { d.insert((7, i), &rows(), 10, 80).unwrap(); }
            d.get((7, 0));
            d.used -= d.evict_one().unwrap();
            survived += u32::from(d.entries.contains_key(&(7, 0)));
        }
        assert!(survived >= 199, "referenced block evicted in {} of 200 sweeps", 200 - survived);
    }

    #[test]
    fn a_pool_release_counts_its_evictions_without_tracing() {
        let mut c = Cache::new(5);
        for i in 0..10 { c.insert((6, i), &rows(), 10, 100).unwrap(); }
        let before = crate::disk_index::io_totals()[crate::disk_index::IO_EVICTIONS];
        // What `Evictable::release` and `repay` do for each shard when the pool takes cache back.
        assert_eq!(c.release(35), 40);
        let after = crate::disk_index::io_totals()[crate::disk_index::IO_EVICTIONS];
        assert!(after - before >= 4, "four 10-byte blocks evicted, counted with tracing off");
    }

    /// Every resident block held by a reader (here all entries share one `Arc`, as a caller holding the rows can make
    /// them): nothing can be evicted, so a new block is not placed, nothing is evicted and the budget holds.
    #[test]
    fn a_shard_whose_blocks_are_all_held_refuses_admission_cleanly() {
        let mut c = Cache::new(5);
        // A reader holds every resident block's rows (its own clones of the cached Arcs).
        let held: Vec<_> = (0..10).map(|_| rows()).collect();
        for (i, r) in held.iter().enumerate() { c.place((7, i), r, 10, 100).unwrap(); }
        assert_eq!(c.used, 100);
        let before = c.keys.len();
        assert_eq!(c.place((7, 500), &rows(), 10, 100).unwrap(), 0, "nothing evicted");
        assert!(!c.entries.contains_key(&(7, 500)), "the new block is not placed");
        assert_eq!((c.used, c.keys.len()), (100, before), "the budget holds and the residents stay");
        assert_eq!(c.release(50), 0, "a pool release frees nothing held");
        drop(held);
        assert_eq!(c.release(50), 50, "once the reader drops them they go");
    }

    /// Every resident entry aliasing one `Arc` (a caller that places the same rows under many keys): all stay held as
    /// long as the alias does, so a new block is refused cleanly, nothing is evicted and the budget holds.
    #[test]
    fn entries_aliasing_one_arc_refuse_admission_cleanly() {
        let mut c = Cache::new(5);
        let shared = rows();
        for i in 0..10 { c.place((7, i), &shared, 10, 100).unwrap(); }
        drop(shared);
        assert_eq!(c.place((7, 500), &rows(), 10, 100).unwrap(), 0, "nothing evicted");
        assert!(!c.entries.contains_key(&(7, 500)) && c.used == 100, "refused, and the budget holds");
        assert_eq!(c.release(50), 0, "a pool release frees nothing that is held");
    }

    #[test]
    fn clear_resets_contents_and_the_generator() {
        let mut c = Cache::new(5);
        for i in 0..50 { c.insert((6, i), &rows(), 10, 100).unwrap(); }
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
        entries: HashMap<(usize, usize), (Arc<Vec<(TermId, Term)>>, usize)>,
        order: VecDeque<(usize, usize)>,
        used: usize,
    }
    impl OldCache {
        fn get(&self, key: (usize, usize)) -> Option<Arc<Vec<(TermId, Term)>>> {
            self.entries.get(&key).map(|(v, _)| Arc::clone(v))
        }
    }
    #[test]
    #[ignore]
    fn b2_hit_path() {
        const BLOCKS: usize = 3_400; // ~54,231 Q9 blocks / 16 shards
        const LOOKUPS: usize = 2_000_000;
        let rows = Arc::new(Vec::new());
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

    /// Gate D item 3 (Kaiming 33733518): the miss path into a full shard. Old: FIFO pop_front + remove + insert (the
    /// pre-B2 code path). New: `Cache::insert` with admission coin and 8-sample reference-bit sweep. Every lookup is a
    /// miss on a key not resident; both shards are full at the same capacity. Reports ns per miss (cache bookkeeping
    /// only; the decode a miss also pays is excluded and measured separately in a38).
    #[test]
    #[ignore]
    fn b2_miss_path() {
        const CAP: usize = 3_400;
        const MISSES: usize = 1_000_000;
        let rows = Arc::new(Vec::new());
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

    /// Writes `terms` as a unified dictionary in `format`: each kind's terms in text order, numbered in that order.
    fn unified_index(path: &Path, format: BlockFormat, terms: Vec<Term>) -> (LazyIndex, Vec<(TermId, Term)>) {
        let mut texts: Vec<(u64, String, Term)> =
            terms.into_iter().map(|t| (text_kind(t.to_string().as_bytes()).unwrap(), t.to_string(), t)).collect();
        texts.sort_by(|a, b| (a.0, &a.1).cmp(&(b.0, &b.1)));
        let rows: Vec<(TermId, Term)> = texts.into_iter().enumerate().map(|(i, (k, _, t))| (TermId((k << 60) | (i as u64 + 1)), t)).collect();
        FORMAT_OVERRIDE.with(|c| c.set(Some(format)));
        write_index(path, Order::Unified, rows.iter().cloned().map(Ok)).unwrap();
        FORMAT_OVERRIDE.with(|c| c.set(None));
        (LazyIndex::open(path, Order::Unified).unwrap(), rows)
    }

    /// #167: a block the cache does not admit is walked in place; in every format it hands out exactly the terms the
    /// decoded rows hold, IRIs, blank nodes and plain, tagged, typed and escaped literals alike, and an ID the block
    /// lacks is refused.
    #[test]
    fn walked_blocks_answer_like_decoded_rows() {
        let mut terms: Vec<Term> = (0..600).map(|i| NamedNode::new(format!("http://example.org/r/{i:05}")).unwrap().into()).collect();
        terms.push(NamedNode::new("http://example.org/é").unwrap().into());
        terms.extend((0..40).map(|i| triplelight_rdf::BlankNode::new(format!("b{i}")).unwrap().into()));
        let xsd_int = NamedNode::new("http://www.w3.org/2001/XMLSchema#integer").unwrap();
        terms.extend((0..300).map(|i| Literal::new_simple_literal(format!("plain {i:04} tab\there \"q\" \\ nl\n é")).into()));
        terms.extend([
            Literal::new_language_tagged_literal("hallo", "de").unwrap().into(),
            Literal::new_typed_literal("5", xsd_int).into(),
        ]);
        let dir = std::env::temp_dir().join(format!("rdf-dict-walk-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
            let (index, rows) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
            assert!(index.dir.len() > 3, "several blocks");
            for block in 0..index.dir.len() {
                let bytes = index.read_verified(block, None).unwrap();
                let (decoded, _) = index.rows_of(block, &bytes).unwrap();
                let requests: Vec<_> = decoded.iter().enumerate().map(|(p, (id, _))| (block, p, *id)).collect();
                let mut walked = vec![None; decoded.len()];
                index.walk_block(block, &bytes, &requests, &mut |p, t| walked[p] = Some(t.into_owned())).unwrap();
                assert_eq!(walked, decoded.iter().map(|(_, t)| Some(t.clone())).collect::<Vec<_>>(), "{format:?} block {block}");
                let absent = TermId(decoded.last().unwrap().0 .0 + 1);
                assert!(index.walk_block(block, &bytes, &[(block, 0, absent)], &mut |_, _| {}).is_err(), "{format:?} block {block}");
            }
            // The output path, whatever the cache admits, resolves every ID to its term.
            let ids: Vec<TermId> = rows.iter().map(|(id, _)| *id).rev().collect();
            let mut got = vec![None; ids.len()];
            index.with_ids(&ids, &mut |p, t| got[p] = Some(t.into_owned())).unwrap();
            assert_eq!(got, rows.iter().rev().map(|(_, t)| Some(t.clone())).collect::<Vec<_>>(), "{format:?}");
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// #177: a sealed dictionary's walk (`walk_sealed`, which parses only requested terms) hands out exactly what
    /// `walk_block` and the decoded rows do, in every format, for every term including the first and last of each block
    /// and the longest literal; refuses an ID the block lacks; and fails the same way on a truncated or reordered block.
    #[test]
    fn sealed_walk_answers_and_fails_like_the_full_walk() {
        let mut terms: Vec<Term> = (0..600).map(|i| NamedNode::new(format!("http://example.org/r/{i:05}")).unwrap().into()).collect();
        terms.extend((0..40).map(|i| triplelight_rdf::BlankNode::new(format!("b{i}")).unwrap().into()));
        terms.extend((0..300).map(|i| Literal::new_simple_literal(format!("plain {i:04} tab\there \"q\" \\ nl\n é")).into()));
        terms.push(Literal::new_simple_literal("x".repeat(20_000)).into());
        terms.push(Literal::new_language_tagged_literal("hallo", "de").unwrap().into());
        let dir = std::env::temp_dir().join(format!("rdf-dict-sealed-walk-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
            let (index, _) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
            for block in 0..index.dir.len() {
                let bytes = index.read_verified(block, None).unwrap();
                let (decoded, _) = index.rows_of(block, &bytes).unwrap();
                let requests: Vec<_> = decoded.iter().enumerate().map(|(p, (id, _))| (block, p, *id)).collect();
                let mut walked = vec![None; decoded.len()];
                index.walk_sealed(block, &bytes, &requests, &mut |p, t| walked[p] = Some(t.into_owned())).unwrap();
                assert_eq!(walked, decoded.iter().map(|(_, t)| Some(t.clone())).collect::<Vec<_>>(), "{format:?} block {block}");
                for one in [0, decoded.len() - 1] {
                    let mut got = None;
                    index.walk_sealed(block, &bytes, &[(block, 0, decoded[one].0)], &mut |_, t| got = Some(t.into_owned())).unwrap();
                    assert_eq!(got.as_ref(), Some(&decoded[one].1), "{format:?} block {block} term {one}");
                }
                let absent = TermId(decoded.last().unwrap().0 .0 + 1);
                assert!(index.walk_sealed(block, &bytes, &[(block, 0, absent)], &mut |_, _| {}).is_err());
                // A block cut short, and a block offered as its neighbour's (wrong order against the directory), fail
                // on both walks with the same message.
                let first = &[(block, 0, decoded[0].0)];
                let cut = &bytes[..bytes.len() - 1];
                let full = index.walk_block(block, cut, first, &mut |_, _| {}).map_err(|e| e.to_string());
                let sealed = index.walk_sealed(block, cut, first, &mut |_, _| {}).map_err(|e| e.to_string());
                assert!(full.is_err() && full == sealed, "{format:?} block {block}: {full:?} vs {sealed:?}");
                if block + 1 < index.dir.len() {
                    let full = index.walk_block(block + 1, &bytes, first, &mut |_, _| {}).map_err(|e| e.to_string());
                    let sealed = index.walk_sealed(block + 1, &bytes, first, &mut |_, _| {}).map_err(|e| e.to_string());
                    assert!(full.is_err() && full == sealed, "{format:?} block {block}+1: {full:?} vs {sealed:?}");
                }
            }
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// #177 (Jianlin d7b22f80): the checksum-valid block with an invalid unrequested term now fails the seal's full
    /// check, so no sealed base can hold it; the sealed walk itself, which trusts the seal, does not parse that term.
    #[test]
    fn an_invalid_unrequested_term_fails_the_seal() {
        let mut terms: Vec<Term> = (0..10).map(|i| NamedNode::new(format!("http://example.org/{i}")).unwrap().into()).collect();
        terms.push(NamedNode::new_unchecked("http://example.org/not an iri").into());
        let dir = std::env::temp_dir().join(format!("rdf-dict-seal-bad-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
            let (index, rows) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
            assert!(index.seal_verify().is_err(), "{format:?}");
            let bytes = index.read_verified(0, None).unwrap();
            assert!(index.walk_sealed(0, &bytes, &[(0, 0, rows[0].0)], &mut |_, _| {}).is_ok(), "{format:?}");
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// #167, Jianlin 100f4a05: a checksum-valid block holding an invalid term fails to load on both paths, even when
    /// only a valid term of it is requested.
    #[test]
    fn an_invalid_unrequested_term_fails_the_walk_and_the_decode() {
        let mut terms: Vec<Term> = (0..10).map(|i| NamedNode::new(format!("http://example.org/{i}")).unwrap().into()).collect();
        terms.push(NamedNode::new_unchecked("http://example.org/not an iri").into());
        let dir = std::env::temp_dir().join(format!("rdf-dict-walk-bad-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
            let (index, rows) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
            let bytes = index.read_verified(0, None).unwrap();
            assert!(index.rows_of(0, &bytes).is_err(), "{format:?}");
            assert!(index.walk_block(0, &bytes, &[(0, 0, rows[0].0)], &mut |_, _| {}).is_err(), "{format:?}");
            assert!(index.with_ids(&[rows[0].0], &mut |_, _| {}).is_err(), "{format:?}");
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
