use super::*;
use crate::{
    adaptive::{
        image::{Field, Sink},
        packed::Endpoints,
    },
    contract::Index,
};
use std::collections::BTreeMap;

/// Force either legal occurrence order independently of its price.
fn image(rows: &[[u64; 2]], major: usize, marked: bool) -> Vec<u8> {
    let minor = 1 - major;
    let mut edges = rows.to_vec();
    edges.sort_unstable_by_key(|e| (e[major], e[minor]));
    let labels = [0, 1].map(|j| {
        let mut set: Vec<_> = rows.iter().map(|e| e[j]).collect();
        set.sort_unstable();
        set.dedup();
        set
    });
    let n = rows.len();
    let ranks: Vec<_> = edges
        .iter()
        .map(|e| labels[minor].binary_search(&e[minor]).unwrap() as u8)
        .collect();
    let axes = Endpoints::new(&labels, Some((minor, &ranks)));
    let mut body = Vec::new();
    let mut sink = Sink::new(Some(&mut body)).unwrap();
    sink.u32(1).unwrap();
    sink.put(&(n as u64).to_le_bytes(), Field::Frame).unwrap();
    sink.put(&17u64.to_le_bytes(), Field::Data).unwrap();
    sink.u32(n).unwrap();
    axes.save(&mut sink).unwrap();
    sink.put(&[12 + major as u8 + 2 * u8::from(marked)], Field::Frame)
        .unwrap();
    if marked {
        let mut ends = vec![0u8; n.div_ceil(8)];
        for i in 0..n {
            if i + 1 == n || edges[i][major] != edges[i + 1][major] {
                ends[i / 8] |= 1 << (i % 8);
            }
        }
        sink.put(&ends, Field::Data).unwrap();
    }
    sink.finish().unwrap();
    body
}

fn oracle(rows: &[[u64; 2]], major: usize, marked: bool) {
    let n = rows.len() as u64;
    let data = image(rows, major, marked);
    Relation::open(&data).unwrap();
    let actual = [0, 1].map(|j| {
        let mut counts = BTreeMap::new();
        for e in rows {
            *counts.entry(e[j]).or_insert(0u64) += 1;
        }
        counts.into_iter().collect::<Vec<_>>()
    });
    let mut sorted = rows.to_vec();
    sorted.sort_unstable_by_key(|e| (e[major], e[1 - major]));
    let runs = 1 + sorted
        .windows(2)
        .filter(|v| v[1][1 - major] < v[0][1 - major])
        .count() as u64;
    for m in 0..4 {
        let legs = [0, 1].map(|j| (m & (1 << j) != 0).then_some((17, j != 0)));
        let mut work = Work::default();
        let mut usage = Natural::default();
        let got = Relation::natural_degrees(&data, legs, &mut work, &mut usage).unwrap();
        for j in [0, 1] {
            if legs[j].is_some() {
                assert_eq!(got[j], actual[j]);
            } else {
                assert!(got[j].is_empty());
            }
        }
        assert_eq!(usage.parts, 1);
        assert_eq!(usage.events, n);
        assert_eq!(usage.runs, runs);
        assert_eq!(usage.peer_rows, n * u64::from(legs[major].is_some()));
        assert_eq!(usage.ignored, n * u64::from(m == 0));
        assert_eq!(
            usage.active_runs,
            runs * u64::from(legs[1 - major].is_some())
        );
        assert_eq!(usage.refills + usage.active_runs, usage.target_rows);
        assert_eq!(work.sorted, usage.target_rows * u64::from(runs > 1));
        assert_eq!(work.decoded, 0);
        assert!(work.read_bytes >= usage.packed_reads + usage.cache_reads);
        if usage.target_rows == 0 {
            assert_eq!(
                (usage.cache_reads, usage.peak_bytes, usage.matches),
                (0, 0, 0)
            );
        }
    }
}

#[test]
fn all_three_by_three_relations_extreme_ids_and_both_sides() {
    let ids = [0, 5, u64::MAX];
    for mask in 1..512 {
        let edges: Vec<_> = (0..9)
            .filter(|i| mask & (1 << i) != 0)
            .map(|i| [ids[i / 3], ids[i % 3]])
            .collect();
        for major in [0, 1] {
            if edges.iter().any(|r| r[1 - major] != edges[0][1 - major]) {
                oracle(&edges, major, true);
            }
        }
    }
}

#[test]
fn non_power_of_two_tournaments_and_slot_255() {
    for n in [3, 5, 7, 17, 63, 127, 129, 255, 256] {
        for modulus in [2, 23, 256] {
            for major in [0, 1] {
                let edges: Vec<_> = (0..n)
                    .map(|i| {
                        let mut row = [i * 29, u64::MAX - (i % modulus)];
                        if major == 1 {
                            row.reverse();
                        }
                        row
                    })
                    .collect();
                oracle(&edges, major, false);
            }
        }
    }
}

#[test]
fn validate_unrequested_duplicate_and_illegal_run_lengths() {
    let bad = [
        image(&[[0, 0], [0, 0], [0, 7]], 0, true),
        image(&[[0, 0], [0, 7], [7, 0]], 0, false),
    ];
    for data in bad {
        assert!(Relation::open(&data).is_err());
        for requested in [
            [None, None],
            [Some((17, true)), None],
            [Some((17, false)), None],
        ] {
            assert!(Relation::natural_degrees(
                &data,
                requested,
                &mut Work::default(),
                &mut Natural::default()
            )
            .is_err());
        }
    }
}
