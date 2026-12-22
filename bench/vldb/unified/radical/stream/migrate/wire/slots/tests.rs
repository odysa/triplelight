use super::*;
use crate::contract::{Index, ORDERS};
use crate::radical::stair::{Navigation, PointIndex, Staircase};
use std::{collections::BTreeSet, io::Cursor};

impl Output for Cursor<Vec<u8>> {
    fn length(&self) -> io::Result<u64> {
        Ok(self.get_ref().len() as u64)
    }
}
fn plan(rows: &[Triple]) -> PointPlan {
    let count = |a| {
        rows.iter()
            .map(|t| t[a])
            .collect::<BTreeSet<u64>>()
            .len()
            .max(1)
    };
    PointPlan::new(rows.len().max(1), count(0), count(1)).unwrap()
}
fn assemble(plan: PointPlan, spo: &[Triple], pos: &[Triple]) -> io::Result<Vec<u8>> {
    let mut dest = Cursor::new(Vec::new());
    let bill = plan.write(
        spo.iter().copied().map(Ok),
        pos.iter().copied().map(Ok),
        &mut dest,
    )?;
    assert!(bill.bytes <= plan.required()[1]);
    assert_eq!(bill.bytes, dest.get_ref().len() as u64);
    assert_eq!(bill.build.counts.source, spo.len() as u64);
    assert_eq!(bill.build.pos_source, pos.len() as u64);
    assert!(
        (bill.moved..=bill.moved + 8 * bill.build.counts.predicates.saturating_sub(1) as u64)
            .contains(&bill.object_reads)
    );
    Ok(dest.into_inner())
}
fn opened(plan: PointPlan, raw: &[u8]) -> io::Result<PointIndex> {
    let bytes = raw.len() as u64;
    plan.open(&mut &raw[..], bytes, plan.read_limit(bytes, None)?)
        .map(|(db, _)| db)
}
fn compare(mut rows: Vec<Triple>) {
    rows.sort_unstable();
    let mut unique = rows.clone();
    unique.dedup();
    let plan = plan(&unique);
    let mut pos = unique.clone();
    pos.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    let raw = assemble(plan, &rows, &pos).unwrap();
    let mut expected = Vec::new();
    Staircase::points(&rows, Navigation::Sweep)
        .write(&mut expected)
        .unwrap();
    assert_eq!(raw.len(), expected.len());
    assert!(raw == expected);
    let copy = opened(plan, &raw).unwrap();
    for order in ORDERS {
        unique.sort_unstable_by_key(|t| order.map(|k| t[k]));
        let mut source = unique.iter();
        let work = copy
            .scan(order, |row| {
                assert_eq!(source.next(), Some(&row));
                Ok(())
            })
            .unwrap();
        assert_eq!(source.next(), None);
        assert_eq!(work.decoded, unique.len() as u64);
        let mut other = unique.iter();
        copy.table()
            .visit(order, &[], 0, None, &mut Work::default(), &mut |r| {
                assert_eq!(other.next(), Some(&r));
                true
            });
        assert_eq!(other.next(), None);
        if !unique.is_empty() {
            let mut attempts = 0;
            assert!(copy
                .scan(order, |_| {
                    attempts += 1;
                    Err(io::Error::other("stop"))
                })
                .is_err());
            assert_eq!(attempts, 1);
        }
    }
}
#[test]
fn every_small_graph_matches_the_point_control_and_all_six_sorts() {
    for mask in 0..512 {
        let mut rows = Vec::new();
        for j in 0..9 {
            if mask & (1 << j) != 0 {
                let s = [0, 2, u64::MAX][j / 3];
                let p = [0, 1, u64::MAX][(j / 3 + j % 3) % 3];
                rows.extend([[s, p, [u64::MAX, 1, 0][j % 3]]; 2]);
            }
        }
        compare(rows);
    }
}

#[test]
fn mixed_key_widths_giant_rows_and_dense_columns() {
    for n in [1, 16, 17, 33, 63, 64, 65, 511, 512, 513, 4096] {
        compare(
            (0..n)
                .map(|i| {
                    [
                        i % 271,
                        if i % 7 == 0 { 0 } else { u64::MAX },
                        i.wrapping_mul(0x9e3779b97f4a7c15),
                    ]
                })
                .collect(),
        );
    }
    compare((0..65537).map(|i| [u64::MAX, i % 5, i]).collect());
    compare(
        (0..513)
            .flat_map(|i| (0..71).map(move |p| [3 * i, p, 17]))
            .collect(),
    );
    compare((0..2049).map(|i| [i / 7, i, 0]).collect());
}

#[test]
fn dimensions_and_file_limits_precede_allocation() {
    for (n, s, p) in [
        (0, 1, 1),
        (1, 0, 1),
        (1, 1, 0),
        (2, 2, 3),
        (2, 3, 1),
        (u32::MAX as usize + 1, 1, 1),
    ] {
        assert!(PointPlan::new(n, s, p).is_err());
    }
    let upper = PointPlan::new(1_253_567_798, 92_498_623, 8604).unwrap();
    assert_eq!(upper.required(), [10_588_212_291, 21_750_296_393]);
    let bytes = upper.required()[1];
    assert_eq!(upper.read_limit(bytes, None).unwrap(), 21_923_769_585);
    assert_eq!(
        upper.read_limit(bytes, Some([1, 0, 2])).unwrap(),
        23_247_051_577
    );
    assert!(upper.read_limit(bytes, Some([1, 1, 0])).is_err());
    assert!(upper.read_limit(bytes + 1, None).is_err());
    let mut src = Cursor::new(vec![0u8; 48]);
    assert!(upper.open(&mut src, bytes, 21_923_769_584).is_err());
    assert_eq!(src.position(), 0);
}

#[test]
fn malformed_dimensions_orders_extrema_and_degrees() {
    let rows = [[0, 0, 0], [1, 1, 1]];
    let plan = plan(&rows);
    for dims in [[1, 1, 1], [2, 1, 2], [2, 2, 1]] {
        let [n, s, p] = dims;
        let small = PointPlan::new(n, s, p).unwrap();
        assert!(assemble(small, &rows, &rows).is_err());
        assert!(opened(small, &assemble(plan, &rows, &rows).unwrap()).is_err());
    }
    let wrong = [[1, 1, 1], [0, 0, 0]];
    assert!(assemble(plan, &wrong, &rows).is_err());
    assert!(assemble(plan, &rows, &wrong).is_err());
    assert!(assemble(plan, &rows, &[[0, 0, 0], [0, 1, 1]]).is_err());
    assert!(assemble(plan, &rows, &[[0, 0, 0], [2, 1, 1]]).is_err());
    assert!(assemble(plan, &rows, &[[0, 0, 0], [1, 1, 0]]).is_err());
    assert!(assemble(plan, &rows, &rows[..1]).is_err());
    assert!(assemble(plan, &rows, &[[0, 0, 0], [1, 1, 2]]).is_err());
    let mut out = Cursor::new(Vec::new());
    assert!(plan
        .write([Err(io::Error::other("bad feed"))], [], &mut out)
        .is_err());
    assert!(plan
        .write(
            rows.map(Ok),
            [Err(io::Error::other("bad posting"))],
            &mut out
        )
        .is_err());
}

#[test]
fn only_external_replay_can_exclude_a_different_matching() {
    let rows = [[0, 0, 0], [1, 0, 1]];
    let plan = plan(&rows);
    let pos = [[1, 0, 0], [0, 0, 1]];
    let raw = assemble(plan, &rows, &pos).unwrap();
    let db = opened(plan, &raw).unwrap();
    let mut observed = Vec::new();
    db.scan(ORDERS[0], |r| {
        observed.push(r);
        Ok(())
    })
    .unwrap();
    assert_ne!(observed, rows);
    assert_eq!(observed, [[0, 0, 1], [1, 0, 0]]);
}

#[test]
fn truncated_stream_corrupt_headers_and_mixed_records_are_rejected() {
    let rows = [[0, 0, 0], [1, 0, 1], [2, 0, 2]];
    let plan = plan(&rows);
    let raw = assemble(plan, &rows, &rows).unwrap();
    for n in 0..raw.len() {
        assert!(opened(plan, &raw[..n]).is_err());
    }
    let mut illegal = raw.clone();
    illegal.push(0);
    assert!(opened(plan, &illegal).is_err());
    for (slot, value) in [(0, 0), (6, 1), (7, 0), (7, 7), (7, 255), (8, 4)] {
        let mut bytes = raw.clone();
        bytes[slot] = value;
        assert!(opened(plan, &bytes).is_err());
    }
    let mut mixed = Vec::new();
    Staircase::build(&rows).write(&mut mixed).unwrap();
    assert!(opened(plan, &mixed).is_err());
}
