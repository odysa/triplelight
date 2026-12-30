//! Sparse rank queries over two complete predicate slices. No storage API.
use std::cell::Cell;
use std::io::{Error, ErrorKind, Result};

pub fn bad(message: &str) -> Error {
    Error::new(ErrorKind::InvalidData, message)
}

pub fn require(ok: bool, reason: &str) -> Result<()> {
    if !ok {
        return Err(bad(reason));
    }
    Ok(())
}

fn allocated<T>(count: usize) -> Result<Vec<T>> {
    let mut v = Vec::new();
    v.try_reserve_exact(count)
        .map_err(|_| bad("allocation failed"))?;
    Ok(v)
}

pub const IDS: [u16; 2] = [155, 158];
pub const TOTAL: [u128; 2] = [3_798_059_560_441, 368_869_491];
pub const EDGES: [usize; 2] = [8_531_447, 3_127_958];
pub const W: usize = 127;
pub const ORIENT: [(usize, usize); 4] = [(0, 0), (0, 1), (1, 0), (1, 1)];
const ABSENT: u32 = u32::MAX;

struct Group {
    key: u64, // object, in increasing POS order
    begin: u32,
    next: Cell<u32>,
}

/// The PSO sequence needs only one u32 group number per row. Within a group,
/// increasing subject order is the same in POS and PSO. Verify that equality
/// for every row before deriving any pages from the compressed sequence.
pub struct Relation {
    expected: usize,
    groups: Vec<Group>,
    subjects: Vec<u64>,
    order: Vec<u32>,
    previous: Option<(u64, u64)>,
}

impl Relation {
    pub fn new(expected: usize) -> Result<Self> {
        require(
            expected > 0 && expected < u32::MAX as usize,
            "unsupported relation length",
        )?;
        Ok(Self {
            expected,
            groups: Vec::new(),
            subjects: allocated(expected)?,
            order: allocated(expected)?,
            previous: None,
        })
    }

    pub fn pos(&mut self, center: u64, subject: u64) -> Result<()> {
        require(
            self.order.is_empty() && self.subjects.len() < self.expected,
            "unexpected POS row",
        )?;
        if let Some(g) = self.groups.last() {
            require(
                (g.key, *self.subjects.last().unwrap()) < (center, subject),
                "POS unsorted or duplicate",
            )?;
        }
        if self.groups.last().is_none_or(|g| g.key != center) {
            self.groups
                .try_reserve(1)
                .map_err(|_| bad("group allocation"))?;
            let begin = self.subjects.len() as u32;
            self.groups.push(Group {
                key: center,
                begin,
                next: Cell::new(begin),
            });
        }
        self.subjects.push(subject);
        Ok(())
    }

    fn end(&self, g: usize) -> u32 {
        self.groups
            .get(g + 1)
            .map_or(self.subjects.len() as u32, |group| group.begin)
    }

    fn degree(&self, g: usize) -> u32 {
        self.end(g) - self.groups[g].begin
    }

    fn take(&self, g: usize) -> Result<u64> {
        let next = &self.groups[g].next;
        let i = next.get();
        require(
            i < self.end(g),
            "PSO has too many subjects for this POS center",
        )?;
        next.set(i + 1);
        Ok(self.subjects[i as usize])
    }

    pub fn pso(&mut self, subject: u64, center: u64) -> Result<()> {
        require(
            self.subjects.len() == self.expected && self.order.len() < self.expected,
            "unexpected PSO row",
        )?;
        require(
            self.previous.is_none_or(|p| p < (subject, center)),
            "PSO unsorted or duplicate",
        )?;
        let g = self
            .groups
            .binary_search_by_key(&center, |g| g.key)
            .map_err(|_| bad("PSO center absent in POS"))?;
        require(self.take(g)? == subject, "PSO and POS disagree on subject")?;
        self.order.push(g as u32);
        self.previous = Some((subject, center));
        Ok(())
    }

    pub fn complete(&self) -> Result<()> {
        require(
            self.subjects.len() == self.expected && self.order.len() == self.expected,
            "incomplete predicate",
        )?;
        require(
            self.groups
                .iter()
                .enumerate()
                .all(|(i, g)| g.next.get() == self.end(i)),
            "unconsumed POS entries",
        )
    }

    fn rewind(&self) {
        for g in &self.groups {
            g.next.set(g.begin)
        }
    }

    pub fn groups(&self) -> usize {
        self.groups.len()
    }
    pub fn rows(&self) -> usize {
        self.order.len()
    }
    pub fn max_degree(&self) -> u32 {
        (0..self.groups())
            .map(|i| self.degree(i))
            .max()
            .unwrap_or(0)
    }
    pub fn bytes(&self) -> usize {
        self.subjects.capacity() * size_of::<u64>()
            + self.order.capacity() * size_of::<u32>()
            + self.groups.capacity() * size_of::<Group>()
    }
}

/// A degree dot product over sorted object IDs supplies an independent
/// cardinality. Cross-links avoid a dictionary or second binary search on
/// repeated passes through the outer order.
pub struct Links {
    other: [Vec<u32>; 2],
    pub totals: [u128; 2],
    pub shared: usize,
}

impl Links {
    pub fn build(rel: &[Relation; 2]) -> Result<Self> {
        let mut other = [allocated(rel[0].groups())?, allocated(rel[1].groups())?];
        for (r, vec) in rel.iter().zip(other.iter_mut()) {
            r.complete()?;
            vec.resize(r.groups(), ABSENT);
        }
        let mut totals = [0u128; 2];
        let (mut j, mut shared) = (0, 0);
        for (i, g) in rel[0].groups.iter().enumerate() {
            while j < rel[1].groups() && rel[1].groups[j].key < g.key {
                j += 1
            }
            let n = u128::from(rel[0].degree(i));
            totals[0] = totals[0]
                .checked_add(n * n)
                .ok_or_else(|| bad("self count overflow"))?;
            if j < rel[1].groups() && rel[1].groups[j].key == g.key {
                other[0][i] = j as u32;
                other[1][j] = i as u32;
                shared += 1;
                let m = u128::from(rel[1].degree(j));
                totals[1] = totals[1]
                    .checked_add(n * m)
                    .ok_or_else(|| bad("cross count overflow"))?;
            }
        }
        Ok(Self {
            other,
            totals,
            shared,
        })
    }

    pub fn bytes(&self) -> usize {
        self.other
            .iter()
            .map(|v| v.capacity() * size_of::<u32>())
            .sum()
    }

    pub fn path<'a>(&'a self, rel: &'a [Relation; 2], q: usize, first: usize) -> Walk<'a> {
        let outer = if first == 0 { 0 } else { q };
        let inner = if first == 0 { q } else { 0 };
        Walk {
            outer: &rel[outer],
            inner: &rel[inner],
            cross: (q == 1).then_some(self.other[outer].as_slice()),
            q,
            first,
            total: self.totals[q],
        }
    }
}

#[derive(Debug, Copy, Clone, PartialEq, Eq)]
pub struct Case {
    pub q: usize,
    pub offset: u128,
    pub limit: usize,
}

impl Case {
    pub fn parse(s: &str) -> Result<Self> {
        let mut words = s.split_ascii_whitespace();
        let id = words.next().ok_or_else(|| bad("missing query"))?;
        let q = match id {
            "155" => 0,
            "158" => 1,
            _ => return Err(bad("unsupported query")),
        };
        let offset = words
            .next()
            .unwrap_or("")
            .parse::<u128>()
            .map_err(|_| bad("offset"))?;
        let limit = words
            .next()
            .unwrap_or("")
            .parse::<usize>()
            .map_err(|_| bad("limit"))?;
        require(
            words.next().is_none() && offset <= i64::MAX as u128 && (1..=128).contains(&limit),
            "invalid bounds",
        )?;
        Ok(Self { q, offset, limit })
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Hit {
    pub case: usize,
    pub first: usize,
    pub row: usize,
    pub projected: [u64; 3],
    pub outer_ordinal: usize,
    pub inner_begin: u32,
    pub degree: u32,
    pub local: u32,
}

pub struct Walk<'a> {
    outer: &'a Relation,
    inner: &'a Relation,
    cross: Option<&'a [u32]>,
    q: usize,
    first: usize,
    total: u128,
}

impl Walk<'_> {
    fn target(&self, g: usize) -> Option<usize> {
        let j = self.cross.map_or(g as u32, |v| v[g]);
        (j != ABSENT).then_some(j as usize)
    }

    /// Pick the first qualifying block end at or after the midpoint. Even
    /// when early rows are skipped, finish the pass for an independent total.
    pub fn wrap(&self) -> Result<Option<Case>> {
        let mut rank = 0u128;
        let mut wanted = None;
        for &g in &self.outer.order {
            if let Some(j) = self.target(g as usize) {
                let len = self.inner.degree(j);
                rank = rank
                    .checked_add(u128::from(len))
                    .ok_or_else(|| bad("wrap overflow"))?;
                if wanted.is_none()
                    && len >= 3
                    && rank >= self.total / 2
                    && self.total.saturating_sub(rank) >= (W - 3) as u128
                {
                    wanted = Some(Case {
                        q: self.q,
                        offset: rank - 3,
                        limit: W,
                    });
                }
            }
        }
        require(
            rank == self.total,
            "outer stream count differs from degree product",
        )?;
        Ok(wanted)
    }

    /// Sparse select by sorted requested ranks. A selected rank uses one
    /// direct inner address. Never enumerate the Cartesian rows in a block.
    pub fn sample(&self, cases: &[Case], hits: &mut Vec<Hit>) -> Result<()> {
        let mut desired = Vec::new();
        for (i, c) in cases.iter().enumerate().filter(|(_, c)| c.q == self.q) {
            for j in 0..c.limit {
                let rank = c
                    .offset
                    .checked_add(j as u128)
                    .ok_or_else(|| bad("requested rank overflow"))?;
                if rank >= self.total {
                    break;
                }
                desired.push((rank, i, j));
            }
        }
        desired.sort_unstable();
        let mut remaining = desired.as_slice();
        self.outer.rewind();
        let mut start = 0u128;
        for (position, &group) in self.outer.order.iter().enumerate() {
            let g = group as usize;
            let subject = self.outer.take(g)?;
            let Some(j) = self.target(g) else { continue };
            let degree = self.inner.degree(j);
            let begin = self.inner.groups[j].begin;
            let end = start
                .checked_add(u128::from(degree))
                .ok_or_else(|| bad("sample count overflow"))?;
            let center = self.outer.groups[g].key;
            require(center == self.inner.groups[j].key, "link mismatch")?;
            while let Some(&(rank, case, row)) = remaining.first() {
                if rank >= end {
                    break;
                }
                let local = u32::try_from(
                    rank.checked_sub(start)
                        .ok_or_else(|| bad("rank regression"))?,
                )
                .map_err(|_| bad("inner address overflow"))?;
                let leaf = self.inner.subjects[(begin + local) as usize];
                let projected = if self.first == 0 {
                    [subject, center, leaf]
                } else {
                    [leaf, center, subject]
                };
                hits.push(Hit {
                    case,
                    first: self.first,
                    row,
                    projected,
                    outer_ordinal: position,
                    inner_begin: begin,
                    degree,
                    local,
                });
                remaining = &remaining[1..];
            }
            start = end;
        }
        self.outer.complete()?;
        require(
            start == self.total && remaining.is_empty(),
            "sample rank mismatch",
        )
    }
}
