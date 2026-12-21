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
            let raw = 8 * (n * (8 - shift)).div_ceil(64) as u64;
            if restored.quotients.as_ref().unwrap().high.is_some() {
                assert!(size.replicas + 16 < raw);
            } else {
                assert_eq!(size.replicas, raw);
            }
            assert_eq!(
                size.framing,
                plain.framing + restored.quotients.as_ref().unwrap().framing() as u64
            );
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

fn packed_quotients(values: &[usize], universe: usize) -> Quotients {
    let bits = width(universe);
    let mut codes = vec![0u64; (bits * values.len()).div_ceil(64)];
    for (i, &v) in values.iter().enumerate() {
        put(&mut codes, bits, i, v as u64);
    }
    Quotients {
        shift: 1,
        subjects: 2 * universe - 1,
        bits,
        codes,
        high: None,
    }
}

#[test]
fn lift_is_minimal_at_every_element_of_every_short_sequence() {
    for n in 1..=7usize {
        for enc in 0..(1 << (2 * n)) {
            let values: Vec<usize> = (0..n).map(|i| enc >> (2 * i) & 3).collect();
            let q = packed_quotients(&values, 4);
            let mut previous = 0;
            for (actual, known) in q.lifted(n).zip(values) {
                let expected = (previous..).find(|x| x % 4 == known).unwrap();
                assert_eq!(actual, expected);
                previous = actual;
            }
        }
    }
}

#[test]
fn variable_length_origin_and_partial_rows_without_per_row_offsets() {
    for (universe, step) in [(501, 1), (1023, 7), (8193, 23), (45671, 97)] {
        let mut values = Vec::new();
        let mut spans = Vec::new();
        for stride in [step, 1, step * 2, step * 3] {
            let at = values.len();
            values.extend((73..universe).step_by(stride));
            spans.push(at..values.len());
        }
        let mut q = packed_quotients(&values, universe);
        q.compress(values.len());
        assert!(q.high.is_some());
        assert!(q.valid(values.len()));
        let mut w = Work::default();
        for span in spans {
            for start in [span.start, span.start + 1, span.end - 1] {
                let mut cursor = Cursor::new(&q, start..span.end, &mut w);
                for &expected in &values[start..span.end] {
                    assert_eq!(cursor.value, expected);
                    cursor.skip(expected + 1, &mut w);
                }
                assert!(cursor.span.is_empty());
            }
        }
    }
    let mut q = packed_quotients(&vec![488; 4093], 501);
    q.compress(4093);
    assert_eq!(q.bits, 0);
    assert_eq!(q.get(4092, &mut Work::default()), 488);
}
