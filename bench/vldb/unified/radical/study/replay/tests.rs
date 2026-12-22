use super::*;
use contract::Triple;
use std::fs::OpenOptions;
use std::io::{Seek, SeekFrom, Write};
use std::sync::atomic::{AtomicUsize, Ordering};

fn image(raw: &[u8]) -> File {
    static ID: AtomicUsize = AtomicUsize::new(0);
    let path = std::env::temp_dir().join(format!(
        "ordered-reopen-{}-{}",
        std::process::id(),
        ID.fetch_add(1, Ordering::Relaxed)
    ));
    let mut f = OpenOptions::new()
        .create_new(true)
        .read(true)
        .write(true)
        .open(&path)
        .unwrap();
    std::fs::remove_file(path).unwrap();
    f.write_all(raw).unwrap();
    f
}

fn bytes(rows: &[Triple], cap: usize) -> Vec<u8> {
    let mut spo = rows.to_vec();
    spo.sort_unstable();
    let mut pos = spo.clone();
    pos.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    let mut result = Vec::new();
    let (db, _) = Relation::migrate(spo.into_iter().map(Ok), pos.into_iter().map(Ok), cap).unwrap();
    db.write(&mut result).unwrap();
    result
}

fn feed(rows: &[Triple], order: [usize; 3], physical: bool) -> Vec<u8> {
    let mut data = rows.to_vec();
    data.sort_unstable_by_key(|row| order.map(|i| row[i]));
    data.into_iter()
        .flat_map(|row| {
            let output = if physical { order.map(|i| row[i]) } else { row };
            output.into_iter().flat_map(u64::to_le_bytes)
        })
        .collect()
}

#[test]
fn both_orderings_with_duplicates_and_every_small_relation() {
    for mask in 0..256 {
        let mut rows = Vec::new();
        for j in 0..8 {
            if mask & (1 << j) != 0 {
                let row = [
                    [0, u64::MAX][j / 4],
                    [4, 8][(j / 2) % 2],
                    [0, u64::MAX][j % 2],
                ];
                rows.extend([row, row]);
            }
        }
        let cap = if mask % 3 == 0 { 1 } else { 16 };
        let raw = bytes(&rows, cap);
        let mut file = image(&raw);
        let plan = Plan::inspect(&mut file, u64::MAX, 1 << 24, cap).unwrap();
        let (len, n, scan) = plan.admit(true).unwrap();
        assert_eq!(len, raw.len() as u64);
        assert_eq!(n, rows.len() / 2);
        let db = reopen(&mut file, len).unwrap();
        for (name, index) in [
            ("spo", 0),
            ("pos", 3),
            ("ops", 5),
            ("native-pos", 3),
            ("native-ops", 5),
        ] {
            let data = feed(&rows, ORDERS[index], name.starts_with("native-"));
            let check = OrderCheck::parse(name).unwrap();
            check
                .verify(&db, BufReader::with_capacity(7, &data[..]), n, scan)
                .unwrap();
            if !data.is_empty() {
                assert!(check.verify(&db, &data[..data.len() - 1], n, scan).is_err());
            }
        }
    }
}

#[test]
fn order_truncation_excess_and_missing_input_are_fatal() {
    let rows = [[0, 8, 2], [0, 8, 4], [1, 4, 6], [1, 8, 2], [u64::MAX, 4, 5]];
    let raw = bytes(&rows, 16);
    let mut file = image(&raw);
    let plan = Plan::inspect(&mut file, u64::MAX, 1 << 20, 16).unwrap();
    let (len, n, scan) = plan.admit(true).unwrap();
    let db = reopen(&mut file, len).unwrap();
    for (mode, index) in [("spo", 0), ("pos", 3), ("ops", 5)] {
        let expected = feed(&rows, ORDERS[index], false);
        let route = OrderCheck::parse(mode).unwrap();
        let mut bad = expected.clone();
        bad.extend_from_slice(&expected[..24]);
        assert!(route.verify(&db, &bad[..], n, scan).is_err());
        bad = expected.clone();
        bad.extend_from_slice(&[255; 24]);
        assert!(route.verify(&db, &bad[..], n, scan).is_err());
        bad = expected.clone();
        bad[..48].rotate_left(24);
        assert!(route.verify(&db, &bad[..], n, scan).is_err());
        assert!(route.verify(&db, &expected[24..], n, scan).is_err());
    }
}

#[test]
fn gate_rejects_invalid_envelopes_and_insufficient_vectors() {
    let raw = bytes(&[[0, 3, 5], [7, 8, 0], [9, 7, 0]], 16);
    let mut file = image(&raw);
    let plan = Plan::inspect(&mut file, 0, 1 << 20, 16).unwrap();
    assert!(plan.admit(false).is_err() && plan.admit(true).is_err());
    let plan = Plan::inspect(&mut file, u64::MAX, 0, 16).unwrap();
    assert!(plan.admit(false).is_ok() && plan.admit(true).is_err());
    assert!(Plan::inspect(&mut file, u64::MAX, 1 << 20, 0).is_err());
    for i in [0, 15, 16, 29, raw.len() - 1] {
        assert!(Plan::inspect(&mut image(&raw[..i]), u64::MAX, 1 << 20, 16).is_err());
    }
    file.seek(SeekFrom::End(0)).unwrap();
    file.write_all(&[0]).unwrap();
    assert!(Plan::inspect(&mut file, u64::MAX, 1 << 20, 16).is_err());
    for i in [0, 7, 15, 16, 32] {
        let mut bad = raw.clone();
        bad[i] = 255;
        assert!(Plan::inspect(&mut image(&bad), u64::MAX, 1 << 20, 16).is_err());
    }
}

#[test]
fn reopening_rejects_permuted_pos_and_ops_while_lengths_still_fit() {
    let raw = bytes(&[[0, 0, 0], [0, 0, 1], [0, 0, 2], [0, 0, 3]], 16);
    // O and the independent OP permutation are each [0,1,2,3].
    // Swap the two middle fields without changing framing or extrema.
    for corrupt in [4, 8] {
        let mut bad = raw.clone();
        let mut header = 16;
        for i in 0..=corrupt {
            let len = u64::from_le_bytes(bad[header..header + 8].try_into().unwrap()) as usize;
            let width = bad[header + 16] as usize;
            if i == corrupt {
                assert_eq!((len, width, bad[header + 17]), (4, 2, 0b11_10_01_00));
                bad[header + 17] = 0b11_01_10_00;
                break;
            }
            header += 17 + 8 * (len * width).div_ceil(64);
        }
        let mut file = image(&bad);
        let plan = Plan::inspect(&mut file, u64::MAX, 1 << 20, 16).unwrap();
        let (len, _, _) = plan.admit(true).unwrap();
        assert!(reopen(&mut file, len).is_err());
    }
}

#[test]
fn compact_predicate_modes_check_physical_and_logical_streams() {
    use radical::{stream::WirePlan, PredicateMode};
    let rows: Vec<_> = (0..1607)
        .map(|i| [i / 7, if i % 9 == 0 { 0 } else { u64::MAX }, i])
        .collect();
    let mut left = rows.clone();
    left.sort_unstable();
    let mut right = rows.clone();
    right.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    for mode in [
        PredicateMode::Guarded,
        PredicateMode::Sampled,
        PredicateMode::Cuts,
    ] {
        let mut file = image(&[]);
        let policy = WirePlan::new(rows.len(), 230, 2, 128)
            .unwrap()
            .with_predicates(mode);
        let bill = Relation::migrate_wire(
            left.iter().copied().map(Ok),
            right.iter().copied().map(Ok),
            &mut file,
            policy,
            policy.required(),
        )
        .unwrap();
        let blocked = Plan::inspect(&mut file, bill.bytes + 4095, 1 << 20, 128).unwrap();
        assert!(blocked.admit(false).is_err());
        let plan = Plan::inspect(&mut file, u64::MAX, 1 << 20, 128).unwrap();
        let (len, n, scan) = plan.admit(true).unwrap();
        assert_eq!(n, rows.len());
        let db = reopen(&mut file, len).unwrap();
        assert_eq!(db.predicate_mode(), bill.predicate_mode);
        for (name, index) in [
            ("spo", 0),
            ("pos", 3),
            ("ops", 5),
            ("native-pos", 3),
            ("native-ops", 5),
        ] {
            let data = feed(&rows, ORDERS[index], name.starts_with("native-"));
            let route = OrderCheck::parse(name).unwrap();
            route.verify(&db, &data[..], n, scan).unwrap();
            assert!(route.verify(&db, &data[24..], n, scan).is_err());
        }
    }
}
