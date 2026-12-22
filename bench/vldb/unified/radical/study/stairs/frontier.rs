//! Compare every admissible ordered chain partition and both
//! activation methods with the two registered builders.
use crate::{
    contract::{Index, Triple, Work},
    operations::{forward, reverse},
    radical::stair::{Method, Navigation, Staircase},
};
use std::collections::BTreeMap;

fn price(db: &Staircase, rows: &[Triple], space: bool) -> (u64, u64, u64) {
    let mut w = Work::default();
    for x in 0..3 {
        let row = forward(x, 7);
        let col = reverse(x, 7);
        for (token, axis) in [(row, 0), (col, 2)] {
            let n = rows.iter().filter(|r| r[axis] == x).count();
            assert_eq!(db.count(token.0, &token.1, &mut w), n as u64);
            for y in x + 1..3 {
                let q = if axis == 0 {
                    forward(y, 7)
                } else {
                    reverse(y, 7)
                };
                let m = rows
                    .iter()
                    .filter(|r| {
                        if r[axis] != x {
                            return false;
                        }
                        let mut b = **r;
                        b[axis] = y;
                        rows.contains(&b)
                    })
                    .count();
                assert_eq!(db.intersect_count(token, q, &mut w), m as u64);
            }
        }
    }
    assert_eq!(w.decoded, 0);
    let s = db.size();
    (
        s.payload + s.navigation + s.framing + s.replicas,
        w.read_bytes,
        if space { w.buffered } else { 0 },
    )
}

fn example(mask: u32, space: bool) {
    let rows: Vec<_> = (0..9)
        .filter(|i| mask & (1 << i) != 0)
        .map(|i| [i / 3, 7, i % 3])
        .collect();
    if (0..3).any(|x| [0, 2].into_iter().any(|a| !rows.iter().any(|r| r[a] == x))) {
        return;
    }
    let mut by_size = BTreeMap::new();
    let mut min_k = usize::MAX;
    let mut counts = [0; 2];
    let variants = Staircase::variants(&rows, &mut |db| {
        let mut wire = Vec::new();
        db.write(&mut wire).unwrap();
        let view = Staircase::open(&wire).unwrap();
        let (bytes, read, buffered) = price(&view, &rows, space);
        assert_eq!(bytes, wire.len() as u64);
        let k = view.chains();
        min_k = min_k.min(k);
        let nav = usize::from(view.navigation() == Navigation::Sweep);
        counts[nav] += 1;
        let choice = (read, k, nav);
        let entry = by_size.entry((bytes, buffered)).or_insert(choice);
        *entry = choice.min(*entry);
    });
    assert_eq!(counts[0], counts[1]);
    assert_eq!(variants, counts.iter().sum());
    let mut builders = Vec::new();
    for method in [Method::Pair, Method::Exact] {
        for nav in [Navigation::Scan, Navigation::Sweep] {
            let db = Staircase::assemble(&rows, method, nav).0;
            if method == Method::Exact {
                assert_eq!(min_k, db.chains());
            }
            builders.push(price(&db, &rows, space));
        }
    }
    for (&(bytes, buffered), &(read, k, nav)) in &by_size {
        if by_size.iter().any(|(&(b, x), &(r, _, _))| {
            (b, x) != (bytes, buffered) && b <= bytes && x <= buffered && r <= read
        }) {
            continue;
        }
        let hits = builders
            .iter()
            .enumerate()
            .map(|(i, &v)| u32::from(v == (bytes, read, buffered)) << i)
            .sum::<u32>();
        let suffix = if space {
            format!("\t{buffered}")
        } else {
            String::new()
        };
        println!(
            "{mask}\t{}\t{variants}\t{min_k}\t{bytes}\t{read}\t{k}\t{nav}\t{hits}{suffix}",
            rows.len()
        );
    }
}

pub fn run(space: bool) {
    let suffix = if space { "\tbuffered" } else { "" };
    println!("mask\tcells\tvariants\tminimum\tbytes\treads\tchains\tsweep\tbuilders{suffix}");
    for mask in 1..1 << 9 {
        example(mask, space);
    }
}
