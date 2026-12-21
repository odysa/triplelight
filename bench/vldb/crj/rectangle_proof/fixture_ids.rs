//! Export native IDs for the small weighted test fixtures, in triple order.
use std::io::{self, Read};
use triplelight::{
    ntriples::read_ntriples,
    storage::{Dictionary, MemorySnapshot},
};

fn main() {
    let mut source = Vec::new();
    io::stdin().read_to_end(&mut source).unwrap();
    let snapshot = MemorySnapshot::from_ntriples(&source[..]).unwrap();
    for row in read_ntriples(&source[..]) {
        let row = row.unwrap();
        for value in [row.subject.into(), row.predicate.into(), row.object] {
            let key = snapshot.lookup(&value).unwrap().unwrap();
            println!("{}\t{value}", key.0);
        }
    }
}
