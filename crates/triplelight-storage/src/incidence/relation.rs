//! Lazy read-only access to aligned object-star predicates in TLSEG001.
//! The caller pins an immutable snapshot. Structure checks detect malformed
//! data and ordinary concurrent changes, but do not authenticate a graph.
mod runs;
mod weighted;
pub(super) use runs::RunMode;

use crate::model::{TermId, id_tag};
use std::{
    fs::File,
    io::{self, BufRead, BufReader, Read, Seek, SeekFrom, Take},
    ops::Range,
    os::unix::fs::FileExt,
    path::Path,
    sync::{Condvar, Mutex, OnceLock},
    time::{Duration, SystemTime},
};

const FILE_BYTES: u64 = 10_000_000_000;
const GRAPH_ROWS: u64 = 1_300_000_000;
const PREDICATES: u64 = 100_000;
const SEGMENT_ROWS: u64 = 300_000_000;
const SEGMENT_BYTES: u64 = 3 << 30;
const REFILL: usize = 64 << 10;
const RECORD: u64 = 32;
const FOOTER: u64 = u64::from_le_bytes(*b"TLSEG001");
const IMAGE: u64 = u64::from_le_bytes(*b"TLRECT02");

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

fn check(ok: bool, reason: &'static str) -> io::Result<()> {
    if ok { Ok(()) } else { Err(invalid(reason)) }
}

fn header<const N: usize>(input: &mut impl Read) -> io::Result<[u64; N]> {
    let mut bytes = [[0; 8]; N];
    input.read_exact(bytes.as_flattened_mut())?;
    Ok(bytes.map(u64::from_le_bytes))
}

// Poll by logical position too. Unit and constant runs can represent
// hundreds of millions of values without another physical read.
#[inline]
fn checkpoint(i: usize, poll: &dyn Fn()) {
    if i != 0 && i.is_multiple_of(4096) {
        poll();
    }
}

type Frame = io::Result<Box<Relation>>;

// A cancellation hook may be supplied by a caller. A recursive cold
// read from it could wait on its own frame, or form a cycle with a
// different loader. Track just cold initialization on this thread.
// Warm hits don't need a guard. Unwinding cancels the scope too.
thread_local! {
    static INITIALIZING: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

struct ColdRead;

impl ColdRead {
    fn enter() -> io::Result<Self> {
        if INITIALIZING.replace(true) {
            return Err(io::Error::new(
                io::ErrorKind::WouldBlock,
                "recursive cold incidence read",
            ));
        }
        Ok(Self)
    }
}

impl Drop for ColdRead {
    fn drop(&mut self) {
        INITIALIZING.set(false);
    }
}

struct Entry {
    id: u64,
    rows: u64,
    offset: u64,
    bytes: u64,
    // Cache failures as well. An invalid frame cannot cause a repeated
    // multi-gigabyte read on every query against the pinned snapshot.
    value: OnceLock<Frame>,
    loading: Mutex<bool>,
    ready: Condvar,
    #[cfg(test)]
    waited: std::sync::atomic::AtomicBool,
}

// Return the initializer role even when a query's cancellation callback
// unwinds. OnceLock then remains empty, whereas an I/O error is a value.
struct Loading<'a>(&'a Mutex<bool>, &'a Condvar);

impl Drop for Loading<'_> {
    fn drop(&mut self) {
        *self.0.lock().unwrap() = false;
        self.1.notify_all();
    }
}

impl Entry {
    // Only the owner enters OnceLock's blocking initializer. Neither the
    // owner nor waiters hold the coordination lock across a callback.
    #[cold]
    fn initialize(&self, poll: &dyn Fn(), load: impl FnOnce() -> Frame) -> &Frame {
        loop {
            let mut busy = self.loading.lock().unwrap();
            if let Some(frame) = self.value.get() {
                return frame;
            }
            if !*busy {
                *busy = true;
                drop(busy);
                let _owner = Loading(&self.loading, &self.ready);
                return self.value.get_or_init(load);
            }
            drop(
                self.ready
                    .wait_timeout(busy, Duration::from_millis(2))
                    .unwrap(),
            );
            #[cfg(test)]
            self.waited
                .store(true, std::sync::atomic::Ordering::Relaxed);
            poll();
        }
    }
}

pub(super) struct Table {
    file: File,
    bytes: u64,
    modified: SystemTime,
    entries: Vec<Entry>,
    rows: u64,
}

impl Table {
    #[cfg(test)]
    pub(super) fn waited(&self, i: usize) -> bool {
        self.entries[i]
            .waited
            .load(std::sync::atomic::Ordering::Relaxed)
    }

    pub(super) fn open(path: &Path) -> io::Result<Self> {
        check(usize::BITS == 64, "incidence reader requires a 64-bit host")?;
        let mut file = File::open(path)?;
        let meta = file.metadata()?;
        let bytes = meta.len();
        let modified = meta.modified()?;
        check(
            meta.is_file() && (RECORD..=FILE_BYTES).contains(&bytes),
            "invalid segment file size or type",
        )?;
        file.seek(SeekFrom::Start(bytes - RECORD))?;
        let [magic, count, rows, start] = header(&mut file)?;
        check(
            magic == FOOTER
                && count <= PREDICATES
                && count <= rows
                && rows <= GRAPH_ROWS
                && start <= bytes
                && bytes - start == (count + 1) * RECORD,
            "invalid segment footer",
        )?;

        file.seek(SeekFrom::Start(start))?;
        let mut directory = BufReader::new(&mut file);
        let mut entries = Vec::<Entry>::new();
        entries
            .try_reserve_exact(count as usize)
            .map_err(io::Error::other)?;
        let (mut end, mut total) = (0, 0);
        for _ in 0..count {
            let [id, n, offset, len] = header(&mut directory)?;
            check(
                id_tag::of(TermId(id)) == id_tag::IRI,
                "invalid predicate ID",
            )?;
            check(
                entries.last().is_none_or(|e| e.id < id)
                    && (1..=SEGMENT_ROWS).contains(&n)
                    && n <= rows - total,
                "invalid predicate order or row count",
            )?;
            // Aligned stars have 56 header bytes and eight 24-byte column
            // headers. At most five columns carry payload in this layout.
            check(
                offset == end
                    && len.is_multiple_of(8)
                    && (248..=248 + 40 * n).contains(&len)
                    && len <= SEGMENT_BYTES
                    && len <= start - end,
                "invalid segment extent",
            )?;
            entries.push(Entry {
                id,
                rows: n,
                offset,
                bytes: len,
                value: OnceLock::new(),
                loading: Mutex::new(false),
                ready: Condvar::new(),
                #[cfg(test)]
                waited: std::sync::atomic::AtomicBool::new(false),
            });
            end += len;
            total += n;
        }
        check(
            total == rows && end == start,
            "segment directory does not cover graph",
        )?;
        let table = Self {
            file,
            bytes,
            modified,
            entries,
            rows,
        };
        table.check_file()?;
        Ok(table)
    }

    pub(super) fn len(&self) -> usize {
        self.entries.len()
    }
    pub(super) fn rows(&self) -> u64 {
        self.rows
    }
    pub(super) fn predicate(&self, i: usize) -> u64 {
        self.entries[i].id
    }
    pub(super) fn cardinality(&self, i: usize) -> u64 {
        self.entries[i].rows
    }
    pub(super) fn find(&self, predicate: u64) -> Option<usize> {
        self.entries
            .binary_search_by_key(&predicate, |entry| entry.id)
            .ok()
    }

    // A first access checks and retains the whole packed predicate. Both
    // directions share its extent. No external donor blocks are necessary.
    pub(super) fn profile(
        &self,
        predicate: u64,
    ) -> Option<triplelight_core::storage::PrefixProfile> {
        use triplelight_core::storage::{Encoding, PrefixProfile};
        let e = &self.entries[self.find(predicate)?];
        Some(PrefixProfile::new(
            Encoding::Packed,
            (e.rows, e.rows),
            1,
            e.rows,
            e.bytes,
            0,
            false,
            false,
        ))
    }

    #[cfg(test)]
    pub(super) fn initialized_frames(&self) -> usize {
        self.entries
            .iter()
            .filter(|e| e.value.get().is_some())
            .count()
    }

    #[inline]
    pub(super) fn get(&self, i: usize) -> io::Result<&Relation> {
        self.get_checked(i, &|| {})
    }

    pub(super) fn get_checked(&self, i: usize, poll: &dyn Fn()) -> io::Result<&Relation> {
        let entry = self
            .entries
            .get(i)
            .ok_or_else(|| invalid("unknown predicate index"))?;
        let value = match entry.value.get() {
            Some(frame) => frame,
            None => {
                let _scope = ColdRead::enter()?;
                entry.initialize(poll, || self.load(entry, poll).map(Box::new))
            }
        };
        match value {
            Ok(relation) => Ok(relation),
            Err(err) => Err(io::Error::new(err.kind(), err.to_string())),
        }
    }

    fn check_file(&self) -> io::Result<()> {
        let meta = self.file.metadata()?;
        check(
            meta.len() == self.bytes && meta.modified()? == self.modified,
            "segment file changed",
        )
    }

    fn load(&self, entry: &Entry, poll: &dyn Fn()) -> io::Result<Relation> {
        poll();
        self.check_file()?;
        let source = Window {
            file: &self.file,
            poll,
            at: entry.offset,
            end: entry.offset + entry.bytes,
        };
        // The window bounds physical prefetch. Take accounts separately for
        // the unconsumed bytes still available inside the buffered frame.
        let cap = REFILL.min(entry.bytes as usize);
        let mut input = BufReader::with_capacity(cap, source).take(entry.bytes);
        let relation = Relation::read(&mut input, entry, poll)?;
        check(input.limit() == 0, "trailing predicate bytes")?;
        self.check_file()?;
        poll();
        Ok(relation)
    }
}

// Positional reads share the pinned descriptor without a shared seek
// position. A blocked read on another frame cannot block this poll.
struct Window<'a> {
    file: &'a File,
    poll: &'a dyn Fn(),
    at: u64,
    end: u64,
}

impl Read for Window<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let n = buf.len().min(REFILL).min((self.end - self.at) as usize);
        if n == 0 {
            return Ok(0);
        }
        (self.poll)();
        let read = self.file.read_at(&mut buf[..n], self.at)?;
        self.at += read as u64;
        Ok(read)
    }
}

// All offsets are into compressed, little-endian 64-bit words. No decoded
// column or inverse is ever allocated. Directory lengths and word counts
// are checked against the current extent before reserving memory.
struct Column {
    n: usize,
    base: u64,
    code: usize,
    pages: Vec<[u64; 2]>,
    words: Vec<u64>,
}

impl Column {
    fn read(
        input: &mut Take<impl BufRead>,
        expected: usize,
        optional: bool,
        poll: &dyn Fn(),
    ) -> io::Result<Self> {
        let [count, base, code] = header(input)?;
        let n = count as usize;
        check(
            (n == expected || (optional && n == 0)) && (n != 0 || (base == 0 && code == 0)),
            "wrong packed column length",
        )?;
        let code = code as usize;
        let mut pages = Vec::new();
        let size = match code {
            0..=64 => (n * code).div_ceil(64),
            65 => {
                check(
                    n >= 2 && base.checked_add((n - 1) as u64).is_some(),
                    "invalid unit column",
                )?;
                0
            }
            134..=138 => {
                let page_len = 1usize << (code - 128);
                let count = n.div_ceil(page_len);
                let available = input.limit() / 8;
                let directory = 2 * count as u64;
                check(
                    directory <= available && base <= available - directory,
                    "short packed page directory or payload",
                )?;
                pages.try_reserve_exact(count).map_err(io::Error::other)?;
                let mut offset = 0usize;
                for page in 0..count {
                    let [start, meta] = header(input)?;
                    let width = (meta & 127) as usize;
                    check(
                        width <= 64 && meta >> 8 == offset as u64,
                        "invalid page width or offset",
                    )?;
                    offset += ((n - page * page_len).min(page_len) * width).div_ceil(64);
                    pages.push([start, meta]);
                }
                check(offset as u64 == base, "wrong packed page length")?;
                offset
            }
            _ => return Err(invalid("unknown column codec")),
        };
        let words = payload(input, size)?;
        if code <= 64 {
            frame(&words, n, base, code, 0, poll)?;
        } else if code != 65 {
            let page_len = 1usize << (code - 128);
            for (page, &[start, meta]) in pages.iter().enumerate() {
                checkpoint(page * page_len, poll);
                let at = (meta >> 8) as usize;
                frame(
                    &words[at..],
                    (n - page * page_len).min(page_len),
                    start,
                    (meta & 127) as usize,
                    (meta >> 7) & 1,
                    poll,
                )?;
            }
        }
        Ok(Self {
            n,
            base,
            code,
            pages,
            words,
        })
    }

    #[inline]
    fn at(&self, i: usize) -> u64 {
        debug_assert!(i < self.n);
        match self.code {
            0..=64 => self.base + field(&self.words, i, self.code),
            65 => self.base + i as u64,
            _ => {
                let shift = self.code - 128;
                let [base, meta] = self.pages[i >> shift];
                let j = i & ((1 << shift) - 1);
                let offset = (meta >> 8) as usize;
                base + ((meta >> 7) & 1) * j as u64
                    + field(&self.words[offset..], j, (meta & 127) as usize)
            }
        }
    }

    // Only called on a validated, sorted key stream.
    fn lower(&self, key: u64) -> usize {
        if self.code == 65 {
            return key.saturating_sub(self.base).min(self.n as u64) as usize;
        }
        if key <= self.at(0) {
            return 0;
        }
        if key > self.at(self.n - 1) {
            return self.n;
        }
        partition(0..self.n, |i| self.at(i) < key)
    }

    // Exponential probing gives constant work on singleton groups and
    // logarithmic work when one subject has many objects.
    fn after(&self, start: usize, key: u64) -> usize {
        let mut lo = start + 1;
        let mut step = 1;
        while lo < self.n && self.at(lo) == key {
            let high = (lo + step).min(self.n);
            if high == self.n || self.at(high) != key {
                return partition(lo + 1..high, |i| self.at(i) == key);
            }
            lo = high + 1;
            step *= 2;
        }
        lo
    }

    fn identity(&self, start: u64, poll: &dyn Fn()) -> bool {
        if self.code == 65 {
            self.base == start
        } else {
            (0..self.n).all(|i| {
                checkpoint(i, poll);
                self.at(i) == start + i as u64
            })
        }
    }
}

fn payload(input: &mut Take<impl BufRead>, n: usize) -> io::Result<Vec<u64>> {
    check(n as u64 <= input.limit() / 8, "short packed column")?;
    let mut out = Vec::new();
    out.try_reserve_exact(n).map_err(io::Error::other)?;
    while out.len() < n {
        let window = match input.fill_buf() {
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            result => result?,
        };
        let words = window.as_chunks::<8>().0;
        let take = words.len().min(n - out.len());
        if take == 0 {
            let [word] = header(input)?;
            out.push(word);
        } else {
            out.extend(words[..take].iter().copied().map(u64::from_le_bytes));
            input.consume(8 * take);
        }
    }
    Ok(out)
}

#[inline]
fn field(words: &[u64], i: usize, width: usize) -> u64 {
    if width == 0 {
        return 0;
    }
    let bit = i * width;
    let (w, k) = (bit / 64, bit % 64);
    let mut value = words[w] >> k;
    if k + width > 64 {
        value |= words[w + 1] << (64 - k);
    }
    value & (u64::MAX >> (64 - width))
}

fn frame(
    words: &[u64],
    n: usize,
    base: u64,
    width: usize,
    step: u64,
    poll: &dyn Fn(),
) -> io::Result<()> {
    let last = step * n.saturating_sub(1) as u64;
    let high = base
        .checked_add(last)
        .ok_or_else(|| invalid("packed base overflow"))?;
    if width == 0 {
        return Ok(());
    }
    let bits = n * width;
    if !bits.is_multiple_of(64) {
        check(
            words[bits / 64] >> (bits % 64) == 0,
            "nonzero frame padding",
        )?;
    }
    // A mathematically safe range needs no per-element overflow checks.
    // Still require the minimal base and width for every page.
    let safe = high.checked_add(u64::MAX >> (64 - width)).is_some();
    let mut zero = false;
    let mut full = false;
    for i in 0..n {
        checkpoint(i, poll);
        let delta = field(words, i, width);
        zero |= delta == 0;
        full |= delta >> (width - 1) != 0;
        if !safe {
            check(
                delta <= u64::MAX - base - step * i as u64,
                "packed value overflow",
            )?;
        } else if zero && full {
            return Ok(());
        }
    }
    check(zero && full, "noncanonical frame")
}

fn partition(range: Range<usize>, mut before: impl FnMut(usize) -> bool) -> usize {
    let (mut lo, mut hi) = (range.start, range.end);
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if before(mid) { lo = mid + 1 } else { hi = mid }
    }
    lo
}

/// One predicate in two physical orders sharing the same memberships.
/// Subject rows are sorted by (subject, object ordinal). The inverse maps
/// POS ranks back to those rows and ends delimit the object runs.
pub(super) struct Relation {
    subjects: Column,
    ordinals: Column,
    ends: Column,
    inverse: Column,
    objects: Column,
}

impl Relation {
    fn read(input: &mut Take<impl BufRead>, entry: &Entry, poll: &dyn Fn()) -> io::Result<Self> {
        let [magic, parts, count, id, rows, groups, mode] = header(input)?;
        check(
            magic == IMAGE
                && parts == 1
                && count == entry.rows
                && rows == count
                && id == entry.id
                && (1..=rows).contains(&groups)
                && mode == 3,
            "invalid aligned predicate header",
        )?;
        let (n, g) = (rows as usize, groups as usize);
        let mut column = |count, optional| Column::read(input, count, optional, poll);
        let relation = Self {
            subjects: column(n, false)?,
            ordinals: column(n, false)?,
            ends: column(g, false)?,
            inverse: column(n, true)?,
            objects: column(g, false)?,
        };
        // The object memberships must be the canonical singleton directory.
        // Verify the three redundant columns and discard them.
        check(
            column(g, false)?.identity(0, poll)
                && column(g, false)?.identity(1, poll)
                && column(0, false)?.n == 0,
            "misaligned object stars",
        )?;
        relation.validate(poll)?;
        Ok(relation)
    }

    fn validate(&self, poll: &dyn Fn()) -> io::Result<()> {
        let groups = self.objects.n;
        let mut last = (0, 0);
        let mut monotone = true;
        for row in 0..self.len() {
            checkpoint(row, poll);
            let pair = (self.subjects.at(row), self.ordinals.at(row));
            check(
                pair.1 < groups as u64 && (row == 0 || last < pair),
                "invalid subject membership",
            )?;
            monotone &= last.1 <= pair.1;
            last = pair;
        }
        check(
            monotone == (self.inverse.n == 0),
            "missing or redundant inverse",
        )?;
        let mut start = 0;
        let mut previous = 0;
        for g in 0..groups {
            checkpoint(g, poll);
            let object = self.objects.at(g);
            check(g == 0 || previous < object, "object keys out of order")?;
            previous = object;
            let end = self.ends.at(g) as usize;
            check(start < end && end <= self.len(), "invalid object run")?;
            if monotone {
                check(
                    self.ordinals.at(start) == g as u64 && self.ordinals.at(end - 1) == g as u64,
                    "incorrect object run",
                )?;
            } else {
                // Strict positions certify distinct slots inside a run.
                // Different runs have disjoint labels. Covering exactly n
                // ranks therefore proves a permutation without a bitmap.
                let mut low = 0;
                for rank in start..end {
                    checkpoint(rank, poll);
                    let slot = self.inverse.at(rank) as usize;
                    check(
                        slot >= low && slot < self.len() && self.ordinals.at(slot) == g as u64,
                        "invalid inverse membership",
                    )?;
                    low = slot + 1;
                }
            }
            start = end;
        }
        // Nonempty sorted keys and contiguous dictionary tags make two
        // endpoint checks sufficient. Payload zero is legal. The caller
        // still authenticates membership in the paired unified dictionary.
        let legal = |keys: &Column, highest| {
            let tags = id_tag::IRI..=highest;
            [0, keys.n - 1]
                .into_iter()
                .all(|i| tags.contains(&id_tag::of(TermId(keys.at(i)))))
        };
        let object_tag = if cfg!(feature = "rdf-12") {
            id_tag::TRIPLE_TERM
        } else {
            id_tag::LITERAL
        };
        check(
            legal(&self.subjects, id_tag::BLANK_NODE),
            "invalid subject ID",
        )?;
        check(legal(&self.objects, object_tag), "invalid object ID")?;
        check(start == self.len(), "incomplete object coverage")
    }

    pub(super) fn len(&self) -> usize {
        self.subjects.n
    }

    #[inline]
    fn slot(&self, rank: usize) -> usize {
        if self.inverse.n == 0 {
            rank
        } else {
            self.inverse.at(rank) as usize
        }
    }

    /// Read one absolute row in POS (true) or PSO (false) order.
    /// Both directions use a constant number of packed-field accesses.
    #[inline]
    pub(super) fn pair(&self, object_first: bool, rank: usize) -> [u64; 2] {
        assert!(rank < self.len(), "incidence rank out of bounds");
        let row = if object_first { self.slot(rank) } else { rank };
        let s = self.subjects.at(row);
        let o = self.objects.at(self.ordinals.at(row) as usize);
        if object_first { [o, s] } else { [s, o] }
    }

    pub(super) fn first_keys(&self, object_first: bool) -> impl Iterator<Item = u64> + '_ {
        let column = if object_first {
            &self.objects
        } else {
            &self.subjects
        };
        let mut next = 0;
        std::iter::from_fn(move || {
            if next == column.n {
                return None;
            }
            let key = column.at(next);
            next = if object_first {
                next + 1
            } else {
                column.after(next, key)
            };
            Some(key)
        })
    }

    fn object_start(&self, ordinal: usize) -> usize {
        if ordinal == 0 {
            0
        } else {
            self.ends.at(ordinal - 1) as usize
        }
    }

    fn object_run(&self, g: usize) -> Range<usize> {
        self.object_start(g)..self.ends.at(g) as usize
    }

    fn first_run(&self, object_first: bool, key: u64) -> Range<usize> {
        if object_first {
            let g = self.objects.lower(key);
            let start = self.object_start(g);
            let end = if g < self.objects.n && self.objects.at(g) == key {
                self.ends.at(g) as usize
            } else {
                start
            };
            start..end
        } else {
            let start = self.subjects.lower(key);
            let end = if start < self.len() && self.subjects.at(start) == key {
                self.subjects.after(start, key)
            } else {
                start
            };
            start..end
        }
    }

    #[inline]
    fn second(&self, object_first: bool, row: usize) -> u64 {
        if object_first {
            self.subjects.at(self.slot(row))
        } else {
            self.objects.at(self.ordinals.at(row) as usize)
        }
    }

    /// Prefix excludes the predicate. Absent keys give an empty range at
    /// their insertion point, including at the beginning and end.
    pub(super) fn range(&self, object_first: bool, prefix: &[u64]) -> Range<usize> {
        match prefix {
            [] => 0..self.len(),
            [a] => self.first_run(object_first, *a),
            [a, b] => {
                let run = self.first_run(object_first, *a);
                let end = run.end;
                let at = partition(run, |i| self.second(object_first, i) < *b);
                let found = at < end && self.second(object_first, at) == *b;
                at..at + usize::from(found)
            }
            _ => self.len()..self.len(),
        }
    }

    /// Absolute lower bound on the next field, capped by the prefix end.
    pub(super) fn seek(&self, object_first: bool, prefix: &[u64], from: u64) -> usize {
        match prefix {
            [] if object_first => self.object_start(self.objects.lower(from)),
            [] => self.subjects.lower(from),
            [key] => partition(self.first_run(object_first, *key), |i| {
                self.second(object_first, i) < from
            }),
            _ => self.range(object_first, prefix).end,
        }
    }
}
