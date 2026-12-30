//! Certify interval geometry and compile full-degree decisions before incidence access.
use crate::{
    check,
    lookup::Lookup,
    margins::Margin,
    policy::{Kind, Rule},
};
use std::{collections::BTreeMap, io};

#[derive(Clone, Copy, Eq, PartialEq)]
pub(crate) enum Arm {
    FullRow,
    FullCol,
    Uniform,
    Local,
    Mixed,
}

#[derive(Clone, Copy)]
struct Band {
    d: u32,
    count: u32,
    base: u32,
    mass: u64,
}
impl Band {
    fn sum(self) -> u64 {
        u64::from(self.d) * u64::from(self.count)
    }
}

struct Axis {
    bands: Vec<Band>,
    n: u64,
    len: u32,
}
impl Axis {
    fn new(m: &Margin) -> Self {
        let mut a = Self {
            bands: Vec::new(),
            n: 0,
            len: 0,
        };
        for (d, count) in m.buckets() {
            let band = Band {
                d,
                count,
                base: a.len,
                mass: a.n,
            };
            a.bands.push(band);
            a.n += band.sum();
            a.len += count;
        }
        a
    }
    fn rank(&self, k: u32) -> usize {
        self.bands.partition_point(|b| b.base + b.count <= k)
    }
    fn mass(&self, k: u32) -> u64 {
        let Some(b) = self.bands.get(self.rank(k)) else {
            return self.n;
        };
        b.mass + u64::from(k - b.base) * u64::from(b.d)
    }
    fn degree(&self, k: u32) -> u32 {
        self.bands[self.rank(k)].d
    }
    fn greater(&self, k: u32) -> usize {
        self.bands.partition_point(|b| b.d > k)
    }
    fn cut(&self, k: u32) -> u32 {
        self.bands.get(self.greater(k)).map_or(self.len, |b| b.base)
    }
}

fn slack(r: &Axis, c: &Axis, k: u32) -> io::Result<u64> {
    let head = c.cut(k);
    let capacity = u64::from(k) * u64::from(head) + c.n - c.mass(head);
    let top = r.mass(k);
    check(capacity >= top, "infeasible margins")?;
    Ok(capacity - top)
}

fn certify(r: &Axis, c: &Axis, rules: &[Rule]) -> io::Result<()> {
    let mut tests = vec![0, r.len];
    tests.extend(r.bands.iter().map(|b| b.base));
    tests.extend(c.bands.iter().map(|b| b.d));
    tests.extend(rules.iter().map(|p| p.stop));
    tests.sort_unstable();
    tests.dedup();
    for k in tests {
        let p = rules[rules.partition_point(|p| p.stop < k)];
        let tight = p.kind == Kind::Forced || k == p.start || k == p.stop;
        check((slack(r, c, k)? == 0) == tight, "incorrect tight cuts")?;
    }
    for &p in rules {
        let (s, t) = (p.start, p.stop);
        match p.kind {
            Kind::Forced => check(p.row == 0 && p.col == 0, "forced thresholds")?,
            _ => {
                check(
                    t > s + 1
                        && slack(r, c, s + 1)? > 0
                        && slack(r, c, t - 1)? > 0
                        && (s == 0 || r.degree(s - 1) > r.degree(s))
                        && (t == r.len || r.degree(t - 1) > r.degree(t)),
                    "split or trivial piece",
                )?;
                let k = p.col;
                match p.kind {
                    Kind::High => check(
                        s + 2 <= k && k < t && slack(r, c, k)? == 1 && p.row == r.degree(k - 1),
                        "bad high cut",
                    )?,
                    Kind::Low => check(
                        s < k && k + 2 <= t && slack(r, c, k)? == 1 && p.row == r.degree(k),
                        "bad low cut",
                    )?,
                    _ => (),
                }
            }
        }
    }
    Ok(())
}

fn best(bands: &[Band]) -> (u64, u32) {
    let chosen = bands
        .iter()
        .min_by_key(|b| (std::cmp::Reverse(b.sum()), b.d))
        .unwrap();
    (
        bands.iter().map(|b| b.sum()).sum::<u64>() - chosen.sum(),
        chosen.d,
    )
}

struct Options<'a> {
    rows: &'a [Band],
    cols: &'a [Band],
    full: u32,
    row: (u64, Rule),
    col: (u64, Rule),
    supplied: Rule,
}
impl<'a> Options<'a> {
    fn new(r: &'a Axis, c: &'a Axis, p: Rule) -> io::Result<Self> {
        let rows = &r.bands[r.rank(p.start)..r.rank(p.stop)];
        let cols = &c.bands[c.greater(p.stop - 1)..c.greater(p.start)];
        check(
            !rows.is_empty() && !cols.is_empty(),
            "empty variable window",
        )?;
        let (rp, a) = best(rows);
        let (cp, b) = best(cols);
        let mut row = (
            rp,
            Rule {
                kind: Kind::Row,
                row: a,
                col: 0,
                ..p
            },
        );
        let mut col = (
            cp,
            Rule {
                kind: Kind::Col,
                row: 0,
                col: b,
                ..p
            },
        );
        if rp == 0 {
            col = row;
        } else if cp == 0 {
            row = col;
        }
        match p.kind {
            Kind::Row => check(rp <= cp && p == row.1, "row choice")?,
            Kind::Col => check(cp < rp && p == col.1, "column choice")?,
            _ => (),
        }
        Ok(Self {
            rows,
            cols,
            full: c.cut(p.stop - 1),
            row,
            col,
            supplied: p,
        })
    }
}

#[derive(Default)]
struct Residual {
    n: u64,
    a: u64,
    b: u64,
    u: u64,
    v: u64,
    su: u64,
    sv: u64,
}
impl Residual {
    fn finish(&self, p: Rule) -> io::Result<u128> {
        let mul = |a: u64, b: u64| u128::from(a) * u128::from(b);
        match p.kind {
            Kind::Row => {
                check(self.a == u64::from(p.row) * self.n, "row residual")?;
                Ok(mul(u64::from(p.row), self.b))
            }
            Kind::Col => {
                check(self.b == u64::from(p.col) * self.n, "col residual")?;
                Ok(mul(self.a, u64::from(p.col)))
            }
            Kind::Low => {
                check(self.n <= 1, "low residual")?;
                Ok(mul(self.a, self.b))
            }
            Kind::High => {
                let size = self.u * self.v;
                check(size >= self.n && size - self.n <= 1, "high residual")?;
                let a = self.su * self.v - self.a;
                let b = self.sv * self.u - self.b;
                Ok(mul(self.su, self.sv) - mul(a, b))
            }
            Kind::Forced => unreachable!(),
        }
    }
}

struct Piece {
    rule: Rule,
    min: u32,
    max: u32,
    rem: Residual,
}

struct Selection {
    near: Vec<u32>,
    far: BTreeMap<u32, u32>,
    pub price: u64,
}
impl Selection {
    fn new() -> Self {
        Self {
            near: vec![0; 2048],
            far: BTreeMap::new(),
            price: 0,
        }
    }
    fn add(&mut self, b: Band, i: u32) {
        self.price += b.sum();
        if (b.d as usize) < self.near.len() {
            self.near[b.d as usize] = i;
        } else {
            self.far.insert(b.d, i);
        }
    }
    fn at(&self, d: u32) -> u32 {
        if (d as usize) < self.near.len() {
            self.near[d as usize]
        } else {
            self.far.get(&d).copied().unwrap_or(0)
        }
    }
}

pub(crate) struct Schedule {
    full: bool,
    pieces: Vec<Piece>,
    rows: Selection,
    cols: Selection,
    answer: u128,
    pub duplicates: u64,
    pub forced_encounters: u64,
    pub forced_mass: u64,
    pub uniform: u64,
    pub local: u64,
}

impl Schedule {
    pub(crate) fn build(map: &Lookup, rules: &[Rule], arm: Arm) -> io::Result<Self> {
        let r = Axis::new(&map.outgoing);
        let c = Axis::new(&map.incoming);
        check(r.n == c.n, "mass")?;
        certify(&r, &c, rules)?;
        let parts = rules
            .iter()
            .copied()
            .filter(|p| p.kind != Kind::Forced)
            .map(|p| Options::new(&r, &c, p))
            .collect::<io::Result<Vec<_>>>()?;
        let rx = parts.iter().map(|p| p.row.0).sum::<u64>();
        let cy = parts.iter().map(|p| p.col.0).sum::<u64>();
        let mut out = Self {
            full: matches!(arm, Arm::FullRow | Arm::FullCol),
            pieces: vec![],
            rows: Selection::new(),
            cols: Selection::new(),
            answer: 0,
            duplicates: 0,
            forced_encounters: 0,
            forced_mass: 0,
            uniform: rx.min(cy),
            local: parts.iter().map(|p| p.row.0.min(p.col.0)).sum(),
        };
        if out.full {
            if arm == Arm::FullRow {
                out.rows.price = r.n;
            } else {
                out.cols.price = r.n;
            }
            return Ok(out);
        }
        // Every column is full only down to its last tight cut. This
        // also handles a column ending inside a coalesced forced span.
        for b in &c.bands {
            let p = rules[rules.partition_point(|p| p.stop < b.d)];
            let top = if b.d == p.stop || p.kind == Kind::Forced {
                b.d
            } else {
                p.start
            };
            out.answer += u128::from(b.sum()) * u128::from(r.mass(top));
            out.forced_mass += u64::from(top) * u64::from(b.count);
        }
        let mut mass = out.forced_mass;
        for part in parts {
            let p = match arm {
                Arm::Uniform => {
                    if rx <= cy {
                        part.row.1
                    } else {
                        part.col.1
                    }
                }
                Arm::Local => {
                    if part.row.0 <= part.col.0 {
                        part.row.1
                    } else {
                        part.col.1
                    }
                }
                Arm::Mixed => part.supplied,
                _ => unreachable!(),
            };
            let i = out.pieces.len() as u32 + 1;
            let before = out.rows.price + out.cols.price;
            let mut rem = Residual::default();
            for &b in part.rows {
                let n = u64::from(b.d - part.full) * u64::from(b.count);
                rem.n += n;
                rem.a += n * u64::from(b.d);
                if p.probes(true, b.d) {
                    out.rows.add(b, i);
                } else {
                    rem.u += u64::from(b.count);
                    rem.su += b.sum();
                }
            }
            let mut incoming = 0;
            for &b in part.cols {
                let n = u64::from(b.d - p.start) * u64::from(b.count);
                incoming += n;
                rem.b += n * u64::from(b.d);
                if p.probes(false, b.d) {
                    out.cols.add(b, i);
                } else {
                    rem.v += u64::from(b.count);
                    rem.sv += b.sum();
                }
            }
            check(incoming == rem.n, "variable margins")?;
            let price = out.rows.price + out.cols.price - before;
            if arm == Arm::Mixed {
                let local = part.row.0.min(part.col.0);
                if matches!(p.kind, Kind::Low | Kind::High) {
                    check(price < local, "unprofitable corner")?;
                } else {
                    check(price == local, "wrong one-direction price")?;
                }
            }
            mass += rem.n;
            out.pieces.push(Piece {
                rule: p,
                min: part.rows.last().unwrap().d,
                max: part.rows[0].d,
                rem,
            });
        }
        check(mass == r.n, "forced+variable mass")?;
        Ok(out)
    }

    pub(crate) fn price(&self, row: bool) -> u64 {
        if row {
            self.rows.price
        } else {
            self.cols.price
        }
    }
    pub(crate) fn lookup(&self, row: bool, d: u32) -> u32 {
        if self.full {
            1
        } else if row {
            self.rows.at(d)
        } else {
            self.cols.at(d)
        }
    }
    #[inline]
    pub(crate) fn observe(&mut self, row: bool, id: u32, r: u32, c: u32) -> io::Result<()> {
        if !self.full {
            let piece = &mut self.pieces[id as usize - 1];
            let rule = piece.rule;
            if (row && c >= rule.stop) || (!row && r > piece.max) {
                self.forced_encounters += 1;
                return Ok(());
            }
            check(
                c > rule.start && c < rule.stop && piece.min <= r && r <= piece.max,
                "impossible incidence",
            )?;
            if !row && rule.probes(true, r) {
                self.duplicates += 1;
                return Ok(());
            }
            let rem = &mut piece.rem;
            check(
                rem.n > 0 && rem.a >= u64::from(r) && rem.b >= u64::from(c),
                "overdraw",
            )?;
            rem.n -= 1;
            rem.a -= u64::from(r);
            rem.b -= u64::from(c);
        }
        self.answer += u128::from(r) * u128::from(c);
        Ok(())
    }

    pub(crate) fn finish(&self, n: u64) -> io::Result<(u128, u64, u64)> {
        let mut answer = self.answer;
        let mut residual = 0;
        let mut defects = 0;
        for p in &self.pieces {
            answer += p.rem.finish(p.rule)?;
            residual += p.rem.n;
            defects += match p.rule.kind {
                Kind::Low => p.rem.n,
                Kind::High => p.rem.u * p.rem.v - p.rem.n,
                _ => 0,
            };
        }
        check(
            self.rows.price + self.cols.price + self.forced_mass + residual
                == n + self.duplicates + self.forced_encounters,
            "encounter accounting",
        )?;
        Ok((answer, residual, defects))
    }
}
