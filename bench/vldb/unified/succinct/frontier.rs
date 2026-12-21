//! Rank strata and specialized bitmap control for reverse_bench.
use super::{
    Detachment, Index, Order, Pair, Postings, Projection, Query, Relation, Strategy, Triple, Work,
};

pub(super) fn strata(
    ranks: &[Pair],
    rows: &[Triple],
    count: usize,
    choose: &mut dyn FnMut(usize) -> usize,
    append: &mut dyn FnMut(&'static str, Query),
) {
    assert!(
        ranks.len() > 1025,
        "rank study requires more than 1025 PO keys"
    );
    for (lo, hi, seek, common) in [
        (0, 16, "seek_r1_16", "count_r1_16"),
        (16, 64, "seek_r17_64", "count_r17_64"),
        (64, 256, "seek_r65_256", "count_r65_256"),
        (256, 1024, "seek_r257_1024", "count_r257_1024"),
        (1024, ranks.len(), "seek_rest", "count_rest"),
    ] {
        for _ in 0..count {
            let n = hi - lo;
            let k = choose(n);
            let a = ranks[lo + k];
            let b = ranks[lo + (k + 1 + choose(n - 1)) % n];
            append(seek, Query::Seek(a, rows[choose(rows.len())][0]));
            append(common, Query::Count(a, b));
        }
    }
    for _ in 0..count {
        let a = ranks[choose(16)];
        let b = ranks[256 + choose(ranks.len() - 256)];
        append("count_r1_16_rest", Query::Count(a, b));
    }
}

/// One uncompressed bitvector per PO key over all distinct subjects.
/// Query metadata and raw masks are both charged to this POS-only control.
struct Dense {
    ids: Vec<u64>,
    keys: Vec<Pair>,
    words: Vec<u64>,
    stride: usize,
}

impl Dense {
    fn new(rows: &[Triple], postings: &Postings) -> Self {
        let mut ids: Vec<_> = rows
            .chunk_by(|x, y| x[0] == y[0])
            .map(|g| g[0][0])
            .collect();
        ids.shrink_to_fit();
        let keys: Vec<_> = postings.keys.iter().map(|x| x.0).collect();
        let stride = ids.len().div_ceil(64);
        let n = stride.checked_mul(keys.len()).unwrap();
        assert!(n <= (256 << 20) / 8, "dense control exceeds 256 MiB");
        let mut words = vec![0; n];
        for ((i, &(_, start)), slot) in postings
            .keys
            .iter()
            .enumerate()
            .zip(words.chunks_exact_mut(stride))
        {
            let end = postings
                .keys
                .get(i + 1)
                .map_or(postings.subjects.len(), |x| x.1);
            for &s in &postings.subjects[start..end] {
                let pos = ids.binary_search(&s).unwrap();
                slot[pos / 64] |= 1 << (pos % 64);
            }
        }
        Self {
            ids,
            keys,
            words,
            stride,
        }
    }

    fn bytes(&self) -> usize {
        std::mem::size_of_val(self)
            + 8 * (self.ids.capacity() + self.words.capacity())
            + 16 * self.keys.capacity()
    }

    fn row(&self, key: Pair) -> &[u64] {
        let Ok(i) = self.keys.binary_search(&key) else {
            return &[];
        };
        &self.words[i * self.stride..(i + 1) * self.stride]
    }

    fn answer(&self, q: Query) -> Option<u64> {
        match q {
            Query::Degree(key) => Some(self.row(key).iter().map(|v| v.count_ones() as u64).sum()),
            Query::Count(a, b) => Some(
                self.row(a)
                    .iter()
                    .zip(self.row(b))
                    .map(|(x, y)| (x & y).count_ones() as u64)
                    .sum(),
            ),
            Query::Seek(k, lo) => {
                let row = self.row(k);
                let start = self.ids.partition_point(|&s| s < lo);
                let mut pos = start / 64;
                let mut word = *row.get(pos)? & (u64::MAX << (start % 64));
                while word == 0 {
                    pos += 1;
                    word = *row.get(pos)?;
                }
                Some(self.ids[pos * 64 + word.trailing_zeros() as usize])
            }
        }
    }
}

pub(super) struct Study {
    dense: Dense,
    indices: Vec<Relation>,
}

impl Study {
    pub(super) fn new(rows: &[Triple], postings: &Postings) -> Self {
        let indices = [16, 64, 256].map(|budget| {
            let built = Relation::construct(rows, budget);
            let mut bytes = Vec::new();
            built.write(&mut bytes).unwrap();
            drop(built);
            let index = Relation::open(&bytes).unwrap();
            let [n_rows, subjects, edges, dense, included, excluded, slice_bytes, ..] = index.decomposition();
            println!(
                "# budget={budget} image={} masks={n_rows} support={subjects} edges={edges} dense={dense} included={included} excluded={excluded} slice_bytes={slice_bytes}",
                bytes.len()
            );
            index
        });
        let dense = Dense::new(rows, postings);
        println!("# dense_pos_allocated={}", dense.bytes());
        Self {
            dense,
            indices: indices.into(),
        }
    }

    pub(super) fn images(
        rows: &[Triple],
        postings: &Postings,
        reference: &Relation,
        paths: &[String],
        variants: &[Strategy],
        forward: bool,
    ) -> Self {
        assert!(paths.len() == 1 || paths.len() == variants.len());
        let mut indices = Vec::with_capacity(variants.len());
        for (i, &strategy) in variants.iter().enumerate() {
            let bytes = std::fs::read(&paths[i % paths.len()]).unwrap();
            let index = Relation::open(&bytes).unwrap();
            let index = match strategy {
                Strategy::Closure(policy) => index.with_alignment(match policy {
                    Detachment::Ordinal64 => "predicate",
                    _ => "fork-plan",
                }),
                Strategy::Prefix(policy) => index.with_alignment(match policy {
                    Projection::OldRank | Projection::NewRank => "direct",
                    _ => "fork-plan",
                }),
                Strategy::Shared => index.with_envelopes("shared"),
                Strategy::All => index.with_envelopes("all"),
                Strategy::Optimal => index.with_routing("off"),
                Strategy::Near => index.with_routing("near"),
                Strategy::Route => index.with_routing("route"),
                Strategy::Fused => index.with_routing("fused"),
                Strategy::Ordinal | Strategy::SignedOrdinal | Strategy::ObjectRanks => {
                    index.with_alignment("predicate")
                }
                Strategy::Signed | Strategy::Objects => index.with_alignment("off"),
                Strategy::ObjectDirect
                | Strategy::SignedDirect
                | Strategy::Pair6
                | Strategy::PairBalanced
                | Strategy::Pair12
                | Strategy::Binary
                | Strategy::Branch
                | Strategy::BranchPrice
                | Strategy::BranchCombined
                | Strategy::Pair15 => index.with_alignment("direct"),
                Strategy::ForkRank => index.with_alignment("direct"),
                Strategy::ForkFull => index.with_alignment("fork-full"),
                Strategy::ForkLocal => index.with_alignment("fork-local"),
                Strategy::ForkMerge => index.with_alignment("fork-merge"),
                Strategy::ForkPlan => index.with_alignment("fork-plan"),
                Strategy::SharedRanks => index.with_alignment("shared"),
                Strategy::Lattice => index.with_alignment("arithmetic"),
                _ => index,
            };
            if matches!(
                strategy,
                Strategy::Signed
                    | Strategy::SignedOrdinal
                    | Strategy::SharedRanks
                    | Strategy::Lattice
                    | Strategy::Objects
                    | Strategy::ObjectRanks
                    | Strategy::ObjectDirect
                    | Strategy::SignedDirect
            ) {
                assert_eq!(reference.band_mask(), 0);
                assert_eq!(index.band_mask(), 0);
                assert_eq!(index.decomposition(), reference.decomposition());
                assert_eq!(index.size().replicas, 0);
                match strategy {
                    Strategy::Objects | Strategy::ObjectRanks | Strategy::ObjectDirect => {
                        assert_eq!(&bytes[..16], b"TLSUCC11TLSUCC03")
                    }
                    Strategy::SignedDirect => assert_eq!(&bytes[..16], b"TLSUCC11TLSUCC10"),
                    _ => assert_eq!(&bytes[..8], b"TLSUCC10"),
                }
            } else if matches!(
                strategy,
                Strategy::Pair6 | Strategy::PairBalanced | Strategy::Pair12 | Strategy::Pair15
            ) {
                assert_eq!(reference.band_mask(), 0);
                assert_eq!(index.band_mask(), 0);
                assert_eq!(index.decomposition(), reference.decomposition());
                assert_eq!(&bytes[..16], b"TLSUCC12TLSUCC03");
                assert!(index.size().replicas > 0);
            } else if matches!(
                strategy,
                Strategy::Binary
                    | Strategy::Branch
                    | Strategy::BranchPrice
                    | Strategy::BranchCombined
                    | Strategy::ForkRank
                    | Strategy::ForkFull
                    | Strategy::ForkLocal
                    | Strategy::ForkMerge
                    | Strategy::ForkPlan
                    | Strategy::Closure(_)
                    | Strategy::Prefix(_)
            ) {
                assert_eq!(reference.band_mask(), 0);
                assert_eq!(index.band_mask(), 0);
                assert_eq!(index.decomposition(), reference.decomposition());
                assert_eq!(index.size().replicas, 0);
                if paths.len() == 1 || matches!(strategy, Strategy::Binary | Strategy::Branch) {
                    assert_eq!(&bytes[..16], b"TLSUCC13TLSUCC03");
                } else if matches!(strategy, Strategy::BranchPrice) {
                    assert!(&bytes[..16] == b"TLSUCC13TLSUCC03" || &bytes[..8] == b"TLSUCC03");
                }
            } else if !matches!(strategy, Strategy::Greedy) {
                assert_eq!(index.decomposition()[..7], reference.decomposition()[..7]);
                if paths.len() == 1 {
                    assert_eq!(reference.band_mask(), 0);
                    assert_eq!(index.decomposition(), reference.decomposition());
                    let size = reference.size();
                    assert!(bytes.len() as u64 <= size.payload + size.navigation + size.framing);
                } else {
                    assert_eq!(index.size().payload, reference.size().payload);
                }
            }
            assert_eq!(
                index.count(super::SPO, &[], &mut Work::default()) as usize,
                rows.len()
            );
            let [masks, support, edges, .., envelope, exact, singletons] = index.decomposition();
            println!(
                "# mode={i} image={} masks={masks} support={support} edges={edges} envelope={envelope} exact={exact} singletons={singletons} band_mask={} replicas={}",
                bytes.len(),index.band_mask(),index.size().replicas
            );
            indices.push(index);
        }
        let dense = Dense::new(rows, postings);
        let axis = if forward { "spo" } else { "pos" };
        println!("# dense_{axis}_allocated={}", dense.bytes());
        Self { dense, indices }
    }

    pub(super) fn answer(
        &self,
        arm: Strategy,
        q: Query,
        order: Order,
        w: &mut Work,
    ) -> Option<u64> {
        match arm {
            Strategy::Closure(policy) => q.index(&self.indices[policy as usize], order, w),
            Strategy::Prefix(policy) => q.index(&self.indices[policy as usize], order, w),
            Strategy::Dense => self.dense.answer(q),
            Strategy::Leaves16
            | Strategy::Degree
            | Strategy::Pruned
            | Strategy::Optimal
            | Strategy::Ordinal
            | Strategy::Binary
            | Strategy::Pair6
            | Strategy::ForkRank
            | Strategy::Greedy => q.index(&self.indices[0], order, w),
            Strategy::Leaves64
            | Strategy::Uniform
            | Strategy::Shared
            | Strategy::Near
            | Strategy::Signed
            | Strategy::Objects
            | Strategy::Branch
            | Strategy::PairBalanced
            | Strategy::ForkFull
            | Strategy::PackedOne => q.index(&self.indices[1], order, w),
            Strategy::Leaves256
            | Strategy::Adaptive
            | Strategy::All
            | Strategy::Route
            | Strategy::SignedOrdinal
            | Strategy::ObjectRanks
            | Strategy::BranchPrice
            | Strategy::Pair12
            | Strategy::ForkLocal
            | Strategy::LiftedOne => q.index(&self.indices[2], order, w),
            Strategy::Fused
            | Strategy::LiftedThree
            | Strategy::SharedRanks
            | Strategy::ForkMerge
            | Strategy::ObjectDirect => q.index(&self.indices[3], order, w),
            Strategy::Lattice
            | Strategy::SignedDirect
            | Strategy::Pair15
            | Strategy::ForkPlan
            | Strategy::BranchCombined => q.index(&self.indices[4], order, w),
            _ => unreachable!(),
        }
    }
}

#[test]
fn dense_boundaries_and_intersections_match_the_sorted_index() {
    let rows: Vec<_> = (0..257).map(|i| [i * 3 + 7, i % 2, i % 3]).collect();
    let lists = Postings::build(&rows);
    let dense = Dense::new(&rows, &lists);
    for j in 0..9 {
        let a = [j % 3, j % 4];
        for s in 0..867 {
            let q = Query::Seek(a, s);
            assert_eq!(dense.answer(q), q.plain(&lists, false));
        }
        for k in 0..9 {
            let q = Query::Count(a, [k % 2, k % 4]);
            assert_eq!(dense.answer(q), q.plain(&lists, false));
        }
    }
}
