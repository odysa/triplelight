//! Object-first orders consume a single carry over the PS axis. POS
//! consumes one per predicate, staging the remaining owners at the end.
use super::{
    footprint, scale, width, Alphabet, Bits, Order, Relation, Selection, Sink, Source, Triple,
    Values, Work,
};

mod window;

impl Relation {
    pub(super) fn try_fork_sweep(
        &self,
        order: Order,
        prefix: &[u64],
        threshold: usize,
        w: &mut Work,
        out: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        let (map, merge) = match std::env::var("TL_SUCCINCT_FORK_SCAN").as_deref() {
            Ok("carry") => (false, false),
            Ok("map") => (true, false),
            Ok("merge") => (false, true),
            Ok("all") => (true, true),
            _ => return false,
        };
        let n = self.bands.edges();
        if n < threshold || n > u32::MAX as usize {
            return false;
        }
        let mut bitmap = None;
        let mut budget = scale::grant();
        if map && prefix.is_empty() && order[0] != 2 {
            if let Alphabet::Bitmap { base, bits } = &self.domain[2] {
                let marks = (Bits::stream_bytes(n) / 4) as usize;
                let needed =
                    (footprint(n) + 2 * marks).max(n + footprint(self.bands.axis().ones()) + marks);
                if bits.ones() <= n / 4 && bits.ones() <= budget.saturating_sub(needed) {
                    budget -= bits.ones();
                    bitmap = Some((*base, bits));
                }
            }
        }
        let mut send = self.translator(bitmap, out);
        if let ([1, 0, 2], [id]) = (order, prefix) {
            if std::env::var("TL_SUCCINCT_PREFIX").as_deref() == Ok("window")
                && self.predicate_window(*id, threshold, budget, w, &mut send)
            {
                return true;
            }
        }
        if merge
            && (order != [1, 2, 0] || !super::source::limited())
            && prefix.is_empty()
            && order[0] != 2
            && self.read_forks(order, budget, w, &mut send)
        {
            return true;
        }
        self.projected(order, prefix, threshold, budget, w, &mut send)
    }

    fn read_forks(&self, order: Order, budget: usize, w: &mut Work, send: &mut Sink) -> bool {
        if self.domain[1].len() > 65536 {
            return false;
        }
        let Some((items, cuts, budget)) = self.bands.restore_forks(budget, w) else {
            return false;
        };
        Source {
            index: self,
            cuts: &cuts,
            budget,
            values: Values::Expanded(items),
        }
        .read(order, w, send)
    }

    fn projected(
        &self,
        order: Order,
        prefix: &[u64],
        threshold: usize,
        budget: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let n = self.bands.edges();
        let m = self.bands.axis().ones();
        if n < threshold || n > u32::MAX as usize || order[0] != 2 && order != [1, 2, 0] {
            return false;
        }
        if let [id] = prefix {
            if order[0] != 1 {
                return false;
            }
            let Some(p) = self.domain[1].lookup(*id, w) else {
                return true;
            };
            let rows = self.p_rows(p, w);
            let count = self.bands.weight(rows.clone(), w);
            let selection = Selection::new(self, p, rows.clone());
            if count < threshold
                || footprint(count).max(count + selection.masks(m)) > budget
                || !self.bands.carry_admitted(&rows, count, budget - count, w)
            {
                return false;
            }
            let mut tags = vec![0; count];
            selection.fill(self, &mut tags[..rows.len()], w);
            let mut tmp = vec![0; count.min(budget - count)];
            self.bands
                .carry_forks(rows, &mut tags, &mut tmp, w, &mut |o, g, w| {
                    g.iter().all(|&s| emit([s, p as u32, o], w))
                });
            return true;
        }
        let predicates = self.domain[1].len();
        if !prefix.is_empty()
            || footprint(n) > budget
            || predicates > 65536
            || !self.bands.carry_admitted(&(0..m), n, budget - n, w)
        {
            return false;
        }
        if order[0] == 2 && width(self.domain[0].len()) + width(predicates) > 32 {
            return scale::allow() && self.ordinal_objects(None, order[1] == 0, budget, w, emit);
        }
        let mut tags = vec![0; n];
        let mut tmp = vec![0; n.min(budget - n)];
        if order[0] == 1 {
            self.owner_tags(&mut tags[n - m..], &mut tmp, w);
            for p in 0..predicates {
                let rows = self.p_rows(p, w);
                let available = n - m + rows.end;
                tags.copy_within(n - m + rows.start..available, 0);
                w.buffered += rows.len() as u64;
                if !self.bands.carry_forks(
                    rows,
                    &mut tags[..available],
                    &mut tmp,
                    w,
                    &mut |o, g, w| g.iter().all(|&s| emit([s, p as u32, o], w)),
                ) {
                    break;
                }
            }
        } else {
            self.owner_tags(&mut tags[..m], &mut tmp, w);
            let mut send = self.object_runs(&mut tags[..m], order[1] == 0, w, emit);
            self.bands
                .carry_forks(0..m, &mut tags, &mut tmp, w, &mut send);
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::{Orientation, Shape};
    use super::super::SLOTS;
    use super::*;
    use crate::contract::{Index, ORDERS};

    pub(super) fn fixture() -> Vec<Triple> {
        let mut rows = vec![];
        for s in 0..173u64 {
            let sid = if s == 172 { u64::MAX } else { s * 97 };
            for p in 0..5 {
                let pid = if p == 4 { u64::MAX } else { p };
                if p == 1 && s % 2 == 1 || p == 2 && s % 3 != 0 {
                    continue;
                }
                let count = if p == 0 && s == 0 {
                    137
                } else {
                    1 + (s * p) % 11
                };
                for i in 0..count {
                    let o = (i * 73 + s * 13 + p * 17) % 137;
                    let oid = if o == 136 { u64::MAX } else { o * 131 };
                    rows.extend([[sid, pid, oid], [sid, pid, oid]]);
                }
            }
        }
        rows.sort_unstable();
        rows
    }

    pub(super) fn build(rows: &[Triple], axis: Orientation, forest: Option<&str>) -> Relation {
        let original = Relation::residual::<u32>(
            rows,
            None,
            vec![],
            None,
            "off",
            None,
            Shape { axis, forest },
        );
        let mut bytes = vec![];
        original.write(&mut bytes).unwrap();
        Relation::open(&bytes).unwrap()
    }

    #[test]
    fn carry_overlaps_and_empty_siblings_preserve_order_in_both_directions() {
        let mut rows = fixture();
        for axis in [
            Orientation::BranchDepth(1),
            Orientation::BranchDepth(5),
            Orientation::Branch,
            Orientation::Ternary(Some(2)),
            Orientation::Ternary(Some(8)),
            Orientation::Binary,
        ] {
            for forest in [None, Some("cover")] {
                let index = build(&rows, axis, forest);
                rows.dedup();
                for order in ORDERS.into_iter().filter(|o| o[0] == 2 || *o == [1, 2, 0]) {
                    let mut prefixes = vec![vec![]];
                    if order[0] == 1 {
                        prefixes.extend([0, 1, 2, 7, u64::MAX].map(|p| vec![p]));
                    }
                    for prefix in prefixes {
                        let mut expected = rows
                            .iter()
                            .copied()
                            .filter(|r| prefix.is_empty() || prefix[0] == r[1])
                            .collect::<Vec<_>>();
                        expected.sort_unstable_by_key(|r| order.map(|j| r[j]));
                        for limit in [1, 53, usize::MAX] {
                            let mut got = vec![];
                            let mut w = Work::default();
                            assert!(index.projected(
                                order,
                                &prefix,
                                1,
                                footprint(rows.len()),
                                &mut w,
                                &mut |r, w| {
                                    got.push(std::array::from_fn(|i| {
                                        index.domain[i].get(r[i] as usize, w)
                                    }));
                                    got.len() < limit
                                }
                            ));
                            assert_eq!(got, expected[..limit.min(expected.len())]);
                            if limit == usize::MAX {
                                assert!(w.sorted >= got.len() as u64);
                            }
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn a_rejected_projected_scan_never_calls_the_sink() {
        let rows = fixture();
        let index = build(&rows, Orientation::Branch, None);
        let n = index.bands.edges();
        for order in ORDERS {
            for (threshold, budget) in [(n + 1, SLOTS), (1, footprint(n) - 1)] {
                assert!(!index.projected(
                    order,
                    &[],
                    threshold,
                    budget,
                    &mut Work::default(),
                    &mut |_, _| panic!("rejected")
                ));
            }
        }
        assert!(!index.projected(
            [1, 2, 0],
            &[1],
            1,
            1,
            &mut Work::default(),
            &mut |_, _| panic!("tiny")
        ));
    }

    #[test]
    fn full_and_choice_planes_can_coexist() {
        let mut rows = vec![];
        for s in 0..129u64 {
            for i in 0..16 {
                rows.push([s, 1, i * 4 + s % 4]);
            }
        }
        let index = build(&rows, Orientation::Branch, None);
        let mut w = Work::default();
        let mut seen = 0;
        assert!(index.projected(
            [2, 1, 0],
            &[],
            1,
            footprint(rows.len()),
            &mut w,
            &mut |[s, p, o], _| {
                assert_eq!((p, s % 4), (0, o % 4));
                seen += 1;
                true
            }
        ));
        assert_eq!(seen, rows.len());
        assert_eq!(w.sorted, rows.len() as u64);
    }

    #[test]
    fn restored_source_obeys_all_orders_and_runtime_admission() {
        let mut rows = fixture();
        rows.dedup();
        for axis in [
            Orientation::BranchDepth(1),
            Orientation::BranchDepth(5),
            Orientation::Branch,
            Orientation::Ternary(Some(2)),
            Orientation::Ternary(Some(8)),
        ] {
            for forest in [None, Some("cover")] {
                let index = build(&rows, axis, forest);
                for order in &ORDERS[..4] {
                    let mut expected = rows.clone();
                    expected.sort_unstable_by_key(|r| order.map(|i| r[i]));
                    assert!(!index.read_forks(
                        *order,
                        footprint(rows.len()),
                        &mut Work::default(),
                        &mut |_, _| panic!("budget")
                    ));
                    for stop in [1, 87, usize::MAX] {
                        let mut w = Work::default();
                        let mut actual = vec![];
                        let (objects, cuts, budget) =
                            index.bands.restore_forks(SLOTS, &mut w).unwrap();
                        let mut src = Source {
                            index: &index,
                            cuts: &cuts,
                            budget,
                            values: Values::Expanded(objects),
                        };
                        let mut sink = |r: [u32; 3], w: &mut Work| {
                            actual.push(std::array::from_fn(|i| {
                                index.domain[i].get(r[i] as usize, w)
                            }));
                            actual.len() < stop
                        };
                        let success = if *order == [1, 2, 0] {
                            src.scatter(true, &mut w, &mut sink)
                        } else {
                            src.read(*order, &mut w, &mut sink)
                        };
                        assert!(success);
                        assert_eq!(actual, expected[..stop.min(expected.len())]);
                    }
                }
            }
        }
    }
    #[test]
    fn moved_columns_with_missing_rows_retain_six_orders_and_fixed_predicates() {
        let mut rows = fixture();
        for s in 0..173 {
            let subject = if s == 172 { u64::MAX } else { 97 * s };
            for p in [0, 1, 2, 3, u64::MAX] {
                rows.push([subject, p, 0]);
                rows.push([subject, p, 131 * 65]);
            }
        }
        rows.sort_unstable();
        for forest in [None, Some("cover")] {
            let index = build(
                &rows,
                Orientation::Detached {
                    toll: 0,
                    guard: false,
                },
                forest,
            );
            assert!(index.bands.is_detached());
            rows.dedup();
            for order in ORDERS {
                let mut prefixes = vec![vec![]];
                if order == [1, 2, 0] {
                    prefixes.extend([0, 1, 2, 7, u64::MAX].map(|p| vec![p]));
                }
                for prefix in prefixes {
                    let mut expected = rows
                        .iter()
                        .copied()
                        .filter(|row| prefix.is_empty() || prefix[0] == row[1])
                        .collect::<Vec<_>>();
                    expected.sort_unstable_by_key(|row| order.map(|j| row[j]));
                    for stop in [1, 311, usize::MAX] {
                        let mut got = vec![];
                        let mut w = Work::default();
                        let mut emit = |r: [u32; 3], w: &mut Work| {
                            got.push(std::array::from_fn(|i| {
                                index.domain[i].get(r[i] as usize, w)
                            }));
                            got.len() < stop
                        };
                        let success = if order[0] == 2 || order == [1, 2, 0] {
                            index.projected(order, &prefix, 1, SLOTS, &mut w, &mut emit)
                        } else {
                            index.read_forks(order, SLOTS, &mut w, &mut emit)
                        };
                        assert!(success);
                        assert_eq!(got, expected[..expected.len().min(stop)]);
                        assert_eq!(w.decoded, 0);
                    }
                }
            }
        }
    }
}
