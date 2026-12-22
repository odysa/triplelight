//! Compile in each pinned reader tree. Only the old executable can
//! create a fixture, and it never overwrites an existing image.
#[path = "../contract.rs"]
pub mod contract;
#[path = "mod.rs"]
pub mod succinct;
use contract::{Index, Triple, Work, ORDERS};
use std::path::Path;
use succinct::Relation;
fn graph() -> Vec<Triple> {
    let mut rows = vec![];
    for i in 0..16_384u64 {
        let s = if i < 8192 { i } else { u64::MAX - 16383 + i };
        let p = if i % 8603 == 0 {
            u64::MAX
        } else {
            1 + i % 8603
        };
        rows.extend([
            [s, 0, 1 + i % 857],
            [s, 0, 1 + i % 857],
            [s, 0, 900 + i * 7919],
            [s, 0, if i % 7 == 0 { u64::MAX } else { 1 << 50 | i }],
            [s, p, i % 11],
        ]);
    }
    rows.sort_unstable();
    rows
}
fn main() {
    let args = std::env::args().collect::<Vec<_>>();
    let path = Path::new(&args[1]);
    let mut rows = graph();
    #[cfg(not(feature = "latest"))]
    {
        let index = Relation::build(&rows);
        index
            .write(&mut std::fs::File::create_new(path).unwrap())
            .unwrap();
    }
    rows.dedup();
    let bytes = std::fs::read(path).unwrap();
    let tag = u64::from_le_bytes(bytes[24..32].try_into().unwrap());
    println!(
        "size {} first alphabet {} raw {}",
        bytes.len(),
        tag,
        rows.len()
    );
    assert_eq!(&bytes[..8], b"TLSUCC03");
    if std::env::var("TL_SUCCINCT_CUTS").as_deref() == Ok("span") {
        assert_eq!(tag, 6);
    }
    let index = Relation::open(&bytes).unwrap();
    let mut duplicate = vec![];
    index.write(&mut duplicate).unwrap();
    assert_eq!(duplicate.as_slice(), bytes.as_slice());
    #[cfg(feature = "latest")]
    {
        let streamed = Relation::open_reader(&mut bytes.as_slice(), bytes.len(), 1 << 26).unwrap();
        duplicate.clear();
        streamed.write(&mut duplicate).unwrap();
        assert_eq!(duplicate.as_slice(), bytes.as_slice());
    }
    let requests = ORDERS.into_iter().map(|order| (order, vec![])).chain([
        ([1, 2, 0], vec![0]),
        ([1, 0, 2], vec![0]),
        ([2, 1, 0], vec![u64::MAX, 0]),
        ([1, 2, 0], vec![0, u64::MAX]),
    ]);
    for (order, key) in requests {
        let mut expected = rows
            .iter()
            .copied()
            .filter(|r| order.map(|i| r[i]).starts_with(&key))
            .collect::<Vec<_>>();
        expected.sort_unstable_by_key(|r| order.map(|i| r[i]));
        let mut w = Work::default();
        let mut seen = 0;
        index.visit(order, &key, 0, None, &mut w, &mut |t| {
            assert_eq!(t, expected[seen]);
            seen += 1;
            true
        });
        assert_eq!(seen, expected.len());
        println!(
            "{order:?} {key:?} {seen} {} {} {}",
            w.read_bytes, w.sorted, w.buffered
        );
    }
}
