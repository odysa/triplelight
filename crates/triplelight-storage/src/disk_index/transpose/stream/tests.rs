use super::*;
use crate::disk_index::{
    DiskIndex,
    transpose::{Partial, tests::prepare},
    write_index,
};
use std::{
    fs::{self, File},
    hint::black_box,
    path::PathBuf,
};

fn directory(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("tl-pos-stream-{name}-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    dir
}

#[test]
fn published_snapshot_capacity_uses_constant_scratch() {
    let blocks = 1_253_567_798_u64.div_ceil(256) as usize;
    assert_eq!(blocks, 4_896_750);
    assert_eq!(fixed(blocks, 8_604), 219_971_296);
    assert!(fixed(blocks, 8_604) <= 256 << 20);
}

#[test]
#[ignore = "touches the published 1.25 billion row geometry in memory, no source data or disk"]
fn capacity_probe() {
    use crate::disk_index::transpose::{Bucket, Buckets, Router, TermId};
    const ROWS: u64 = 1_253_567_798;
    const P: usize = 8_604;
    let blocks = ROWS.div_ceil(256) as usize;
    let mut plan = Plan::allocate(blocks).unwrap();
    for (i, slot) in plan.slots.iter_mut().enumerate() {
        slot.place(i as u64 + 1);
    }
    let buckets: Buckets = (0..P as u64)
        .map(|i| {
            (
                TermId(i + 1),
                Bucket {
                    positions: i..i + 1,
                    previous_object: TermId(0),
                },
            )
        })
        .collect();
    let mut router = Router::new(buckets.clone(), ROWS);
    for i in 0..2 * P {
        let mut partial = Partial::empty();
        partial.rows.fill([TermId(1 + i as u64); 3]);
        router.partial.insert(i as u32, partial);
    }
    let scratch = vec![1_u8; FIXED];
    black_box((&plan, &router, &buckets, &scratch));
    eprintln!(
        "pos_probe rows={ROWS} blocks={blocks} predicates={P} partial={} fixed={} slots={} scratch={FIXED}",
        router.partial.len(),
        fixed(blocks, P),
        std::mem::size_of_val(&plan.slots[..])
    );
}

#[test]
fn exact_bytes_across_mixed_boundaries_and_directory_slabs() {
    let dir = directory("bytes");
    let path = dir.join("pos");
    for len in [0, 1, 255, 256, 257, 1023, 281_273] {
        let keys: Vec<_> = (0..len)
            .map(|i| {
                if i < 35_123 {
                    [3, 7, 2 + i]
                } else if i < 180_000 {
                    [if i % 2 == 0 { 3 } else { 2 }, 11 + i / 50_003, 3 + i * 11]
                } else {
                    [5 + i % 113, 3 + i / 717, 1 + i]
                }
            })
            .collect();
        let expected = prepare(&dir, &keys);
        for (share, weight) in [(false, None), (true, None), (true, Some(100))] {
            let price = Price::new(weight, 256);
            let reference = super::super::output::tests::build(&dir, share, true, 0, weight);
            let bytes = reference.map(|_| {
                let buf = fs::read(&path).unwrap();
                fs::remove_file(&path).unwrap();
                buf
            });
            let result = build(&dir, share, 8 << 20, price, true).unwrap();
            assert_eq!(reference, result);
            if let Some(bytes) = bytes {
                assert_eq!(fs::read(&path).unwrap(), bytes);
                let index = DiskIndex::<3>::open(&path).unwrap();
                index.validate().unwrap();
                assert_eq!(Some(index.identity()), result);
                fs::remove_file(&path).unwrap();
            } else {
                assert!(!path.exists());
            }
        }
        write_index(File::create(&path).unwrap(), expected.iter().copied()).unwrap();
        let before = fs::read(&path).unwrap();
        audit_pos(&dir, 8 << 20).unwrap();
        assert_eq!(fs::read(&path).unwrap(), before);
        fs::remove_file(&path).unwrap();
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn resource_veto_and_corruption_are_distinct_and_do_not_publish() {
    let dir = directory("damage");
    let path = dir.join("pos");
    let keys: Vec<_> = (1..=4_800).map(|i| [1 + i % 2, i / 797 + 1, i]).collect();
    let rows = prepare(&dir, &keys);
    let price = Price::new(None, 0);
    let required = fixed(rows.len().div_ceil(256), 2);
    for budget in [0, FIXED, required - 1] {
        assert_eq!(build(&dir, true, budget, price, true).unwrap(), None);
        assert!(!path.exists());
    }
    let input = Inputs::open(&dir, required, true).unwrap().unwrap();
    let plan = Plan::collect(
        &input,
        true,
        [("unpriced", price)],
        true,
        schedule::Mode::Off,
    )
    .unwrap()
    .unwrap();
    let osp = fs::read(dir.join("osp")).unwrap();
    let mut changed = osp.clone();
    changed[HEADER as usize + 1] ^= 1;
    fs::write(dir.join("osp"), &changed).unwrap();
    assert!(plan.write(&dir, input, true).is_err());
    assert!(DiskIndex::<3>::open(&path).is_err());
    fs::remove_file(&path).unwrap();
    fs::write(dir.join("osp"), &osp).unwrap();
    for name in ["pso", "osp"] {
        let original = fs::read(dir.join(name)).unwrap();
        for at in [HEADER as usize + 1, original.len() - 33, original.len() - 1] {
            let mut data = original.clone();
            data[at] ^= 1;
            fs::write(dir.join(name), data).unwrap();
            assert!(build(&dir, true, required, price, true).is_err());
            assert!(!path.exists());
        }
        fs::write(dir.join(name), original).unwrap();
    }
    write_index(File::create(&path).unwrap(), rows.iter().copied()).unwrap();
    let original = fs::read(&path).unwrap();
    for at in [HEADER as usize + 1, original.len() - 33, original.len() - 1] {
        let mut data = original.clone();
        data[at] ^= 1;
        fs::write(&path, &data).unwrap();
        assert!(audit_pos(&dir, required).is_err());
        assert_eq!(fs::read(&path).unwrap(), data);
    }
    fs::remove_dir_all(dir).unwrap();
}
