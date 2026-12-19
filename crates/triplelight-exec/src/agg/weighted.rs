//! Grouped COUNT over independent star leaves. Scan one sorted (center, leaf) stream per
//! pattern, multiplying run lengths instead of expanding the cross product. Two joined
//! counts on the same star can share every scan and one group table. Each lane has its
//! own filters. Intersect the *groups*, never the centers that contributed to them.
use crate::{
    Ctx, Row, UNBOUND, conjuncts, expr_vars,
    id_hash::IdMap,
    impure,
    model::{Perm, TermId},
    pattern::{self, Slot},
    phase, plan_trace,
    sparql::{
        AggregateExpression, AggregateFunction, Expression, GraphPattern, TermPattern,
        TriplePattern,
    },
    storage::Snapshot,
    storage_failure,
};

struct Lane<'q> {
    patterns: &'q [TriplePattern],
    key: usize,
    filters: Vec<(usize, &'q Expression)>,
    counts: Vec<usize>,
    // For a projected subquery, evaluate HAVING on the group before exporting its alias.
    having: Option<&'q Expression>,
    alias: Option<usize>,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn weighted_count(&self, p: &GraphPattern, input: &[Row]) -> Option<Vec<Row>> {
        if self.data.get().is_some()
            || self.force_wide_tables
            || self.auto_wide_tables
            || self.forced_spill(usize::MAX)
            || input.len() != 1
            || input[0].iter().any(|&t| t != UNBOUND)
        {
            return None;
        }
        match p {
            GraphPattern::Group { .. } => self.run_star([self.count_lane(p)?]),
            GraphPattern::Join { left, right } => {
                let a = self.projected_lane(left)?;
                let b = self.projected_lane(right)?;
                if a.patterns != b.patterns || a.key != b.key || a.alias == b.alias {
                    return None;
                }
                self.run_star([a, b])
            }
            _ => None,
        }
    }

    fn projected_lane<'q>(&self, p: &'q GraphPattern) -> Option<Lane<'q>> {
        let GraphPattern::Project { inner, variables } = p else {
            return None;
        };
        let GraphPattern::Extend {
            inner,
            variable,
            expression: Expression::Variable(source),
        } = inner.as_ref()
        else {
            return None;
        };
        let (group, having) = match inner.as_ref() {
            GraphPattern::Filter { inner, expr } if !impure(expr) => (inner.as_ref(), Some(expr)),
            other => (other, None),
        };
        let mut lane = self.count_lane(group)?;
        let alias = self.var(variable);
        if variables.len() != 2
            || !variables.contains(variable)
            || alias == lane.key
            || !variables.iter().any(|v| self.var(v) == lane.key)
            || !lane.counts.contains(&self.var(source))
        {
            return None;
        }
        lane.alias = Some(alias);
        lane.having = having;
        Some(lane)
    }

    fn count_lane<'q>(&self, p: &'q GraphPattern) -> Option<Lane<'q>> {
        let GraphPattern::Group {
            inner,
            variables,
            aggregates,
        } = p
        else {
            return None;
        };
        let [key] = variables.as_slice() else {
            return None;
        };
        let (bgp, filter) = match inner.as_ref() {
            GraphPattern::Filter { inner, expr } => (inner.as_ref(), Some(expr)),
            other => (other, None),
        };
        let GraphPattern::Bgp { patterns } = bgp else {
            return None;
        };
        // Reuse the order proof for range scans. No reordered answers below a sensitive
        // aggregate, an unordered slice or a top-k with possible ties.
        if patterns.len() < 2
            || aggregates.is_empty()
            || !self
                .range_reorderable
                .contains(&(patterns.as_ptr() as usize))
        {
            return None;
        }
        let bound = |v| {
            patterns.iter().any(|p| {
                [&p.subject, &p.object]
                    .iter()
                    .any(|t| matches!(t, TermPattern::Variable(x) if x==v))
            })
        };
        if !bound(key) {
            return None;
        }
        let mut counts = Vec::new();
        for (out, agg) in aggregates {
            match agg {
                AggregateExpression::CountSolutions { distinct: false } => (),
                AggregateExpression::FunctionCall {
                    name: AggregateFunction::Count,
                    expr: Expression::Variable(v),
                    distinct: false,
                } if bound(v) => (),
                _ => return None,
            }
            counts.push(self.var(out));
        }
        let mut filters = Vec::new();
        for e in filter.into_iter().flat_map(conjuncts) {
            if impure(e) {
                return None;
            }
            let names = expr_vars(e);
            let [name] = names.as_slice() else {
                return None;
            };
            filters.push((*self.vars.get(name)?, e));
        }
        Some(Lane {
            patterns,
            key: self.var(key),
            filters,
            counts,
            having: None,
            alias: None,
        })
    }

    fn run_star<const N: usize>(&self, lanes: [Lane<'_>; N]) -> Option<Vec<Row>> {
        let Lane { patterns, key, .. } = &lanes[0];
        if patterns.iter().any(|p| {
            !matches!(
                (&p.subject, &p.object),
                (TermPattern::Variable(_), TermPattern::Variable(_))
            )
        }) {
            return None;
        }
        let pats: Vec<_> = patterns.iter().map(|p| self.slots(p)).collect();
        let center = pattern::star_center(&pats)?;
        let mut spokes = Vec::new();
        for pat in &pats {
            let [Slot::Var(s), Slot::Const(Some(pred)), Slot::Var(o)] = *pat else {
                return None;
            };
            if s == o {
                return None;
            }
            let (perm, leaf) = if s == center {
                (Perm::Pso, o)
            } else {
                (Perm::Pos, s)
            };
            spokes.push((perm, pred, leaf));
        }
        if lanes
            .iter()
            .flat_map(|l| &l.filters)
            .any(|(v, _)| !spokes.iter().any(|s| s.2 == *v))
        {
            return None;
        }
        // The grouping leaf comes last. A surviving value there receives the product of
        // all *other* degrees, even if this leaf has more than one value.
        if *key != center {
            let pos = spokes.iter().position(|s| s.2 == *key)?;
            let last = spokes.len() - 1;
            spokes.swap(pos, last);
        }
        // Avoid replacing a small driving relation and indexed probes by huge scans.
        let sizes: Vec<_> = spokes
            .iter()
            .map(|&(perm, pred, _)| self.count(perm, &[pred]))
            .collect();
        if *sizes.iter().max()? > sizes.iter().min()?.saturating_mul(64) {
            return None;
        }
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let mut positions = IdMap::default();
        let mut groups = Vec::new();
        let mut held = self.reserve(0);
        let mut add = |id, weights: [u128; N]| {
            if weights == [0; N] {
                return;
            }
            let pos = *positions.entry(id).or_insert_with(|| {
                groups.push((id, [0u64; N]));
                if held.is_some() {
                    Self::resize(&mut held, groups.len() as u64 * 96);
                }
                groups.len() - 1
            });
            let counts = &mut groups[pos].1;
            for (count, w) in counts.iter_mut().zip(weights) {
                *count = u64::try_from(w)
                    .ok()
                    .and_then(|w| count.checked_add(w))
                    .unwrap_or_else(|| {
                        storage_failure(std::io::Error::new(
                            std::io::ErrorKind::InvalidData,
                            "aggregate count overflow",
                        ))
                    });
            }
        };
        phase::count(|| {
            self.in_memory_or_spill(true, || {
                let mut start = TermId(1);
                if self.range_pushdown
                    && let [(Perm::Pso, pred, leaf), (perm, keys, k)] = spokes.as_slice()
                    && k == key
                    && lanes
                        .iter()
                        .all(|l| l.filters.iter().all(|(v, _)| v == leaf))
                    && let Some(objects) = self.postings(&lanes, *pred, *leaf)
                {
                    let nkeys = self.count(*perm, &[*keys]);
                    let hits = objects
                        .iter()
                        .map(|(o, _)| self.count(Perm::Pos, &[*pred, *o]))
                        .sum::<u64>();
                    // For very selective object lists, keep the existing parallel index probes.
                    if hits > 0 && hits.saturating_mul(64) < nkeys {
                        return None;
                    }
                    if let Some(t) = &mut trace {
                        t.note("postings", objects.len());
                        t.note("hits", hits);
                    }
                    let next = self.transpose(*pred, objects, *perm, *keys, nkeys, &mut add);
                    let Some(resume) = next else { return Some(()) };
                    start = resume;
                } else if self.range_pushdown {
                    // A selective interval on a larger star may make a few probes far
                    // cheaper than streaming all spokes. Keep the ordinary range plan.
                    for lane in &lanes {
                        if lane.filters.is_empty() {
                            continue;
                        }
                        let filters: Vec<_> =
                            lane.filters.iter().map(|&(v, e)| (e, vec![v])).collect();
                        if !self
                            .object_ranges(lane.patterns, &pats, &filters, &self.empty_row())
                            .is_empty()
                        {
                            return None;
                        }
                    }
                }
                if let Some(t) = &mut trace {
                    t.note("merge", 1);
                }
                self.merge_counts(&lanes, center, &spokes, start, &mut add);
                Some(())
            })
        })??;
        drop(positions);
        let out = phase::count(|| self.finish_counts(&lanes, groups));
        if let Some(mut t) = trace {
            t.note("lanes", N);
            t.finish(
                if N == 1 {
                    "count-weighted"
                } else {
                    "count-weighted-pair"
                },
                out.len(),
            );
        }
        Some(out)
    }

    /// One column per distinct object in the union of the lanes' range supersets.
    /// An RDF graph contains each (center,predicate,object) once, so at most 128
    /// columns also proves each lane's per-center count fits in one byte.
    fn postings<const N: usize>(
        &self,
        lanes: &[Lane<'_>; N],
        pred: TermId,
        leaf: usize,
    ) -> Option<Vec<(TermId, [u8; N])>> {
        const LIMIT: usize = 128;
        let mut objects = Vec::new();
        for lane in lanes {
            let filters: Vec<_> = lane.filters.iter().map(|&(_, e)| e).collect();
            objects.extend(self.star_objects(pred, &filters, LIMIT)?);
        }
        objects.sort_unstable();
        objects.dedup();
        if objects.len() > LIMIT {
            return None;
        }
        let mut binding = self.empty_row();
        Some(
            objects
                .into_iter()
                .filter_map(|o| {
                    binding[leaf] = o;
                    let mask = lanes
                        .each_ref()
                        .map(|l| u8::from(l.filters.iter().all(|(_, e)| self.ebv(e, &binding))));
                    (mask != [0; N]).then_some((o, mask))
                })
                .collect(),
        )
    }

    /// Scatter object-major postings into a small center-major tile, then gather
    /// weights in key-edge order. The key stream sets the next tile's origin, so
    /// even a gap between ID tags costs no empty tiles. In a fragmented domain
    /// switch to the streaming merge at the first untouched center.
    fn transpose<const N: usize>(
        &self,
        pred: TermId,
        objects: Vec<(TermId, [u8; N])>,
        perm: Perm,
        keys: TermId,
        nkeys: u64,
        mut add: impl FnMut(TermId, [u128; N]),
    ) -> Option<TermId> {
        const TILE: usize = 32768;
        if objects.is_empty() {
            return None;
        }
        let first = self
            .snap
            .seek(perm, &[keys], TermId(1))
            .unwrap_or_else(|e| storage_failure(e))?;
        let bytes = (TILE * N + objects.len() * 4096 * 8) as u64;
        if self.budget.is_some_and(|b| b.available() < bytes) {
            return Some(first);
        }
        let _held = self.reserve(bytes);
        let mut postings: Vec<_> = objects
            .into_iter()
            .map(|(o, mask)| {
                let rows = self
                    .snap
                    .scan_from(Perm::Pos, &[pred, o], first)
                    .flat_map(|batch| {
                        self.check();
                        let [_, _, centers] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
                        centers
                    })
                    .peekable();
                (rows, mask)
            })
            .collect();
        let mut tile = vec![[0u8; N]; TILE].into_boxed_slice();
        let mut base = None;
        let mut left = 4 + 4 * nkeys.div_ceil(TILE as u64);
        for batch in self.snap.scan(perm, &[keys]) {
            self.check();
            let [_, centers, values] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
            for (c, id) in centers.into_iter().zip(values) {
                if base.is_none_or(|lo| c.0 - lo >= TILE as u64) {
                    if left == 0 {
                        return Some(c);
                    }
                    left -= 1;
                    base = Some(c.0);
                    tile.fill([0; N]);
                    let last = c.0.saturating_add(TILE as u64 - 1);
                    for (rows, mask) in &mut postings {
                        while let Some(x) = rows.next_if(|x| x.0 <= last) {
                            if x >= c {
                                let dest = &mut tile[(x.0 - c.0) as usize];
                                for i in 0..N {
                                    dest[i] += mask[i];
                                }
                            }
                        }
                    }
                }
                let weights = tile[(c.0 - base.unwrap()) as usize];
                if weights != [0; N] {
                    add(id, weights.map(u128::from));
                }
            }
        }
        None
    }

    fn merge_counts<const N: usize>(
        &self,
        lanes: &[Lane<'_>; N],
        center: usize,
        spokes: &[(Perm, TermId, usize)],
        start: TermId,
        mut add: impl FnMut(TermId, [u128; N]),
    ) {
        let key = lanes[0].key;
        let mut binding = self.empty_row();
        let mut memo_entries = 0;
        let mut held = self.reserve(0);
        let mut streams: Vec<_> = spokes
            .iter()
            .map(|&(perm, pred, leaf)| {
                let rows = self
                    .snap
                    .scan_from(perm, &[pred], start)
                    .flat_map(|batch| {
                        self.check();
                        let [_, centers, values] =
                            batch.unwrap_or_else(|e| storage_failure(e)).cols;
                        centers.into_iter().zip(values)
                    })
                    .peekable();
                let tests = lanes.each_ref().map(|lane| {
                    lane.filters
                        .iter()
                        .filter_map(|&(v, e)| (v == leaf).then_some(e))
                        .collect::<Vec<_>>()
                });
                let filtered = tests.iter().any(|v| !v.is_empty());
                (rows, leaf, tests, filtered, IdMap::<[bool; N]>::default())
            })
            .collect();

        'centers: while let Some(&(c, _)) = streams[0].0.peek() {
            let mut product = [1u128; N];
            for (rows, leaf, tests, filtered, memo) in &mut streams {
                while rows.next_if(|&(x, _)| x < c).is_some() {}
                if rows.peek().is_none() {
                    break 'centers;
                }
                let mut degree = [0u64; N];
                while let Some((_, id)) = rows.next_if(|&(x, _)| x == c) {
                    let keep = if !*filtered {
                        [true; N]
                    } else if let Some(&k) = memo.get(&id) {
                        k
                    } else {
                        binding[*leaf] = id;
                        let k = tests
                            .each_ref()
                            .map(|es| es.iter().all(|e| self.ebv(e, &binding)));
                        // Memoization is optional. Keep space for groups and avoid
                        // charging rejected leaves until a small query runs out of memory.
                        if memo.len() < 65536
                            && self.budget.is_none_or(|b| {
                                b.available() >= 48 && memo_entries * 48 < b.limit() / 8
                            })
                        {
                            memo.insert(id, k);
                            memo_entries += 1;
                            Self::resize(&mut held, memo_entries * 48);
                        }
                        k
                    };
                    if *leaf == key {
                        add(
                            id,
                            std::array::from_fn(|i| if keep[i] { product[i] } else { 0 }),
                        );
                    } else {
                        for i in 0..N {
                            degree[i] += u64::from(keep[i]);
                        }
                    }
                }
                // An oversized partial product may still be annihilated by a later
                // zero. Saturate above u64, then check only actual contributions.
                for i in 0..N {
                    product[i] = product[i].saturating_mul(u128::from(degree[i]));
                }
                if product == [0; N] {
                    continue 'centers;
                }
            }
            if key == center {
                add(c, product);
            }
        }
    }

    fn finish_counts<const N: usize>(
        &self,
        lanes: &[Lane<'_>; N],
        groups: Vec<(TermId, [u64; N])>,
    ) -> Vec<Row> {
        let mut terms = crate::id_hash::FastMap::default();
        let mut out = Vec::new();
        let key = lanes[0].key;
        let mut binding = self.empty_row();
        'groups: for (i, (id, counts)) in groups.into_iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            if counts.contains(&0) {
                continue;
            }
            let mut row = self.empty_row();
            row[key] = id;
            for (lane, n) in lanes.iter().zip(counts) {
                let t = *terms.entry(n).or_insert_with(|| self.count_literal(n));
                if let Some(h) = lane.having {
                    // HAVING sees only its own group, including repeated aggregate aliases.
                    binding.fill(UNBOUND);
                    binding[key] = id;
                    for &col in &lane.counts {
                        binding[col] = t;
                    }
                    if !self.ebv(h, &binding) {
                        continue 'groups;
                    }
                }
                if let Some(alias) = lane.alias {
                    row[alias] = t;
                } else {
                    for &col in &lane.counts {
                        row[col] = t;
                    }
                }
            }
            out.push(row);
        }
        out
    }
}
