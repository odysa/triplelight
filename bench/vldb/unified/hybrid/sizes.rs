//! Report every persistent component after a verified reopen. Input is a
//! little-endian, ordered SPO dump with 64-bit term IDs.
#[path = "../contract.rs"]
pub mod contract;
#[path = "../succinct/mod.rs"]
pub mod succinct;
use contract::{Index, Triple, Work};
use std::{env, fs, io, path::Path};
use succinct::{hybrid::Fibers, Relation};

fn measure<T: Index>(rows: &[Triple]) -> io::Result<()> {
    let graph = T::build(rows);
    let size = graph.size();
    let mut image = Vec::new();
    graph.write(&mut image)?;
    assert_eq!(
        image.len() as u64,
        size.payload + size.navigation + size.framing + size.replicas
    );
    drop(graph);
    let copy = T::open(&image)?;
    assert_eq!(size, copy.size());
    let mut w = Work::default();
    let mut count = 0;
    copy.visit([0, 1, 2], &[], 0, None, &mut w, &mut |row| {
        assert_eq!(row, rows[count]);
        count += 1;
        true
    });
    assert_eq!(count, rows.len());
    println!(
        "{} {count} {} {} {} {} {} {}",
        T::NAME,
        image.len(),
        size.payload,
        size.navigation,
        size.framing,
        w.buffered,
        w.sorted
    );
    Ok(())
}

fn main() -> io::Result<()> {
    let path = env::args_os().nth(1).expect("expected SPO");
    let bytes = fs::read(Path::new(&path))?;
    let (chunks, tail) = bytes.as_chunks::<24>();
    assert!(tail.is_empty());
    let mut triples: Vec<_> = chunks
        .iter()
        .map(|r| {
            std::array::from_fn(|i| u64::from_le_bytes(r[i * 8..i * 8 + 8].try_into().unwrap()))
        })
        .collect();
    drop(bytes);
    assert!(triples.is_sorted());
    triples.dedup();
    measure::<Relation>(&triples)?;
    measure::<Fibers<false>>(&triples)?;
    measure::<Fibers<true>>(&triples)
}
