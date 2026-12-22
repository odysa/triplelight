use super::*;
use crate::{
    adaptive::Policy,
    contract::ORDERS,
    paged::{grid, write, Plan},
};
use std::io::Cursor;

const PLANS: [Retain; 5] = [
    Retain::Indexed,
    Retain::Rectangle,
    Retain::Upper,
    Retain::Slack,
    Retain::Shift,
];

fn roundtrip(low: Triple, high: Triple, rows: &[Triple], plan: Retain) -> Meter {
    let mut m = Meter::default();
    let n = rows.len() - 1;
    let mut pending = Run::start(plan, low, high, rows[0], n, &mut m).unwrap();
    for (i, &key) in rows[1..].iter().enumerate() {
        assert!(pending.append(key, n - i - 1, &mut m));
    }
    assert_eq!(pending.charge().0, rows.len());
    for &key in &rows[1..] {
        assert_eq!(pending.advance(&mut m), Some(key));
    }
    assert_eq!(pending.advance(&mut m), None);
    assert_eq!(m.writes, m.reads);
    assert_eq!(m.widths.iter().sum::<u64>(), n as u64);
    m
}

#[test]
fn exact_tail_and_sparse_subsequences_fit_the_first_stall() {
    let start = [u64::MAX - 2, 17, 0];
    let end = [u64::MAX, 19, 5];
    let all: Vec<_> = (0..54)
        .map(|i| [start[0] + i / 18, 17 + i / 6 % 3, i % 6])
        .collect();
    for first in 0..54 {
        for step in 1..=5 {
            let rows: Vec<_> = all[first..].iter().copied().step_by(step).collect();
            for plan in PLANS {
                let m = roundtrip(start, end, &rows, plan);
                if step == 1 && plan == Retain::Slack {
                    assert_eq!(m.widths[0], (rows.len() - 1) as u64);
                    assert_eq!(m.writes, 0);
                }
            }
        }
    }
    let dense: Vec<_> = (0..=256).map(|i| [1, 2, i]).collect();
    for (plan, width) in [
        (Retain::Rectangle, 2),
        (Retain::Upper, 2),
        (Retain::Slack, 0),
        (Retain::Shift, 0),
    ] {
        assert_eq!(
            roundtrip([1, 2, 0], [1, 2, 256], &dense, plan).widths[width],
            256
        );
    }
}

#[test]
fn a_large_domain_can_still_have_a_short_continuation() {
    let max = u64::MAX;
    let near = [[max, max, max - 3], [max, max, max - 1], [max; 3]];
    let wide = [[0; 3], [0, 1, 0], [max; 3]];
    let half = [[max, 0, 0], [max, 1, max], [max; 3]];
    for plan in PLANS {
        let a = roundtrip([0; 3], [max; 3], &near, plan);
        let b = roundtrip([0; 3], [max; 3], &wide, plan);
        let c = roundtrip([0; 3], [max; 3], &half, plan);
        let raw = matches!(plan, Retain::Rectangle | Retain::Indexed);
        assert_eq!(a.writes, if raw { 48 } else { 2 });
        assert_eq!(b.writes, 48);
        assert_eq!(b.overflow, u64::from(plan != Retain::Indexed));
        assert_eq!(c.writes, if raw { 48 } else { 32 });
    }
}

fn make(rows: &[Triple], cap: usize, plan: Option<Plan>) -> Vec<u8> {
    let mut out = vec![];
    let input = rows.iter().copied().map(Ok);
    if let Some(choice) = plan {
        grid(input, &mut out, cap, choice, Policy::default(), |_, _, _| 1)
    } else {
        write(input, &mut out, cap, Policy::default(), |_, _, _| 1)
    }
    .unwrap();
    out
}

fn read(
    bytes: &[u8],
    q: Query<'_>,
    batch: usize,
    cap: usize,
    plan: Option<Retain>,
) -> io::Result<(Vec<Triple>, Traffic, Meter)> {
    let mut t = Traffic::default();
    let mut archive = Archive::open(Cursor::new(bytes), &mut t)?;
    let mut rows = Vec::new();
    let mut accept = |r| {
        rows.push(r);
        rows.len() < cap
    };
    let m = if let Some(choice) = plan {
        retained_scan(&mut archive, q, batch, &mut t, choice, &mut accept)?
    } else {
        archive.buffered(q, batch, &mut t, &mut accept)?;
        Meter::default()
    };
    Ok((rows, t, m))
}

fn same_schedule(a: &Traffic, b: &Traffic) {
    let counters = |t: &Traffic| {
        let s = &t.schedule;
        (
            t.directory,
            t.images,
            t.leaves,
            t.parts,
            t.local,
            (
                s.staged,
                s.direct,
                s.pushes,
                s.ranges,
                s.peak_rows,
                s.peak_heads,
                s.reopened,
                s.upper_bytes,
            ),
        )
    };
    assert_eq!(counters(a), counters(b));
}

#[test]
fn exact_multilevel_frontier_and_early_termination() {
    let rows: Vec<_> = (0..587).map(|i| [i / 17, i % 17, (i * 53) % 211]).collect();
    for packing in [Plan::Fixed(4), Plan::Known(rows.len() as u64), Plan::Online] {
        let bytes = make(&rows, 7, Some(packing));
        for order in ORDERS {
            let mut sorted = rows.clone();
            sorted.sort_unstable_by_key(|r| order.map(|i| r[i]));
            let q = Query::new(order, &[], 0, None).unwrap();
            for cap in [1, 53, usize::MAX] {
                let (control, base, _) = read(&bytes, q, 7, cap, None).unwrap();
                assert_eq!(control, sorted[..cap.min(rows.len())]);
                for plan in PLANS {
                    let (got, t, m) = read(&bytes, q, 7, cap, Some(plan)).unwrap();
                    assert_eq!(control, got);
                    same_schedule(&t, &base);
                    assert!(m.active);
                    assert!(m.reads <= m.writes);
                    assert_eq!(m.widths.iter().sum::<u64>() + m.waits, t.schedule.staged);
                    if cap == usize::MAX {
                        assert_eq!(m.reads, m.writes);
                        assert_eq!(t.directory + t.images, bytes.len() as u64);
                    }
                }
            }
        }
    }
}

#[test]
fn restrictions_source_order_single_page_and_small_buffers_use_the_reference() {
    let rows: Vec<_> = (0..51).map(|i| [i, i % 5, 100 - i]).collect();
    for (cap, layout) in [
        (2, Some(Plan::Fixed(2))),
        (60, Some(Plan::Online)),
        (2, None),
    ] {
        let bytes = make(&rows, cap, layout);
        let q = Query::new(ORDERS[5], &[], 0, None).unwrap();
        assert!(read(&bytes, q, 0, 10, Some(Retain::Shift)).is_err());
        for (query, batch) in [
            (q, 1),
            (Query::new(ORDERS[2], &[2], 0, None).unwrap(), cap),
            (Query::new(ORDERS[1], &[], 13, None).unwrap(), cap),
            (Query::new(ORDERS[3], &[], 0, Some(4)).unwrap(), cap),
            (q, cap),
        ] {
            let (want, base, _) = read(&bytes, query, batch, usize::MAX, None).unwrap();
            let (got, t, m) = read(&bytes, query, batch, usize::MAX, Some(Retain::Slack)).unwrap();
            assert_eq!(got, want);
            same_schedule(&base, &t);
            assert_eq!(
                m.active,
                cap == 2
                    && layout.is_some()
                    && batch == 2
                    && query.prefix.is_empty()
                    && query.lo == 0
                    && query.hi.is_none()
            );
        }
    }
}

#[test]
fn inconsistent_directory_geometry_and_bad_suffix_are_errors() {
    let rows: Vec<_> = (0..70).map(|i| [i, i, i]).collect();
    let mut bytes = make(&rows, 10, Some(Plan::Fixed(1)));
    let end = bytes.len() - crate::paged::FOOTER - crate::paged::CHECK;
    let start = end - 7 * crate::paged::DESCRIPTOR;
    bytes[start + 32..start + 40].copy_from_slice(&3u64.to_le_bytes());
    let hash = crate::paged::checksum(&bytes[start..end]);
    bytes[end..end + hash.len()].copy_from_slice(&hash);
    let q = Query::new(ORDERS[0], &[], 0, None).unwrap();
    let err = read(&bytes, q, 10, usize::MAX, Some(Retain::Slack))
        .err()
        .unwrap();
    assert_eq!(err.kind(), io::ErrorKind::InvalidData);

    let mut m = Meter::default();
    assert!(Run::start(Retain::Slack, [0; 3], [8; 3], [8; 3], 1, &mut m).is_none());
    let mut run = Run::start(Retain::Slack, [0; 3], [8; 3], [0; 3], 2, &mut m).unwrap();
    assert!(!run.append([8; 3], 1, &mut m));
}
