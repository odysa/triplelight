mod completion;
use super::*;
use crate::radical::reach::ordered::paired::lifetime::{Order, Replay};

fn inspect(before: &Replay, after: &Replay) {
    assert_eq!(before.product().count(), after.product().count());
    assert_eq!(before.charges(), after.charges());
    assert_eq!(before.increment(), after.increment());
    assert!(before.entries().eq(after.entries()));
    let a = before.product().stats();
    let b = after.product().stats();
    assert_eq!(a.seeded, b.seeded);
    assert_eq!(a.reached, b.reached);
    assert_eq!(a.contacts, b.contacts);
    assert_eq!(a.expanded, b.expanded);
    assert_eq!(a.setup_bytes, b.setup_bytes);
    assert_eq!(a.expansion_bytes, b.expansion_bytes);
    assert_eq!(a.pending, b.pending);
    assert_eq!(a.residual, b.residual);
    assert_eq!(a.service, b.service);
    assert_eq!(a.allowance, b.allowance);
    assert_eq!(a.reused, b.reused);
    assert_eq!(a.improved, b.improved);
    assert_eq!(spell(before.product()), spell(after.product()));
}

fn check(
    policy: Policy,
    db: &Relation,
    left: &[Endpoint],
    right: &[Endpoint],
    trace: bool,
) -> Option<[usize; 3]> {
    let run = |order: Order, lim| {
        let mut work = Work::default();
        let answer = policy.replay(db, P, left, right, trace, order, lim, &mut work);
        (answer, work)
    };
    let (first, w) = run(Order::Rows, LIMIT);
    let rows = first.unwrap()?;
    let (second, v) = run(Order::Columns, LIMIT);
    let cols = second.unwrap().unwrap();
    assert_eq!(w, v);
    inspect(&rows, &cols);
    let (fixed, final_charge, total) = rows.charges();
    let [m, n] = rows.product().stats().classes;
    let mut gross = fixed as u128;
    let mut released = 0;
    for (index, (t, refund)) in rows.entries().enumerate() {
        for (s, last) in [(0, index % n == n - 1), (1, index / n == m - 1)] {
            if last {
                gross += t[s] as u128;
                assert!(refund[s] <= t[s]);
                released += refund[s] as u128;
            } else {
                assert_eq!(refund[s], 0);
            }
        }
    }
    assert_eq!(gross, total);
    assert_eq!(gross - released, final_charge as u128);
    assert!(trace || fixed == final_charge);
    let mut plan_work = Work::default();
    let solution = rows.optimize(LIMIT, &mut plan_work).unwrap();
    assert_eq!(plan_work.read_bytes, 0);
    let a = rows.product().stats().reserved;
    let b = cols.product().stats().reserved;
    assert!(solution.peak <= a.min(b));
    let (optimized, t) = run(Order::Strips(&solution.word), solution.peak);
    let best = optimized.unwrap().unwrap();
    assert_eq!(w, t);
    assert_eq!(best.product().stats().reserved, solution.peak);
    inspect(&rows, &best);
    let (adaptive, u) = run(Order::Online, LIMIT);
    let online = adaptive.unwrap().unwrap();
    inspect(&rows, &online);
    assert_eq!(u, w);
    let fixed = online.charges().0;
    assert!(online.increment() <= solution.peak - fixed);
    assert!(
        online.product().stats().reserved - fixed
            <= 2 * (solution.peak - fixed) + online.increment()
    );
    let (external, z) = run(Order::External, LIMIT);
    let external = external.unwrap().unwrap();
    inspect(&rows, &external);
    assert_eq!(z, w);
    assert!(external.product().stats().reserved - fixed <= 2 * (solution.peak - fixed));
    let mut x = Work::default();
    if trace {
        let direct = policy
            .plan(true)
            .product(db, P, left, right, LIMIT, &mut x)
            .unwrap();
        assert_eq!(spell(&direct), spell(best.product()));
        assert_eq!(direct.count(), best.product().count());
    } else {
        let (value, _) = policy
            .plan(true)
            .total(db, P, left, right, LIMIT, &mut x)
            .unwrap();
        assert_eq!(value, best.product().count());
    }
    assert_eq!(w.read_bytes, x.read_bytes);
    Some([a, b, solution.peak])
}

#[test]
fn prefix_charges_and_answers_match_over_all_three_vertex_graphs() {
    let ids = [0, 1, u64::MAX];
    let left = [(0, 1), (1, 2), (1, 3), (u64::MAX, 7)];
    let right = [(0, 3), (1, 1), (u64::MAX, 2), (u64::MAX, 5)];
    let mut checked = 0;
    for mask in 0..512 {
        let mut rows = Vec::new();
        for k in 0..9 {
            if mask & (1 << k) != 0 {
                rows.push([ids[k / 3], P, ids[k % 3]]);
            }
        }
        let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
        for policy in [
            Policy::Forward,
            Policy::Reverse,
            Policy::Paired,
            Policy::Credit,
            Policy::Sliced,
            Policy::Funded,
        ] {
            for trace in [false, true] {
                let result = check(policy, &db, &left, &right, trace);
                assert_eq!(result.is_none(), mask == 0);
                checked += usize::from(result.is_some());
            }
        }
    }
    assert_eq!(checked, 511 * 12);
}

fn missing_diagonal(n: u64) -> (Relation, Vec<Endpoint>, Vec<Endpoint>) {
    let rows = (0..n)
        .flat_map(|i| (0..n).filter(move |&j| i != j).map(move |j| [i, P, j + n]))
        .collect::<Vec<_>>();
    let left = (0..n).map(|i| (i, 1)).collect();
    let right = (0..n).map(|i| (n + i, 1)).collect();
    (
        Relation::routed(&rows, Shape::Runs, Routing::Reverse),
        left,
        right,
    )
}

#[test]
fn the_missing_diagonal_delays_the_first_position_table() {
    for n in [4, 8, 16, 32] {
        let (db, left, right) = missing_diagonal(n);
        for policy in [
            Policy::Paired,
            Policy::Credit,
            Policy::Sliced,
            Policy::Funded,
        ] {
            for trace in [false, true] {
                let [a, b, c] = check(policy, &db, &left, &right, trace).unwrap();
                let replay = policy
                    .replay(
                        &db,
                        P,
                        &left,
                        &right,
                        trace,
                        Order::Rows,
                        LIMIT,
                        &mut Work::default(),
                    )
                    .unwrap()
                    .unwrap();
                let plan = replay.optimize(LIMIT, &mut Work::default()).unwrap();
                assert_eq!(replay.product().count(), u128::from(n * (n - 1)));
                let (fixed, end, issued) = replay.charges();
                let work = replay.product().stats().expansion_bytes;
                let adaptive = policy
                    .replay(
                        &db,
                        P,
                        &left,
                        &right,
                        trace,
                        Order::Online,
                        LIMIT,
                        &mut Work::default(),
                    )
                    .unwrap()
                    .unwrap();
                let online = adaptive.product().stats().reserved;
                let delta = adaptive.increment();
                let external = policy
                    .replay(
                        &db,
                        P,
                        &left,
                        &right,
                        trace,
                        Order::External,
                        LIMIT,
                        &mut Work::default(),
                    )
                    .unwrap()
                    .unwrap()
                    .product()
                    .stats()
                    .reserved;
                println!("diagonal n={n} p={policy:?} trace={trace} heads={} fixed={fixed} end={end} issued={issued} peaks={a},{b},{c} online={online} external={external} delta={delta} workspace={} work={},{} word={}",db.heads(),plan.workspace,work[0],work[1],plan.word);
            }
        }
    }
}

#[test]
fn precharged_limits_and_unsupported_words() {
    let (db, l, r) = missing_diagonal(5);
    let run =
        |order, lim| Policy::Funded.replay(&db, P, &l, &r, true, order, lim, &mut Work::default());
    assert!(run(Order::Strips("Z"), LIMIT).unwrap().is_none());
    let result = run(Order::Rows, LIMIT).unwrap().unwrap();
    let plan = result.optimize(LIMIT, &mut Work::default()).unwrap();
    let word = Order::Strips(&plan.word);
    assert!(
        matches!(run(word,plan.peak-1),Err(Failure::Budget{bound,limit}) if bound==plan.peak as u128 && limit+1==plan.peak)
    );
    assert!(run(word, plan.peak).unwrap().is_some());
    assert!(matches!(
        result.optimize(plan.workspace - 1, &mut Work::default()),
        Err(Failure::Budget { .. })
    ));
}
