use super::*;
use crate::contract::{Index, Triple};
use crate::radical::stair::{Navigation, Staircase};
use std::io::{Cursor, Read};

struct Split(Cursor<Vec<u8>>, usize);
impl Read for Split {
    fn read(&mut self, dst: &mut [u8]) -> io::Result<usize> {
        let n = dst.len().min(self.1);
        self.0.read(&mut dst[..n])
    }
}

fn bytes(rows: &[Triple], order: Order) -> Vec<u8> {
    rows.iter()
        .flat_map(|r| order.map(|i| r[i]))
        .flat_map(u64::to_le_bytes)
        .collect()
}

#[test]
fn partial_pipe_records_and_wrong_references() {
    let mut rows = vec![
        [0, 3, 1],
        [0, 7, 0],
        [1, 3, 0],
        [1, 7, 0],
        [u64::MAX, 0, u64::MAX],
    ];
    let mut wire = Vec::new();
    Staircase::points(&rows, Navigation::Sweep)
        .write(&mut wire)
        .unwrap();
    let plan = PointPlan::new(5, 3, 3).unwrap();
    let (db, _) = plan
        .open(&mut wire.as_slice(), wire.len() as u64, u64::MAX)
        .unwrap();
    for (name, order) in NAMES.into_iter().zip(ORDERS) {
        assert_eq!(scan_order(name).unwrap(), Some(order));
        assert_eq!(scan_order(&format!("native-{name}")).unwrap(), Some(order));
        rows.sort_unstable_by_key(|t| order.map(|i| t[i]));
        for fields in [ORDERS[0], order] {
            let data = bytes(&rows, fields);
            let check = |data: Vec<_>, block| {
                Source::new(Box::new(Split(Cursor::new(data), block)), fields).compare(&db, order)
            };
            for block in [1, 7, 23, 24, 25, 31, 97, 4096] {
                assert_eq!(check(data.clone(), block).unwrap().decoded, 5);
                assert!(check(data[..data.len() - 1].to_vec(), block).is_err());
                assert!(check(data[24..].to_vec(), block).is_err());
            }
            let mut extra = data.clone();
            extra.extend_from_slice(&data[..24]);
            assert!(check(extra, 24).is_err());
            let mut wrong = data.clone();
            wrong[..48].rotate_left(24);
            assert!(check(wrong, 16).is_err());
        }
    }
    assert!(scan_order("native-pops").is_err());
}
