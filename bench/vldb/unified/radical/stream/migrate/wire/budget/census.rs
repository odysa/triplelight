//! Preflight only the ordinary reverse encoding. Bound the framing and
//! every packed payload independently, then recheck the pricing inputs.
use super::{packed, Bounds, MigrationWork};
use crate::radical::{packed::HEADER, PredicateMode};
use std::io::{self, Read};

fn invalid() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "invalid or inconsistent migration census",
    )
}

fn values<const N: usize>(input: impl Read, names: [&str; N]) -> io::Result<[u64; N]> {
    const LIMIT: u64 = 4096;
    let mut text = String::new();
    input.take(LIMIT + 1).read_to_string(&mut text)?;
    if text.len() > LIMIT as usize {
        return Err(invalid());
    }
    let mut result = [0; N];
    let mut occupied = [false; N];
    for token in text.split_ascii_whitespace() {
        let (name, v) = token.split_once('=').ok_or_else(invalid)?;
        let i = names
            .iter()
            .position(|&key| key == name)
            .ok_or_else(invalid)?;
        if occupied[i] || !v.as_bytes().iter().all(u8::is_ascii_digit) {
            return Err(invalid());
        }
        result[i] = v.parse::<u64>().map_err(|_| invalid())?;
        occupied[i] = true;
    }
    if occupied.contains(&false) {
        return Err(invalid());
    }
    Ok(result)
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Census {
    source: [u64; 2],
    n: usize,
    s: usize,
    p: usize,
    d: usize,
    h: usize,
    c: usize,
    span: usize,
    giants: usize,
    degree: u32,
    extent: [u64; 3],
}

impl Census {
    pub fn parse(cap: usize, spo: impl Read, pos: impl Read) -> io::Result<Self> {
        let [left, n, b, s, degree, _, giants, _, c, h, _, _, _, span, spill, x, y, z] = values(
            spo,
            [
                "source",
                "rows",
                "cap",
                "subjects",
                "max_degree",
                "batches",
                "giants",
                "giant_rows",
                "tokens",
                "heads",
                "provisional",
                "extensions",
                "patches",
                "span",
                "spill",
                "s_range",
                "p_range",
                "o_range",
            ],
        )?;
        let [right, m, p, d, posting] = values(
            pos,
            ["source", "rows", "predicates", "labels", "max_posting"],
        )?;
        if usize::BITS != 64
            || !(1..=1 << 20).contains(&cap)
            || b != cap as u64
            || n != m
            || n > u32::MAX as u64
            || left < n
            || right < n
            || s > n
            || p > d
            || d > c
            || h > c
            || c > n
            || span > s
            || giants > s.min(n / (b + 1))
            || degree > d
            || posting > s
            || spill != 24 * c
        {
            return Err(invalid());
        }
        if n == 0 {
            if left | right | x | y | z != 0 {
                return Err(invalid());
            }
        } else {
            if [s, p, h, span, degree, posting].contains(&0)
                || x < s - 1
                || y < p - 1
                || (s == 1 && x != 0)
                || (p == 1 && y != 0)
                || (d == 1 && z != 0)
                || d as u128 > p as u128 * (1 + z as u128)
                || n > s * degree
                || n > d * posting
                || n > c * span
                || span - 1 > n - c
                || (span == 1 && (s != h || n != c))
                || (degree > b) != (giants != 0)
            {
                return Err(invalid());
            }
            // At any given first rank, intervals have distinct positive
            // lengths. Every additional token contributes at least a row.
            let (q, r) = (h / s, h % s);
            if s * q * (q + 1) / 2 + r * (q + 1) + (c - h) > n {
                return Err(invalid());
            }
        }
        Ok(Self {
            source: [left, right],
            n: n as usize,
            s: s as usize,
            p: p as usize,
            d: d as usize,
            h: h as usize,
            c: c as usize,
            span: span as usize,
            giants: giants as usize,
            degree: degree as u32,
            extent: [x, y, z],
        })
    }

    pub fn limits(&self) -> [usize; 3] {
        [self.n.max(1), self.s.max(1), self.p.max(1)]
    }

    pub fn image(&self, mode: PredicateMode) -> u64 {
        let (_, predicate) = mode
            .quote(self.d, self.p, self.extent[1])
            .expect("validated census dimensions");
        let framing = 16 + 12 * HEADER + predicate;
        if self.n == 0 {
            return framing;
        }
        let Self {
            s,
            d,
            h,
            c,
            span,
            extent,
            ..
        } = *self;
        let [x, _, z] = extent.map(|a| a as usize);
        let geometry = if span == 1 {
            0
        } else {
            packed(h, s - 1) + packed(h, span - 1) + packed(h, h.max(s) - 1)
        };
        let marks = 2 * c / 17;
        let words = c.div_ceil(64);
        let subjects = packed(s, x - (s - 1));
        let labels = packed(d, z) + packed(d, d - 1);
        let incidence = packed(h + 1, c - h) + packed(d + 1, c - d) + packed(c, c - 1);
        let samples = 8 * words + packed(words, marks) + packed(marks, c - 1);
        framing + (subjects + geometry + labels + incidence + samples) as u64
    }

    pub fn owners(&self, report: &MigrationWork, bounds: Bounds) -> io::Result<usize> {
        let c = &report.counts;
        let limits = [
            report.subject_range,
            bounds.high[0].saturating_sub(bounds.low[0]),
            bounds.high[1].saturating_sub(bounds.low[1]),
        ];
        if c.source != self.source[0]
            || c.distinct != self.n as u64
            || c.subjects != self.s
            || c.tokens != self.c
            || c.heads != self.h
            || c.giant_stars != self.giants
            || report.largest_star != self.degree
            || report.longest_span as usize != self.span
            || limits != self.extent
        {
            return Err(invalid());
        }
        Ok(self.d)
    }
    pub fn postings(&self, report: &MigrationWork) -> io::Result<()> {
        if report.pos_source != self.source[1]
            || report.counts.predicates != self.p
            || report.counts.labels != self.d
        {
            return Err(invalid());
        }
        Ok(())
    }
}
