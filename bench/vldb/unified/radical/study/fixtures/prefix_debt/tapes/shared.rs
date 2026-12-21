//! Merged clocks with literal arrivals, and contiguous joint twins.
use super::*;

struct Model {
    role: [Vec<usize>; 2],
    visible: [Mask; 2],
    keep: Mask,
    direct_by_class: bool,
}

fn literal(out: &[Mask], back: &[Mask], p: Mask, axes: [Mask; 2]) -> Model {
    let visible = [p | axes[1], p | axes[0]];
    let role = std::array::from_fn(|d| {
        let graph = if d == 0 { out } else { back };
        graph
            .iter()
            .map(|row| {
                graph
                    .iter()
                    .position(|candidate| (row ^ candidate) & visible[d] == 0)
                    .unwrap()
            })
            .collect()
    });
    Model {
        role,
        visible,
        keep: p,
        direct_by_class: false,
    }
}

fn twins(out: &[Mask], back: &[Mask], contiguous: bool) -> Model {
    let mut classes = Vec::new();
    let mut firsts = 0;
    for i in 0..out.len() {
        let same = |j: usize| out[i] == out[j] && back[i] == back[j];
        let leader = if contiguous {
            if i > 0 && same(i - 1) {
                classes[i - 1]
            } else {
                i
            }
        } else {
            (0..=i).find(|&j| same(j)).unwrap()
        };
        classes.push(leader);
        firsts |= bit(leader);
    }
    Model {
        role: [classes.clone(), classes],
        visible: [firsts; 2],
        keep: firsts,
        direct_by_class: true,
    }
}

/// The first retained row of a class is charged in full. Earlier
/// delivery through a sibling never suppresses literal evidence.
fn rows(graph: &[Mask], model: &Model, d: usize, root: usize) -> Tape {
    let role = &model.role[d];
    let mut result = Tape::default();
    result.arrivals.push(0);
    let mut hits = 0;
    let mut scheduled = bit(role[root]);
    let mut q = vec![root];
    let mut at = 0;
    while at < q.len() {
        let s = q[at];
        at += 1;
        for v in ids(graph[s] & model.visible[d]) {
            hits |= bit(v);
            result.events.push((s, Some(v)));
            result.arrivals.push(hits);
            let next = bit(role[v]);
            if model.keep & bit(v) != 0 && scheduled & next == 0 {
                scheduled |= next;
                q.push(v);
            }
        }
        result.events.push((s, None));
        result.arrivals.push(hits);
    }
    result
}

fn materialize(out: &[Mask], back: &[Mask], model: &Model) -> Tapes {
    let sides = std::array::from_fn(|d| {
        let graph = if d == 0 { out } else { back };
        let tapes = (0..out.len())
            .map(|i| rows(graph, model, d, i))
            .collect::<Vec<_>>();
        for (i, &j) in model.role[d].iter().enumerate() {
            assert_eq!(tapes[i].arrivals, tapes[j].arrivals);
            assert!(tapes[i]
                .events
                .iter()
                .map(|e| e.1)
                .eq(tapes[j].events.iter().map(|e| e.1)));
        }
        tapes
    });
    Tapes {
        sides,
        meet: model.keep,
    }
}

#[derive(Default, Debug)]
pub struct Shared {
    pub workloads: u64,
    pub mapped_prefixes: u64,
    pub alias_requests: u64,
    pub unequal_lifts: u64,
    pub schedules: u64,
    pub requests: u64,
    pub raw_cost: u64,
    pub kept_cost: u64,
    pub charged_lags: u64,
    pub strict_prefixes: u64,
    pub later_costs: u64,
}

fn endpoints(model: &Model, ij: Pair) -> Pair {
    if model.direct_by_class {
        owners(model, ij)
    } else {
        ij
    }
}

fn owners(model: &Model, ij: Pair) -> Pair {
    std::array::from_fn(|d| model.role[d][ij[d]])
}

fn verify(raw: &Tapes, small: &Tapes, model: &Model, map: &Lift, ij: Pair, stats: &mut Shared) {
    let pair = endpoints(model, ij);
    let s = &map.last[0][ij[0]];
    let t = &map.last[1][ij[1]];
    for (i, &x) in s.iter().enumerate() {
        for (j, &y) in t.iter().enumerate() {
            assert_eq!(verdict(raw, ij, [x, y]), verdict(small, pair, [i, j]));
            stats.mapped_prefixes += 1;
        }
    }
}

fn class_lag(raw: &State, clocks: &State, model: &Model, map: &Lift) -> usize {
    let mut total = 0;
    for d in 0..2 {
        let mut largest = [0usize; 128];
        for (i, &j) in model.role[d].iter().enumerate() {
            let depth = map.last[d][i][clocks[d][j]];
            largest[j] = largest[j].max(raw[d][i].saturating_sub(depth));
        }
        total += largest.iter().sum::<usize>();
    }
    total
}

fn trace(
    raw: &Tapes,
    reduced: &Tapes,
    model: &Model,
    map: &Lift,
    order: &[Pair],
    stats: &mut Shared,
) {
    let mut all = start(raw);
    let mut shared = start(reduced);
    let (mut a, mut b, mut prior) = (0, 0, 0);
    for &ij in order {
        let keys = owners(model, ij);
        let pair = endpoints(model, ij);
        let (d, p) = settle(raw, &mut all, ij);
        let (k, q) = advance(reduced, &mut shared, pair, keys);
        assert_eq!(p, q);
        let due = class_lag(&all, &shared, model, map);
        assert!(k + due <= d + prior);
        a += d;
        b += k;
        assert!(b + due <= a);
        prior = due;
        stats.alias_requests += u64::from(keys != ij);
        stats.requests += 1;
        stats.later_costs += u64::from(k > d);
        stats.charged_lags += u64::from(due > 0);
        stats.strict_prefixes += u64::from(a > b);
    }
    stats.schedules += 1;
    stats.raw_cost += a as u64;
    stats.kept_cost += b as u64;
}

fn inspect(
    out: &[Mask],
    back: &[Mask],
    raw: &Tapes,
    model: Model,
    order: &[Pair],
    stats: &mut Shared,
) {
    let small = materialize(out, back, &model);
    let map = lift(raw, &small);
    for d in 0..2 {
        for (i, &j) in model.role[d].iter().enumerate() {
            stats.unequal_lifts += u64::from(map.last[d][i] != map.last[d][j]);
        }
    }
    for &ij in order {
        verify(raw, &small, &model, &map, ij, stats);
    }
    let mut repeated = order.iter().rev().copied().collect::<Vec<_>>();
    repeated.extend_from_slice(order);
    trace(raw, &small, &model, &map, order, stats);
    trace(raw, &small, &model, &map, &repeated, stats);
    stats.workloads += 1;
}

pub fn check() -> [Shared; 2] {
    let mut stats = [Shared::default(), Shared::default()];
    for mask in 0..512 {
        let out = [mask & 7, (mask >> 3) & 7, (mask >> 6) & 7];
        let back = transpose(&out);
        let original = make(&out, &back, Mask::MAX, [0, 0]);
        let p = first(&out, &back, true);
        for l in 1..8 {
            for r in 1..8 {
                let order = ids(l)
                    .flat_map(|s| ids(r).map(move |t| [s, t]))
                    .collect::<Vec<_>>();
                inspect(
                    &out,
                    &back,
                    &original,
                    literal(&out, &back, p, [l, r]),
                    &order,
                    &mut stats[0],
                );
                inspect(
                    &out,
                    &back,
                    &original,
                    twins(&out, &back, true),
                    &order,
                    &mut stats[1],
                );
            }
        }
    }
    assert!(stats[0].unequal_lifts > 0);
    for mode in &stats {
        assert!(mode.strict_prefixes > 0 && mode.alias_requests > 0);
    }
    stats
}

pub fn interleaved() {
    // 0 and 2 are joint twins, separated by a retained 1.
    let out = [0, 7, 0];
    let back = transpose(&out);
    let original = make(&out, &back, Mask::MAX, [0, 0]);
    let model = twins(&out, &back, false);
    let reduced = materialize(&out, &back, &model);
    let map = lift(&original, &reduced);
    let raw = [map.last[0][1][1], map.last[1][2][0]];
    assert_eq!(raw, [1, 0]);
    assert_eq!(verdict(&original, [1, 2], raw), None);
    assert_eq!(
        verdict(&reduced, endpoints(&model, [1, 2]), [1, 0]),
        Some(true)
    );
}
