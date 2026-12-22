use super::*;
use crate::radical::placement::Workload;
use crate::{
    contract::{Index, Triple, Work},
    radical::{
        placement::directory::{Forecast, Format, Mass},
        stair::{Navigation, Staircase},
        Orientation,
    },
};

fn check(mut rows: Vec<Triple>) {
    rows.sort_unstable();
    let mut image = vec![];
    Staircase::points(&rows, Navigation::Sweep)
        .write(&mut image)
        .unwrap();
    rows.dedup();
    let n = rows.len();
    let plan = PointPlan::new(n.max(1), n.max(1), n.max(1)).unwrap();
    let size = image.len() as u64;
    let profile = (0..n as u32)
        .step_by(17)
        .map(|i| Mass {
            slot: i,
            forward: 64 * u32::from(i % 5 < 2),
            inverse: 32 * u32::from(i % 5 > 2),
        })
        .collect::<Vec<_>>();
    for format in [
        Format::Dense,
        Format::Forest(0),
        Format::Forest(1),
        Format::Forest(3),
    ] {
        let limit = plan
            .placement_limit(size, profile.len(), Workload::Forecast(format))
            .unwrap();
        let (mut db, _) = plan.open(&mut image.as_slice(), size, limit).unwrap();
        let receipt = db
            .install(Forecast {
                format,
                profile: &profile,
                rent: 1,
            })
            .unwrap();
        assert!(receipt.peak as u64 + size + (16 << 20) <= limit);
        for order in ORDERS {
            let mut got = vec![];
            let mut push = |r| {
                got.push(r);
                Ok(())
            };
            if matches!(order, [0, 2, 1] | [1, 0, 2] | [2, 0, 1]) {
                db.sweep(order, &mut push).unwrap();
            } else {
                db.scan(order, &mut push).unwrap();
            }
            rows.sort_unstable_by_key(|r| order.map(|i| r[i]));
            assert_eq!(got, rows);
        }
        if n != 0 {
            assert!(db.restored(&mut Vec::new()).is_err());
            assert!(db
                .install(Forecast {
                    format,
                    profile: &profile,
                    rent: 1
                })
                .is_err());
        }
        let mut w = Work::default();
        for i in 0..n {
            let x = db.mapping(i, false, &mut w).unwrap();
            assert_eq!(db.mapping(x, true, &mut w).unwrap(), i);
        }
        assert!(db.mapping(n, false, &mut w).is_err());
        db.orient(Orientation::Posting).unwrap();
        let mut out = vec![];
        db.restored(&mut out).unwrap();
        assert_eq!(out, image);
    }
}

#[test]
fn six_orders_after_compaction_with_all_tiny_graphs_and_long_boundaries() {
    for mask in 0..256 {
        check(
            (0..8)
                .filter(|i| mask & (1 << i) != 0)
                .map(|i| [i / 4, i / 2 % 2, i % 2])
                .collect(),
        );
    }
    let mut rows = (0..1051)
        .map(|i| [u64::MAX - i % 73, i % 11, i % 19])
        .collect::<Vec<_>>();
    rows.extend_from_within(..73);
    check(rows);
}
