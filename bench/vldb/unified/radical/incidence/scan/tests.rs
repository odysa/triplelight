use super::*;
use crate::{
    contract::Index,
    radical::{Cover, Shape, SpanIndex},
};
use ScanMethod::{Blocks, Scatter, Smaller};

fn roundtrip(db: Relation) -> Relation {
    let mut bytes = vec![];
    db.write(&mut bytes).unwrap();
    Relation::open(&bytes).unwrap()
}

fn check(db: &Relation, source: &[Triple], method: ScanMethod) -> ScanWork {
    let mut expected = source.to_vec();
    expected.dedup();
    let mut next = expected.iter();
    let mut w = Work {
        read_bytes: 333,
        decoded: 45,
        ..Work::default()
    };
    let stats = db
        .try_scan_spo(method, usize::MAX, &mut w, &mut |row| {
            assert_eq!(next.next(), Some(&row));
            true
        })
        .unwrap();
    assert!(next.next().is_none());
    assert!(stats.complete);
    assert_eq!(w.decoded, 45 + expected.len() as u64);
    assert_eq!(stats.first_read_bytes.is_some(), !expected.is_empty());
    if let Some(first) = stats.first_read_bytes {
        assert!(first <= w.read_bytes - 333);
    }
    assert!(stats.max_live <= stats.carry_bound);
    if stats.preflight_bytes != 0 {
        assert_eq!(stats.max_live, stats.carry_bound);
    }
    assert_eq!(stats.placed, db.incidence_dimensions()[2]);
    assert!(stats.scheduled <= stats.placed);
    if stats.reserved_bytes > 0 {
        let mut declined = Work::default();
        assert!(db
            .try_scan_spo(
                method,
                stats.reserved_bytes - 1,
                &mut declined,
                &mut |_| panic!("leak on refusal")
            )
            .is_none());
        assert_eq!(declined.decoded, 0);
    }
    stats
}

#[test]
fn every_four_by_three_graph_duplicates_zero_and_extreme_ids() {
    for mask in 0..(1 << 12) {
        let mut rows = vec![];
        for bit in 0..12 {
            if mask & (1 << bit) != 0 {
                let s = [0, 1, 1 << 63, u64::MAX][bit / 3];
                let [p, o] = [[0, 0], [0, u64::MAX], [u64::MAX, 0]][bit % 3];
                rows.extend([[s, p, o]; 2]);
            }
        }
        for shape in [Shape::Flat, Shape::Balanced, Shape::Local, Shape::Runs] {
            let db = roundtrip(Relation::routed(&rows, shape, Routing::Reverse));
            let a = check(&db, &rows, Blocks);
            let b = check(&db, &rows, Scatter);
            let c = check(&db, &rows, Smaller);
            assert_eq!(c.reserved_bytes, a.reserved_bytes.min(b.reserved_bytes));
        }
    }
}

#[test]
fn heads_can_cross_expire_or_share_a_start_without_buffering_a_giant_singleton() {
    let mut rows = Vec::new();
    for s in 0..49 {
        for j in 0..131 {
            let start = (j * 7) % 13;
            let end = 25 + (j * 3) % 23;
            if start <= s && s < end {
                rows.push([s, j % 5, j]);
            }
        }
        for k in 0..if s == 23 { 65_539 } else { 7 } {
            rows.push([s, k % 6, 1_000_000 + s * 100_000 + k]);
        }
    }
    rows.sort_unstable();
    for method in [SpanIndex::Search, SpanIndex::Rank] {
        let db =
            roundtrip(Relation::routed(&rows, Shape::Runs, Routing::Reverse).fold_spans(method));
        for route in [Blocks, Scatter, Smaller] {
            let stats = check(&db, &rows, route);
            assert_eq!(stats.max_live, 131);
            assert_eq!(stats.carry_bound, 131);
            for limit in [1, 2, 4095, 4096, 4097, 65_535, rows.len()] {
                let mut n = 0;
                let mut w = Work::default();
                let stopped = db
                    .try_scan_spo(route, stats.reserved_bytes, &mut w, &mut |row| {
                        assert_eq!(rows[n], row);
                        n += 1;
                        n < limit
                    })
                    .unwrap();
                assert!(!stopped.complete);
                assert_eq!(n, limit);
                assert_eq!(w.decoded, n as u64);
                assert_eq!(stopped.first_read_bytes, stats.first_read_bytes);
                if n == 1 {
                    assert_eq!(Some(w.read_bytes), stats.first_read_bytes);
                }
            }
        }
    }
}

#[test]
fn scheduled_labels_recur_across_ragged_blocks() {
    let mut rows = vec![];
    for s in 0..1701 {
        for o in 0..17 {
            rows.push([s, s % 29, o]);
        }
        rows.push([s, u64::MAX, 42]);
    }
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let a = check(&db, &rows, Smaller);
    assert!(a.blocks && a.scheduled > db.incidence_dimensions()[1] && a.scheduled < a.placed);
    assert!(a.reserved_bytes < check(&db, &rows, Scatter).reserved_bytes);
}

#[test]
fn unsupported_orientations_refuse_before_work() {
    let rows = (0..16)
        .flat_map(|s| (0..5).map(move |o| [s, s % 2, o]))
        .collect::<Vec<_>>();
    let reject = |db: Relation| {
        let mut work = Work::default();
        assert!(db
            .try_scan_spo(Blocks, usize::MAX, &mut work, &mut |_| panic!())
            .is_none());
        assert_eq!(work, Work::default());
    };
    for route in [Routing::Forward, Routing::Grid, Routing::Mirrored] {
        reject(Relation::routed(&rows, Shape::Runs, route));
    }
    reject(Relation::rectangles(
        &rows,
        Cover::Classes,
        Routing::Reverse,
    ));
    reject(Relation::strided(&rows, Routing::Reverse, Some(2)));
}

#[cfg(feature = "footprint")]
#[test]
fn streaming_line_fills_match_cold_distinct_wire_lines_when_fitting() {
    let rows = (0..47)
        .flat_map(|s| (0..6).map(move |j| [s, j, s / (j + 1)]))
        .collect::<Vec<_>>();
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    for method in [Blocks, Scatter] {
        let query = |w: &mut Work| {
            db.try_scan_spo(method, usize::MAX, w, &mut |_| true)
                .unwrap()
        };
        let (_, reference, lines) = db.footprint(query);
        let (out, w, [image, slots, heads, links]) = db.cache_model(query);
        assert_eq!(w, reference);
        assert_eq!(image.misses_2m, lines.wire64);
        assert_eq!(image.misses_32k, lines.wire64);
        assert_eq!(slots.references as usize, 2 * out.placed);
        assert_eq!(links.references as usize, 2 * out.scheduled);
        assert_eq!(
            heads.references as usize,
            if out.blocks { out.scheduled + 1 } else { 0 }
        );
        for data in [slots, heads, links] {
            assert_eq!(data.misses_32k, data.sequential_lines);
            assert_eq!(data.misses_2m, data.sequential_lines);
        }
    }
}
