//! Minimize the union of aligned, actually fetched F/V blocks.
//! Fix all but the most expensive local piece. On that piece, an
//! unforced block can vanish at one pure-class omission or throughout
//! one interval of ordered corner cuts. No incidence value is needed.
use super::{Arm, Axis, Kind, Lookup, Options, Rule, Selection, check, io, slack};
use crate::seg::{
    Frame,
    blocks::{Bank, Mark, PIVOT},
};
use std::collections::BTreeMap;

const OTHER: u32 = 8;

impl Options<'_> {
    fn local(&self) -> (u64, Rule) {
        if self.row.0 <= self.col.0 {
            self.row
        } else {
            self.col
        }
    }
    fn uniform(&self, row: bool) -> (u64, Rule) {
        if row { self.row } else { self.col }
    }
}

#[derive(Clone, Copy, Default)]
struct Candidate {
    bytes: u64,
    entries: u64,
    tag: u32,
    override_rule: Option<Rule>,
}
impl Candidate {
    fn rule(self, p: &Options<'_>, row: bool) -> Rule {
        match self.tag {
            0 | 3 => p.supplied,
            1 => p.uniform(row).1,
            _ => self
                .override_rule
                .filter(|r| r.start == p.supplied.start)
                .unwrap_or(p.local().1),
        }
    }
    fn overrides(rule: Rule, bytes: u64, entries: u64) -> Self {
        let tag = match rule.kind {
            Kind::Row => 4,
            Kind::Col => 5,
            Kind::High => 6,
            Kind::Low => 7,
            _ => unreachable!(),
        };
        Self {
            bytes,
            entries,
            tag,
            override_rule: Some(rule),
        }
    }
    fn params(self) -> (u32, u32) {
        self.override_rule.map_or((0, 0), |r| (r.row, r.col))
    }
    fn key(self) -> (u64, u64, u32, (u32, u32)) {
        (self.bytes, self.entries, self.tag, self.params())
    }
    fn best(self, other: Self) -> Self {
        if self.key() <= other.key() {
            self
        } else {
            other
        }
    }
    fn hits(self, m: &Mark) -> Option<bool> {
        if self.tag == 0 {
            return None;
        }
        if self.tag <= 3 {
            return Some(m.flags & (1 << (self.tag - 1)) != 0);
        }
        if m.flags & OTHER != 0 {
            return Some(true);
        }
        let r = self.override_rule.unwrap();
        Some((0..2).any(|side| {
            m.low[side] != 0
                && (r.probes(side == 0, m.low[side]) || r.probes(side == 0, m.high[side]))
        }))
    }
}

// Every high or low plan is ordered by increasing cut k and nonincreasing
// row threshold. A page with contacts on both sides is avoided iff both
// tests succeed. Accumulate the weight once on that intersection.
struct Corners {
    high: bool,
    rules: Vec<(Rule, u64)>,
    delta: Vec<i64>,
}
impl Corners {
    fn new(axes: (&Axis, &Axis), window: Rule, high: bool) -> io::Result<Self> {
        let (r, c) = axes;
        let mut rules = vec![];
        for b in &r.bands[r.rank(window.start)..r.rank(window.stop)] {
            let k = b.base;
            if k <= window.start
                || (high && k < window.start + 2)
                || (!high && k + 2 > window.stop)
                || slack(r, c, k)? != 1
            {
                continue;
            }
            // Canonical k lies at a strict drop, so the omitted row
            // threshold includes exactly the corresponding rank prefix/suffix.
            let (kind, q, cost) = if high {
                let rows = r.mass(window.stop) - r.mass(k);
                let cols = c.mass(c.cut(window.start)) - c.mass(c.cut(k - 1));
                (Kind::High, r.degree(k - 1), rows + cols)
            } else {
                let rows = r.mass(k) - r.mass(window.start);
                let cols = c.mass(c.cut(k)) - c.mass(c.cut(window.stop - 1));
                (Kind::Low, r.degree(k), rows + cols)
            };
            rules.push((
                Rule {
                    kind,
                    row: q,
                    col: k,
                    ..window
                },
                cost,
            ));
        }
        let delta = vec![0; rules.len() + 1];
        Ok(Self { high, rules, delta })
    }
    fn observe(&mut self, m: &Mark, n: u64) {
        if self.rules.is_empty() {
            return;
        }
        let (a, b) = if self.high {
            let row = if m.low[0] == 0 { u32::MAX } else { m.low[0] };
            let col = if m.low[1] == 0 { u32::MAX } else { m.low[1] };
            (
                self.rules.partition_point(|(r, _)| r.row > row),
                self.rules.partition_point(|(r, _)| r.col <= col),
            )
        } else {
            (
                self.rules.partition_point(|(r, _)| r.col < m.high[1]),
                self.rules.partition_point(|(r, _)| r.row >= m.high[0]),
            )
        };
        if a < b {
            self.delta[a] += n as i64;
            self.delta[b] -= n as i64;
        }
    }
    fn best(self, mut best: Candidate, all: u64, fixed: u64) -> Candidate {
        let mut omit = 0_i64;
        for ((rule, entries), step) in self.rules.into_iter().zip(self.delta) {
            omit += step;
            best = best.best(Candidate::overrides(
                rule,
                all - omit as u64,
                fixed + entries,
            ));
        }
        best
    }
}

#[derive(Default)]
struct Charges {
    fixed: u64,
    pivot: u64,
    total: [u64; 2],
    saved: [BTreeMap<u32, u64>; 2],
}

impl Charges {
    fn observe(&mut self, m: &Mark, n: u64, paid: bool, cuts: &mut [Corners; 2]) {
        if paid || m.flags & OTHER != 0 {
            self.fixed += n;
            return;
        }
        if m.flags & PIVOT == 0 {
            return;
        }
        self.pivot += n;
        for side in 0..2 {
            let d = m.low[side];
            if d != 0 {
                self.total[side] += n;
                if m.high[side] == d {
                    *self.saved[side].entry(d).or_default() += n;
                }
            }
        }
        for c in cuts {
            c.observe(m, n);
        }
    }
    fn minimize(&self, mut best: Candidate, part: &Options<'_>, fixed: u64) -> Candidate {
        for (side, bands) in [part.rows, part.cols].into_iter().enumerate() {
            let n = bands.iter().map(|b| b.sum()).sum::<u64>();
            for b in bands {
                let omitted = self.saved[side].get(&b.d).copied().unwrap_or(0);
                let bytes = self.fixed + self.total[side] - omitted;
                let (kind, row, col) = if side == 0 {
                    (Kind::Row, b.d, 0)
                } else {
                    (Kind::Col, 0, b.d)
                };
                let rule = Rule {
                    kind,
                    row,
                    col,
                    ..part.supplied
                };
                best = best.best(Candidate::overrides(rule, bytes, fixed + n - b.sum()));
            }
        }
        best
    }
}

#[derive(Default)]
pub(crate) struct Forecast {
    pick: Candidate,
    bytes: [u64; 5],
    active: u64,
    range: (u32, u32),
    classes: usize,
    corners: usize,
}
impl Forecast {
    pub(super) fn rule(&self, p: &Options<'_>, row: bool) -> Rule {
        self.pick.rule(p, row)
    }
    pub(crate) fn settle(
        &self,
        bank: &Bank<'_>,
        entries: u64,
    ) -> io::Result<crate::seg::blocks::Bill> {
        let bill = bank.bill(|m| self.pick.hits(m))?;
        if self.pick.tag != 0 {
            check(
                bill.bytes == self.pick.bytes && self.pick.entries == entries,
                "forecast mismatch",
            )?;
        }
        Ok(bill)
    }
    pub(crate) fn fields(&self) -> [u64; 15] {
        let (r, c) = self.pick.params();
        let [a, b, d, e, f] = self.bytes;
        [
            a,
            b,
            d,
            e,
            f,
            self.pick.bytes,
            self.pick.entries,
            self.pick.tag.into(),
            r.into(),
            c.into(),
            self.active,
            self.range.0.into(),
            self.range.1.into(),
            self.classes as u64,
            self.corners as u64,
        ]
    }
    pub(super) fn compile(
        arm: Arm,
        f: &Frame<'_>,
        bank: &mut Bank<'_>,
        map: &Lookup,
        axes: (&Axis, &Axis),
        parts: &[Options<'_>],
        row: bool,
    ) -> io::Result<Self> {
        if arm == Arm::Direct {
            return Ok(Self::default());
        }
        let mut out = Self::default();
        let mut base = [1, 2, 3].map(|tag| Candidate {
            tag,
            ..Candidate::default()
        });
        let mut pivot = None;
        let mut maximum = 0;
        for (i, p) in parts.iter().enumerate() {
            let n = p.local().0;
            out.active += u64::from(n > 0);
            if n > maximum {
                maximum = n;
                pivot = Some(i);
            }
        }
        let Some(which) = pivot else {
            out.pick = base[match arm {
                Arm::Local => 1,
                Arm::Mixed => 2,
                _ => 0,
            }];
            return Ok(out);
        };
        let mut lookup = [Selection::new(), Selection::new()];
        for (i, p) in parts.iter().enumerate() {
            let rules = [p.uniform(row).1, p.local().1, p.supplied];
            for (side, bands) in [p.rows, p.cols].into_iter().enumerate() {
                for &b in bands {
                    let mut flags = 0;
                    for (j, r) in rules.iter().enumerate() {
                        if r.probes(side == 0, b.d) {
                            base[j].entries += b.sum();
                            flags |= 1 << j;
                        }
                    }
                    if i == which {
                        flags |= PIVOT;
                    } else if flags & 2 != 0 {
                        flags |= OTHER;
                    }
                    lookup[side].add(b, flags);
                }
            }
        }
        bank.price(f, map, |side, d| lookup[side].at(d))?;
        let part = &parts[which];
        out.range = (part.supplied.start, part.supplied.stop);
        out.classes = part.rows.len() + part.cols.len();
        let mut cuts = [
            Corners::new(axes, part.supplied, true)?,
            Corners::new(axes, part.supplied, false)?,
        ];
        out.corners = cuts.iter().map(|c| c.rules.len()).sum();
        let mut amounts = Charges::default();
        for (m, n, paid) in bank.marks() {
            for (idx, profile) in base.iter_mut().enumerate() {
                if paid || m.flags & (1 << idx) != 0 {
                    profile.bytes += n;
                }
            }
            amounts.observe(m, n, paid, &mut cuts);
        }
        let [u, l, m] = base;
        let fixed = l.entries - maximum;
        let rank = amounts.minimize(u.best(l), part, fixed);
        let mut page = rank.best(m);
        for c in cuts {
            page = c.best(page, amounts.fixed + amounts.pivot, fixed);
        }
        out.bytes = [u.bytes, l.bytes, m.bytes, rank.bytes, page.bytes];
        out.pick = match arm {
            Arm::Uniform => u,
            Arm::Local => l,
            Arm::Mixed => m,
            Arm::Rank => rank,
            Arm::Page => page,
            Arm::Direct => unreachable!(),
        };
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn range_savings_equal_explicit_contacts() {
        for high in [true, false] {
            let mut choices = Corners {
                high,
                rules: (1..=10)
                    .map(|k| {
                        (
                            Rule {
                                kind: if high { Kind::High } else { Kind::Low },
                                start: 0,
                                stop: 12,
                                row: 11 - k,
                                col: k,
                            },
                            0,
                        )
                    })
                    .collect(),
                delta: vec![0; 11],
            };
            let mut brute = [0_i64; 10];
            for x in 0..13 {
                for y in 0..13 {
                    for z in 0..13 {
                        for w in 0..13 {
                            let mut mark = Mark::default();
                            for (i, d) in [x, y, z, w].into_iter().enumerate() {
                                let s = i / 2;
                                if d != 0 && (mark.low[s] == 0 || d < mark.low[s]) {
                                    mark.low[s] = d;
                                }
                                mark.high[s] = mark.high[s].max(d);
                            }
                            let n = if w == 0 { 704 } else { 4096 };
                            choices.observe(&mark, n);
                            for (i, (r, _)) in choices.rules.iter().enumerate() {
                                if ![x, y, z, w]
                                    .into_iter()
                                    .enumerate()
                                    .any(|(j, d)| d > 0 && r.probes(j < 2, d))
                                {
                                    brute[i] += n as i64;
                                }
                            }
                        }
                    }
                }
            }
            let mut sum = 0;
            for (step, want) in choices.delta.iter().zip(brute) {
                sum += step;
                assert_eq!(sum, want);
            }
        }
    }
    #[test]
    fn omitted_class_does_not_erase_paid_or_shared_blocks() {
        let mut c = Charges::default();
        let mut cuts = [true, false].map(|high| Corners {
            high,
            rules: vec![],
            delta: vec![0],
        });
        for (flags, paid, high) in [
            (PIVOT, true, 2),
            (OTHER | PIVOT, false, 2),
            (PIVOT, false, 2),
            (PIVOT, false, 3),
        ] {
            let m = Mark {
                flags,
                low: [2, 7],
                high: [high, 7],
            };
            c.observe(&m, 4096, paid, &mut cuts);
        }
        assert_eq!((c.fixed, c.pivot, c.total), (8192, 8192, [8192, 8192]));
        assert_eq!(c.saved[0][&2], 4096);
        assert_eq!(c.saved[1][&7], 8192);
    }
}
