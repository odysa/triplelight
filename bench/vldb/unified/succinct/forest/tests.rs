use super::super::tests::{check_intersections, check_lookups, sorted};
use super::*;
use crate::contract::{Index, Triple, ORDERS};

fn compile(rows: &[Triple], mode: &str) -> Relation {
    Relation::residual::<u32>(rows, None, Vec::new(), None, "off", None, Some(mode).into())
}

fn bytes(index: &Relation) -> Vec<u8> {
    let mut bytes = Vec::new();
    index.write(&mut bytes).unwrap();
    let size = index.size();
    assert_eq!(size.replicas, 0);
    assert_eq!(
        size.payload + size.navigation + size.framing,
        bytes.len() as u64
    );
    bytes
}

fn sample(n: u64) -> Vec<Triple> {
    let mut rows = Vec::new();
    for i in 0..n {
        let s = if i + 1 == n { u64::MAX } else { 2 * i };
        for p in 0..9 {
            let include = match p {
                0 => true,
                1 | 2 => i % 17 != 7,
                3 => i % 3 == 2 || i == 0,
                4 => i % 81 == 0 || i % 81 == 49 || i % 81 == 10,
                5 => i % 9 == 0,
                6 => i == 2 || (i >= 10 && i < n / 2) || i + 1 == n,
                7 => i % 17 == 7,
                _ => i % 7 < 4,
            };
            if include {
                rows.extend([[s, p, 0], [s, p, 0], [s, p, i + 9]]);
            }
        }
    }
    rows
}

#[test]
fn signed_holes_shared_atoms_and_all_six_orders() {
    let rows = sample(83);
    let queries = [
        [0, 0, 0],
        [14, 1, 0],
        [4, 6, 11],
        [5, 7, 0],
        [u64::MAX, 2, 91],
        [28, 3, 0],
    ];
    for mode in ["direct", "positive", "strip", "cover", "auto"] {
        let built = compile(&rows, mode);
        let data = bytes(&built);
        assert_eq!(data, bytes(&compile(&sorted(&rows, ORDERS[0]), mode)));
        let index = Relation::open(&data).unwrap();
        assert_eq!(data, bytes(&index));
        if mode != "auto" {
            let forest = index.forest.as_ref().unwrap();
            assert!(forest.offsets.len() < 9);
            if mode == "strip" {
                let p = forest.programs[1];
                assert!(p.core().subtract);
                assert_eq!(p.atom(), forest.programs[2].atom());
            }
        }
        for order in ORDERS {
            let oracle = sorted(&rows, order);
            for &query in &queries {
                check_lookups(&index, &oracle, order, query);
            }
        }
        check_intersections(&index, &rows, &queries);
    }
}

#[test]
fn every_cut_and_inverse_match_independent_memberships() {
    let rows = sample(1025);
    for mode in ["direct", "positive", "strip", "cover"] {
        let index = compile(&rows, mode);
        let mut w = Work::default();
        let mut base = 0;
        for p in 0..9 {
            let mut support: Vec<_> = rows
                .iter()
                .filter_map(|&[s, t, _]| (t == p as u64).then_some(s))
                .collect();
            support.dedup();
            assert_eq!(index.p_rows(p, &mut w), base..base + support.len());
            for s in 0..=1025 {
                let expected = if s == 1025 {
                    support.len()
                } else {
                    support.partition_point(|&id| id < 2 * s as u64)
                };
                assert_eq!(index.p_cut(p, s, &mut w), base + expected);
            }
            for (j, &id) in support.iter().enumerate() {
                let s = if id == u64::MAX {
                    1024
                } else {
                    id as usize / 2
                };
                assert_eq!(index.label(base + j, &mut w), (s, p), "{mode}, {id}");
            }
            base += support.len();
        }
    }
}

#[test]
fn exact_cost_charges_empty_tapes_header_and_word_rounding() {
    for n in [1, 2, 63, 64, 65, 511, 512, 513, 1025, 4093] {
        let rows = sample(n);
        let ordinary = compile(&rows, "off");
        let baseline = bytes(&ordinary);
        let m = ordinary.subjects.len();
        let sigma = ordinary.domain[1].len();
        let standard = Bits::stream_bytes(m) * (1 + width(sigma)) as u128;
        let mut prices = Vec::new();
        for mode in ["direct", "strip", "cover"] {
            let index = compile(&rows, mode);
            let forest = index.forest.as_ref().unwrap();
            let covered =
                16 + 24 * sigma as u128 + cost(n as usize, forest.offsets.len(), forest.incidences);
            let data = bytes(&index);
            assert_eq!(
                data.len() as u128 + standard,
                baseline.len() as u128 + covered
            );
            prices.push(data.len());
        }
        assert!(prices[2] <= prices[0].min(prices[1]));
        let auto = compile(&rows, "auto");
        assert_eq!(bytes(&auto).len(), baseline.len().min(prices[2]));
        assert_eq!(auto.forest.is_some(), prices[2] < baseline.len());
    }
    let labels: Vec<_> = (0..LIMIT + 1).map(|p| [0, p as u64, 1]).collect();
    assert!(compile(&labels, "cover").forest.is_none());
    assert!(compile(&[], "cover").forest.is_none());
}

#[test]
fn corrupt_programs_and_truncation() {
    let index = compile(&sample(30), "strip");
    let data = bytes(&index);
    for i in 0..data.len() {
        assert!(Relation::open(&data[..i]).is_err());
    }
    let mut bad = index;
    let old = bad.forest.as_ref().unwrap().programs[1];
    for (word, value) in [(0, 0), (1, u64::MAX), (2, 0), (2, u64::MAX)] {
        let mut modified = old;
        modified.0[word] = value;
        bad.forest.as_mut().unwrap().programs[1] = modified;
        assert!(Relation::open(&bytes(&bad)).is_err());
    }
    bad.forest.as_mut().unwrap().programs[1] = old;
    bad.forest.as_mut().unwrap().offsets[0] = 1;
    assert!(Relation::open(&bytes(&bad)).is_err());
}

#[test]
fn reverse_expansion_is_overlap_safe_without_additional_slots() {
    for n in [1, 2, 3, 23, 64, 513, 1025] {
        let rows = sample(n);
        for mode in ["direct", "positive", "strip", "cover"] {
            let index = compile(&rows, mode);
            let forest = index.forest.as_ref().unwrap();
            let m = index.bands.starts().ones();
            let mut w = Work::default();
            let mut tags = vec![u32::MAX; m];
            let mut scratch = vec![u32::MAX; m / 2];
            forest.expand(&index, &mut tags, &mut scratch, &mut w);
            for (r, s) in tags.into_iter().enumerate() {
                assert_eq!(s as usize, index.label(r, &mut w).0);
            }
        }
    }
}
