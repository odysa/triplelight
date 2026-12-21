//! A certified partition of moved labels into total functions of the
//! local PS ordinal. The lane of label j is j mod g, so there is no
//! permutation table. Each lane has one function, shared by all its labels.
use super::{
    malformed, price, width, Bits, Column, Decoder, Detached, Encoder, Mask, Matrix, Sink, Span,
    Vertical, Work,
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

pub(super) enum Function {
    Wavelet(Matrix),
    Vertical(Vertical),
}

impl Function {
    fn boundary(&self, row: usize, symbol: usize, w: &mut Work) -> usize {
        match self {
            Self::Wavelet(m) => m.boundary(row, symbol, w),
            Self::Vertical(v) => v.rank(row, symbol, w),
        }
    }
    fn map(&self, rows: Span, symbol: usize, w: &mut Work) -> Span {
        match self {
            Self::Wavelet(m) => m.map(rows, symbol, w),
            Self::Vertical(v) => v.rank(rows.start, symbol, w)..v.rank(rows.end, symbol, w),
        }
    }
    fn symbol(&self, row: usize, w: &mut Work) -> usize {
        match self {
            Self::Wavelet(m) => m.route(row, w).0,
            Self::Vertical(v) => v.symbol(row, w),
        }
    }
    fn route(&self, row: usize, w: &mut Work) -> (usize, usize) {
        match self {
            Self::Wavelet(m) => m.route(row, w),
            Self::Vertical(v) => {
                let x = v.symbol(row, w);
                (x, v.rank(row, x, w))
            }
        }
    }
    fn owner(&self, symbol: usize, pos: usize, w: &mut Work) -> usize {
        match self {
            Self::Wavelet(m) => m.back(pos, w).1,
            Self::Vertical(v) => v.owner(symbol, pos, w),
        }
    }
    fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        match self {
            Self::Wavelet(m) => m.encode(out),
            Self::Vertical(v) => v.encode(out),
        }
    }
}

pub(super) enum Hits {
    Mask(Mask),
    Lane {
        index: Arc<Function>,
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
            Self::Lane { index, digit, .. } => index.symbol(row, w) == *digit,
        }
    }

    pub(super) fn owner(&self, i: usize, w: &mut Work) -> usize {
        match self {
            Self::Mask(m) => m.owner(i, w),
            Self::Lane { index, run, digit } => index.owner(*digit, run.start + i, w),
        }
    }

    pub(super) fn owners(&self, span: Span, w: &mut Work, mut visit: impl FnMut(usize, &mut Work)) {
        match self {
            Self::Mask(m) => m.owners(span, w, visit),
            Self::Lane { index, run, digit } => {
                for i in span {
                    let row = index.owner(*digit, run.start + i, w);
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
                if x.is_empty() || y.is_empty() {
                    return Some(0);
                }
                if let (Function::Vertical(l), Function::Vertical(r)) = (a.as_ref(), b.as_ref()) {
                    let mut range = 0..l.rows();
                    for (column, span) in [(self, &x), (other, &y)] {
                        if span.start > 0 {
                            range.start = range.start.max(column.owner(span.start, w));
                        }
                        if span.end < column.len() {
                            range.end = range.end.min(column.owner(span.end - 1, w) + 1);
                        }
                    }
                    return Some(Vertical::join((l, *i), (r, *j), range, w, emit));
                }
                let (Function::Wavelet(a), Function::Wavelet(b)) = (a.as_ref(), b.as_ref()) else {
                    return None;
                };
                let bytes = pullback()?;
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
pub(super) struct Lanes(Vec<Arc<Function>>);

impl Lanes {
    pub(super) fn indices(&self) -> impl Iterator<Item = &Function> {
        self.0.iter().map(AsRef::as_ref)
    }

    pub(super) fn vertical(&self) -> bool {
        matches!(self.indices().next(), Some(Function::Vertical(_)))
    }
    pub(super) fn vertical_savings(g: usize, d: usize, batches: &[Vec<u32>]) -> usize {
        if g == 0 || batches.iter().any(|hits| hits.len() > u16::MAX as usize) {
            return 0;
        }
        let (mut matrix, mut planes) = (0, 0);
        for i in 0..g {
            let sigma = (batches.len() - i).div_ceil(g);
            let Some(bytes) = Vertical::price(d, sigma) else {
                return 0;
            };
            planes += bytes;
            matrix += width(sigma) * Bits::stream_bytes(d) as usize;
        }
        matrix.saturating_sub(planes)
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

    pub(super) fn build(g: usize, d: usize, batches: &[Vec<u32>], vertical: bool) -> Self {
        let mut lanes = Vec::with_capacity(g);
        for i in 0..g {
            let sigma = (batches.len() - i).div_ceil(g);
            if vertical {
                let index = Vertical::build(d, sigma, batches[i..].iter().step_by(g));
                lanes.push(Arc::new(Function::Vertical(index)));
                continue;
            }
            let mut symbols = vec![0usize; d];
            for (j, batch) in batches[i..].iter().step_by(g).enumerate() {
                for &row in batch {
                    symbols[row as usize] = j;
                }
            }
            lanes.push(Arc::new(Function::Wavelet(Matrix::new(
                symbols, sigma, false,
            ))));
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
        vertical: bool,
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
            let lane = if vertical {
                Function::Vertical(Vertical::decode(input, d, symbols)?)
            } else {
                Function::Wavelet(Matrix::decode(input, d, symbols, false)?)
            };
            indices.push(Arc::new(lane));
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
            let x = lane.symbol(a, w);
            if x == lane.symbol(b, w) {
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
                let table = Lanes::build(g, d, &source, false);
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
