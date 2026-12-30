//! Streaming decoder for the original aligned-star TLSEG001 layout.
//! A column cursor stores a directory read buffer, a payload read buffer,
//! and at most 127 unconsumed bits. No compressed frame is materialized.
use crate::{check, invalid};
use std::{
    fs::{self, File},
    io::{self, BufReader, Read},
    os::unix::fs::{FileExt, MetadataExt},
    path::Path,
};

const SEG: u64 = u64::from_le_bytes(*b"TLSEG001");
const RECT: u64 = u64::from_le_bytes(*b"TLRECT02");
const BUFFER: usize = 1 << 15;

fn identity(m: &fs::Metadata) -> (u64, u64, u64, i64, i64, i64, i64) {
    (
        m.dev(),
        m.ino(),
        m.len(),
        m.mtime(),
        m.mtime_nsec(),
        m.ctime(),
        m.ctime_nsec(),
    )
}

struct Window<'a> {
    source: &'a File,
    at: u64,
    end: u64,
}
impl Read for Window<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let len = buf.len().min((self.end - self.at) as usize);
        if len == 0 {
            return Ok(0);
        }
        let n = self.source.read_at(&mut buf[..len], self.at)?;
        self.at += n as u64;
        Ok(n)
    }
}

type Stream<'a> = BufReader<Window<'a>>;
fn stream(source: &File, at: u64, end: u64) -> Stream<'_> {
    BufReader::with_capacity(BUFFER.min((end - at) as usize), Window { source, at, end })
}
fn word(input: &mut Stream<'_>) -> io::Result<u64> {
    let mut raw = [0; 8];
    input.read_exact(&mut raw)?;
    Ok(u64::from_le_bytes(raw))
}

struct Directory<'a> {
    source: &'a File,
    at: u64,
    end: u64,
}
impl<'a> Directory<'a> {
    fn take(&mut self, count: u64) -> io::Result<u64> {
        check(count <= (self.end - self.at) / 8, "extent overrun")?;
        let start = self.at;
        self.at += 8 * count;
        Ok(start)
    }
    fn header<const N: usize>(&mut self) -> io::Result<[u64; N]> {
        let offset = self.take(N as u64)?;
        let mut raw = [[0; 8]; N];
        self.source.read_exact_at(raw.as_flattened_mut(), offset)?;
        Ok(raw.map(u64::from_le_bytes))
    }
    fn column(&mut self, expected: u64, optional: bool) -> io::Result<Column<'a>> {
        let [n, base, code] = self.header()?;
        check(n == expected || (optional && n == 0), "axis length")?;
        check(n != 0 || (base == 0 && code == 0), "empty axis")?;
        let (page, words) = match code {
            0..=64 => (0, (n * code).div_ceil(64)),
            65 => {
                check(n >= 2, "unit axis length")?;
                (0, 0)
            }
            134..=138 => (1u64 << (code - 128), base),
            _ => return Err(invalid("axis code")),
        };
        let descriptors = if page == 0 { 0 } else { 2 * n.div_ceil(page) };
        let directory = self.take(descriptors)?;
        let data = self.take(words)?;
        Ok(Column {
            source: self.source,
            n,
            base,
            code,
            page,
            directory,
            data,
            end: self.at,
        })
    }
}

#[derive(Clone, Copy)]
pub(crate) struct Column<'a> {
    source: &'a File,
    n: u64,
    base: u64,
    code: u64,
    page: u64,
    directory: u64,
    data: u64,
    end: u64,
}
impl<'a> Column<'a> {
    pub(crate) fn cursor(self) -> Cursor<'a> {
        Cursor {
            remaining: self.n,
            descriptors: stream(self.source, self.directory, self.data),
            data: stream(self.source, self.data, self.end),
            column: self,
            words: 0,
            run: Run::default(),
        }
    }
}
#[derive(Default)]
struct Run {
    left: u64,
    anchor: u64,
    step: u64,
    width: u32,
    mask: u64,
    full: bool,
    zero: bool,
    bits: u32,
    reservoir: u128,
}
impl Run {
    fn new(left: u64, anchor: u64, step: u64, width: u32) -> io::Result<Self> {
        check(width <= 64 && left > 0, "packed run")?;
        check(
            anchor.checked_add((left - 1) * step).is_some(),
            "axis base overflow",
        )?;
        Ok(Self {
            left,
            anchor,
            step,
            width,
            mask: u64::MAX.checked_shr(64 - width).unwrap_or(0),
            full: width == 0,
            zero: width == 0,
            ..Self::default()
        })
    }
    fn pull(&mut self, input: &mut Stream<'_>) -> io::Result<u64> {
        if self.bits < self.width {
            self.reservoir |= u128::from(word(input)?) << self.bits;
            self.bits += 64;
        }
        let delta = self.reservoir as u64 & self.mask;
        self.reservoir >>= self.width;
        self.bits -= self.width;
        self.zero |= delta == 0;
        self.full |= delta > self.mask / 2;
        let value = self
            .anchor
            .checked_add(delta)
            .ok_or_else(|| invalid("axis overflow"))?;
        self.left -= 1;
        if self.left == 0 {
            check(
                self.zero && self.full && self.reservoir == 0,
                "axis range or padding",
            )?;
        } else {
            self.anchor += self.step;
        }
        Ok(value)
    }
}

pub(crate) struct Cursor<'a> {
    column: Column<'a>,
    descriptors: Stream<'a>,
    data: Stream<'a>,
    remaining: u64,
    words: u64,
    run: Run,
}
impl Cursor<'_> {
    fn advance(&mut self) -> io::Result<()> {
        let c = self.column;
        check(self.remaining != 0, "axis exhausted")?;
        self.run = if c.page == 0 {
            let unit = c.code == 65;
            Run::new(
                c.n,
                c.base,
                u64::from(unit),
                if unit { 0 } else { c.code as u32 },
            )?
        } else {
            let base = word(&mut self.descriptors)?;
            let meta = word(&mut self.descriptors)?;
            check(meta >> 8 == self.words, "packed page origin")?;
            Run::new(
                self.remaining.min(c.page),
                base,
                (meta >> 7) & 1,
                (meta & 127) as u32,
            )?
        };
        self.words += (self.run.left * u64::from(self.run.width)).div_ceil(64);
        check(self.words <= (c.end - c.data) / 8, "packed page end")
    }
    pub(crate) fn value(&mut self) -> io::Result<u64> {
        if self.run.left == 0 {
            self.advance()?
        }
        self.remaining -= 1;
        self.run.pull(&mut self.data)
    }
    pub(crate) fn close(self) -> io::Result<()> {
        check(
            self.remaining == 0
                && self.run.left == 0
                && self.words == (self.column.end - self.column.data) / 8,
            "axis coverage",
        )
    }
}

pub(crate) struct Frame<'a> {
    pub(crate) predicate: u64,
    pub(crate) n: u64,
    pub(crate) g: u64,
    pub(crate) subjects: Column<'a>,
    pub(crate) labels: Column<'a>,
    pub(crate) ends: Column<'a>,
    pub(crate) inverse: Option<Column<'a>>,
}

fn decode(source: &File, offset: u64, len: u64, predicate: u64, n: u64) -> io::Result<Frame<'_>> {
    let mut input = Directory {
        source,
        at: offset,
        end: offset + len,
    };
    let [magic, parts, rows, id, edges, g, mode] = input.header()?;
    check(
        [magic, parts, rows, id, edges, mode] == [RECT, 1, n, predicate, n, 3]
            && (1..=n).contains(&g),
        "predicate header",
    )?;
    let subjects = input.column(n, false)?;
    let labels = input.column(n, false)?;
    let ends = input.column(g, false)?;
    let inverse = input.column(n, true)?;
    let mut objects = input.column(g, false)?.cursor();
    let mut previous = None;
    for _ in 0..g {
        let object = objects.value()?;
        check(previous.is_none_or(|v| v < object), "object order")?;
        previous = Some(object);
    }
    objects.close()?;
    for first in [0, 1] {
        let mut identity = input.column(g, false)?.cursor();
        for i in 0..g {
            check(identity.value()? == first + i, "singleton directory")?
        }
        identity.close()?;
    }
    input.column(0, false)?;
    check(input.at == input.end, "trailing frame bytes")?;
    Ok(Frame {
        predicate,
        n,
        g,
        subjects,
        labels,
        ends,
        inverse: (inverse.n > 0).then_some(inverse),
    })
}

pub(crate) fn inspect(
    path: &Path,
    mut accept: impl FnMut(Frame<'_>) -> io::Result<()>,
) -> io::Result<()> {
    check(usize::BITS == 64, "64-bit Unix required")?;
    let stat = fs::symlink_metadata(path)?;
    check(
        stat.is_file() && (32..=10_000_000_000).contains(&stat.len()),
        "input type or length",
    )?;
    let file = File::open(path)?;
    let unchanged = || -> io::Result<()> {
        check(
            identity(&stat) == identity(&file.metadata()?)
                && identity(&stat) == identity(&fs::symlink_metadata(path)?),
            "input changed",
        )
    };
    unchanged()?;
    let end = stat.len() - 32;
    let [tag, count, total, start] = Directory {
        source: &file,
        at: end,
        end: stat.len(),
    }
    .header()?;
    check(
        tag == SEG
            && count <= 100_000
            && count <= total
            && total <= 1_300_000_000
            && start <= end
            && end - start == 32 * count,
        "SEG footer",
    )?;
    let mut directory = Directory {
        source: &file,
        at: start,
        end,
    };
    let (mut next, mut seen, mut previous) = (0, 0, None);
    for _ in 0..count {
        let [predicate, n, offset, len] = directory.header()?;
        check(
            previous.is_none_or(|p| p < predicate)
                && (1..=300_000_000).contains(&n)
                && n <= total - seen,
            "predicate order or rows",
        )?;
        check(
            offset == next
                && len.is_multiple_of(8)
                && (248..=248 + 40 * n).contains(&len)
                && len <= 3 << 30
                && len <= start - next,
            "frame bounds",
        )?;
        accept(decode(&file, offset, len, predicate, n)?)?;
        previous = Some(predicate);
        next += len;
        seen += n;
    }
    check(
        directory.at == end && next == start && seen == total,
        "graph coverage",
    )?;
    unchanged()
}
