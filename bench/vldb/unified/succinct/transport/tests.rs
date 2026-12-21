use super::{footprint, Relation, Work, SLOTS};
use crate::contract::{Triple, ORDERS};

fn check(mut rows: Vec<Triple>) {
    rows.sort_unstable();
    let index = Relation::construct(&rows, 0);
    rows.dedup();
    let n = rows.len();
    let m = index.subjects.len();
    // First budget forces one-sided partitions on both majorities.
    for budget in [footprint(n).max(n + footprint(m)), SLOTS] {
        let sweep = index.sweep(budget).unwrap();
        for order in ORDERS {
            let mut values = vec![vec![]];
            if order[0] == 1 {
                values.extend([0, 1, 3, u64::MAX - 1, u64::MAX].map(|p| vec![p]));
            }
            for prefix in values {
                let mut expected: Vec<_> = rows
                    .iter()
                    .copied()
                    .filter(|t| prefix.is_empty() || t[1] == prefix[0])
                    .collect();
                expected.sort_unstable_by_key(|t| order.map(|j| t[j]));
                for stop in [1, 71, usize::MAX] {
                    let mut out = Vec::new();
                    let mut w = Work::default();
                    let handled = sweep.scan(order, &prefix, 1, &mut w, &mut |codes, w| {
                        out.push(std::array::from_fn(|j| {
                            index.domain[j].get(codes[j] as usize, w)
                        }));
                        out.len() < stop
                    });
                    if !handled {
                        assert!(budget < SLOTS);
                        assert!(out.is_empty());
                    } else {
                        assert_eq!(
                            out,
                            expected[..stop.min(expected.len())],
                            "{order:?} {prefix:?} {budget}"
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn carries_preserve_arbitrary_ordered_u64_domains() {
    check(vec![[0, 0, u64::MAX]; 3]);
    check((0..128).map(|s| [s, 0, 0]).collect());
    for seed in [1, 4, 79] {
        let mut rows = vec![];
        for i in 0..2371u64 {
            let s = if i % 5 == 0 { u64::MAX } else { i % 67 };
            let p = if i % 3 == 0 { 0 } else { i % 13 };
            let o = i.wrapping_mul(0xf3e5a7b124281d1f).rotate_left(seed) % 271;
            rows.extend([[s, p, o], [s, u64::MAX, o], [s, p, o]]);
        }
        check(rows);
    }
}

#[test]
fn exact_memory_rejection_emits_nothing() {
    let rows = (0..4097).map(|o| [1, 3, o]).collect::<Vec<_>>();
    let index = Relation::construct(&rows, 0);
    let mut w = Work::default();
    for order in ORDERS {
        assert!(!index
            .sweep(128)
            .unwrap()
            .scan(order, &[], 1, &mut w, &mut |_, _| panic!(
                "unexpected result"
            )));
        assert!(!index
            .sweep(SLOTS)
            .unwrap()
            .scan(order, &[], 5000, &mut w, &mut |_, _| panic!(
                "below threshold"
            )));
    }
    assert!(!index.sweep(footprint(rows.len())).unwrap().scan(
        ORDERS[1],
        &[],
        1,
        &mut w,
        &mut |_, _| panic!("a single SOP run exceeds budget")
    ));
}

#[test]
fn sparse_object_bitmap_keeps_external_ids_at_full_precision() {
    use crate::contract::Index;
    let mut rows = Vec::new();
    for s in 0..591u64 {
        for p in 0..4u64 {
            for k in 0..26u64 {
                let o = (s * 41 + p * 67 + k * 313) % 383;
                rows.push([s, p, u64::MAX - (o + o / 7)]);
            }
        }
    }
    rows.sort_unstable();
    let index = Relation::construct(&rows, 0);
    assert!(matches!(index.domain[2], super::Alphabet::Bitmap { .. }));
    for order in ORDERS {
        let mut expected = rows.clone();
        expected.sort_unstable_by_key(|t| order.map(|j| t[j]));
        let mut actual = vec![];
        index.visit(order, &[], 0, None, &mut Work::default(), &mut |t| {
            actual.push(t);
            true
        });
        assert_eq!(actual, expected);
    }
}

#[test]
fn support_reuse_preserves_pos_order_and_rejects_before_emission() {
    let mut source = Vec::new();
    for s in 0..193u64 {
        for p in 0..11u64 {
            // Complete, dense and tiny sets interleaved; at least one
            // unused scratch bit in each dense packet.
            if p % 3 == 0 || (p % 3 == 1 && s % 5 != 0) || (p % 3 == 2 && s == p) {
                for k in 0..if p == 0 { 9 } else { 1 } {
                    source.push([s, p, (37 * s + 71 * k + p * 149) % 380]);
                }
            }
        }
    }
    source.sort_unstable();
    let index = Relation::construct(&source, 0);
    source.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    for stop in [1, 133, 193 * 9 + 10, usize::MAX] {
        for compact in [false, true] {
            let mut seen = Vec::new();
            assert!(index.sweep(SLOTS).unwrap().scatter(
                compact,
                &mut Work::default(),
                &mut |row, w| {
                    seen.push(std::array::from_fn(|j| {
                        index.domain[j].get(row[j] as usize, w)
                    }));
                    seen.len() < stop
                }
            ));
            assert_eq!(seen, source[..stop.min(source.len())]);
        }
    }
    let n = source.len();
    let sweep = index.sweep(n + n / 2 + 1200).unwrap();
    let mut w = Work::default();
    assert!(!sweep.scatter(false, &mut w, &mut |_, _| panic!("lists should not fit")));
    assert!(sweep.scatter(true, &mut w, &mut |_, _| true));
    assert!(w.read_bytes > 0);
}
