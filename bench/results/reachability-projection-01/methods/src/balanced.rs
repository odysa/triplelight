// Deterministic 20-slot positive-length reachability assignments.
// Input is the sorted original directed graph, even for a transposed panel.
type Edge = (u64, u64);

fn quantiles(raw: &[Edge]) -> [Edge; 4] {
    std::array::from_fn(|i| raw[(raw.len() - 1) * i / 3])
}

fn reverse(raw: &[Edge]) -> Vec<Edge> {
    let mut result: Vec<_> = raw.iter().map(|&(x, y)| (y, x)).collect();
    result.sort_unstable();
    result
}

fn non_loop(row: &[Edge], v: u64, high: bool) -> Option<u64> {
    let i = row.partition_point(|e| e.0 < v);
    let j = row.partition_point(|e| e.0 <= v);
    let mut candidates = row[i..j].iter().map(|e| e.1).filter(|&x| x != v);
    if high {
        candidates.next_back()
    } else {
        candidates.next()
    }
}

// Merge the two ordered role dictionaries. No closure or measured outcome
// enters the eligibility test. A two-cycle qualifies.
fn continuation(raw: &[Edge], back: &[Edge]) -> Option<[Edge; 4]> {
    let mut lo = None;
    let mut hi = None;
    let (mut i, mut j) = (0, 0);
    while i < raw.len() && j < back.len() {
        let v = raw[i].0.min(back[j].0);
        if raw[i].0 == back[j].0 {
            let mut proper_out = false;
            let mut proper_in = false;
            while i < raw.len() && raw[i].0 == v {
                proper_out |= raw[i].1 != v;
                i += 1;
            }
            while j < back.len() && back[j].0 == v {
                proper_in |= back[j].1 != v;
                j += 1;
            }
            if proper_out && proper_in {
                lo.get_or_insert(v);
                hi = Some(v);
            }
        } else if raw[i].0 == v {
            i += 1;
        } else {
            j += 1;
        }
    }
    let (a, b) = (lo?, hi?);
    Some([
        (non_loop(back, a, false)?, a),
        (a, non_loop(raw, a, false)?),
        (non_loop(back, b, true)?, b),
        (b, non_loop(raw, b, true)?),
    ])
}

fn expand(a: [Edge; 4], columns: bool, flip: bool) -> Vec<Edge> {
    let orient = |(x, y)| if flip { (y, x) } else { (x, y) };
    let mut out = Vec::with_capacity(20);
    for i in 0..4 {
        for j in 0..4 {
            let (r, c) = if columns { (j, i) } else { (i, j) };
            out.push(orient((a[r].0, a[c].1)));
        }
    }
    out.extend(a.map(orient));
    out
}

/// Drop-in legacy signature, retained as the subject control.
pub fn demand(raw: &[Edge]) -> Vec<Edge> {
    panel(raw, "S", false).unwrap()
}

/// Each call creates one independent solve request. In a flipped view, also
/// transpose Graph::visit and Graph::degree by XORing rev with flip.
pub fn panel(raw: &[Edge], policy: &str, flip: bool) -> Option<Vec<Edge>> {
    assert!(!raw.is_empty() && raw.windows(2).all(|w| w[0] < w[1]));
    let a = match policy {
        "S" => quantiles(raw),
        "O" => quantiles(&reverse(raw)).map(|(y, x)| (x, y)),
        "CS" | "CO" => {
            let mut a = continuation(raw, &reverse(raw))?;
            if policy == "CO" {
                a.swap(0, 1);
                a.swap(2, 3);
            }
            a
        }
        _ => panic!("unknown assignment {policy}"),
    };
    Some(expand(a, matches!(policy, "O" | "CO"), flip))
}
