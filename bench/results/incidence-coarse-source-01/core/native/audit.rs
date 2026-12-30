//! Decoder for a coarse image. Never opens the SEG file, the encoder plan,
//! the historical digest table or an uncompressed on-disk permutation.
use crate::{
    LIMIT, MARK, RESERVE,
    base::{Axes, Table},
    require, words,
};
use std::{
    io::{self, BufWriter, Read, Write},
    path::Path,
};

#[derive(Clone, Copy)]
struct Fields<'a> {
    data: &'a [u8],
    bits: usize,
}
impl<'a> Fields<'a> {
    fn take(input: &mut &'a [u8], bits: usize) -> io::Result<Self> {
        let size = bits.div_ceil(64) * 8;
        require(size <= input.len(), "short navigation stream")?;
        let (data, rest) = input.split_at(size);
        *input = rest;
        let t = Self { data, bits };
        if bits % 64 != 0 {
            require(
                t.word(bits / 64) >> (bits % 64) == 0,
                "nonzero navigation padding",
            )?;
        }
        Ok(t)
    }
    #[inline]
    fn word(self, i: usize) -> u64 {
        u64::from_le_bytes(self.data[i * 8..i * 8 + 8].try_into().unwrap())
    }
    #[inline]
    fn get(self, pos: usize, w: usize) -> usize {
        assert!(w <= 64 && pos + w <= self.bits);
        if w == 0 {
            return 0;
        }
        let mut x = self.word(pos / 64) >> (pos % 64);
        if pos % 64 + w > 64 {
            x |= self.word(pos / 64 + 1) << (64 - pos % 64);
        }
        (x & (u64::MAX >> (64 - w))) as usize
    }
}

// Locate high ones independently of the encoder's zero-run loop.
#[derive(Default)]
struct Record {
    values: Vec<u32>,
    end: usize,
}
impl Record {
    fn read(&mut self, h: Fields<'_>, degree: usize, q: usize) -> io::Result<()> {
        self.values.clear();
        if q == 1 {
            return Ok(());
        }
        let size = degree.min(q - 1);
        let max = degree.max(q - 1);
        let width = (max / size).ilog2() as usize;
        let low = self.end;
        let mut high = low + size * width;
        self.end = high + size + (max >> width);
        require(self.end <= h.bits, "record extent")?;
        let base = high;
        while high < self.end {
            let span = (self.end - high).min(64);
            let mut ones = h.get(high, span);
            while ones != 0 {
                let index = self.values.len();
                require(index < size, "too many high ones")?;
                let bit = high - base + ones.trailing_zeros() as usize;
                let v = ((bit - index) << width) | h.get(low + index * width, width);
                require(
                    v <= max && self.values.last().is_none_or(|&a| a as usize <= v),
                    "nonmonotone coarse vector",
                )?;
                self.values.push(v as u32);
                ones &= ones - 1;
            }
            high += span;
        }
        require(self.values.len() == size, "missing high ones")
    }
}
struct Reader<'a> {
    axes: &'a Axes,
    mode: u8,
    b: usize,
    r: usize,
    q: usize,
    hot: [usize; 3],
    cold: usize,
    hist: Fields<'a>,
    walk: Fields<'a>,
    sample: Fields<'a>,
    main: Fields<'a>,
    tail: Fields<'a>,
}
fn check_top(a: &Axes, hot: [usize; 3]) -> io::Result<usize> {
    // Larger degree first, then smaller ordinal.
    let mut leaders = [0u64; 3];
    for x in 0..a.groups() {
        let mut key = ((a.degree(x) as u64) << 32) | (u32::MAX as u64 - x as u64);
        for place in &mut leaders {
            if key > *place {
                std::mem::swap(place, &mut key);
            }
        }
    }
    let mut ids = leaders.map(|k| {
        if k == 0 {
            usize::MAX
        } else {
            (u32::MAX - k as u32) as usize
        }
    });
    ids.sort_unstable();
    require(ids == hot, "wrong hot labels")?;
    let mass = leaders.iter().map(|w| (w >> 32) as usize).sum::<usize>();
    Ok(a.len() - mass)
}

impl<'a> Reader<'a> {
    fn parse(axes: &'a Axes, desc: [u64; 8], mut data: &'a [u8]) -> io::Result<Self> {
        let [tag, raw, b, r, x, y, z, h] = desc;
        require(
            tag == MARK
                && matches!(raw, 70 | 72 | 73)
                && (9..=19).contains(&b)
                && r.is_power_of_two()
                && (64..=4096).contains(&r)
                && h <= 8 * data.len() as u64,
            "bad descriptor",
        )?;
        let (mode, b, r) = (raw as u8, b as usize, r as usize);
        let n = axes.len();
        let g = axes.groups();
        let q = n.div_ceil(1 << b);
        require(
            q <= 1024 && (q != 1 || b == 9) && (mode == b'I' || r == 64) && (mode != b'H' || g > 3),
            "bad geometry",
        )?;
        let hot = [x as usize, y as usize, z as usize];
        let cold = check_top(axes, hot)?;
        let groups = (g - 1) / r;
        let hist = Fields::take(&mut data, h as usize)?;
        let walk = Fields::take(&mut data, 64 * groups)?;
        let sample = Fields::take(
            &mut data,
            match mode {
                b'H' => 32 * (q - 1),
                b'I' => (b + 1) * q * groups,
                _ => 0,
            },
        )?;
        let label_width = match mode {
            b'H' => 2,
            b'I' => b,
            _ => (usize::BITS - (g - 1).leading_zeros()) as usize,
        };
        let main = Fields::take(&mut data, label_width * n)?;
        let cold_width = if mode == b'H' {
            (usize::BITS - (g - 4).leading_zeros()) as usize
        } else {
            0
        };
        let tail = Fields::take(&mut data, cold_width * cold)?;
        require(data.is_empty(), "trailing navigation bytes")?;
        Ok(Self {
            axes,
            mode,
            b,
            r,
            q,
            hot,
            cold,
            hist,
            walk,
            sample,
            main,
            tail,
        })
    }

    // Independent F/H scan. Verify every cold sample and dictionary mapping.
    fn labels(&self, mut visit: impl FnMut(usize, usize) -> io::Result<()>) -> io::Result<()> {
        let a = self.axes;
        let mut cold = 0;
        let w = self.main.bits / a.len();
        let width = self.tail.bits / self.cold.max(1);
        for i in 0..a.len() {
            let tag = self.main.get(i * w, w);
            let x = if self.mode == b'F' {
                tag
            } else {
                let j = i >> self.b;
                if i != 0 && i == (j << self.b) {
                    require(self.sample.get((j - 1) * 32, 32) == cold, "cold sample")?;
                }
                if tag != 0 {
                    self.hot[tag - 1]
                } else {
                    require(cold < self.cold, "cold overflow")?;
                    let mut x = self.tail.get(cold * width, width);
                    cold += 1;
                    for &h in &self.hot {
                        x += usize::from(x >= h);
                    }
                    x
                }
            };
            require(x < a.groups(), "label outside alphabet")?;
            visit(i, x)?;
        }
        require(self.mode != b'H' || cold == self.cold, "wrong cold count")
    }
    fn stable_inverse(&self, slots: &mut [u32]) -> io::Result<()> {
        let a = self.axes;
        let mut cursors = (0..a.groups())
            .map(|x| a.offset(x) as u32)
            .collect::<Vec<_>>();
        self.labels(|i, x| {
            let pos = cursors[x] as usize;
            require(pos < a.offset(x + 1), "object overflow")?;
            slots[pos] = i as u32;
            cursors[x] += 1;
            Ok(())
        })?;
        for (x, &count) in cursors.iter().enumerate() {
            require(count as usize == a.offset(x + 1), "object underflow")?;
        }
        Ok(())
    }
    fn counts(&self, x: usize, pos: usize, used: &[usize]) -> io::Result<()> {
        if x > 0 && x % self.r == 0 {
            let start = x / self.r - 1;
            require(self.walk.word(start) == pos as u64, "record offset")?;
            if self.mode == b'I' {
                let w = self.b + 1;
                for (j, &count) in used.iter().enumerate() {
                    require(
                        self.sample.get((start * self.q + j) * w, w) == count,
                        "I block sample",
                    )?;
                }
            }
        }
        Ok(())
    }

    fn emit(&self, p: u64, out: &mut impl Write) -> io::Result<()> {
        let a = self.axes;
        let n = a.len();
        let block = 1usize << self.b;
        // Exactly one temporary array. For I use it as the scattered PSO
        // labels. F and H instead need a temporary POS-to-PSO permutation.
        let mut map = vec![u32::MAX; n];
        if self.mode != b'I' {
            self.stable_inverse(&mut map)?;
        }
        let mut used = vec![0usize; self.q];
        let mut record = Record::default();
        words(out, &[p, n as u64, 1])?;
        for x in 0..a.groups() {
            self.counts(x, record.end, &used)?;
            let d = a.degree(x);
            record.read(self.hist, d, self.q)?;
            let mut j = 0;
            let mut last = None;
            let object = a.o(x);
            let start = a.offset(x);
            for k in 0..d {
                if d < self.q {
                    j = record.values[k] as usize;
                } else {
                    while j < record.values.len() && record.values[j] as usize <= k {
                        j += 1;
                    }
                }
                let base = j * block;
                require(used[j] < block.min(n - base), "block overflow")?;
                let slot = if self.mode == b'I' {
                    let pos = (base + used[j]) * self.b;
                    let index = base + self.main.get(pos, self.b);
                    require(
                        index < n && map[index] == u32::MAX,
                        "repeated or invalid position",
                    )?;
                    map[index] = x as u32;
                    index
                } else {
                    let index = map[start + k] as usize;
                    require(
                        index < n && index >> self.b == j,
                        "coarse count does not match labels",
                    )?;
                    index
                };
                used[j] += 1;
                let s = a.s(slot);
                require(
                    last.is_none_or(|(prev, subj)| prev < slot && subj < s),
                    "POS order",
                )?;
                last = Some((slot, s));
                triple(out, p, object, s)?;
            }
        }
        require(record.end == self.hist.bits, "unused histogram bits")?;
        for (j, &k) in used.iter().enumerate() {
            require(k == block.min(n - j * block), "block underflow")?;
        }
        words(out, &[p, n as u64, 0])?;
        let mut previous = None;
        let mut write = |i: usize, x: usize| {
            require(x < a.groups(), "unassigned slot")?;
            let row = (a.s(i), a.o(x));
            require(previous.is_none_or(|prev| prev < row), "PSO order")?;
            previous = Some(row);
            triple(out, p, row.0, row.1)
        };
        if self.mode == b'I' {
            for (i, &x) in map.iter().enumerate() {
                write(i, x as usize)?;
            }
        } else {
            self.labels(write)?;
        }
        Ok(())
    }
}
#[inline(always)]
fn triple(out: &mut impl Write, p: u64, l: u64, r: u64) -> io::Result<()> {
    out.write_all([p.to_le_bytes(), l.to_le_bytes(), r.to_le_bytes()].as_flattened())
}

pub(super) fn run(path: &Path) -> io::Result<()> {
    let table = Table::coarse(path)?;
    require(table.len() != 0, "empty coarse image")?;
    let mut out = BufWriter::with_capacity(1 << 20, io::stdout().lock());
    for i in 0..table.len() {
        let (n, size) = table.dimensions(i);
        require(size + RESERVE <= LIMIT, "decoder frame memory")?;
        let (axes, info, mut input) = table.packet(i)?;
        let charged = size + 4 * n + 4 * axes.groups() + RESERVE;
        require(charged <= LIMIT, "decoder scratch memory")?;
        let mut bytes = vec![0u8; input.limit() as usize];
        input.read_exact(&mut bytes)?;
        require(input.limit() == 0, "incomplete packet")?;
        Reader::parse(&axes, info, &bytes)?.emit(table.predicate(i), &mut out)?;
    }
    out.flush()?;
    table.unchanged()
}
