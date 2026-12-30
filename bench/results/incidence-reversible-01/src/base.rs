//! Lazy read-only access to aligned object-star predicates in TLSEG001.
//! The caller pins an immutable snapshot. Structure checks detect malformed
//! data and ordinary concurrent changes, but do not authenticate a graph.
pub(crate) mod whole;
use std::{
    fs::File,
    io::{self, BufRead, BufReader, Read, Seek, SeekFrom, Take},
    path::Path,
    sync::Mutex,
    time::SystemTime,
};

const FILE_BYTES: u64 = 10_000_000_000;
const GRAPH_ROWS: u64 = 1_300_000_000;
const PREDICATES: u64 = 100_000;
const SEGMENT_ROWS: u64 = 300_000_000;
const SEGMENT_BYTES: u64 = 3 << 30;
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

struct Entry {
    id: u64,
    rows: u64,
    offset: u64,
    bytes: u64,
}

pub(super) struct Table {
    file: Mutex<File>,
    bytes: u64,
    modified: SystemTime,
    entries: Vec<Entry>,
    rows: u64,
}

impl Table {
    pub(super) fn open(path: &Path) -> io::Result<Self> {
        Self::open_kind(path, false)
    }
    fn open_kind(path: &Path, held: bool) -> io::Result<Self> {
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
            magic == (if held { whole::HELD } else { FOOTER })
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
                    && ((if held { 216 } else { 248 })..=248 + 40 * n).contains(&len)
                    && len <= SEGMENT_BYTES
                    && len <= start - end,
                "invalid segment extent",
            )?;
            entries.push(Entry {
                id,
                rows: n,
                offset,
                bytes: len,
            });
            end += len;
            total += n;
        }
        check(
            total == rows && end == start,
            "segment directory does not cover graph",
        )?;
        let table = Self {
            file: Mutex::new(file),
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
    pub(super) fn once(&self, i: usize) -> io::Result<Relation> {
        self.load(&self.entries[i])
    }
    pub(super) fn bytes(&self) -> u64 {
        self.bytes
    }

    fn file(&self) -> io::Result<std::sync::MutexGuard<'_, File>> {
        self.file
            .lock()
            .map_err(|_| io::Error::other("segment reader poisoned"))
    }

    fn check_file(&self) -> io::Result<()> {
        let meta = self.file()?.metadata()?;
        check(
            meta.len() == self.bytes && meta.modified()? == self.modified,
            "segment file changed",
        )
    }

    fn load(&self, entry: &Entry) -> io::Result<Relation> {
        self.check_file()?;
        let source = Window {
            table: self,
            at: entry.offset,
            end: entry.offset + entry.bytes,
        };
        // The window bounds physical prefetch. Take accounts separately for
        // the unconsumed bytes still available inside the buffered frame.
        let cap = (64 << 10).min(entry.bytes as usize);
        let mut input = BufReader::with_capacity(cap, source).take(entry.bytes);
        let relation = Relation::read(&mut input, entry)?;
        check(input.limit() == 0, "trailing predicate bytes")?;
        self.check_file()?;
        Ok(relation)
    }
}

// Independent frame cursors share one open file. Only a window refill needs
// the seek lock. Decoding, validation and warm lookups run outside it.
struct Window<'a> {
    table: &'a Table,
    at: u64,
    end: u64,
}

impl Read for Window<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let n = buf.len().min((self.end - self.at) as usize);
        if n == 0 {
            return Ok(0);
        }
        let mut file = self.table.file()?;
        file.seek(SeekFrom::Start(self.at))?;
        let read = file.read(&mut buf[..n])?;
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
    fn read(input: &mut Take<impl BufRead>, expected: usize, optional: bool) -> io::Result<Self> {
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
            frame(&words, n, base, code, 0)?;
        } else if code != 65 {
            let page_len = 1usize << (code - 128);
            for (page, &[start, meta]) in pages.iter().enumerate() {
                let at = (meta >> 8) as usize;
                frame(
                    &words[at..],
                    (n - page * page_len).min(page_len),
                    start,
                    (meta & 127) as usize,
                    (meta >> 7) & 1,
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

    fn identity(&self, start: u64) -> bool {
        if self.code == 65 {
            self.base == start
        } else {
            (0..self.n).all(|i| self.at(i) == start + i as u64)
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
pub(super) fn field(words: &[u64], i: usize, width: usize) -> u64 {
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

fn frame(words: &[u64], n: usize, base: u64, width: usize, step: u64) -> io::Result<()> {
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

/// One predicate in two physical orders sharing the same memberships.
/// Subject rows are sorted by (subject, object ordinal). The inverse maps
/// POS ranks back to those rows and ends delimit the object runs.
pub(super) struct Axes {
    subjects: Column,
    ends: Column,
    objects: Column,
}

pub(super) struct Relation {
    pub(super) axes: Axes,
    ordinals: Column,
    inverse: Column,
}

impl Relation {
    fn read(input: &mut Take<impl BufRead>, entry: &Entry) -> io::Result<Self> {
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
        Self::columns(input, n, g)
    }

    fn columns(input: &mut Take<impl BufRead>, n: usize, g: usize) -> io::Result<Self> {
        let subjects = Column::read(input, n, false)?;
        let ordinals = Column::read(input, n, false)?;
        let ends = Column::read(input, g, false)?;
        let inverse = Column::read(input, n, true)?;
        let objects = Column::read(input, g, false)?;
        let relation = Self {
            axes: Axes {
                subjects,
                ends,
                objects,
            },
            ordinals,
            inverse,
        };
        // The object memberships must be the canonical singleton directory.
        // Verify the three redundant columns and discard them.
        check(
            Column::read(input, g, false)?.identity(0)
                && Column::read(input, g, false)?.identity(1)
                && Column::read(input, 0, false)?.n == 0,
            "misaligned object stars",
        )?;
        relation.validate()?;
        Ok(relation)
    }

    fn validate(&self) -> io::Result<()> {
        let groups = self.axes.objects.n;
        let mut last = (0, 0);
        let mut monotone = true;
        for row in 0..self.len() {
            let pair = (self.axes.subjects.at(row), self.ordinals.at(row));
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
            let object = self.axes.objects.at(g);
            check(g == 0 || previous < object, "object keys out of order")?;
            previous = object;
            let end = self.axes.ends.at(g) as usize;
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
        check(start == self.len(), "incomplete object coverage")
    }

    pub(super) fn len(&self) -> usize {
        self.axes.subjects.n
    }

    #[inline]
    pub(super) fn slot(&self, rank: usize) -> usize {
        if self.inverse.n == 0 {
            rank
        } else {
            self.inverse.at(rank) as usize
        }
    }

    #[inline]
    pub(super) fn label(&self, row: usize) -> usize {
        self.ordinals.at(row) as usize
    }
    pub(super) fn columns_size(&self) -> [usize; 2] {
        [self.ordinals.bytes(), self.inverse.bytes()]
    }
}

impl Column {
    fn bytes(&self) -> usize {
        24 + 16 * self.pages.len() + 8 * self.words.len()
    }
}

impl Axes {
    pub(super) fn len(&self) -> usize {
        self.subjects.n
    }
    pub(super) fn groups(&self) -> usize {
        self.objects.n
    }
    pub(super) fn bytes(&self) -> usize {
        self.subjects.bytes() + self.objects.bytes() + self.ends.bytes()
    }
    #[inline]
    pub(super) fn s(&self, x: usize) -> u64 {
        self.subjects.at(x)
    }
    #[inline]
    pub(super) fn o(&self, g: usize) -> u64 {
        self.objects.at(g)
    }
    #[inline]
    pub(super) fn offset(&self, g: usize) -> usize {
        if g == 0 {
            0
        } else {
            self.ends.at(g - 1) as usize
        }
    }
    #[inline]
    pub(super) fn degree(&self, g: usize) -> usize {
        self.offset(g + 1) - self.offset(g)
    }
    pub(super) fn verify(&self) -> io::Result<()> {
        let mut last = 0;
        for g in 0..self.groups() {
            let end = self.offset(g + 1);
            check(
                self.offset(g) < end && end <= self.len() && (g == 0 || last < self.o(g)),
                "axis order",
            )?;
            last = self.o(g);
        }
        check(self.offset(self.groups()) == self.len(), "axis coverage")
    }
}

// Low-cardinality test oracle, including nonconsecutive full-width identifiers.
#[cfg(test)]
pub(super) fn make(mut pairs: Vec<(u64, u64)>) -> Relation {
    fn literal(v: Vec<u64>) -> Column {
        Column {
            n: v.len(),
            base: 0,
            code: 64,
            pages: Vec::new(),
            words: v,
        }
    }
    pairs.sort_unstable();
    pairs.dedup();
    let mut keys = pairs.iter().map(|x| x.1).collect::<Vec<_>>();
    keys.sort_unstable();
    keys.dedup();
    let labels = pairs
        .iter()
        .map(|x| keys.binary_search(&x.1).unwrap() as u64)
        .collect::<Vec<_>>();
    let mut inverse = (0..pairs.len() as u64).collect::<Vec<_>>();
    inverse.sort_by_key(|x| labels[*x as usize]);
    let ends = (0..keys.len())
        .map(|g| inverse.partition_point(|x| labels[*x as usize] <= g as u64) as u64)
        .collect();
    let inverse = if labels.is_sorted() {
        Column {
            n: 0,
            base: 0,
            code: 0,
            pages: Vec::new(),
            words: Vec::new(),
        }
    } else {
        literal(inverse)
    };
    let result = Relation {
        axes: Axes {
            subjects: literal(pairs.iter().map(|x| x.0).collect()),
            objects: literal(keys),
            ends: literal(ends),
        },
        ordinals: literal(labels),
        inverse,
    };
    result.validate().unwrap();
    result
}
