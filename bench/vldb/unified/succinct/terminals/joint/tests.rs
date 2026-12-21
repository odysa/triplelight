use super::super::super::{tests::sorted, Relation};
use super::*;
use crate::contract::{Index, Work, ORDERS};

fn check_price_and_answers(rows: &[Triple]) {
    let mut ids: Vec<_> = rows.iter().map(|r| r[2]).collect();
    ids.sort_unstable();
    ids.dedup();
    let (keys, _) = Policy::Priced.choose(rows, 256, None);
    assert!(!keys.is_empty());
    let plans = Plans::new(rows, &ids, keys, false);
    assert!(plans.options.len() >= 2);
    let references = ORDERS.map(|o| sorted(rows, o));
    let n = references[0].len();
    let mut sizes = Vec::new();
    for &candidate in &plans.options {
        let audited = plans.choose(Mode {
            goal: Goal::parse(&format!("rows:{}", candidate.prefix)).unwrap(),
            pruned: false,
            trace: false,
        });
        assert_eq!(audited.prefix, candidate.prefix);
        let keys = plans.keys(audited);
        let (leaves, removed) = Terminals::materialize(rows, keys, candidate.support, true);
        let labels = if candidate.edges == 0 {
            vec![]
        } else {
            ids.clone()
        };
        let relation = Relation::residual::<u32>(rows, leaves, removed, Some(labels), "optimal");
        assert_eq!(relation.bands.edges(), candidate.edges);
        assert_eq!(relation.band_mask(), candidate.cuts);
        let mut image = Vec::new();
        relation.write(&mut image).unwrap();
        assert_eq!(candidate.bytes, image.len() as u128);
        sizes.push((candidate.prefix, candidate.bytes));
        let index = Relation::open(&image).unwrap();
        let mut again = Vec::new();
        index.write(&mut again).unwrap();
        assert_eq!(again, image);
        for (order, reference) in ORDERS.into_iter().zip(&references) {
            let mut at = 0;
            let mut w = Work::default();
            index.visit(order, &[], 0, None, &mut w, &mut |r| {
                assert_eq!(r, reference[at]);
                at += 1;
                true
            });
            assert_eq!(at, n);
            for row in reference.iter().step_by(113) {
                let prefix = order.map(|i| row[i]);
                assert_eq!(index.count(order, &prefix, &mut w), 1);
                assert_eq!(
                    index.seek(order, &prefix[..2], prefix[2], &mut w),
                    Some(*row)
                );
            }
        }
    }
    let best = sizes.iter().map(|r| r.1).min().unwrap();
    for extra in [0u32, 1, 2, 4, 10, 20, 100, 1000] {
        let selected = plans.choose(Mode {
            goal: Goal::LongestUnder(extra),
            pruned: false,
            trace: false,
        });
        let expected = sizes
            .iter()
            .filter(|(_, bytes)| *bytes * 100 <= best * (100 + extra as u128))
            .max_by_key(|(prefix, _)| *prefix)
            .unwrap();
        assert_eq!((selected.prefix, selected.bytes), *expected);
    }
}

#[test]
fn stable_ordinals_survive_complete_predicate_and_subject_removal() {
    let mut rows = Vec::new();
    for i in 0..271u64 {
        let s = if i < 220 { i * 2 } else { u64::MAX - 270 + i };
        // The hottest object has two predicates so no pruned directory applies.
        rows.extend([[s, 0, 0], [s, u64::MAX, 0], [s, u64::MAX, 0]]);
        for j in 1..=13u64 {
            if i * (j + 1) % 271 < 70 + 9 * j && i != 0 {
                rows.push([s, 7 * (j % 4), 17 * j]);
            }
        }
        if i % 3 == 1 {
            rows.push([s, 99, u64::MAX - i]);
        }
    }
    rows.sort_unstable();
    check_price_and_answers(&rows);
}

#[test]
fn all_selected_and_no_surviving_alphabet_use_empty_core() {
    let mut rows = Vec::new();
    for s in 0..120u64 {
        for o in [0, 1, 7, 11, 63, 4096, u64::MAX] {
            rows.extend([[s, 1, o], [s, 2, o]]);
        }
    }
    rows.sort_unstable();
    check_price_and_answers(&rows);
}
