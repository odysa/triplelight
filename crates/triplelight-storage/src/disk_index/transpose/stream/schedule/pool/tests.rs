use super::*;
use std::{fs, os::unix::fs::FileExt};

fn replay(name: &str, order: &[usize], lengths: &[usize]) -> usize {
    let dir = std::env::temp_dir().join(format!("tl-pool-{name}-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let path = dir.join("pos");
    let file = File::create_new(&path).unwrap();
    file.write_all_at(&[0; HEADER as usize], 0).unwrap();
    let mut base = 0;
    let mut slots = lengths
        .iter()
        .map(|&len| {
            let mut slot = Slot {
                packed: len as u64,
                ..Slot::default()
            };
            slot.place(base);
            base += len as u64;
            slot
        })
        .collect::<Vec<_>>();
    assert_eq!(order.len(), lengths.len());
    for (arrival, &id) in order.iter().enumerate() {
        slots[id].arrival = arrival as u32;
    }
    let mut writer = Writer::new(&slots, &file, HEADER + base);
    for &id in order {
        writer
            .push(
                id as u32,
                &vec![(id % 251) as u8; lengths[id]],
                &[(id % 253) as u8; ENTRY],
            )
            .unwrap();
    }
    let writes = writer.finish(false).unwrap();
    let actual = fs::read(path).unwrap();
    let mut expected = vec![0; HEADER as usize];
    for (id, &len) in lengths.iter().enumerate() {
        expected.extend(std::iter::repeat_n((id % 251) as u8, len));
    }
    for id in 0..lengths.len() {
        expected.extend_from_slice(&[(id % 253) as u8; ENTRY]);
    }
    assert_eq!(expected.len(), actual.len());
    assert!(actual == expected, "wrong page permutation in {name}");
    fs::remove_dir_all(dir).unwrap();
    assert_eq!(writes % 2, 0);
    writes / 2
}

#[test]
fn a_long_fat_run_requires_multiple_independent_flushes() {
    let max = (1..)
        .take_while(|&n| (n * 6171_usize).div_ceil(PAGE) + (n * ENTRY).div_ceil(PAGE) <= PAGES)
        .count();
    let n = 10 * max + 1;
    let order = (0..n).collect::<Vec<_>>();
    assert_eq!(replay("long", &order, &vec![6171; n]), 11);
    assert_eq!(replay("single", &[0], &[6171]), 1);
    assert_eq!(replay("empty", &[], &[]), 0);
    let huge = Event {
        id: 0,
        arrival: 0,
        length: 6172,
        next: None,
    };
    assert!(Control::new().push(huge, |_| Ok(())).is_err());
}

#[test]
fn a_full_slot_table_breaks_the_latest_equal_size_tie() {
    let n = RUNS + 1;
    let order = (0..n)
        .map(|i| 2 * i)
        .chain((0..n).map(|i| 2 * i + 1))
        .collect::<Vec<_>>();
    assert_eq!(replay("slots", &order, &vec![22; 2 * n]), n + 1);
}

#[test]
fn a_large_pending_predecessor_can_be_its_own_victim() {
    let order = (0..39).chain([41, 39, 40, 42]).collect::<Vec<_>>();
    assert_eq!(replay("own", &order, &[6171; 43]), 3);
}

#[test]
fn disconnected_permutation_uses_page_and_slot_pressure() {
    let n = 4097;
    let lengths = (0..n).map(|i| 27 + (i * 1039) % 6145).collect::<Vec<_>>();
    let order = (0..n).map(|i| (i * 2971) % n).collect::<Vec<_>>();
    let count = replay("disconnected", &order, &lengths);
    assert!(count > 1 && count <= n);
}
