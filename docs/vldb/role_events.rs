//! Full, untimed, instrumented BFS for the ordered 17-by-17 panel.
//! Input: sorted, unique little-endian [subject, predicate, object] u64s.
//! Usage: role-events SPO.bin [predicate] [--joint]
//! The Python driver solves checked prefix cuts on these witness staircases.
use std::collections::HashMap;
use std::io;

type Triple = [u64; 3];
type Occurrence = (u64, u32);

struct Axis {
    owner: Vec<usize>,
    adj: Vec<Vec<usize>>,
}

impl Axis {
    fn new(rows: &[Triple], ranks: &HashMap<u64, usize>, p: u64) -> Self {
        let dead = ranks.len();
        let mut adj = vec![Vec::new(); dead + 1];
        let mut owner = vec![dead; dead + 1];
        let mut groups = Vec::new();
        for group in rows.chunk_by(|a, b| a[0] == b[0]) {
            let root = ranks[&group[0][0]];
            let begin = group.partition_point(|r| r[1] < p);
            let end = group.partition_point(|r| r[1] <= p);
            adj[root] = group[begin..end].iter().map(|r| ranks[&r[2]]).collect();
            groups.push(group);
        }
        fn key(group: &[Triple]) -> impl Iterator<Item = (u64, u64)> + '_ {
            group.iter().map(|r| (r[1], r[2]))
        }
        groups.sort_unstable_by(|a, b| {
            a.len()
                .cmp(&b.len())
                .then_with(|| key(a).cmp(key(b)))
                .then_with(|| a[0][0].cmp(&b[0][0]))
        });
        for class in groups.chunk_by(|a, b| a.len() == b.len() && key(a).eq(key(b))) {
            let minimum = ranks[&class[0][0][0]];
            for group in class {
                owner[ranks[&group[0][0]]] = minimum;
            }
        }
        Self { owner, adj }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Mode {
    Raw,
    Group,
    Coalesced,
    Cells,
    Marks,
    Predicate,
}

impl Mode {
    fn root(self, axis: &Axis, x: usize) -> usize {
        if self == Self::Raw {
            x
        } else {
            axis.owner[x]
        }
    }

    fn expandable(self, axis: &Axis, x: usize) -> bool {
        match self {
            Self::Cells | Self::Marks => axis.owner[x] + 1 < axis.owner.len(),
            Self::Predicate => !axis.adj[x].is_empty(),
            _ => true,
        }
    }
}

struct Profile {
    length: u32,
    first: Vec<u32>,
    order: Vec<usize>,
    discovery: Vec<u32>,
    distance: Vec<u32>,
}

struct Search<'a> {
    mode: Mode,
    joint: &'a [bool],
    out: &'a Axis,
    incoming: &'a Axis,
}

impl Search<'_> {
    fn profile(&self, root: usize) -> Profile {
        let n = self.out.owner.len();
        let mut p = Profile {
            length: 0,
            first: vec![0; n],
            order: Vec::new(),
            discovery: vec![0; n],
            distance: vec![0; n],
        };
        let mut enqueued = vec![false; n];
        let mut previous = vec![n; n];
        let mut queue = vec![(root, 1u32)];
        enqueued[root] = true;
        let mut at = 0;
        while at < queue.len() {
            let (u, depth) = queue[at];
            at += 1;
            for &x in &self.out.adj[u] {
                let next = self.mode.root(self.out, x);
                let goal = self.mode.root(self.incoming, x);
                let live = self.mode.expandable(self.out, x);
                let retain = match self.mode {
                    Mode::Raw | Mode::Group => true,
                    Mode::Coalesced => self.joint[x],
                    Mode::Cells => x == goal || (live && self.joint[x]),
                    Mode::Marks | Mode::Predicate => x == goal || (live && previous[next] != u),
                };
                previous[next] = u;
                if !retain {
                    continue;
                }
                p.length += 1;
                if p.first[x] == 0 {
                    p.first[x] = p.length;
                    p.order.push(x);
                }
                if p.discovery[goal] == 0 {
                    p.discovery[goal] = p.length;
                    p.distance[goal] = depth;
                }
                if live && !enqueued[next] {
                    enqueued[next] = true;
                    queue.push((next, depth + 1));
                }
            }
            p.length += 1;
        }
        p
    }
}

fn roots(
    mode: Mode,
    axis: &Axis,
    entries: &[Occurrence],
    ranks: &HashMap<u64, usize>,
) -> Vec<usize> {
    let mut result = Vec::new();
    let mut indices = Vec::new();
    for &(x, _) in entries {
        let root = mode.root(axis, ranks[&x]);
        let position = result.iter().position(|&v| v == root).unwrap_or_else(|| {
            result.push(root);
            result.len() - 1
        });
        indices.push(position);
    }
    println!("roots {indices:?}");
    result
}

fn emit(source: usize, target: usize, f: &Profile, r: &Profile, i: usize, j: usize) {
    assert_eq!(f.distance[target], r.distance[source]);
    let direct = |t, end| if t == 0 { end } else { t };
    let x = direct(f.discovery[target], f.length);
    let y = direct(r.discovery[source], r.length);
    let mut best = y;
    print!("pair {i} {j} {} {x} {y}", f.distance[target]);
    for &v in &f.order {
        let a = f.first[v];
        if a >= x {
            break;
        }
        let b = r.first[v];
        if b != 0 && b < best {
            print!(" {a} {b}");
            best = b;
        }
    }
    println!();
}

fn sample(rows: &[Triple], p: u64) -> (Vec<Occurrence>, Vec<Occurrence>) {
    let n = rows.iter().filter(|r| r[1] == p).count();
    assert!(n > 0, "the sampled predicate must occur");
    let mut left = Vec::new();
    let mut right = Vec::new();
    for (position, row) in rows.iter().filter(|r| r[1] == p).enumerate() {
        while left.len() < 16 && n * left.len() / 16 == position {
            let i = left.len() as u32;
            left.push((row[0], 1 + i % 3));
            right.push((row[2], 1 + i % 5));
        }
    }
    left.push(left[0]);
    right.push(right[0]);
    left.sort_unstable();
    right.sort_unstable();
    println!("input {} {p} {n}", rows.len());
    for group in [&left, &right] {
        for &(id, weight) in group {
            println!("endpoint {id} {weight}");
        }
    }
    (left, right)
}

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let bytes = std::fs::read(args.next().expect("SPO file"))?;
    let (records, leftover) = bytes.as_chunks::<24>();
    assert!(!records.is_empty() && leftover.is_empty());
    let mut rows: Vec<Triple> = records
        .iter()
        .map(|record| {
            std::array::from_fn(|i| {
                u64::from_le_bytes(record[8 * i..8 * i + 8].try_into().unwrap())
            })
        })
        .collect();
    drop(bytes);
    assert!(rows.windows(2).all(|p| p[0] < p[1]));
    assert!(rows.len() * 3 < u32::MAX as usize);
    let mut options = args.collect::<Vec<_>>();
    let refine = options.last().is_some_and(|s| s == "--joint");
    if refine {
        options.pop();
    }
    assert!(options.len() <= 1);
    let p = options
        .first()
        .map_or(rows[0][1], |s| s.parse().expect("predicate ID"));
    let (left, right) = sample(&rows, p);
    let mut terms = rows.iter().flat_map(|r| [r[0], r[2]]).collect::<Vec<_>>();
    terms.sort_unstable();
    terms.dedup();
    let n = terms.len();
    let ranks: HashMap<_, _> = terms.into_iter().enumerate().map(|(i, x)| (x, i)).collect();
    let mut outgoing = Axis::new(&rows, &ranks, p);
    for row in &mut rows {
        row.swap(0, 2);
    }
    rows.sort_unstable();
    let mut incoming = Axis::new(&rows, &ranks, p);
    drop(rows);
    let mut ordered: Vec<usize> = (0..n).collect();
    let key = |i: usize| (outgoing.owner[i], incoming.owner[i]);
    ordered.sort_unstable_by_key(|&i| (key(i), i));
    let mut joint = vec![false; n];
    for cell in ordered.chunk_by(|&u, &v| key(u) == key(v)) {
        joint[cell[0]] = true;
    }
    if refine {
        // Each occupied joint cell has its own minimum in every active role.
        // A missing role remains the common empty continuation, even for twins.
        let mut head = n;
        for &x in &ordered {
            if joint[x] {
                head = x;
            }
            for axis in [&mut outgoing, &mut incoming] {
                if axis.owner[x] != n {
                    axis.owner[x] = head;
                }
            }
        }
    }
    drop(ordered);
    for mode in [
        Mode::Raw,
        Mode::Group,
        Mode::Coalesced,
        Mode::Cells,
        Mode::Marks,
        Mode::Predicate,
    ] {
        println!("mode {mode:?}");
        let sources = roots(mode, &outgoing, &left, &ranks);
        let targets = roots(mode, &incoming, &right, &ranks);
        let f = Search {
            mode,
            joint: &joint,
            out: &outgoing,
            incoming: &incoming,
        };
        let r = Search {
            mode,
            joint: &joint,
            out: &incoming,
            incoming: &outgoing,
        };
        let forward = sources.iter().map(|&s| f.profile(s)).collect::<Vec<_>>();
        for (j, &target) in targets.iter().enumerate() {
            let reverse = r.profile(target);
            for (i, &source) in sources.iter().enumerate() {
                emit(source, target, &forward[i], &reverse, i, j);
            }
        }
    }
    Ok(())
}
