use super::*;
use crate::contract::{Index, Triple};
use crate::radical::{
    stair::{Navigation, Staircase},
    Orientation,
};

fn round_trip(mut rows: Vec<Triple>) {
    rows.sort_unstable();
    let mut image = vec![];
    Staircase::points(&rows, Navigation::Sweep)
        .write(&mut image)
        .unwrap();
    rows.dedup();
    let n = rows.len().max(1);
    let size = image.len() as u64;
    let plan = PointPlan::new(n, n, n).unwrap();
    let base = size + (16 << 20);
    let limit = plan.orientation_limit(size).unwrap();
    let (mut index, _) = plan.open(&mut image.as_slice(), size, limit).unwrap();
    use Orientation::*;
    for target in [Posting, Subject, Even, Subject, Posting] {
        let t = index.orient(target).unwrap();
        assert!(base + t.peak as u64 <= limit);
        for key in ORDERS {
            rows.sort_unstable_by_key(|triple| key.map(|i| triple[i]));
            let mut output = vec![];
            let mut append = |row| {
                output.push(row);
                Ok(())
            };
            let bytes = if matches!(key, [0, 2, 1] | [1, 0, 2] | [2, 0, 1]) {
                index.sweep(key, &mut append).unwrap().1.scratch
            } else {
                index.scan(key, &mut append).unwrap();
                0
            };
            assert_eq!(output, rows);
            assert!(base + (bytes + t.resident) as u64 <= limit);
        }
        let mut dst = vec![];
        if target == Posting || rows.is_empty() {
            index.restored(&mut dst).unwrap();
            assert_eq!(dst, image);
        } else {
            assert!(index.restored(&mut dst).is_err());
            assert!(dst.is_empty());
        }
    }
}

#[test]
fn every_orientation_and_order_on_all_two_by_two_by_three_relations() {
    for mask in 0..4096 {
        round_trip(
            (0..12)
                .filter(|i| mask & (1 << i) != 0)
                .map(|i| [i / 6, i / 3 % 2, i % 3])
                .collect(),
        );
    }
}

#[test]
fn long_cycles_crossing_maximum_ids_and_duplicated_slots() {
    let mut rows = (0..2003)
        .map(|i| {
            [
                u64::MAX - i % 31,
                if i % 3 == 0 { u64::MAX } else { i % 13 },
                i % 111,
            ]
        })
        .collect::<Vec<_>>();
    rows.extend_from_within(..77);
    round_trip(rows)
}
