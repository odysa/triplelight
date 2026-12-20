//! ORDER BY: the order of a solution sequence under its keys, with LIMIT as top-k.
mod iri;
mod literal;
pub(crate) use literal::losing_interval;
use std::cmp::Ordering;
use triplelight_rdf::Term;

/// A slice can count input rows directly, or different projected bindings.
#[derive(Clone, Copy)]
pub(crate) enum Limit {
    Rows(usize),
    Distinct(usize, [usize; 2]),
}

impl Limit {
    /// When sort keys are projected columns, every occurrence of a projected
    /// binding has the same sort keys. Its first occurrence wins every stable
    /// tie, so deduplicating before sorting gives the same distinct prefix.
    pub(crate) fn projected(
        pattern: &crate::sparql::GraphPattern, top: usize, slot: impl Fn(&triplelight_rdf::Variable) -> usize,
    ) -> Option<Self> {
        use crate::sparql::{Expression, GraphPattern, OrderExpression};
        let GraphPattern::Distinct { inner } = pattern else { return None };
        let GraphPattern::Project { inner, variables } = inner.as_ref() else { return None };
        let GraphPattern::OrderBy { expression, .. } = inner.as_ref() else { return None };
        if !(1..=512).contains(&top) || !(1..=2).contains(&variables.len()) { return None }
        for key in expression {
            let (OrderExpression::Asc(Expression::Variable(v)) | OrderExpression::Desc(Expression::Variable(v))) = key else { return None };
            if !variables.contains(v) { return None }
        }
        Some(Self::Distinct(top, [slot(variables.first()?), slot(variables.last()?)]))
    }

    pub(crate) fn apply(self, rows: &mut Vec<crate::Row>, mut check: impl FnMut()) -> Option<usize> {
        let (top, slots) = match self {
            Self::Rows(top) => return Some(top),
            Self::Distinct(top, slots) => (top, slots),
        };
        // The ordinary DISTINCT remains in place. Cap the temporary ID set and
        // avoid building it when the requested prefix is already a large share.
        if rows.len() > 1 << 18 || top > rows.len() / 8 { return None }
        let mut seen = crate::id_hash::fast_set(rows.len());
        let mut n = 0usize;
        rows.retain(|row| {
            if n.is_multiple_of(4096) { check() }
            n += 1;
            seen.insert(slots.map(|slot| row[slot]))
        });
        Some(top)
    }
}

/// A key and its number when it is a numeric literal, decoded once (`num`, as `order_cmp` decodes it), so that sorting
/// many numeric keys does not parse both lexical forms on every comparison.
type Key = (Option<super::Num>, Option<Term>);

fn key_of(t: Option<Term>) -> Key { (t.as_ref().and_then(super::num), t) }

/// `order_cmp` on two keys. Two numbers take `order_num_cmp`, which is what `order_cmp` computes for two numeric
/// literals; anything else takes `order_cmp` itself. So the result is `order_cmp`'s in every case.
fn key_cmp(a: &Key, b: &Key) -> Ordering {
    if let (Some(x), Some(y)) = (a.0, b.0) { return super::order_num_cmp(x, y) }
    super::order_cmp(a.1.as_ref(), b.1.as_ref())
}

/// The indices of `n` rows in the order of their keys (`desc[k]`: key `k` descends), only the first `limit` if given.
/// `key(i, k)` is row `i`'s `k`-th key. Ties keep input order, so the result is that of a stable sort.
///
/// Top-k with more than one key: a row can be among the first `limit` only if its first key is no later than the
/// `limit`-th smallest first key, so the later keys are asked only for those rows (for an ORDER BY on a value, then on
/// an IRI, the IRIs of every other row are never decoded).
pub(crate) fn order(n: usize, desc: &[bool], limit: Option<usize>, mut key: impl FnMut(usize, usize) -> Option<Term>) -> Vec<usize> {
    let dir = |k: usize, c: Ordering| if desc[k] { c.reverse() } else { c };
    let mut idx: Vec<usize> = (0..n).collect();
    let width = desc.len();
    // Keep keys in candidate order. The compact positions preserve original
    // input order, including ties, without a separate allocation per row.
    let mut keys = Vec::new();
    let mut original = None;
    if let Some(top) = limit && top > 0 && top < n && width > 1 {
        let mut first: Vec<Key> = (0..n).map(|i| key_of(key(i, 0))).collect();
        let cmp = |a: &Key, b: &Key| dir(0, key_cmp(a, b));
        idx.select_nth_unstable_by(top - 1, |a, b| cmp(&first[*a], &first[*b]));
        let bound = &first[idx[top - 1]];
        idx.clear();
        idx.extend((0..n).filter(|&i| cmp(&first[i], bound).is_le()));
        keys.reserve_exact(idx.len() * width);
        for &i in &idx {
            keys.push(std::mem::take(&mut first[i]));
            for k in 1..width { keys.push(key_of(key(i, k))); }
        }
        let positions = (0..idx.len()).collect();
        original = Some(std::mem::replace(&mut idx, positions));
    } else {
        keys.reserve_exact(n * width);
        for i in 0..n {
            for k in 0..width { keys.push(key_of(key(i, k))); }
        }
    }
    let cmp = |a: &usize, b: &usize| -> Ordering {
        for k in 0..desc.len() {
            let c = dir(k, key_cmp(&keys[*a * width + k], &keys[*b * width + k]));
            if c.is_ne() { return c }
        }
        a.cmp(b) // ties keep input order (as a stable sort would)
    };
    match limit {
        Some(top) if top < idx.len() => {
            // Stable top-k: the comparator is a total order (index tie-break), so the `top` smallest equal the
            // first `top` of a full stable sort.
            if top > 0 { idx.select_nth_unstable_by(top - 1, cmp); }
            idx.truncate(top);
            idx.sort_unstable_by(cmp);
        }
        _ => idx.sort_unstable_by(cmp),
    }
    if let Some(original) = original {
        for i in &mut idx { *i = original[*i]; }
    }
    idx
}

/// Top-k on one or two materialized columns. A histogram in *ID* space is cheap to
/// build. Sort its dictionary in *value* space, coalescing equal keys such as
/// 1, 1.0 and "01"^^xsd:integer before finding the cutoff. All rows at that
/// cutoff remain eligible. Only ties can require a secondary-key lookup.
pub(crate) fn ranked_top(
    n: usize,
    desc: &[bool],
    top: usize,
    dict: &(impl crate::storage::Dictionary + ?Sized),
    id: impl Fn(usize, usize) -> crate::model::TermId,
    decode: impl FnMut(crate::model::TermId) -> Option<Term>,
    mut check: impl FnMut(),
) -> Option<Vec<usize>> {
    if !(1..=2).contains(&desc.len()) || n < 4096 || !(1..=512).contains(&top) || top > n / 8 {
        return None;
    }
    if desc == [false]
        && let Some(winners) = iri::ascending(dict, n, top, |i| Some(id(i, 0)), &mut check)
    {
        return Some(winners);
    }
    let mut codes = crate::id_hash::IdMap::default();
    let mut entries = Vec::new();
    let mut lane = Vec::with_capacity(n);
    for i in 0..n {
        if i.is_multiple_of(4096) { check(); }
        let key = id(i, 0);
        let c = *codes.entry(key).or_insert_with(|| {
            entries.push((key, 0));
            (entries.len() - 1) as u16
        });
        // Avoid resolving any keys before the distinct-value guard succeeds.
        if (i == 255 && codes.len() == 256) || codes.len() > (n / 8).min(4096) { return None }
        entries[c as usize].1 += 1;
        lane.push(c);
    }
    RankedColumn { entries, lane, top }.select(desc, dict, |i| id(i, 1), decode, check)
}

/// Each code maps to a primary term and frequency. Two codes may map to
/// the same term or value. They coalesce before selecting the cutoff.
pub(crate) struct RankedColumn {
    entries: Vec<(crate::model::TermId, usize)>,
    lane: Vec<u16>,
    top: usize,
}

impl RankedColumn {
    /// A grouped join has already assigned consecutive slots to pairs of
    /// counts. Use those slots directly instead of hashing every score again.
    pub(crate) fn from_slots(
        scores: impl ExactSizeIterator<Item = crate::model::TermId>,
        slots: impl ExactSizeIterator<Item = usize>,
        top: usize,
        mut check: impl FnMut(),
    ) -> Option<Self> {
        let n = slots.len();
        if n < 4096 || !(1..=512).contains(&top) || top > n / 8 || scores.len() > (n / 8).min(4096) {
            return None;
        }
        let mut entries: Vec<_> = scores.map(|id| (id, 0)).collect();
        let mut lane = Vec::with_capacity(n);
        for (i, slot) in slots.enumerate() {
            if i.is_multiple_of(4096) { check(); }
            entries[slot].1 += 1;
            lane.push(slot as u16);
        }
        Some(Self { entries, lane, top })
    }

    pub(crate) fn select(
        self,
        desc: &[bool],
        dict: &(impl crate::storage::Dictionary + ?Sized),
        secondary: impl Fn(usize) -> crate::model::TermId,
        mut decode: impl FnMut(crate::model::TermId) -> Option<Term>,
        mut check: impl FnMut(),
    ) -> Option<Vec<usize>> {
        if !(1..=2).contains(&desc.len()) { return None; }
        let Self { entries, lane, top } = self;
        let n = lane.len();
        let mut values: Vec<_> = entries.iter().enumerate()
            .map(|(code, &(id, _))| (code, key_of(decode(id)))).collect();
        values.sort_unstable_by(|a, b| key_cmp(&a.1, &b.1));
        if desc[0] { values.reverse(); }
        // A class's rank is the number of rows STRICTLY better than it. A rank
        // >= top loses regardless of any later sort key.
        let mut rank = vec![top; entries.len()];
        let mut class_size = vec![0; top];
        let mut before = 0;
        for equal in values.chunk_by(|a, b| key_cmp(&a.1, &b.1).is_eq()) {
            let mut size = 0;
            for (code, _) in equal {
                rank[*code] = before;
                size += entries[*code].1;
            }
            class_size[before] = size;
            before += size;
            if before >= top { break }
        }
        // With no ties or no secondary key, stable scatter is the entire sort.
        if desc.len() == 1 || class_size.iter().all(|&size| size <= 1) {
            let mut out = vec![0; top];
            let mut next: Vec<_> = (0..top).collect();
            for (i, c) in lane.into_iter().enumerate() {
                if i.is_multiple_of(4096) { check(); }
                let r = rank[c as usize];
                if r < top && next[r] < top {
                    out[next[r]] = i;
                    next[r] += 1;
                }
            }
            return Some(out);
        }
        // Only the last qualifying class can overflow the prefix. If it is
        // dominated by stored IRIs, select that suffix in dictionary order
        // with a lexical repair. Earlier classes contain at most k-1 rows.
        let cut = class_size.iter().rposition(|&size| size > 0)?;
        let suffix = if !desc[1] && class_size[cut] >= 4096 {
            iri::ascending(dict, n, top - cut, |i| {
                (rank[lane[i] as usize] == cut).then(|| secondary(i))
            }, &mut check)
        } else { None };
        let bound = if suffix.is_some() { cut } else { top };
        if bound == 0 { return suffix }
        // A large cutoff tie might span the whole input. Prune each 2k window
        // back to k so later keys occupy bounded space, even under extreme skew.
        type Candidate = (usize, Key, usize);
        let cmp = |a: &Candidate, b: &Candidate| {
            a.0.cmp(&b.0).then_with(|| {
                let c = key_cmp(&a.1, &b.1);
                if desc[1] { c.reverse() } else { c }
            }).then(a.2.cmp(&b.2))
        };
        let mut winners = Vec::with_capacity(top * 2);
        for (i, c) in lane.into_iter().enumerate() {
            if i.is_multiple_of(4096) { check(); }
            let r = rank[c as usize];
            if r >= bound { continue }
            let value = if class_size[r] > 1 { decode(secondary(i)) } else { None };
            winners.push((r, key_of(value), i));
            if winners.len() == top * 2 {
                winners.select_nth_unstable_by(top - 1, cmp);
                winners.truncate(top);
            }
        }
        winners.sort_unstable_by(cmp);
        Some(winners.into_iter().take(top).map(|(_, _, i)| i).chain(suffix.into_iter().flatten()).collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight_rdf::{Literal, NamedNode};

    struct Unordered;
    impl crate::storage::Dictionary for Unordered {
        fn lookup(&self, _: &Term) -> std::io::Result<Option<crate::model::TermId>> { unreachable!() }
        fn resolve(&self, _: crate::model::TermId) -> std::io::Result<Term> { unreachable!() }
        fn with_term(&self, _: crate::model::TermId, _: &mut dyn FnMut(triplelight_rdf::TermRef<'_>)) -> std::io::Result<()> { unreachable!() }
    }

    /// The answer `order` must give, computed the plain way: a stable sort of all rows by `order_cmp` on each key in
    /// turn (stable, so ties keep input order), then the first `limit`.
    fn order_reference(n: usize, desc: &[bool], limit: Option<usize>, key: &dyn Fn(usize, usize) -> Option<Term>) -> Vec<usize> {
        let keys: Vec<Vec<Option<Term>>> = (0..n).map(|i| (0..desc.len()).map(|k| key(i, k)).collect()).collect();
        let mut idx: Vec<usize> = (0..n).collect();
        idx.sort_by(|&a, &b| {
            for k in 0..desc.len() {
                let c = super::super::order_cmp(keys[a][k].as_ref(), keys[b][k].as_ref());
                let c = if desc[k] { c.reverse() } else { c };
                if c.is_ne() { return c }
            }
            std::cmp::Ordering::Equal
        });
        if let Some(top) = limit { idx.truncate(top) }
        idx
    }

    /// A small xorshift, so the differential cases are the same on every run.
    struct Rng(u64);
    impl Rng { fn next(&mut self) -> u64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; self.0 } }

    fn typed(v: &str, t: &str) -> Option<Term> {
        Some(Literal::new_typed_literal(v, NamedNode::new_unchecked(format!("http://www.w3.org/2001/XMLSchema#{t}"))).into())
    }

    /// Numbers of every type (mixed ints and floats around 2^24, where promotion is not transitive), signed zeros,
    /// NaN and infinities, invalid lexical forms, strings, IRIs and unbound: the cached comparator must order every mix
    /// exactly as `order_cmp` alone, with and without LIMIT, on one key and on two.
    #[test]
    fn cached_numbers_order_exactly_as_order_cmp() {
        let pool: Vec<Option<Term>> = vec![
            typed("16777216", "integer"), typed("16777217", "integer"), typed("16777216", "float"), typed("16777217.0", "double"),
            typed("1", "integer"), typed("1.0", "decimal"), typed("1.0", "float"), typed("1", "float"), typed("1E0", "double"),
            typed("-0", "float"), typed("0", "float"), typed("-0.0", "double"), typed("0", "integer"),
            typed("NaN", "float"), typed("NaN", "double"), typed("INF", "float"), typed("-INF", "double"),
            typed("0.1", "float"), typed("0.1", "double"), typed("0.30000001", "float"), typed("0.3", "float"),
            typed("abc", "integer"), typed("1.2.3", "decimal"), typed(" 2", "integer"), typed("2 ", "float"),
            Some(Literal::new_simple_literal("7").into()), Some(NamedNode::new_unchecked("urn:x").into()), None,
        ];
        let mut rng = Rng(0x5eed_0bad_cafe_0001);
        let mut panicked = 0;
        for trial in 0..400 {
            let n = 1 + (rng.next() % 60) as usize;
            let narrow = trial % 3 == 0; // every value from a few, so ties reach the second key and input order
            let pick = |rng: &mut Rng| pool[(rng.next() % if narrow { 6 } else { pool.len() as u64 }) as usize].clone();
            let rows: Vec<[Option<Term>; 2]> = (0..n).map(|_| [pick(&mut rng), pick(&mut rng)]).collect();
            for keys in [1usize, 2] {
                let desc: Vec<bool> = (0..keys).map(|k| (trial + k) % 2 == 0).collect();
                for limit in [None, Some(1), Some(3), Some(n / 2), Some(n + 1)] {
                    // A comparator that is not a total order can make the standard sorts panic; both versions run under
                    // `catch_unwind` so such a regression in `order_cmp` reports here instead of aborting the test.
                    let run = |f: fn(usize, &[bool], Option<usize>, &dyn Fn(usize, usize) -> Option<Term>) -> Vec<usize>| {
                        std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| f(n, &desc, limit, &|i, k| rows[i][k].clone())))
                    };
                    let new = run(|n, d, l, key| order(n, d, l, key));
                    let old = run(order_reference);
                    match (new, old) {
                        (Ok(a), Ok(b)) => assert_eq!(a, b, "trial {trial}, keys {keys}, limit {limit:?}"),
                        (Err(_), Err(_)) => panicked += 1, // `order_cmp` is a total order since #347: none expected
                        (a, b) => panic!("trial {trial}, keys {keys}, limit {limit:?}: new {:?}, old {:?}", a.is_ok(), b.is_ok()),
                    }
                }
            }
        }
        assert_eq!(panicked, 0, "{panicked} sorts panicked: order_cmp should be a total order");
    }

    /// The comparator itself, on every pair of the pool: exactly `order_cmp`.
    #[test]
    fn key_cmp_is_order_cmp_on_every_pair() {
        let pool = [typed("16777216", "integer"), typed("16777217", "integer"), typed("16777216", "float"), typed("-0", "float"),
            typed("0", "double"), typed("NaN", "float"), typed("INF", "double"), typed("1.0", "decimal"), typed("1", "integer"),
            typed("x", "float"), Some(Literal::new_simple_literal("1").into()), Some(NamedNode::new_unchecked("urn:a").into()), None];
        for a in &pool { for b in &pool {
            assert_eq!(key_cmp(&key_of(a.clone()), &key_of(b.clone())), super::super::order_cmp(a.as_ref(), b.as_ref()), "{a:?} {b:?}");
        } }
    }

    #[test]
    fn ranked_top_coalesces_numeric_ties_and_preserves_stable_prefixes() {
        let pool = [typed("01", "integer"), typed("1.0", "decimal"), typed("1", "float"),
            typed("NaN", "double"), None, typed("-2", "integer"), typed("-2", "double"),
            Some(NamedNode::new_unchecked("urn:a").into()), typed("-0", "double"), typed("0", "integer")];
        let mut rng = Rng(0x0bad_babe);
        let n = 4613;
        for distinct in [1, 3, pool.len()] {
            let rows: Vec<_> = (0..n).map(|_| [rng.next() as usize % distinct, rng.next() as usize % pool.len()]).collect();
            for desc in [&[true][..], &[false], &[true, false], &[false, true], &[true, true]] {
                let get = |i: usize, k: usize| pool[rows[i][k]].clone();
                let expected = order_reference(n, desc, None, &get);
                for top in [1, 10, 512] {
                    let ids = ranked_top(n, desc, top, &Unordered,
                        |i, k| crate::model::TermId(rows[i][k] as u64),
                        |id| pool[id.0 as usize].clone(), || {}).unwrap();
                    assert_eq!(ids, expected[..top]);
                }
            }
        }
    }

    #[test]
    fn count_slots_can_share_values_and_have_unused_codes() {
        use crate::model::TermId;
        let pool = [None, typed("01", "integer"), typed("1", "decimal"), typed("9", "integer"),
            typed("-1", "integer"), typed("2", "integer"), typed("1.0", "double")];
        // Slots 1 and 2 share a term, 3 and 4 have the same value, and 5 is unused.
        let scores = [0, 1, 1, 2, 6, 4, 3].map(TermId);
        let slots: Vec<_> = (0..5000).map(|i| [1, 3, 4, 2, 0, 6, 1][i % 7]).collect();
        let decode = |id: TermId| pool[id.0 as usize].clone();
        let second = |i: usize| TermId((i % pool.len()) as u64);
        for desc in [&[true][..], &[false], &[true, false], &[false, true], &[false, false]] {
            let expected = order_reference(slots.len(), desc, None,
                &|i, k| decode(if k == 0 { scores[slots[i]] } else { second(i) }));
            for top in [1, 511, 512] {
                let column = RankedColumn::from_slots(scores.into_iter(), slots.iter().copied(), top, || {}).unwrap();
                let actual = column.select(desc, &Unordered, second, decode, || {}).unwrap();
                assert_eq!(actual, expected[..top]);
            }
        }
        let many = (0..4097).map(|i| TermId(i as u64));
        assert!(RankedColumn::from_slots(many, (0..40000).map(|i| i % 4097), 1,
            || panic!("guard should decline before scanning rows")).is_none());
    }

    #[test]
    fn ranked_top_skips_losing_ties_and_declines_distinct_columns_before_decode() {
        use crate::model::TermId;
        let best = ranked_top(4096, &[false, true], 2, &Unordered,
            |i, k| { assert_eq!(k, 0, "losing tie"); TermId(i.min(3) as u64) },
            |id| Some(Literal::from(id.0 as i64).into()), || {});
        assert_eq!(best, Some(vec![0, 1]));
        assert!(ranked_top(4096, &[true], 2, &Unordered, |i, _| TermId(i as u64),
            |_| panic!("distinct keys"), || {}).is_none());
    }
}
