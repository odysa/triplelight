//! An independent multiset interpreter for the registered fragment.
//! The interpreter reads only predicate-complete integer tables and a plan.
mod relations;
use relations::{Expansion, Slice, adjacent, contains, cyclic};
use std::{
    fs::File,
    io::{BufWriter, Write},
    path::Path,
    time::Instant,
};

type Row = [u32; 32];

enum Clause {
    Edge {
        left: usize,
        right: usize,
        exp: Expansion,
    },
    Set {
        pos: usize,
        values: Vec<u32>,
    },
}

impl Clause {
    fn parse(x: &[&str], row: &Row, tables: &mut Slice) -> Self {
        let left: usize = x[1].parse().unwrap();
        let right: usize = x[2].parse().unwrap();
        let quantifier = x[3].chars().next().unwrap();
        let (forward, reverse): (Vec<_>, Vec<_>) = x[4].split(',').map(|p| tables.get(p)).unzip();
        let exp = Expansion {
            forward,
            reverse,
            quantifier,
        };
        assert!(
            matches!(quantifier, '?' | '*' | '+') || (quantifier == '=' && exp.forward.len() == 1)
        );
        if left == right && row[left] == 0 {
            assert_eq!(exp.forward.len(), 1);
            let f = &exp.forward[0];
            let values = match quantifier {
                '+' => cyclic(f, &exp.reverse[0]),
                '=' => f
                    .iter()
                    .filter(|&&v| v as u32 == (v >> 32) as u32)
                    .map(|&v| v as u32)
                    .collect(),
                _ => panic!("unrestricted zero-length diagonal"),
            };
            return Clause::Set { pos: left, values };
        }
        if quantifier != '=' && (row[left] != 0 || row[right] != 0) {
            let back = row[right] != 0;
            let id = row[if back { right } else { left }];
            let pos = if back { left } else { right };
            return Clause::Set {
                pos,
                values: exp.endpoints(back, id),
            };
        }
        Clause::Edge { left, right, exp }
    }
}

enum Source<'a> {
    Values(&'a [u32]),
    Tail(&'a [u64]),
    Pending(&'a Expansion, bool, u32),
}
impl Source<'_> {
    fn size(&self) -> usize {
        match self {
            Self::Values(v) => v.len(),
            Self::Tail(t) => t.len(),
            // Prefer a short exact link over an unestimated closure,
            // then run the closure before expanding a large independent set.
            Self::Pending(..) => 128,
        }
    }
}

/// Collapse multiple anchored links on the same free key by testing
/// the smallest list once. Each witness here is a graph edge, not a
/// walk. This cannot drop multiplicity from alternatives or sequences.
fn fold_links(branch: &mut Vec<Clause>, row: &Row) {
    fn free<'a>(c: &'a Clause, row: &Row) -> Option<(usize, &'a [u64])> {
        let Clause::Edge { left, right, exp } = c else {
            return None;
        };
        if exp.quantifier != '=' {
            return None;
        }
        match (row[*left], row[*right]) {
            (0, 0) => None,
            (a, 0) => Some((*right, adjacent(&exp.forward[0], a))),
            (0, b) => Some((*left, adjacent(&exp.reverse[0], b))),
            _ => None,
        }
    }
    for pos in 0..row.len() {
        let mut lists: Vec<_> = branch
            .iter()
            .filter_map(|c| free(c, row))
            .filter(|(p, _)| *p == pos)
            .map(|(_, list)| list)
            .collect();
        if lists.len() < 2 {
            continue;
        }
        lists.sort_by_key(|list| list.len());
        let values = lists[0]
            .iter()
            .map(|&v| v as u32)
            .filter(|id| {
                lists[1..]
                    .iter()
                    .all(|list| list.binary_search_by_key(id, |&v| v as u32).is_ok())
            })
            .collect();
        branch.retain(|c| free(c, row).is_none_or(|(p, _)| p != pos));
        branch.push(Clause::Set { pos, values });
    }
}

fn search(branch: &[Clause], mut todo: u32, row: &mut Row, sink: &mut dyn FnMut(&mut Row)) {
    let mut choice: Option<(usize, usize, Source<'_>)> = None;
    let mut left = todo;
    while left != 0 {
        let i = left.trailing_zeros() as usize;
        left &= left - 1;
        let (pos, src) = match &branch[i] {
            Clause::Set { pos, values } => {
                if row[*pos] != 0 {
                    if values.binary_search(&row[*pos]).is_err() {
                        return;
                    }
                    todo &= !(1 << i);
                    continue;
                }
                (*pos, Source::Values(values))
            }
            Clause::Edge { left, right, exp } => {
                let (a, b) = (row[*left], row[*right]);
                if a == 0 && b == 0 {
                    continue;
                }
                if a != 0 && b != 0 {
                    let ok = if exp.quantifier == '=' {
                        contains(&exp.forward[0], a, b)
                    } else {
                        exp.endpoints(false, a).binary_search(&b).is_ok()
                    };
                    if !ok {
                        return;
                    }
                    todo &= !(1 << i);
                    continue;
                }
                let (pos, back, v) = if a == 0 {
                    (*left, true, b)
                } else {
                    (*right, false, a)
                };
                let src = if exp.quantifier == '=' {
                    Source::Tail(adjacent(&exp.links(back)[0], v))
                } else {
                    Source::Pending(exp, back, v)
                };
                (pos, src)
            }
        };
        if src.size() == 0 {
            return;
        }
        if choice
            .as_ref()
            .is_none_or(|(_, _, old)| src.size() < old.size())
        {
            choice = Some((i, pos, src))
        }
    }
    if todo == 0 {
        sink(row);
        return;
    }
    if let Some((i, pos, src)) = choice {
        let mut visit = |v| {
            row[pos] = v;
            search(branch, todo & !(1 << i), row, sink)
        };
        match src {
            Source::Values(v) => v.iter().for_each(|&x| visit(x)),
            Source::Tail(t) => t.iter().for_each(|&p| visit(p as u32)),
            Source::Pending(exp, back, id) => exp.endpoints(back, id).into_iter().for_each(visit),
        }
        row[pos] = 0;
        return;
    }
    // A disconnected component with no bound argument. Seed it with
    // the smallest complete edge relation, then enumerate all witnesses.
    let (i, l, r, table) = branch
        .iter()
        .enumerate()
        .filter_map(|(i, atom)| match atom {
            Clause::Edge { left, right, exp } if todo & (1 << i) != 0 && exp.quantifier == '=' => {
                Some((i, *left, *right, &exp.forward[0]))
            }
            _ => None,
        })
        .min_by_key(|t| t.3.len())
        .expect("unsupported unbound path");
    assert_ne!(l, r);
    for &p in table.iter() {
        row[l] = (p >> 32) as u32;
        row[r] = p as u32;
        search(branch, todo & !(1 << i), row, sink);
    }
    row[l] = 0;
    row[r] = 0;
}

fn execute(groups: &[Vec<Clause>], row: &mut Row, sink: &mut dyn FnMut(&mut Row)) {
    for branch in groups {
        assert!(!branch.is_empty() && branch.len() < 32);
        search(branch, (1 << branch.len()) - 1, row, sink);
    }
}

/// A closed walk whose internal positions are all existential and distinct.
/// Meet equal endpoints of the two half walks. Each duplicate at the meeting
/// position represents an independent choice of intermediate bindings.
fn closed_walk(branch: &[Clause], sink: &mut dyn FnMut(&mut Row)) -> bool {
    fn walk(path: &[&[u64]], id: u32, out: &mut Vec<u32>) {
        if let Some((t, tail)) = path.split_first() {
            for &w in adjacent(t, id) {
                walk(tail, w as u32, out);
            }
        } else {
            out.push(id)
        }
    }
    let mut prefix = Vec::new();
    let mut suffix = Vec::new();
    let len = branch.len();
    if len < 2 {
        return false;
    }
    for (i, c) in branch.iter().enumerate() {
        let Clause::Edge { left, right, exp } = c else {
            return false;
        };
        if *left != i || *right != (i + 1) % len || exp.quantifier != '=' {
            return false;
        }
        if i < len / 2 {
            prefix.push(exp.forward[0].as_slice())
        } else {
            suffix.push(exp.reverse[0].as_slice())
        }
    }
    suffix.reverse();
    let mut prev = 0;
    let mut row = [0; 32];
    let (mut f, mut r) = (Vec::new(), Vec::new());
    for start in suffix[0].iter().map(|&p| (p >> 32) as u32) {
        if prev == start {
            continue;
        }
        prev = start;
        f.clear();
        walk(&prefix, start, &mut f);
        if f.is_empty() {
            continue;
        }
        r.clear();
        walk(&suffix, start, &mut r);
        r.sort_unstable();
        row[0] = start;
        for &v in &f {
            let i = r.partition_point(|&w| w < v);
            let j = r.partition_point(|&w| w <= v);
            for _ in i..j {
                sink(&mut row);
            }
        }
    }
    true
}

fn evaluate(tables: &mut Slice, plan: &str, dir: &Path) {
    let mut lines = plan.lines();
    let header: Vec<_> = lines.next().unwrap().split_whitespace().collect();
    let key = header[0];
    assert!(
        key.chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '-' | '_'))
    );
    let n: usize = header[1].parse().unwrap();
    let start = Instant::now();
    eprintln!("start {key}");
    let mut row = [0u32; 32];
    let mut main = Vec::new();
    let mut optional = Vec::new();
    let mut group = &mut main;
    for line in lines {
        let words: Vec<_> = line.split_whitespace().collect();
        match words[0] {
            "bind" => row[words[1].parse::<usize>().unwrap()] = words[2].parse().unwrap(),
            "and" => group.push(Vec::new()),
            "opt" => {
                group = &mut optional;
                group.push(Vec::new());
            }
            "edge" => group
                .last_mut()
                .unwrap()
                .push(Clause::parse(&words, &row, tables)),
            _ => panic!("bad plan"),
        }
    }
    for branch in main.iter_mut().chain(&mut optional) {
        fold_links(branch, &row);
    }
    let mut count = 0u64;
    let mut file = BufWriter::new(File::create_new(dir.join(format!("{key}.bin"))).unwrap());
    let mut write = |r: &mut Row| {
        for v in &r[..n] {
            file.write_all(&v.to_le_bytes()).unwrap();
        }
        count += 1;
        assert!(count <= 5_000_000, "verification row guard");
    };
    if !(n == 1
        && row == [0; 32]
        && optional.is_empty()
        && main.len() == 1
        && closed_walk(&main[0], &mut write))
    {
        execute(&main, &mut row, &mut |r| {
            let mut any = false;
            execute(&optional, r, &mut |matched| {
                any = true;
                write(matched)
            });
            if !any {
                write(r);
            }
        });
    }
    file.flush().unwrap();
    println!("{key} {n} {count} {}", start.elapsed().as_millis());
}

fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    assert_eq!(args.len(), 4);
    let mut tables = Slice::new((&args[1]).into());
    let root = Path::new(&args[3]);
    std::fs::create_dir(root).unwrap();
    let plan = std::fs::read_to_string(&args[2]).unwrap();
    for query in plan.split_terminator("end\n") {
        evaluate(&mut tables, query.strip_prefix("case ").unwrap(), root);
    }
}
