//! A certified partition of moved labels into total functions of the
//! local PS ordinal. The lane of label j is j mod g, so there is no
//! permutation table. Each lane has one matrix, shared by all its labels.
use super::{
    malformed, price, width, Bits, Column, Decoder, Detached, Encoder, Mask, Matrix, Sink, Span,
    Work,
};
use std::io;
use std::sync::{Arc, OnceLock};

const LIMIT: usize = 32;

fn pullback() -> Option<bool> {
    static MODE: OnceLock<Option<bool>> = OnceLock::new();
    *MODE.get_or_init(|| match std::env::var("TL_SUCCINCT_LANE_MEET").as_deref() {
        Ok("stream") => Some(false),
        Ok("bytes") => Some(true),
        _ => None,
    })
}

pub(super) enum Hits {
    Mask(Mask),
    Lane {
        index: Arc<Matrix>,
        digit: usize,
        run: Span,
    },
}

impl Hits {
    pub(super) fn len(&self) -> usize {
        match self {
            Self::Mask(m) => m.len(),
            Self::Lane { run, .. } => run.len(),
        }
    }

    pub(super) fn rank(&self, row: usize, w: &mut Work) -> usize {
        match self {
            Self::Mask(m) => m.rank(row, w),
            Self::Lane { index, digit, run } => index.boundary(row, *digit, w) - run.start,
        }
    }

    pub(super) fn map(&self, rows: Span, w: &mut Work) -> Span {
        match self {
            Self::Mask(m) => m.map(rows, w),
            Self::Lane { index, digit, run } => {
                let range = index.map(rows, *digit, w);
                range.start - run.start..range.end - run.start
            }
        }
    }

    pub(super) fn hit(&self, row: usize, w: &mut Work) -> bool {
        match self {
            Self::Mask(m) => m.hit(row, w),
            Self::Lane { index, digit, .. } => index.route(row, w).0 == *digit,
        }
    }

    pub(super) fn owner(&self, i: usize, w: &mut Work) -> usize {
        match self {
            Self::Mask(m) => m.owner(i, w),
            Self::Lane { index, run, .. } => index.back(run.start + i, w).1,
        }
    }

    pub(super) fn owners(&self, span: Span, w: &mut Work, mut visit: impl FnMut(usize, &mut Work)) {
        match self {
            Self::Mask(m) => m.owners(span, w, visit),
            Self::Lane { index, run, .. } => {
                for i in span {
                    let row = index.back(run.start + i, w).1;
                    visit(row, w);
                }
            }
        }
    }

    /// Different labels in one lane cannot share an owner. Distinct
    /// lanes share a coordinate space, even on partial terminal runs.
    pub(super) fn intersect(
        &self,
        x: Span,
        other: &Self,
        y: Span,
        w: &mut Work,
        emit: Option<&mut Sink>,
    ) -> Option<u64> {
        match (self, other) {
            (Self::Mask(a), Self::Mask(b)) => Some(a.intersect(x, b, y, w, emit)),
            (
                Self::Lane {
                    index: a, digit: i, ..
                },
                Self::Lane {
                    index: b, digit: j, ..
                },
            ) if Arc::ptr_eq(a, b) => {
                if i != j {
                    return Some(0);
                }
                let common = x.start.max(y.start)..x.end.min(y.end);
                if let Some(sink) = emit {
                    let mut n = 0;
                    for at in common {
                        n += 1;
                        if !sink(self.owner(at, w), w) {
                            break;
                        }
                    }
                    Some(n)
                } else {
                    Some(common.len() as u64)
                }
            }
            (
                Self::Lane {
                    index: a, digit: i, ..
                },
                Self::Lane {
                    index: b, digit: j, ..
                },
            ) => {
                let bytes = pullback()?;
                if x.is_empty() || y.is_empty() {
                    return Some(0);
                }
                // Coordinate monotonicity makes the outer owners exact
                // bounds for every occurrence between the two cuts.
                let lo = self.owner(x.start, w).max(other.owner(y.start, w));
                let hi = self.owner(x.end - 1, w).min(other.owner(y.end - 1, w)) + 1;
                Some(if bytes {
                    Matrix::synchronized::<true>((a, *i), (b, *j), lo..hi, w, emit)
                } else {
                    Matrix::synchronized::<false>((a, *i), (b, *j), lo..hi, w, emit)
                })
            }
            _ => None,
        }
    }
}

#[derive(Default)]
pub(super) struct Lanes(Vec<Arc<Matrix>>);

impl Lanes {
    pub(super) fn indices(&self) -> impl Iterator<Item = &Matrix> {
        self.0.iter().map(AsRef::as_ref)
    }

    pub(super) fn count(&self) -> usize {
        self.0.len()
    }

    pub(super) fn plan(rows: usize, d: usize, batches: &[Vec<u32>]) -> Option<(usize, usize)> {
        let k = batches.len();
        let edges = batches.iter().map(Vec::len).sum::<usize>();
        if d == 0 || !edges.is_multiple_of(d) {
            return None;
        }
        let g = edges / d;
        if g == 0 || g > k || g > LIMIT {
            return None;
        }
        let planes: usize = (0..g).map(|i| width((k - i).div_ceil(g))).sum();
        let cost = 8 * k.div_ceil(2) + planes * Bits::stream_bytes(d) as usize;
        let before = batches.iter().map(|b| price(d, b.len())).sum::<usize>();
        if cost >= before {
            return None;
        }
        // Cardinality equality is necessary but not sufficient. Test
        // pairwise disjointness exactly with one reused bit per owner.
        let mut seen = vec![0u64; rows.div_ceil(64)];
        for i in 0..g {
            if batches[i..].iter().step_by(g).map(Vec::len).sum::<usize>() != d {
                return None;
            }
            seen.fill(0);
            for &row in batches[i..].iter().step_by(g).flatten() {
                let word = &mut seen[row as usize / 64];
                let bit = 1 << (row % 64);
                if *word & bit != 0 {
                    return None;
                }
                *word |= bit;
            }
        }
        Some((g, before - cost))
    }

    pub(super) fn build(g: usize, d: usize, batches: &[Vec<u32>]) -> Self {
        let mut lanes = Vec::with_capacity(g);
        for i in 0..g {
            let mut symbols = vec![0usize; d];
            for (j, batch) in batches[i..].iter().step_by(g).enumerate() {
                for &row in batch {
                    symbols[row as usize] = j;
                }
            }
            lanes.push(Arc::new(Matrix::new(
                symbols,
                (batches.len() - i).div_ceil(g),
                false,
            )));
        }
        Self(lanes)
    }

    pub(super) fn column(&self, j: usize, d: usize) -> Hits {
        let i = j % self.count();
        let digit = j / self.count();
        let index = self.0[i].clone();
        let run = index.map(0..d, digit, &mut Work::default());
        Hits::Lane { index, digit, run }
    }

    pub(super) fn encode(&self, columns: &[Column], out: &mut Encoder) -> io::Result<()> {
        if self.count() == 0 {
            for c in columns {
                let Hits::Mask(mask) = &c.hits else {
                    unreachable!()
                };
                out.header(&[c.code as u64 | ((mask.len() as u64) << 32)])?;
                mask.encode(out)?;
            }
        } else {
            for pair in columns.chunks(2) {
                let hi = pair.get(1).map_or(0, |c| c.code as u64);
                out.directory(&[pair[0].code as u64 | (hi << 32)])?;
            }
            for lane in &self.0 {
                lane.encode(out)?;
            }
        }
        Ok(())
    }

    pub(super) fn decode(
        input: &mut Decoder,
        g: usize,
        d: usize,
        k: usize,
        objects: usize,
    ) -> io::Result<(Self, Vec<Column>)> {
        if g == 0 || g > LIMIT || g > k {
            return Err(malformed());
        }
        let keys = input.words(k.div_ceil(2))?;
        if k % 2 == 1 && keys[k / 2] >> 32 != 0 {
            return Err(malformed());
        }
        let mut indices = Vec::with_capacity(g);
        for i in 0..g {
            let symbols = (k - i).div_ceil(g);
            if symbols > d {
                return Err(malformed());
            }
            indices.push(Arc::new(Matrix::decode(input, d, symbols, false)?));
        }
        let lanes = Self(indices);
        let mut columns: Vec<Column> = Vec::with_capacity(k);
        let mut base = 0;
        for j in 0..k {
            let code = (keys[j / 2] >> (32 * (j % 2))) as u32 as usize;
            if code >= objects || columns.last().is_some_and(|c| c.code >= code) {
                return Err(malformed());
            }
            let hits = lanes.column(j, d);
            if hits.len() == 0 {
                return Err(malformed());
            }
            let n = hits.len();
            columns.push(Column { code, base, hits });
            base += n;
        }
        if base != g * d {
            return Err(malformed());
        }
        Ok((lanes, columns))
    }
}

impl Detached {
    /// Only a single active PS row is needed. The result consists of
    /// (global object code, absolute occurrence address) pairs.
    pub(super) fn single(&self, row: usize, w: &mut Work) -> Vec<(usize, usize)> {
        let mut hits = Vec::with_capacity(self.lanes.count());
        for (i, lane) in self.lanes.0.iter().enumerate() {
            let (symbol, pos) = lane.route(row, w);
            let c = &self.columns[symbol * self.lanes.count() + i];
            let Hits::Lane { run, .. } = &c.hits else {
                unreachable!()
            };
            w.read_bytes += 4;
            hits.push((c.code, c.base + pos - run.start));
        }
        w.buffered += hits.len() as u64;
        if !hits.is_sorted() {
            hits.sort_unstable();
            w.sorted += hits.len() as u64;
        }
        hits
    }

    pub(super) fn common(
        &self,
        a: usize,
        b: usize,
        labels: bool,
        w: &mut Work,
    ) -> (u64, Vec<usize>) {
        let mut codes = Vec::new();
        let mut count = 0;
        for (i, lane) in self.lanes.0.iter().enumerate() {
            let x = lane.route(a, w).0;
            if x == lane.route(b, w).0 {
                count += 1;
                if labels {
                    w.read_bytes += 4;
                    codes.push(self.columns[x * self.lanes.count() + i].code);
                }
            }
        }
        w.buffered += codes.len() as u64;
        if !codes.is_sorted() {
            codes.sort_unstable();
            w.sorted += codes.len() as u64;
        }
        (count, codes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_duplicate_with_unchanged_counts_rejects_the_implicit_assignment() {
        let d = 997;
        let mut columns = vec![Vec::new(); 15];
        for r in 0..d {
            for i in 0..3 {
                columns[3 * ((r * (1 + i) + i) % 5) + i].push(r as u32);
            }
        }
        assert_eq!(Lanes::plan(d, d, &columns).unwrap().0, 3);
        // Row one appears in both labels 0 and 3. Row zero disappears
        // from this lane. All per-column and per-lane counts still match.
        columns[0][0] = 1;
        assert!(Lanes::plan(d, d, &columns).is_none());
        columns[0].pop();
        assert!(Lanes::plan(d, d, &columns).is_none());
        let wide = vec![(0..d as u32).collect::<Vec<_>>(); LIMIT + 1];
        assert!(Lanes::plan(d, d, &wide).is_none());
    }

    #[test]
    fn certified_lanes_are_stable_order_isomorphisms_on_unequal_alphabets() {
        for d in [1, 65, 513, 4099] {
            for g in [1, 2, 3, 5, 17, 32] {
                let k = (7 * g - 1).min(d * g);
                let mut source = vec![Vec::new(); k];
                for r in 0..d {
                    for i in 0..g {
                        let sigma = (k - i).div_ceil(g);
                        let x = (r + 5 * i) % sigma;
                        source[x * g + i].push(r as u32);
                    }
                }
                let (selected, delta) = Lanes::plan(d, d, &source).unwrap();
                assert_eq!(g, selected);
                assert!(delta > 0);
                let table = Lanes::build(g, d, &source);
                let mut w = Work::default();
                for (j, expected) in source.iter().enumerate() {
                    let hits = table.column(j, d);
                    assert_eq!(hits.len(), expected.len());
                    let mut actual = vec![];
                    hits.owners(0..hits.len(), &mut w, |i, _| actual.push(i as u32));
                    assert_eq!(&actual, expected);
                    for r in [0, d / 3, d - 1, d] {
                        let rank = expected.partition_point(|&x| x < r as u32);
                        assert_eq!(hits.rank(r, &mut w), rank);
                        if r != d {
                            let yes = expected.contains(&(r as u32));
                            assert_eq!(hits.hit(r, &mut w), yes);
                            assert_eq!(hits.map(r..r + 1, &mut w), rank..rank + usize::from(yes));
                        }
                    }
                }
            }
        }
    }
}
