use super::super::{tests::check_intersections, Relation};
use super::*;
use crate::contract::{Index, Triple};

fn fixture() -> Vec<Triple> {
    let mut input = Vec::new();
    for s in 0..137 {
        for p in [0, 3, u64::MAX] {
            for o in 0..19 {
                let yes = match o {
                    0 => p == 0,
                    1 => s % 2 == p % 2,
                    2 => s % 4 == p % 4,
                    3 => s % 3 != 0,
                    _ => (s * 17 + p % 23 + o * 7) % 13 <= (s + p % 11) % 12,
                };
                if yes {
                    let id = if s == 136 { u64::MAX } else { s * 17 };
                    input.extend([[id, p, o]; 2]);
                }
            }
        }
    }
    input
}

#[test]
fn all_cuts_preserve_terminal_ordinals_and_bytes_are_explicit() {
    let rows = fixture();
    for cuts in (0..32).step_by(2) {
        let plan = (1..5)
            .filter(|j| cuts >> j & 1 != 0)
            .map(|i| i.to_string())
            .collect::<Vec<_>>()
            .join(",");
        let plain = Relation::compile::<u32>(&rows, 0, false, &plan, None).size();
        for shift in 1..8 {
            let index = Relation::compile::<u32>(&rows, 0, false, &plan, Some(shift));
            assert_eq!(index.band_mask(), cuts);
            let mut raw = Vec::new();
            index.write(&mut raw).unwrap();
            let restored = Relation::open(&raw).unwrap();
            let size = restored.size();
            let n = rows.len() / 2;
            assert_eq!(size.replicas, 8 * (n * (8 - shift)).div_ceil(64) as u64);
            assert_eq!(size.framing, plain.framing + 16);
            assert_eq!(size.payload, plain.payload);
            assert_eq!(size.navigation, plain.navigation);
            let map = restored.quotients.as_ref().unwrap();
            let mut w = Work::default();
            for i in 0..n {
                assert_eq!(map.get(i, &mut w), restored.endpoints(i, &mut w).0 >> shift);
            }
        }
    }
}

#[test]
fn aligned_pairs_partial_buckets_predicate_crossings_and_sink_stop() {
    let rows = fixture();
    let queries = [
        [0, 0, 1],
        [0, 3, 1],
        [0, 0, 2],
        [0, 3, 2],
        [0, u64::MAX, 3],
        [0, 3, 7],
        [0, 5, 9],
        [0, 0, 0],
    ];
    for shift in [1, 2, 4, 7] {
        let index = Relation::compile::<usize>(&rows, 0, true, "1,2,4", Some(shift));
        let mut raw = Vec::new();
        index.write(&mut raw).unwrap();
        let restored = Relation::open(&raw).unwrap();
        check_intersections(&restored, &rows, &queries);
    }
}

#[test]
fn constant_objects_and_degenerate_shift_limits() {
    let rows: Vec<_> = (0..77).map(|i| [i, i % 3, 0]).collect();
    for shift in [0usize, 1, 2, 6, 7, usize::MAX] {
        let index = Relation::compile::<u32>(&rows, 0, false, "off", Some(shift));
        assert_eq!(index.quotients.is_some(), (1..7).contains(&shift));
        check_intersections(&index, &rows, &[[1, 0, 0], [1, 1, 0], [1, 2, 0]]);
    }
}
