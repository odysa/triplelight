//! Succinct relation with an order-preserving contraction of SP groups.
//! The default uses a single object matrix. Opt-in physical alternatives
//! include object-major ranking and paired projections with local matchings.
mod alphabet;
mod bands;
mod bits;
mod codes;
mod columns;
pub mod feed;
mod forest;
#[cfg(feature = "fiber")]
#[path = "../hybrid/mod.rs"]
pub mod hybrid;
mod image;
mod quotient;
mod reverse;
mod scan;
mod terminals;
#[cfg(test)]
mod tests;
mod transport;

use crate::contract::{Index, Order, Size, Triple, Work};
use alphabet::Alphabet;
use bands::{Bands, Orientation};
use bits::{Bits, Code, Fold, Matrix, SupportRanks};
use forest::Forest;
use quotient::Quotients;
use scan::Tail;
use std::io;
use terminals::Terminals;

// Streaming permits one high boundary bit alongside each ordinal.
const P_LIMIT: usize = 1 << 15;
const O_LIMIT: usize = 1 << 31;

#[derive(Default)]
struct Shape<'a> {
    forest: Option<&'a str>,
    axis: Orientation,
}

#[cfg(test)]
impl<'a> From<Option<&'a str>> for Shape<'a> {
    fn from(forest: Option<&'a str>) -> Self {
        Self {
            forest,
            ..Default::default()
        }
    }
}

pub struct Relation {
    domain: [Alphabet; 3],
    subjects: Bits,
    predicates: Matrix,
    bands: Bands,
    forest: Option<Forest>,
    alignment: reverse::Alignment,
    terminals: Option<Terminals>,
    quotients: Option<Quotients>,
}

fn distinct<'a>(input: &'a [Triple], removed: &'a [u64]) -> impl Iterator<Item = Triple> + 'a {
    input.iter().enumerate().filter_map(move |(i, &row)| {
        let retained = removed.is_empty() || removed[i / 64] >> (i % 64) & 1 == 0;
        (retained && (i == 0 || row != input[i - 1])).then_some(row)
    })
}

impl Relation {
    /// Collect local alphabets and route the second pass with predicate
    /// counters. The staging array has only object ordinals, never triples.
    pub(super) fn construct(input: &[Triple], budget: usize) -> Self {
        Self::assemble(input, budget, "off", None)
    }

    fn assemble(input: &[Triple], budget: usize, chain: &str, quotient: Option<usize>) -> Self {
        let mode = std::env::var("TL_SUCCINCT_BUILD").unwrap_or_default();
        let ranked = matches!(mode.as_str(), "ranked" | "fused");
        if matches!(mode.as_str(), "packed" | "fused") && u32::try_from(input.len()).is_ok() {
            Self::compile::<u32>(input, budget, ranked, chain, quotient)
        } else {
            Self::compile::<usize>(input, budget, ranked, chain, quotient)
        }
    }

    fn compile<C: Code>(
        input: &[Triple],
        budget: usize,
        ranked: bool,
        chain: &str,
        quotient: Option<usize>,
    ) -> Self {
        let preordered = ranked && budget != 0;
        let mut objects = Vec::new();
        if preordered {
            objects.reserve_exact(input.len());
            objects.extend(distinct(input, &[]).map(|[_, _, o]| o));
            objects.sort_unstable();
        }
        let (terminals, removed, expected) =
            Terminals::factor(input, budget, preordered.then_some(&mut objects), chain);
        let initial = preordered.then_some(objects);
        let forest = std::env::var("TL_SUCCINCT_FOREST").ok();
        let shape = if budget == 0 && quotient.is_none() && chain == "off" {
            Shape {
                forest: forest.as_deref(),
                axis: Orientation::requested(forest.is_none() && input.len() <= O_LIMIT),
            }
        } else {
            Shape::default()
        };
        let pivot = std::env::var("TL_SUCCINCT_PIVOT");
        let relation = Self::place::<C>(
            input,
            terminals,
            removed,
            initial,
            chain,
            quotient,
            (shape, pivot.as_deref().ok()),
        );
        if let Some(price) = expected {
            let size = relation.size();
            assert_eq!(
                price
                    + u128::from(size.replicas)
                    + relation.quotients.as_ref().map_or(0, Quotients::framing),
                u128::from(size.payload + size.replicas + size.navigation + size.framing)
                    + relation.span_savings(),
                "joint image prediction"
            );
        }
        relation
    }

    /// The fiber adapter supplies an immutable exclusion mask. Keep
    /// the ranked input in place even when this call borrows the mask.
    #[cfg(feature = "fiber")]
    fn selected(input: &[Triple], removed: &[u64]) -> Self {
        assert_eq!(removed.len(), input.len().div_ceil(64));
        assert!(u32::try_from(input.len()).is_ok());
        Self::residual::<u32>(input, None, removed, None, "off", None, Shape::default())
    }

    /// The A20 planner prices before optional role span cuts. This
    /// reconstructs the exact original quote without expanding any map.
    fn span_savings(&self) -> u128 {
        self.domain.iter().map(Alphabet::span_savings).sum::<u128>()
            + self.terminals.as_ref().map_or(0, Terminals::span_savings)
    }

    #[cfg(any(test, feature = "fiber"))]
    fn residual<C: Code>(
        input: &[Triple],
        terminals: Option<Terminals>,
        removed: impl AsRef<[u64]>,
        initial: Option<Vec<u64>>,
        chain: &str,
        quotient: Option<usize>,
        shape: Shape,
    ) -> Self {
        Self::place::<C>(
            input,
            terminals,
            removed,
            initial,
            chain,
            quotient,
            (shape, None),
        )
    }

    fn place<C: Code>(
        input: &[Triple],
        terminals: Option<Terminals>,
        removed: impl AsRef<[u64]>,
        initial: Option<Vec<u64>>,
        chain: &str,
        quotient: Option<usize>,
        (shape, pivot): (Shape, Option<&str>),
    ) -> Self {
        let removed = removed.as_ref();
        let preordered = initial.is_some();
        let mut objects = initial.unwrap_or_default();
        objects.shrink_to_fit();
        let mut subjects = Vec::new();
        let mut starts = Vec::new();
        let mut labels = Vec::new();
        let mut n = 0;
        for [s, p, o] in distinct(input, removed) {
            if subjects.last() != Some(&s) {
                subjects.push(s);
                starts.push(labels.len());
                labels.push(p);
            } else if labels.last() != Some(&p) {
                labels.push(p);
            }
            if !preordered {
                objects.push(o);
            }
            n += 1;
        }
        let m = labels.len();
        let domain = [
            Alphabet::sorted(subjects),
            Alphabet::distinct(labels.clone()),
            if preordered {
                Alphabet::sorted(objects)
            } else {
                Alphabet::distinct(objects)
            },
        ];
        let forest_mode = shape.forest;
        let ordinary = forest_mode
            .is_none()
            .then(|| Bits::starts(m, std::mem::take(&mut starts).into_iter()));
        let direct = if codes::Direct::enabled("emit") {
            [
                None,
                codes::Direct::index(&domain[1]),
                codes::Direct::index(&domain[2]),
            ]
        } else {
            [None, None, None]
        };
        let by_id = |col: usize, id: u64| match &direct[col] {
            Some(table) => table.get(id),
            None => domain[col].lower(id, &mut Work::default()),
        };
        let mut freq = vec![0; domain[1].len()];
        for [_, p, _] in distinct(input, removed) {
            freq[by_id(1, p)] += 1usize;
        }
        let mut offset = 0;
        for cursor in &mut freq {
            let len = *cursor;
            *cursor = offset;
            offset += len;
        }
        let labels: Vec<_> = labels
            .into_iter()
            .map(|p| C::ordinal(by_id(1, p)))
            .collect();
        let sigma = domain[1].len();
        let compiled = forest_mode.and_then(|mode| Forest::build(&starts, &labels, sigma, mode));
        let fold = if forest_mode.is_none()
            && terminals.is_none()
            && quotient.is_none()
            && chain == "off"
            && matches!(
                shape.axis,
                Orientation::Rows
                    | Orientation::Binary
                    | Orientation::Branch
                    | Orientation::BranchPrice
                    | Orientation::BranchDepth(_)
                    | Orientation::Ternary(_)
                    | Orientation::Terminal(_)
            ) {
            pivot.and_then(|mode| Fold::requested(mode, m, sigma, labels.iter().map(|p| p.value())))
        } else {
            None
        };
        let (subjects, predicates, forest) = if let Some((a, x, f)) = compiled {
            drop(starts);
            drop(labels);
            (a, x, Some(f))
        } else {
            (
                ordinary.unwrap_or_else(|| Bits::starts(m, starts.into_iter())),
                Matrix::predicates(labels, sigma, fold),
                None,
            )
        };
        let mut positions = Vec::with_capacity(m);
        let mut stream = vec![C::default(); n];
        let mut previous = None;
        for [s, p, o] in distinct(input, removed) {
            let cursor = &mut freq[by_id(1, p)];
            if previous != Some((s, p)) {
                positions.push(*cursor);
                previous = Some((s, p));
            }
            stream[*cursor] = C::ordinal(by_id(2, o));
            *cursor += 1;
        }
        drop(direct);
        let quotients = quotient.and_then(|shift| {
            Quotients::build(shift, &stream, &positions, &subjects, domain[2].len())
        });
        let bands = shape.axis.build(stream, positions, domain[2].len(), chain);
        Self {
            domain: domain.map(Alphabet::compact),
            subjects,
            predicates,
            bands,
            forest,
            alignment: Default::default(),
            terminals,
            quotients,
        }
    }

    pub(super) fn with_envelopes(mut self, mode: &str) -> Self {
        if let Some(leaves) = &mut self.terminals {
            leaves.prepare_envelopes(mode);
        }
        self
    }

    pub(super) fn with_routing(mut self, mode: &str) -> Self {
        self.bands.configure(mode);
        self
    }

    fn with_occupancy(mut self) -> Self {
        if let Some(leaves) = &mut self.terminals {
            leaves.bind_objects(&self.domain[2]);
        }
        self
    }

    pub(super) fn with_alignment(mut self, mode: &str) -> Self {
        self.alignment = reverse::Alignment::from(mode);
        self
    }

    fn with_source_ranks(mut self) -> Self {
        if self.forest.is_none()
            && self.terminals.is_none()
            && self.quotients.is_none()
            && (self.bands.flat().is_some() || self.bands.is_forked() || self.bands.is_clipped())
        {
            let alphabet = self
                .predicates
                .fold()
                .map_or(self.domain[1].len(), Fold::low_alphabet);
            let ranks = SupportRanks::requested(self.subjects.len(), alphabet);
            ranks.apply(&mut self.subjects, &mut self.predicates);
        }
        self
    }

    fn configure(self) -> Self {
        let configured = if let Ok(policy) = std::env::var("TL_SUCCINCT_ALIGN") {
            self.with_alignment(&policy)
        } else {
            self
        };
        let configured = if let Ok(policy) = std::env::var("TL_SUCCINCT_ROUTING") {
            configured.with_routing(&policy)
        } else {
            configured
        };
        let configured = if std::env::var("TL_SUCCINCT_LIVE").as_deref() == Ok("1") {
            configured.with_occupancy()
        } else {
            configured
        };
        if let Ok(policy) = std::env::var("TL_SUCCINCT_ENVELOPE") {
            configured.with_envelopes(&policy)
        } else {
            configured
        }
    }

    pub(super) fn band_mask(&self) -> u64 {
        self.bands.cuts()
    }

    pub(super) fn decomposition(&self) -> [usize; 10] {
        self.terminals.as_ref().map_or([0; 10], Terminals::shape)
    }

    fn fixed(&self, order: Order, prefix: &[u64], w: &mut Work) -> Option<[usize; 3]> {
        let mut ids = [0; 3];
        for (&col, &value) in order.iter().zip(prefix) {
            ids[col] = self.domain[col].lookup(value, w)?;
        }
        Some(ids)
    }

    fn meet(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        w: &mut Work,
        mut emit: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let Some(a) = self.fixed(left.0, &left.1, w) else {
            return 0;
        };
        let Some(b) = self.fixed(right.0, &right.1, w) else {
            return 0;
        };
        let (i, j) = (left.0[2], right.0[2]);
        let Some(a) = self.tail(i, a, w) else {
            return 0;
        };
        let Some(b) = self.tail(j, b, w) else {
            return 0;
        };
        if let (Tail::Objects(l), Tail::Objects(r)) = (&a, &b) {
            let gaps = self.terminals.as_ref().map_or(0, Terminals::gaps);
            let coverage = if gaps != 0 || self.bands.flat().is_none() {
                Some(self.domain[2].len() - gaps)
            } else {
                None
            };
            return match emit {
                None => self
                    .bands
                    .intersect(l.clone(), r.clone(), w, None, coverage),
                Some(out) => self.bands.intersect(
                    l.clone(),
                    r.clone(),
                    w,
                    Some(&mut |o, w| out(self.domain[2].get(o, w))),
                    coverage,
                ),
            };
        }
        if let (Tail::Subjects(l), Tail::Subjects(r)) = (&a, &b) {
            return self.reverse_meet(l, r, w, emit);
        }
        // Established merge fallback, retaining only tail IDs. Row ordinals
        // belong to distinct local alphabets and must be translated first.
        let mut ids = Vec::new();
        self.enumerate(a, 0..self.domain[i].len(), w, &mut |v, w| {
            ids.push(self.domain[i].get(v, w));
            w.buffered += 1;
            true
        });
        if ids.is_empty() {
            return 0;
        }
        let (mut at, mut n) = (0, 0);
        self.enumerate(b, 0..self.domain[j].len(), w, &mut |v, w| {
            let value = self.domain[j].get(v, w);
            while at < ids.len() && ids[at] < value {
                at += 1;
            }
            if at == ids.len() {
                return false;
            }
            if ids[at] == value {
                n += 1;
                at += 1;
                if let Some(out) = emit.as_mut() {
                    if !out(value) {
                        return false;
                    }
                }
            }
            at < ids.len()
        });
        n
    }
}

impl Index for Relation {
    const NAME: &'static str = "succinct";
    const METERED: bool = true;

    fn build(sorted: &[Triple]) -> Self {
        let budget = std::env::var("TL_SUCCINCT_LEAVES")
            .ok()
            .and_then(|v| v.parse().ok())
            .unwrap_or(0);
        let quotient = std::env::var("TL_SUCCINCT_QUOTIENT")
            .ok()
            .and_then(|v| v.parse().ok());
        let chain = std::env::var("TL_SUCCINCT_CHAIN").ok();
        let index = if chain.is_none() && quotient.is_none() {
            Self::construct(sorted, budget)
        } else {
            Self::assemble(sorted, budget, chain.as_deref().unwrap_or("off"), quotient)
        };
        index.with_source_ranks().configure()
    }

    fn size(&self) -> Size {
        self.encode(None).expect("size-only writer")
    }

    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        self.encode(Some(out)).map(|_| ())
    }

    fn open(image: &[u8]) -> io::Result<Self> {
        Self::decode(image).map(Self::configure)
    }

    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if let Some(leaves) = &self.terminals {
            leaves.visit(self, order, prefix, (lo, hi), work, emit);
        } else {
            self.base_visit(order, prefix, lo, hi, work, emit);
        }
    }

    fn seek(&self, order: Order, prefix: &[u64], lo: u64, w: &mut Work) -> Option<Triple> {
        if let Some(leaves) = &self.terminals {
            return leaves.seek(self, order, prefix, lo, w);
        }
        self.base_seek(order, prefix, lo, w)
    }

    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        if prefix.is_empty() {
            return (self.bands.edges() + self.decomposition()[2]) as u64;
        }
        self.base_count(order, prefix, w)
            + self
                .terminals
                .as_ref()
                .map_or(0, |t| t.count(order, prefix, w))
    }

    fn intersect(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        w: &mut Work,
        emit: &mut dyn FnMut(u64) -> bool,
    ) {
        if let Some(leaves) = &self.terminals {
            leaves.meet(self, left, right, w, Some(emit));
        } else {
            self.meet(left, right, w, Some(emit));
        }
    }

    fn intersect_count(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        w: &mut Work,
    ) -> u64 {
        if let Some(leaves) = &self.terminals {
            return leaves.meet(self, left, right, w, None);
        }
        self.meet(left, right, w, None)
    }
}

impl Relation {
    /// Discover reverse groups without a second histogram or a query log.
    /// Each stable digit permutation preserves predicate order among equal
    /// object labels. Adjacent child expansion does too. Thus every (p,o)
    /// run with >= stride subjects contains a sampled terminal position.
    /// This is a candidate superset. Check exact degrees before admission.
    pub fn reverse_candidates(
        &self,
        stride: std::num::NonZeroUsize,
        w: &mut Work,
    ) -> Option<Vec<[u64; 2]>> {
        if self.terminals.is_some() {
            return None;
        }
        let mut keys = Vec::new();
        for terminal in (stride.get() - 1..self.bands.edges()).step_by(stride.get()) {
            let (row, object) = self.bands.row_object(terminal, w)?;
            let (_, predicate) = self.label(row, w);
            keys.push([
                self.domain[1].get(predicate, w),
                self.domain[2].get(object, w),
            ]);
        }
        keys.sort_unstable();
        keys.dedup();
        Some(keys)
    }

    fn scalar(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if hi.is_some_and(|h| lo >= h) {
            return;
        }
        let Some(mut row) = self.fixed(order, prefix, work) else {
            return;
        };
        if prefix.len() == 3 {
            if self.contains(row, work) {
                work.decoded += 1;
                emit(std::array::from_fn(|j| self.domain[j].get(row[j], work)));
            }
            return;
        }
        let col = order[prefix.len()];
        let d = &self.domain[col];
        let band = d.lower(lo, work)..hi.map_or(d.len(), |h| d.lower(h, work));
        if band.is_empty() {
            return;
        }
        let mut sink = |codes: [usize; 3], w: &mut Work| {
            w.decoded += 1;
            emit(std::array::from_fn(|j| self.domain[j].get(codes[j], w)))
        };
        match prefix.len() {
            0 => {
                let second = 0..self.domain[order[1]].len();
                for first in band {
                    if !self.one(order, first, second.clone(), work, &mut sink) {
                        return;
                    }
                }
            }
            1 => {
                self.one(order, row[order[0]], band, work, &mut sink);
            }
            2 => {
                if let Some(tail) = self.tail(col, row, work) {
                    self.enumerate(tail, band, work, &mut |value, w| {
                        row[col] = value;
                        sink(row, w)
                    });
                }
            }
            _ => unreachable!(),
        }
    }
}

impl Relation {
    fn base_visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if self.try_continuation(order, prefix, (lo, hi), work, emit) {
            return;
        }
        if lo == 0 && hi.is_none() && self.try_transport(order, prefix, work, emit) {
            return;
        }
        if self.forest.is_none()
            && prefix.is_empty()
            && lo == 0
            && hi.is_none()
            && self.use_columns()
        {
            self.columns(order, work, emit);
        } else {
            self.scalar(order, prefix, lo, hi, work, emit);
        }
    }

    fn base_seek(&self, order: Order, prefix: &[u64], lo: u64, work: &mut Work) -> Option<Triple> {
        if prefix.len() == 2 && order[2] != 1 && scan::want_pair_seek() {
            return self.pair_seek(order, prefix, lo, work);
        }
        let mut first = None;
        self.scalar(order, prefix, lo, None, work, &mut |row| {
            first = Some(row);
            false
        });
        first
    }

    fn base_count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        let Some(row) = self.fixed(order, prefix, w) else {
            return 0;
        };
        match prefix.len() {
            0 => self.bands.edges() as u64,
            1 => self.degree(order[0], row[order[0]], w) as u64,
            2 => self
                .tail(order[2], row, w)
                .map_or(0, |q| self.cardinality(q, w) as u64),
            3 => self.contains(row, w) as u64,
            _ => unreachable!(),
        }
    }
}
