//! Independent physical-row controls for two-arm products, ordered
//! posting intersections and weighted positive reachability.
use crate::contract::{Index, Triple, Work, ORDERS};
use crate::radical::{
    reach::{Failure, DEFAULT_BUDGET},
    Relation,
};
use std::collections::BTreeSet;

fn products(relation: &Relation, rows: &[Triple]) {
    let p = rows.first().unwrap()[1];
    let q = rows.last().unwrap()[1];
    let mut w = Work::default();
    let mixed = relation.witness_count(&[p, q], &mut w).unwrap();
    let oracle = rows
        .chunk_by(|a, b| a[0] == b[0])
        .map(|star| {
            let degree = |pred| star.iter().filter(|r| r[1] == pred).count() as u128;
            degree(p) * degree(q)
        })
        .sum::<u128>();
    assert_eq!(mixed, oracle);
    assert_eq!(w.decoded, 0);
    println!(
        "mixed={mixed} product_read={} product_sort={} product_buffer={}",
        w.read_bytes, w.sorted, w.buffered
    );
}

fn intersections(relation: &Relation, rows: &[Triple]) {
    let mut pos: Vec<_> = rows.iter().map(|&[s, p, o]| [p, o, s]).collect();
    pos.sort_unstable();
    let posting = |[_, p, o]: Triple| {
        let i = pos.partition_point(|r| [r[0], r[1]] < [p, o]);
        let j = pos.partition_point(|r| [r[0], r[1]] <= [p, o]);
        &pos[i..j]
    };
    let samples = rows.len().min(1024);
    let mut total = 0;
    let mut w = Work::default();
    for j in 0..samples {
        let i = j * rows.len() / samples;
        let a = rows[i];
        let b = rows
            .get(i + 1)
            .copied()
            .filter(|r| r[0] == a[0])
            .unwrap_or(a);
        let key = |r: Triple| (ORDERS[3], [r[1], r[2]]);
        let got = relation.intersect_count(key(a), key(b), &mut w);
        let right = posting(b);
        let expected = posting(a)
            .iter()
            .filter(|l| right.binary_search_by_key(&l[2], |r| r[2]).is_ok())
            .count();
        assert_eq!(got as usize, expected);
        total += got;
    }
    assert_eq!(w.decoded, 0);
    println!(
        "matches={total} samples={samples} match_read={}",
        w.read_bytes
    );
}

type Endpoint = (u64, u64);

fn walk(rows: &[Triple], p: u64, sources: &[Endpoint], targets: &[Endpoint]) -> u128 {
    let mut total = 0;
    for &(s, a) in sources {
        let mut reached = BTreeSet::new();
        let mut pending = vec![s];
        while let Some(u) = pending.pop() {
            let i = rows.partition_point(|r| [r[0], r[1]] < [u, p]);
            for &[v, q, o] in &rows[i..] {
                if [v, q] != [u, p] {
                    break;
                }
                if reached.insert(o) {
                    pending.push(o);
                }
            }
        }
        for &(o, b) in targets {
            if reached.contains(&o) {
                total += u128::from(a) * u128::from(b);
            }
        }
    }
    total
}

fn paths(relation: &Relation, rows: &[Triple]) {
    let p = rows[0][1];
    let edges = rows.iter().filter(|r| r[1] == p).collect::<Vec<_>>();
    let mut left = vec![];
    let mut right = vec![];
    for i in 0..16 {
        let &[s, _, o] = edges[i * edges.len() / 16];
        left.push((s, (i % 3 + 1) as u64));
        right.push((o, (i % 5 + 1) as u64));
    }
    left.push(left[0]);
    right.push(right[0]);
    let oracle = walk(rows, p, &left, &right);
    let mut w = Work::default();
    println!(
        "positive={oracle} predicate_edges={} limit={DEFAULT_BUDGET}",
        edges.len()
    );
    match relation.reach_bounded(p, &left, &right, DEFAULT_BUDGET, &mut w) {
        Ok(out) => {
            assert_eq!(out.count, oracle);
            let f = out.flow;
            println!(
                "reached=1 tokens={} active_heads={} slabs={} classes={} bridges={} vertices={} arcs={} mask_arcs={} bound={}",
                out.tokens, out.heads, out.slabs, out.classes, out.bridges,
                f.vertices, f.arcs, f.mask_arcs, f.scratch_bound
            );
        }
        Err(Failure::Budget { bound, limit }) => {
            assert!(bound > limit as u128);
            println!("reached=0 bound={bound}");
        }
        Err(Failure::Overflow) => panic!("unexpected overflow"),
    }
    assert_eq!(w.decoded, 0);
    println!(
        "path_read={} path_sort={} path_buffer={}",
        w.read_bytes, w.sorted, w.buffered
    );
}

pub fn measure(relation: &Relation, rows: &[Triple]) {
    println!("period={}", relation.stride().unwrap_or(1));
    products(relation, rows);
    intersections(relation, rows);
    paths(relation, rows);
}
