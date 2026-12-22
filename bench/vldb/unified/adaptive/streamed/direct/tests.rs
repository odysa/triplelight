use super::*;
use crate::contract::{Index, Work, ORDERS};

fn image(relation: &Relation) -> Vec<u8> {
    let mut bytes = Vec::new();
    relation.write(&mut bytes).unwrap();
    bytes
}

fn policy(band_bits: Option<u8>) -> Policy {
    Policy {
        strategy: Strategy::Anchors,
        band_bits,
        ..Policy::default()
    }
}

fn check(rows: &[Triple], policy: Policy) {
    let primary = Relation::with_policy(rows, policy, |_, _, _| 1);
    let expected = image(&primary);
    let mut reference = rows.to_vec();
    reference.dedup();
    for plan in SortPlan::ALL {
        let (index, bill) = Relation::assemble(rows, policy, plan).unwrap();
        assert_eq!(bill.slot_rows.iter().sum::<usize>(), reference.len());
        assert!(bill.slot_bytes <= 8 * reference.len());
        assert!(bill.groups <= bill.segments && bill.objects <= bill.segments);
        assert!(bill.segments <= reference.len());
        assert!(bill.scratch_peak >= bill.slot_bytes);
        let bytes = image(&index);
        assert_eq!(bytes, expected, "{plan:?}");
        let loaded = Relation::open(&bytes).unwrap();
        for order in ORDERS {
            let mut got = Vec::new();
            reference.sort_unstable_by_key(|r| order.map(|key| r[key]));
            loaded.visit(order, &[], 0, None, &mut Work::default(), &mut |r| {
                got.push(r);
                true
            });
            assert_eq!(got, reference);
        }
    }
}

#[test]
fn exhaustive_small_supports_survive_duplicate_rows_and_ordinal_references() {
    let values = [0, 19, u64::MAX];
    for mask in 0..512 {
        let mut rows = Vec::new();
        for (i, &x) in values.iter().enumerate() {
            for (j, &y) in values.iter().enumerate() {
                if mask >> (3 * i + j) & 1 == 1 {
                    rows.extend([[x, u64::MAX, y]; 2]);
                }
            }
        }
        check(&rows, policy(None));
    }
}

#[test]
fn anchored_and_plain_images_match_for_every_width() {
    let mut rows = Vec::new();
    for x in 0..1031 {
        for p in 0..3 {
            for k in 0..1 + (x + 7 * p) % 4 {
                rows.push([x * 17, p, ((13 * x + 3 * k) % 211) << (16 * p)]);
            }
        }
    }
    rows.sort_unstable();
    for strategy in [Strategy::Anchors, Strategy::Bands] {
        for bits in (0..=10).map(Some).chain([None]) {
            check(
                &rows,
                Policy {
                    strategy,
                    ..policy(bits)
                },
            );
        }
    }
}

#[test]
fn covers_all_integer_classes_and_full_width_tag() {
    let highs = [(1 << 15) - 1, 1 << 15, 1 << 31, 1 << 63];
    let mut rows = Vec::new();
    for (p, &y) in highs.iter().enumerate() {
        rows.push([0, p as u64, 0]);
        rows.push([u64::MAX, p as u64, y]);
    }
    rows.sort_unstable();
    let (_, cost) = Relation::assemble(&rows, policy(None), SortPlan::Fit).unwrap();
    assert_eq!(cost.slot_rows, [2, 2, 2, 2]);
    assert_eq!(cost.slot_bytes, 44);
    check(&rows, policy(None));
    check(&[[0, 1, 0], [0, 1, u64::MAX]], policy(None));
}

#[test]
fn descents_and_unrelated_layouts_error_before_construction() {
    let descending = [[2, 2, 2], [2, 2, 2], [1, 2, 3]];
    for plan in SortPlan::ALL {
        assert!(Relation::assemble(&descending, policy(None), plan).is_err());
        assert!(Relation::assemble(&[], policy(Some(11)), plan).is_err());
        assert!(Relation::assemble(&[], Policy::default(), plan).is_err());
    }
}
