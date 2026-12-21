//! One graph, layout and start. The direct method pays for its entire
//! query graph. Indexed search stops when all distinct targets are found.
#[path = "../../contract.rs"]
pub mod contract;
mod fixtures;
#[path = "../mod.rs"]
pub mod radical;
#[path = "../selection.rs"]
mod selection;

use contract::{Index, Triple, Work};
use radical::Relation;
use std::collections::{BTreeMap, BTreeSet, HashSet, VecDeque};
use std::io::{self, Read};
use std::time::Instant;

type Endpoint = (u64, u64);
type Weights = BTreeMap<u64, u128>;

fn source(shape: &str, path: Option<&str>) -> io::Result<Vec<Triple>> {
    let mut rows = Vec::new();
    if let Some(path) = path {
        let f = std::fs::File::open(path)?;
        let bytes = f.metadata()?.len();
        assert_eq!(bytes % 24, 0);
        let mut f = io::BufReader::new(f);
        for _ in 0..bytes / 24 {
            let mut row = [0; 3];
            for id in &mut row {
                let mut v = [0; 8];
                f.read_exact(&mut v)?;
                *id = u64::from_le_bytes(v);
            }
            rows.push(row);
        }
        assert!(rows.is_sorted());
    } else if let Some(case) = fixtures::Pattern::parse(shape) {
        return Ok(case.rows(if shape == "flip" { 262144 } else { 65536 }));
    } else {
        let (n, d) = match shape {
            "complete" => (1024, 1024),
            "square" => (1000, 1000),
            "layers" => (8192, 64),
            "shift" => (4096, 64),
            "islands" => (4096, 64),
            "chain" => (65536, 1),
            "sparse" => (16384, 4),
            _ => return Err(io::Error::other("unknown graph")),
        };
        for s in 0..n {
            let begin = rows.len();
            for j in 0..d {
                let o = match shape {
                    "complete" | "square" => j,
                    "layers" => (s / d + 1) * d + j,
                    "shift" => (s + j + 1) % n,
                    "islands" => s / d * d + j,
                    "chain" => s + 1,
                    "sparse" if j == 0 => (s + 1) % n,
                    _ => (s * 9341 + 1999 * j + 271) % n,
                };
                rows.push([s, 11, o]);
            }
            rows[begin..].sort_unstable();
        }
    }
    rows.dedup();
    Ok(rows)
}

fn oracle(rows: &[Triple], p: u64) -> BTreeMap<u64, Vec<u64>> {
    let mut edges = BTreeMap::<u64, Vec<u64>>::new();
    for &[s, q, o] in rows {
        if p == q {
            edges.entry(s).or_default().push(o);
        }
    }
    edges
}

/// Deliberately independent traversal, new search even on duplicated
/// seeds. The root enters the positive set only via a real return edge.
fn expected(edges: &BTreeMap<u64, Vec<u64>>, left: &[Endpoint], right: &[Endpoint]) -> u128 {
    let mut result = 0;
    for &(s, a) in left {
        if a == 0 {
            continue;
        }
        let mut pending = vec![s];
        let mut reached = BTreeSet::new();
        while let Some(node) = pending.pop() {
            if let Some(adj) = edges.get(&node) {
                for &o in adj {
                    if reached.insert(o) {
                        pending.push(o);
                    }
                }
            }
        }
        for &(o, b) in right {
            if reached.contains(&o) {
                result += u128::from(a) * u128::from(b);
            }
        }
    }
    result
}

fn weights(endpoints: &[Endpoint]) -> Weights {
    let mut out = Weights::new();
    for &(id, value) in endpoints {
        if value != 0 {
            *out.entry(id).or_default() += u128::from(value);
        }
    }
    out
}

fn bfs(db: &Relation, p: u64, left: &[Endpoint], right: &[Endpoint], w: &mut Work) -> (u128, bool) {
    let mut from = weights(left);
    let mut to = weights(right);
    w.buffered += (from.len() + to.len()) as u64;
    let reverse = from.len() > to.len();
    if reverse {
        std::mem::swap(&mut from, &mut to);
    }
    let order = if reverse { [2, 1, 0] } else { [0, 1, 2] };
    let mut count = 0;
    for (s, amount) in from {
        let mut pending = VecDeque::from([s]);
        let mut seen = HashSet::new();
        let mut missing = to.len();
        let mut buffered = 1;
        while missing > 0 {
            let Some(next) = pending.pop_front() else {
                break;
            };
            db.visit(order, &[next, p], 0, None, w, &mut |row| {
                let reached = row[order[2]];
                if seen.insert(reached) {
                    buffered += 1;
                    if let Some(&v) = to.get(&reached) {
                        count += amount * v;
                        missing -= 1;
                    }
                    if reached != s && missing > 0 {
                        pending.push_back(reached);
                        buffered += 1;
                    }
                }
                missing > 0
            });
        }
        w.buffered += buffered;
    }
    (count, reverse)
}

fn sample(id: &[u64]) -> Vec<Endpoint> {
    let mut terms = (0..32)
        .map(|k| (id[k * id.len() / 32], 1 + (k % 5) as u64))
        .collect::<Vec<_>>();
    terms.extend([(id[0], 2), (u64::MAX, 0)]);
    terms
}

fn measure(
    db: &Relation,
    p: u64,
    call: &str,
    left: &[Endpoint],
    right: &[Endpoint],
    first: bool,
    oracle: &BTreeMap<u64, Vec<u64>>,
) {
    let answer = expected(oracle, left, right);
    for direct in [first, !first] {
        let mut w = Work::default();
        let began = Instant::now();
        let (elapsed, count, extra) = if direct {
            let proof = db
                .reach_bounded(p, left, right, radical::reach::DEFAULT_BUDGET, &mut w)
                .unwrap();
            let elapsed = began.elapsed().as_nanos();
            assert_eq!(w.decoded, 0);
            let f = proof.flow;
            (elapsed,proof.count,format!("tokens={} heads={} slabs={} classes={} bridges={} vertices={} arcs={} components={} live={} seeds={} targets={} batches={} reverse={} mask_arcs={} bound={}",
                proof.tokens,proof.heads,proof.slabs,proof.classes,proof.bridges,
                f.vertices,f.arcs,f.components,f.live_components,f.source_components,f.target_components,f.batches,f.reverse,f.mask_arcs,f.scratch_bound))
        } else {
            let (value, reverse) = bfs(db, p, left, right, &mut w);
            (
                began.elapsed().as_nanos(),
                value,
                format!("reverse={reverse}"),
            )
        };
        assert_eq!(count, answer, "{call} direct={direct}");
        println!("query={call} method={} answer={answer} read={} decoded={} buffered={} sorted={} ns={elapsed} {extra}",if direct{"quotient"}else{"search"},w.read_bytes,w.decoded,w.buffered,w.sorted);
    }
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if !(3..=4).contains(&args.len()) {
        return Err(io::Error::other("LAYOUT GRAPH 0|1 [SPO.bin]"));
    }
    let build = selection::parse(&args[0]).ok_or_else(|| io::Error::other("unknown layout"))?;
    let first = args[2] == "1";
    let rows = source(&args[1], args.get(3).map(|s| s.as_str()))?;
    let mut freq = BTreeMap::new();
    for &[_, p, _] in &rows {
        *freq.entry(p).or_insert(0usize) += 1;
    }
    let (&p, &n) = freq
        .iter()
        .min_by_key(|&(&p, &n)| (std::cmp::Reverse(n), p))
        .unwrap();
    let data = oracle(&rows, p);
    let left = data.keys().copied().collect::<Vec<_>>();
    let mut right = data.values().flatten().copied().collect::<Vec<_>>();
    right.sort_unstable();
    right.dedup();
    let middle = left[left.len() / 2];
    let single = data[&middle][0];
    let model = build(&rows);
    let mut bytes = Vec::new();
    model.write(&mut bytes)?;
    drop(model);
    let db = Relation::open(&bytes)?;
    println!("rows={} p={p} edges={n} bytes={}", rows.len(), bytes.len());
    drop(bytes);
    if args[1] == "paired" {
        let mut payload = String::new();
        io::stdin().read_to_string(&mut payload)?;
        let mut l = Vec::new();
        let mut r = Vec::new();
        for record in payload.lines() {
            let (role, value) = record
                .split_once(' ')
                .ok_or_else(|| io::Error::other("role and ID required"))?;
            let id = value.parse::<u64>().map_err(io::Error::other)?;
            match role {
                "L" => l.push((id, 1)),
                "R" => r.push((id, 1)),
                _ => return Err(io::Error::other("unknown role")),
            }
        }
        assert!(!l.is_empty() && !r.is_empty());
        measure(&db, p, "weighted", &l, &r, first, &data);
        return Ok(());
    }
    let left = sample(&left);
    let many = sample(&right);
    measure(&db, p, "one", &[(middle, 3)], &[(single, 4)], first, &data);
    measure(&db, p, "both", &left, &many, first, &data);
    measure(
        &db,
        p,
        "right",
        &left,
        &[(*right.last().unwrap(), 4)],
        first,
        &data,
    );
    if args[1] == "islands" {
        let a = (0..32).map(|s| (s, 3)).collect::<Vec<_>>();
        let b = (0..32).map(|s| (4095 - s, 5)).collect::<Vec<_>>();
        measure(&db, p, "disconnected", &a, &b, first, &data);
    }
    Ok(())
}
