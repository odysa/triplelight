use super::*;
use row::{Pause, Row, Separate, Shared};

type Steps = Vec<(u64, Key, Key, Key)>;

fn trace<const J: bool, P: Pause>(
    db: &Fibers<J>,
    mode: Projection,
    order: Order,
    positions: bool,
    limit: usize,
) -> (Steps, Stats) {
    let mut nav = Navigator::prepare(db, mode, 0, 0, &mut Preparation::default()).unwrap();
    if positions {
        nav = nav.positions();
    }
    let mut s = Stats::default();
    let mut b = Budget::bare(limit);
    b.add(1, &mut s).unwrap();
    let mut row = Row::<P>::open(&nav, order, Some(0), 7, &mut s);
    let mut visits = Vec::new();
    while let Some(hit) = row.step(&nav, order, &mut b, &mut s).unwrap() {
        assert_eq!(b.used, row.records());
        visits.push((hit.id, hit.reached, hit.continuation, row.cut()));
    }
    assert_eq!(b.used, 1);
    (visits, s)
}

fn compare<const J: bool, P: Pause>(db: &Fibers<J>, order: Order, positions: bool) {
    let (want, a) = trace::<J, P>(db, Projection::Stream, order, positions, usize::MAX);
    let (got, b) = trace::<J, P>(db, Projection::Gaps, order, positions, a.peak_records);
    assert_eq!(got, want);
    assert!(!got.is_empty());
    assert_eq!(a.seeks, b.seeks);
    assert_eq!(a.positions, b.positions);
    assert!(b.peak_records <= a.peak_records);
    assert!(b.alias_reads < a.alias_reads);
    if J {
        assert_eq!(b.direct_heads, got.len() as u64);
        assert_eq!(b.peak_records, 1);
        assert_eq!(b.alias_reads, 0);
    } else {
        // 127 is not a head on either axis. Its expansion is required.
        assert!(got.iter().any(|&(v, _, key, _)| v == 127 && key == Some(3)));
        assert_eq!(a.alias_reads, b.alias_reads + b.skipped_aliases);
        assert_eq!(a.suppressed, b.suppressed + b.skipped_aliases);
        assert!(b.skipped_aliases >= 40);
    }
}

fn exercise<const J: bool>(input: &[Triple], order: Order) {
    let db = Fibers::<J>::build(input);
    let mut image = Vec::new();
    db.write(&mut image).unwrap();
    let db = Fibers::<J>::open(&image).unwrap();
    for positions in [true, false] {
        compare::<J, Separate>(&db, order, positions);
        compare::<J, Shared>(&db, order, positions);
    }
}

#[test]
fn skip_one_owner_at_a_time_across_interleaved_tails_and_live_aliases() {
    let mut edges = Vec::new();
    for x in (100..=227).chain([u64::MAX]) {
        edges.push([0, 7, x]);
        if x % 2 == 0 {
            edges.push([2, 7, x]);
        }
    }
    // 3, 127, 166 have identical outgoing rows but different incoming
    // ones. 127 must be delivered first. Other live leaders delimit gaps.
    edges.extend([
        [3, 7, 10],
        [127, 7, 10],
        [166, 7, 10],
        [175, 8, 1],
        [184, 7, 11],
        [u64::MAX, 7, 12],
    ]);
    for order in [FORWARD, REVERSE] {
        edges.sort_unstable();
        exercise::<false>(&edges, order);
        exercise::<true>(&edges, order);
        for row in &mut edges {
            row.swap(0, 2);
        }
    }
}
