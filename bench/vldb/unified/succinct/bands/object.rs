//! Orient the incidence relation by object. Physical groups now name
//! objects. The matrix contains sorted PS row ordinals within each
//! object. Logical row intervals are addressed by their ordinals alone,
//! with no second PS delimiter stream.
use super::super::bits::Span;
use super::{malformed, offsets, Bands, Bits, Code, Decoder, Head, Matrix, Work};
use super::{Moved, Terminal};
use std::io;

#[derive(Default, Clone, Copy)]
pub(in super::super) enum Orientation {
    #[default]
    Rows,
    Objects,
    Price,
    Paired(Option<usize>),
    Binary,
    Branch,
    BranchPrice,
    BranchDepth(usize),
    Ternary(Option<usize>),
    Terminal(Terminal),
    Shift {
        toll: u32,
        guard: bool,
    },
    Planes {
        toll: u32,
        guard: bool,
    },
    Lanes {
        toll: u32,
        guard: bool,
    },
    Local {
        toll: u32,
        guard: bool,
    },
    Detached {
        toll: u32,
        guard: bool,
    },
}

impl Orientation {
    pub(in super::super) fn requested(allow_terminal: bool) -> Self {
        match std::env::var("TL_SUCCINCT_AXIS").as_deref() {
            Ok("closure") => Self::Detached {
                toll: 0,
                guard: true,
            },
            Ok(v) if v.starts_with("closure-") || v.starts_with("detach-") => {
                let Some((policy, price)) = v.split_once('-') else {
                    return Self::Rows;
                };
                let guard = policy == "closure";
                if let Some(amount) = price.strip_prefix("shift-") {
                    amount
                        .parse()
                        .ok()
                        .map_or(Self::Rows, |toll| Self::Shift { toll, guard })
                } else if let Some(amount) = price.strip_prefix("planes-") {
                    amount
                        .parse()
                        .ok()
                        .map_or(Self::Rows, |toll| Self::Planes { toll, guard })
                } else if let Some(amount) = price.strip_prefix("lanes-") {
                    amount
                        .parse()
                        .ok()
                        .map_or(Self::Rows, |toll| Self::Lanes { toll, guard })
                } else if let Some(amount) = price.strip_prefix("local-") {
                    amount
                        .parse()
                        .ok()
                        .map_or(Self::Rows, |toll| Self::Local { toll, guard })
                } else {
                    price
                        .parse()
                        .ok()
                        .map_or(Self::Rows, |toll| Self::Detached { toll, guard })
                }
            }
            Ok("object") => Self::Objects,
            Ok("price") => Self::Price,
            Ok("ternary") => Self::Ternary(Some(usize::MAX)),
            Ok("ternary-price") if allow_terminal => {
                Terminal::requested().map_or(Self::Ternary(None), Self::Terminal)
            }
            Ok("ternary-price") => Self::Ternary(None),
            Ok(v) if v.starts_with("ternary-") => v[8..]
                .parse()
                .ok()
                .map_or(Self::Rows, |h| Self::Ternary(Some(h))),
            Ok("binary") => Self::Binary,
            Ok("branch") => Self::Branch,
            Ok("branch-price") => Self::BranchPrice,
            Ok(v) if v.starts_with("branch-") => {
                v[7..].parse().ok().map_or(Self::Rows, Self::BranchDepth)
            }
            Ok("paired") => Self::Paired(None),
            Ok(v) if v.starts_with("paired-") => v[7..]
                .parse()
                .ok()
                .filter(|k| (1..=15).contains(k))
                .map_or(Self::Rows, |k| Self::Paired(Some(k))),
            _ => Self::Rows,
        }
    }

    pub(in super::super) fn build<C: Code>(
        self,
        input: Vec<C>,
        positions: Vec<usize>,
        objects: usize,
        chain: &str,
    ) -> Bands {
        let n = input.len();
        if n == 0 {
            return Bands::build(input, positions, objects, chain);
        }
        match self {
            Self::Detached { toll, guard } => {
                Bands::detach(input, positions, objects, toll, guard, Moved::Global)
            }
            Self::Local { toll, guard } => {
                Bands::detach(input, positions, objects, toll, guard, Moved::Local)
            }
            Self::Shift { toll, guard } => {
                Bands::detach(input, positions, objects, toll, guard, Moved::Shift)
            }
            Self::Planes { toll, guard } => {
                Bands::detach(input, positions, objects, toll, guard, Moved::Planes)
            }
            Self::Lanes { toll, guard } => {
                Bands::detach(input, positions, objects, toll, guard, Moved::Lanes)
            }
            Self::Paired(d) => {
                let shift = d.unwrap_or_else(|| super::width(n).div_ceil(2).clamp(1, 15));
                Bands::pair(input, positions, objects, shift)
            }
            Self::Objects => Bands::transpose(input, positions, objects),
            Self::Price
                if 8 + super::width(positions.len()) as u128 * Bits::stream_bytes(n)
                    < super::width(objects) as u128 * Bits::stream_bytes(n) =>
            {
                Bands::transpose(input, positions, objects)
            }
            Self::Branch
            | Self::BranchPrice
            | Self::BranchDepth(_)
            | Self::Binary
            | Self::Ternary(_)
            | Self::Terminal(_) => Bands::forks(input, positions, objects, self),
            _ => Bands::build(input, positions, objects, chain),
        }
    }
}

pub(in super::super) enum Axis<'a> {
    Physical(&'a Bits),
    Logical(usize),
}

impl Axis<'_> {
    pub(in super::super) fn len(&self) -> usize {
        match self {
            Self::Physical(v) => v.len(),
            Self::Logical(m) => *m,
        }
    }

    pub(in super::super) fn ones(&self) -> usize {
        match self {
            Self::Physical(v) => v.ones(),
            Self::Logical(m) => *m,
        }
    }

    pub(in super::super) fn cut(&self, row: usize, w: &mut Work) -> usize {
        match self {
            Self::Physical(v) => v.cut(row, w),
            Self::Logical(_) => row,
        }
    }

    pub(in super::super) fn expand(&self, rows: Span, w: &mut Work) -> Span {
        match self {
            Self::Physical(v) => v.expand(rows, w),
            Self::Logical(_) => rows,
        }
    }

    pub(in super::super) fn group(&self, row: usize, w: &mut Work) -> Span {
        self.expand(row..row + 1, w)
    }
}

impl Bands {
    pub(in super::super) fn transpose<C: Code>(
        input: Vec<C>,
        positions: Vec<usize>,
        sigma: usize,
    ) -> Self {
        let n = input.len();
        let m = positions.len();
        let starts = Bits::starts(n, positions.into_iter());
        let mut freq = vec![0; sigma];
        for &o in &input {
            freq[o.value()] += 1;
        }
        let mut next = offsets(freq);
        let objects = Bits::starts(n, next.iter().copied());
        let mut rows = vec![C::default(); n];
        let mut seen = 0;
        for (i, o) in input.into_iter().enumerate() {
            seen += usize::from(starts.test(i, &mut Work::default()));
            let cursor = &mut next[o.value()];
            rows[*cursor] = C::ordinal(seen - 1);
            *cursor += 1;
        }
        assert_eq!(seen, m);
        drop(starts);
        drop(next);
        Self::object_axis(objects, C::finish(rows, m, false), m)
    }

    fn object_axis(starts: Bits, labels: Matrix, m: usize) -> Self {
        Self {
            starts,
            labels,
            shift: 0,
            child: None,
            excess: None,
            navigation: Default::default(),
            head: Head::Objects(m),
        }
    }

    pub(in super::super) fn decode_objects(
        input: &mut Decoder,
        n: usize,
        m: usize,
        objects: usize,
    ) -> io::Result<Self> {
        let starts = Bits::decode(input, n)?;
        if n == 0 || !starts.valid_starts(objects) {
            return Err(malformed());
        }
        let labels = Matrix::decode(input, n, m, false)?;
        Ok(Self::object_axis(starts, labels, m))
    }

    pub(in super::super) fn axis(&self) -> Axis<'_> {
        match &self.head {
            Head::Objects(n) => Axis::Logical(*n),
            Head::Detached(split) => Axis::Logical(split.rows()),
            Head::Forks(tree) => Axis::Logical(tree.rows()),
            _ => Axis::Physical(&self.starts),
        }
    }

    pub(super) fn transposed(&self) -> Option<Objects<'_>> {
        let Head::Objects(m) = self.head else {
            return None;
        };
        Some(Objects {
            objects: &self.starts,
            labels: &self.labels,
            m,
        })
    }

    pub(in super::super) fn is_transposed(&self) -> bool {
        matches!(self.head, Head::Objects(_))
    }
}

pub(super) struct Objects<'a> {
    objects: &'a Bits,
    labels: &'a Matrix,
    m: usize,
}

type Sink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

impl Objects<'_> {
    fn lower(&self, row: usize, items: Span, w: &mut Work) -> usize {
        if row == 0 {
            items.start
        } else if row == self.m {
            items.end
        } else {
            items.start + self.labels.less(items, row, w)
        }
    }

    pub(super) fn boundary(&self, row: usize, o: usize, w: &mut Work) -> usize {
        self.lower(row, self.objects.group(o, w), w)
    }

    pub(super) fn map(&self, rows: Span, o: usize, w: &mut Work) -> Span {
        let items = self.objects.group(o, w);
        if rows.len() == 1 {
            let base = items.start;
            let (offset, hit) = self.labels.lower_rank(items, rows.start, w);
            let start = base + offset;
            start..start + usize::from(hit)
        } else {
            self.lower(rows.start, items.clone(), w)..self.lower(rows.end, items, w)
        }
    }

    pub(super) fn weight(&self, rows: Span, w: &mut Work) -> usize {
        let all = 0..self.objects.len();
        if rows.len() == 1 {
            self.labels.map(all, rows.start, w).len()
        } else {
            self.lower(rows.end, all.clone(), w) - self.lower(rows.start, all, w)
        }
    }

    fn occurrences(&self, row: usize, band: Span, w: &mut Work) -> Span {
        let objects = self.objects.expand(band, w);
        self.labels.map(objects, row, w)
    }

    fn object(&self, i: usize, w: &mut Work) -> usize {
        self.objects.owner(self.labels.back(i, w).1, w)
    }

    pub(super) fn successor(&self, r: Span, lo: usize, w: &mut Work) -> Option<usize> {
        debug_assert_eq!(r.len(), 1);
        let first = self
            .occurrences(r.start, lo..self.objects.ones(), w)
            .next()?;
        Some(self.object(first, w))
    }

    pub(super) fn row(&self, rows: Span, band: Span, w: &mut Work, emit: &mut Sink) -> bool {
        debug_assert_eq!(rows.len(), 1);
        let bound = band.start..band.end.min(self.objects.ones());
        self.occurrences(rows.start, bound, w)
            .all(|i| emit(self.object(i, w), w))
    }

    pub(super) fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        mut emit: Option<&mut Sink>,
    ) -> u64 {
        debug_assert_eq!((a.len(), b.len()), (1, 1));
        let sigma = self.objects.ones();
        let x = self.occurrences(a.start, 0..sigma, w);
        let y = self.occurrences(b.start, 0..sigma, w);
        let (short, target, dense) = if x.len() > y.len() {
            (y, a.start, x.len() == sigma)
        } else {
            (x, b.start, y.len() == sigma)
        };
        if emit.is_none() && (dense || a == b) {
            return short.len() as u64;
        }
        let mut count = 0;
        for i in short {
            let o = self.object(i, w);
            if dense
                || a == b
                || !self
                    .labels
                    .map(self.objects.group(o, w), target, w)
                    .is_empty()
            {
                count += 1;
                if emit.as_mut().is_some_and(|f| !f(o, w)) {
                    break;
                }
            }
        }
        count
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::{
        tests::{check_intersections, check_lookups, sorted},
        Relation, Shape,
    };
    use super::*;
    use crate::contract::{Index, Triple, ORDERS};

    fn build(rows: &[Triple], axis: Orientation, forest: Option<&str>) -> Vec<u8> {
        let index = Relation::residual::<u32>(
            rows,
            None,
            vec![],
            None,
            "off",
            None,
            Shape { forest, axis },
        );
        let mut bytes = Vec::new();
        index.write(&mut bytes).unwrap();
        let size = index.size();
        assert_eq!(
            bytes.len() as u64,
            size.payload + size.navigation + size.framing
        );
        assert_eq!(size.replicas, 0);
        bytes
    }

    #[test]
    fn both_orientations_preserve_prefixes_intersections_and_ranges() {
        let mut rows = vec![];
        for s in 0..137u64 {
            for p in 0..5 {
                if (s + p) % 4 == 0 {
                    continue;
                }
                let id = if s == 136 { u64::MAX } else { 3 * s };
                for a in 0..(s + 2 * p) % 8 + 1 {
                    let o = if a == 7 { u64::MAX } else { (s * a + p) % 17 };
                    rows.extend([[id, p, o], [id, p, o]]);
                }
            }
        }
        rows.sort_unstable();
        let probes = [
            [0, 2, 2],
            [44, 2, 0],
            [3, 3, 9],
            [15, 0, 0],
            [99, 3, 2],
            [u64::MAX, 3, u64::MAX],
        ];
        for forest in [None, Some("direct"), Some("strip"), Some("cover")] {
            let bytes = build(&rows, Orientation::Objects, forest);
            assert_eq!(&bytes[..8], b"TLSUCC11");
            for policy in ["off", "predicate", "arithmetic", "direct"] {
                let index = Relation::open(&bytes).unwrap().with_alignment(policy);
                for order in ORDERS {
                    let oracle = sorted(&rows, order);
                    for &q in &probes {
                        check_lookups(&index, &oracle, order, q);
                    }
                }
                check_intersections(&index, &rows, &probes);
            }
        }
    }

    #[test]
    fn stable_object_lists_and_exact_price() {
        for (s, p, o) in [
            (1, 1, 1),
            (1, 1, 65),
            (63, 2, 2),
            (65, 3, 70),
            (61, 7, 523),
            (128, 2, 257),
        ] {
            let mut rows = vec![];
            for i in 0..4097u64 {
                rows.push([(31 * i) % s, (i / 5) % p, (i * 53) % o]);
            }
            rows.sort_unstable();
            rows.dedup();
            let flat = build(&rows, Orientation::Rows, None);
            let data = build(&rows, Orientation::Objects, None);
            let index = Relation::open(&data).unwrap();
            let groups = index.bands.axis().ones();
            let charge = Bits::stream_bytes(rows.len()) as i128;
            let width = super::super::width;
            assert_eq!(
                data.len() as i128 - flat.len() as i128,
                8 + charge * (width(groups) as i128 - width(index.domain[2].len()) as i128)
            );
            assert_eq!(
                build(&rows, Orientation::Price, None),
                if data.len() < flat.len() { data } else { flat }
            );
            let oracle = sorted(&rows, ORDERS[5]);
            let mut w = Work::default();
            for (t, &[s, p, o]) in oracle.iter().enumerate() {
                let r = index.bands.owner(t, &mut w);
                let (x, y) = index.label(r, &mut w);
                assert_eq!(index.domain[0].get(x, &mut w), s);
                assert_eq!(index.domain[1].get(y, &mut w), p);
                let z = index.domain[2].lookup(o, &mut w).unwrap();
                assert_eq!(index.bands.map(r..r + 1, z, &mut w), t..t + 1);
            }
        }
    }

    #[test]
    fn framing_and_truncation() {
        let data = build(
            &[[0, 0, 0], [0, 0, 1], [1, 0, 1]],
            Orientation::Objects,
            Some("cover"),
        );
        for i in 0..data.len() {
            assert!(Relation::open(&data[..i]).is_err());
        }
        let mut bytes = data;
        bytes[8] ^= 7;
        assert!(Relation::open(&bytes).is_err());
        assert_eq!(
            build(&[], Orientation::Rows, None),
            build(&[], Orientation::Objects, None)
        );
    }
}
