//! Connect two unary guards without expanding either into the other.
//! Each common key maps to a word of seed witnesses. Test the entire
//! incident two-edge chain before expanding a word into output rows.
use super::*;
use crate::{UNBOUND, plan_trace, triple_term_free};

fn batch_size() -> Option<usize> {
    static WIDTH: OnceLock<Option<usize>> = OnceLock::new();
    *WIDTH.get_or_init(|| match std::env::var("TL_CRJ_BRIDGE").as_deref() {
        Ok("scalar") => Some(1),
        Ok("bits") => Some(64),
        _ => None,
    })
}

struct Chain {
    seed: usize,
    first: (TermId, Walk),
    middle: Walk,
    near: Arm,
    far: Arm,
    last: (TermId, Walk),
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn connect(
        &self,
        [anchor, link, guard]: [&GraphPattern; 3],
        edges: &[[Slot; 3]; 2],
    ) -> Option<Chain> {
        let GraphPattern::Path {
            subject,
            path,
            object,
        } = link
        else {
            return None;
        };
        let column = |t: &TermPattern| {
            if !matches!(t, TermPattern::Variable(_) | TermPattern::BlankNode(_)) {
                return None;
            }
            let Endpoint::Column(i) = self.endpoint(t)? else {
                return None;
            };
            Some(i)
        };
        let (left, right) = (column(subject)?, column(object)?);
        if left == right {
            return None;
        }
        let (seed, key, first) = if let Some(first) = self.suffix(anchor, left) {
            (left, right, first)
        } else {
            (right, left, self.suffix(anchor, right)?)
        };
        let middle = Walk::from_path(&self.resolve_path(path), seed == right)?;
        if first.1.once || middle.once {
            return None;
        }
        for i in 0..2 {
            let Some(near) = Arm::resolve(&edges[i], key, seed) else {
                continue;
            };
            let Some(far) = Arm::resolve(&edges[1 - i], near.leaf, seed) else {
                continue;
            };
            if far.leaf == key {
                continue;
            }
            let Some(last) = self.suffix(guard, far.leaf) else {
                continue;
            };
            if !last.1.once {
                return Some(Chain {
                    seed,
                    first,
                    middle,
                    near,
                    far,
                    last,
                });
            }
        }
        None
    }

    pub(in crate::path::source) fn anchored_chain(
        &self,
        bgp: &GraphPattern,
        paths: [&GraphPattern; 3],
        input: &[Row],
    ) -> Option<Vec<Row>> {
        let width = batch_size()?;
        let GraphPattern::Bgp { patterns } = bgp else {
            return None;
        };
        let [a, b] = patterns.as_slice() else {
            return None;
        };
        if input.len() != 1
            || input[0].iter().any(|&x| x != UNBOUND)
            || self.force_wide_tables
            || !triple_term_free(patterns)
            || !paths.iter().all(|p| matches!(p, GraphPattern::Path { .. }))
        {
            return None;
        }
        let edges = [self.slots(a), self.slots(b)];
        let chain = [
            [0, 1, 2],
            [2, 1, 0],
            [0, 2, 1],
            [1, 2, 0],
            [1, 0, 2],
            [2, 0, 1],
        ]
        .into_iter()
        .find_map(|order| self.connect(order.map(|i| paths[i]), &edges))?;
        // Each guard is a complete, checked search. Keep the first one's
        // seed IDs while reusing its queue and marks for the middle walk.
        let available = self.budget.map_or(u64::MAX, |b| b.available());
        let limit = (available / (4 * 416)).min(1 << 17) as usize;
        if limit == 0 {
            return None;
        }
        let _space = self.reserve(limit as u64 * 416);
        let state = || Supports {
            limit,
            remaining: 1 << 24,
            ..Supports::default()
        };
        let (mut work, mut guard) = (state(), state());
        let mut row = input[0].clone();
        let mut output = self.list(self.row_bytes());
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let mut count = 0;
        let done = on_data!(self, |g| {
            (|| {
                let check = || self.check();
                work.propagate(g, &[chain.first.0], &chain.first.1, check)?;
                let mut seeds = Vec::with_capacity(work.marks.len());
                seeds.extend(
                    work.marks
                        .iter()
                        .filter_map(|(&x, m)| (m.reached != 0).then_some(x)),
                );
                count = seeds.len();
                seeds.sort_unstable();
                if seeds.is_empty() {
                    return Some(());
                }
                guard.propagate(g, &[chain.last.0], &chain.last.1, check)?;
                let mut steps = 1usize << 24;
                for chunk in seeds.chunks(width) {
                    work.propagate(g, chunk, &chain.middle, check)?;
                    chain.expand(g, chunk, &mut work, &guard, &mut steps, check, |cells| {
                        for (slot, value) in cells {
                            row[slot] = value;
                        }
                        output.push_with(|| row.clone());
                    })?;
                }
                Some(())
            })()
        });
        work.events += guard.events;
        work.lists += guard.lists;
        work.report(width, count, done.is_some());
        done?;
        if let Some(tr) = trace.as_mut() {
            tr.note("width", width);
            tr.note("seeds", count);
            tr.note("edges", work.events);
            tr.note("probes", work.probes);
        }
        if let Some(tr) = trace {
            tr.finish("anchored-chain", output.len());
        }
        Some(output.values)
    }
}

impl Chain {
    fn expand<S: Snapshot + ?Sized>(
        &self,
        graph: &S,
        seeds: &[TermId],
        work: &mut Supports,
        guard: &Supports,
        steps: &mut usize,
        check: impl Fn(),
        mut emit: impl FnMut([(usize, TermId); 4]),
    ) -> Option<()> {
        for (&key, mark) in &work.marks {
            if mark.reached == 0 {
                continue;
            }
            check();
            work.probes += 1;
            *steps = steps.checked_sub(1)?;
            for a in graph.scan(self.near.order, &[self.near.edge, key]) {
                let a = a.unwrap_or_else(|e| storage_failure(e));
                *steps = steps.checked_sub(2 * a.len())?;
                work.events += a.len();
                for &center in &a.cols[2] {
                    check();
                    work.probes += 1;
                    for b in graph.scan(self.far.order, &[self.far.edge, center]) {
                        check();
                        let b = b.unwrap_or_else(|e| storage_failure(e));
                        *steps = steps.checked_sub(b.len())?;
                        work.events += b.len();
                        for &leaf in &b.cols[2] {
                            if !guard.marks.get(&leaf).is_some_and(|v| v.reached != 0) {
                                continue;
                            }
                            let mut mask = mark.reached;
                            while mask != 0 {
                                if work.outputs.is_multiple_of(4096) {
                                    check()
                                }
                                let seed = seeds[mask.trailing_zeros() as usize];
                                mask &= mask - 1;
                                emit([
                                    (self.seed, seed),
                                    (self.near.key, key),
                                    (self.near.leaf, center),
                                    (self.far.leaf, leaf),
                                ]);
                                work.outputs += 1;
                            }
                        }
                    }
                }
            }
        }
        Some(())
    }
}
