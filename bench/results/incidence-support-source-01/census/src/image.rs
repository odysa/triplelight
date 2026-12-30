//! The validated Coarse directory already orders predicates. S supplies
//! runs by subject. O and E supply object identities and posting lengths.
//! No data-dependent navigation through the incidence permutation.
use crate::{Mode, Predicate, Result, ensure};

fn take<'a>(src: &mut &'a [u64], n: usize, why: &'static str) -> Result<&'a [u64]> {
    let (part, tail) = src.split_at_checked(n).ok_or(why)?;
    *src = tail;
    Ok(part)
}

struct Axis<'a> {
    pages: &'a [u64],
    words: &'a [u64],
    block: usize,
    left: usize,
    page_len: usize,
    index: usize,
    start: usize,
    base: u64,
    step: u64,
    width: usize,
}

impl<'a> Axis<'a> {
    fn read(src: &mut &'a [u64], n: usize) -> Result<Self> {
        let h = take(src, 3, "bad axis")?;
        ensure(h[0] == n as u64, "bad axis")?;
        let code = h[2] as usize;
        let (block, entries, size) = match code {
            0..=64 => (n, 0, (n * code).div_ceil(64)),
            65 => {
                ensure(
                    n >= 2 && h[1].checked_add((n - 1) as u64).is_some(),
                    "bad axis",
                )?;
                (n, 0, 0)
            }
            134..=138 => {
                let block = 1 << (code - 128);
                (block, 2 * n.div_ceil(block), h[1] as usize)
            }
            _ => return Err("bad axis".into()),
        };
        Ok(Self {
            pages: take(src, entries, "bad axis")?,
            words: take(src, size, "bad axis")?,
            block,
            left: n,
            page_len: 0,
            index: 0,
            start: 0,
            base: h[1],
            step: u64::from(code == 65),
            width: if code <= 64 { code } else { 0 },
        })
    }

    fn refill(&mut self) -> Result<()> {
        self.start += (self.page_len * self.width).div_ceil(64);
        self.page_len = self.left.min(self.block);
        self.index = 0;
        if !self.pages.is_empty() {
            let header = take(&mut self.pages, 2, "bad descriptor")?;
            self.base = header[0];
            self.step = (header[1] >> 7) & 1;
            self.width = (header[1] & 127) as usize;
            ensure(
                self.width <= 64 && header[1] >> 8 == self.start as u64,
                "bad descriptor",
            )?;
        }
        let end = self.start + (self.page_len * self.width).div_ceil(64);
        ensure(
            end <= self.words.len() && (self.left != self.page_len || end == self.words.len()),
            "bad descriptor",
        )
    }

    #[inline]
    fn next(&mut self) -> Result<Option<(u64, u32)>> {
        if self.left == 0 {
            return Ok(None);
        }
        if self.index == self.page_len {
            self.refill()?;
        }
        let j = self.index;
        let width = self.width;
        let (residual, len) = if width == 0 {
            (0, if self.step == 0 { self.page_len - j } else { 1 })
        } else {
            let pos = j * width;
            let i = self.start + pos / 64;
            let shift = pos % 64;
            let mut val = self.words[i] >> shift;
            if shift + width > 64 {
                val |= self.words[i + 1] << (64 - shift);
            }
            (val & (u64::MAX >> (64 - width)), 1)
        };
        let value = self
            .base
            .checked_add(self.step * j as u64)
            .and_then(|x| x.checked_add(residual))
            .ok_or("bad axis")?;
        self.index += len;
        self.left -= len;
        Ok(Some((value, len as u32)))
    }
}

struct Subjects<'a> {
    axis: Axis<'a>,
    pending: Option<(u64, u32)>,
}

impl Subjects<'_> {
    fn next(&mut self) -> Result<Option<(u64, u32)>> {
        let pair = match self.pending.take() {
            Some(p) => Some(p),
            None => self.axis.next()?,
        };
        let Some((key, mut degree)) = pair else {
            return Ok(None);
        };
        while let Some((id, n)) = self.axis.next()? {
            if id != key {
                ensure(id > key, "unsorted subjects")?;
                self.pending = Some((id, n));
                break;
            }
            degree += n;
        }
        Ok(Some((key, degree)))
    }
}

struct Objects<'a> {
    ids: Axis<'a>,
    ends: Axis<'a>,
    previous: Option<u64>,
    used: u32,
    n: u32,
}

impl Objects<'_> {
    fn next(&mut self) -> Result<Option<(u64, u32)>> {
        let Some((id, steps)) = self.ids.next()? else {
            ensure(self.used == self.n && self.ends.left == 0, "wrong E extent")?;
            return Ok(None);
        };
        ensure(
            steps == 1 && self.previous.is_none_or(|prev| prev < id),
            "unsorted objects",
        )?;
        self.previous = Some(id);
        let (end, n) = self.ends.next()?.ok_or("invalid posting end")?;
        ensure(
            n == 1 && u64::from(self.used) < end && end <= u64::from(self.n),
            "invalid posting end",
        )?;
        let degree = end as u32 - self.used;
        self.used = end as u32;
        Ok(Some((id, degree)))
    }
}

pub(crate) struct Source<'a> {
    subjects: Subjects<'a>,
    objects: Objects<'a>,
    s: Option<(u64, u32)>,
    o: Option<(u64, u32)>,
}

impl<'a> Source<'a> {
    fn read(mut src: &'a [u64], p: u64, n: usize, mode: Mode) -> Result<(Self, Predicate)> {
        let h = take(&mut src, 15, "bad frame")?;
        let g = h[5] as usize;
        ensure(
            h[0] == u64::from_le_bytes(*b"TLRECT02")
                && h[1..5] == [1, n as u64, p, n as u64]
                && (1..=n).contains(&g)
                && h[6] == u64::from_le_bytes(*b"COARSE01")
                && h[7] == u64::from_le_bytes(*b"TLBLK001")
                && matches!(h[8], 70 | 72 | 73),
            "bad frame",
        )?;
        let (bits, stride) = (h[9] as usize, h[10] as usize);
        ensure(
            (9..=19).contains(&bits)
                && (64..=4096).contains(&stride)
                && stride.is_power_of_two()
                && (h[8] == 73 || stride == 64),
            "bad descriptor",
        )?;
        let blocks = n.div_ceil(1 << bits);
        ensure(
            blocks <= 1024 && (blocks > 1 || bits == 9),
            "bad descriptor",
        )?;
        let mut subjects = Subjects {
            axis: Axis::read(&mut src, n)?,
            pending: None,
        };
        let ends = Axis::read(&mut src, g)?;
        let mut objects = Objects {
            ids: Axis::read(&mut src, g)?,
            ends,
            previous: None,
            used: 0,
            n: n as u32,
        };
        let unit = if g > 1 { 65 } else { 0 };
        let k = g as u64;
        ensure(
            take(&mut src, 9, "bad singleton")? == [k, 0, unit, k, 1, unit, 0, 0, 0],
            "bad singleton",
        )?;
        ensure(h[14] <= src.len() as u64 * 64, "bad descriptor")?;
        let s = if mode == Mode::O {
            None
        } else {
            subjects.next()?
        };
        let o = if mode == Mode::S {
            None
        } else {
            objects.next()?
        };
        Ok((
            Self {
                subjects,
                objects,
                s,
                o,
            },
            Predicate {
                id: p,
                rows: n as u32,
                objects: g as u32,
            },
        ))
    }

    #[inline]
    pub(crate) fn head(&self) -> Option<u64> {
        match (self.s, self.o) {
            (Some((s, _)), Some((o, _))) => Some(s.min(o)),
            (Some((s, _)), None) => Some(s),
            (None, Some((o, _))) => Some(o),
            (None, None) => None,
        }
    }

    #[inline]
    pub(crate) fn pop(&mut self, key: u64) -> Result<(u32, u32)> {
        let mut degrees = (0, 0);
        if let Some((s, d)) = self.s
            && s == key
        {
            degrees.0 = d;
            self.s = self.subjects.next()?;
        }
        if let Some((o, d)) = self.o
            && o == key
        {
            degrees.1 = d;
            self.o = self.objects.next()?;
        }
        ensure(degrees != (0, 0), "bad tournament head")?;
        Ok(degrees)
    }
}

pub(crate) fn open(words: &[u64], mode: Mode) -> Result<(Vec<Source<'_>>, Vec<Predicate>, u64)> {
    ensure(words.len() >= 4, "bad footer")?;
    let h = &words[words.len() - 4..];
    let (count, n, at) = (h[1] as usize, h[2], h[3] as usize);
    ensure(
        h[0] == u64::from_le_bytes(*b"TLCRS001")
            && (1..=100000).contains(&count)
            && (count as u64..=1_300_000_000).contains(&n)
            && at.is_multiple_of(8)
            && at / 8 + 4 * (count + 1) == words.len(),
        "bad footer",
    )?;
    let mut sources = Vec::new();
    let mut roster = Vec::new();
    sources.try_reserve_exact(count)?;
    roster.try_reserve_exact(count)?;
    let (mut start, mut total, mut last) = (0usize, 0u64, None);
    for record in words[at / 8..words.len() - 4].chunks_exact(4) {
        let (id, rows, offset, bytes) = (record[0], record[1], record[2], record[3] as usize);
        ensure(
            last.is_none_or(|prev| prev < id)
                && (1..=300_000_000).contains(&rows)
                && offset == start as u64 * 8
                && (264..=3 << 30).contains(&bytes)
                && bytes.is_multiple_of(8)
                && start + bytes / 8 <= at / 8,
            "bad directory",
        )?;
        let end = start + bytes / 8;
        let (source, p) = Source::read(&words[start..end], id, rows as usize, mode)?;
        sources.push(source);
        roster.push(p);
        total += rows;
        start = end;
        last = Some(id);
    }
    ensure(start == at / 8 && total == n, "bad directory")?;
    Ok((sources, roster, n))
}
