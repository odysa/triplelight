//! Offline checks for the G6 Marks and Stream policies. Read one strict SPO
//! array and a sequence of interruptions computed from independent certificates.
//! This audit never touches an index, runs a heap or reads physical receipts.
use std::collections::{HashMap, HashSet, VecDeque};
use std::io::{self, Read};

mod role_single;

type Triple = [u64; 3];
const DEAD: usize = usize::MAX;
const MASK: u8 = 1;
const STREAM: u8 = 2;

#[derive(Clone, Copy, PartialEq)]
enum Filter {
    Raw,
    Group,
    Coalesced,
    Cells,
    Marks,
}

impl Filter {
    fn key(self, g: &Graph, dir: usize, x: usize) -> usize {
        if self == Self::Raw {
            x
        } else {
            g.owners[dir][x]
        }
    }
}

fn classes(rows: &[Triple], codes: &HashMap<u64, usize>) -> Vec<usize> {
    let mut owner = vec![DEAD; codes.len()];
    let mut seen = HashMap::new();
    for group in rows.chunk_by(|x, y| x[0] == y[0]) {
        let x = codes[&group[0][0]];
        let key: Vec<_> = group.iter().map(|r| [r[1], r[2]]).collect();
        owner[x] = *seen.entry(key).or_insert(x);
    }
    owner
}

struct Graph {
    codes: HashMap<u64, usize>,
    owners: [Vec<usize>; 2],
    lists: [Vec<Vec<usize>>; 2],
    minima: Vec<bool>,
}

impl Graph {
    fn read(path: &str, p: u64, joint: bool) -> Self {
        let data = std::fs::read(path).unwrap();
        let (chunks, tail) = data.as_chunks::<24>();
        assert!(tail.is_empty());
        let mut rows: Vec<Triple> = chunks
            .iter()
            .map(|chunk| {
                std::array::from_fn(|i| {
                    u64::from_le_bytes(chunk[8 * i..8 * i + 8].try_into().unwrap())
                })
            })
            .collect();
        drop(data);
        assert!(rows.windows(2).all(|w| w[0] < w[1]));
        let mut names: Vec<_> = rows.iter().flat_map(|r| [r[0], r[2]]).collect();
        names.sort_unstable();
        names.dedup();
        // The physical lower bound of the next seek is the last leader + 1.
        assert!(names.last().is_some_and(|&x| x != u64::MAX));
        let n = names.len();
        let codes: HashMap<_, _> = names.into_iter().enumerate().map(|(i, x)| (x, i)).collect();
        let mut lists = [vec![vec![]; n], vec![vec![]; n]];
        for &[s, _, t] in rows.iter().filter(|r| r[1] == p) {
            let x = codes[&s];
            let y = codes[&t];
            lists[0][x].push(y);
            lists[1][y].push(x);
        }
        let s = classes(&rows, &codes);
        for r in &mut rows {
            r.swap(0, 2);
        }
        rows.sort_unstable();
        let o = classes(&rows, &codes);
        let mut owners = [s, o];
        let mut cells = HashMap::new();
        let mut minima = vec![false; n];
        for (i, flag) in minima.iter_mut().enumerate() {
            let head = *cells.entry((owners[0][i], owners[1][i])).or_insert(i);
            *flag = i == head;
            if joint {
                for axis in &mut owners {
                    if axis[i] != DEAD {
                        axis[i] = head;
                    }
                }
            }
        }
        Self {
            codes,
            owners,
            lists,
            minima,
        }
    }

    fn roots(&self, dir: usize, terms: &[u64], mode: Filter) -> Vec<usize> {
        let mut unique = Vec::new();
        for x in terms {
            let key = mode.key(self, dir, self.codes[x]);
            assert_ne!(key, DEAD);
            if !unique.contains(&key) {
                unique.push(key);
            }
        }
        unique
    }
}

#[derive(Default)]
struct Candidate {
    id: usize,
    leader: bool,
    first: bool,
    eligible: u8,
    later: u8,
}

#[derive(Default)]
struct List {
    ids: Vec<Candidate>,
    at: usize,
    opened: usize,
    previous: u8,
    last_alias: bool,
    heads_left: usize,
}

impl List {
    fn new(g: &Graph, dir: usize, source: usize, mode: Filter) -> Self {
        if source == DEAD {
            return Self::default();
        }
        let mut seen = HashSet::new();
        let mut ids = Vec::new();
        let mut heads_left = 0;
        for &x in &g.lists[dir][source] {
            let leader = x == g.owners[1 - dir][x];
            let role = g.owners[dir][x];
            let live = role != DEAD;
            let first = mode == Filter::Marks && live && seen.insert(role);
            let eligible = match mode {
                Filter::Coalesced if !g.minima[x] => continue,
                Filter::Cells if !leader && !(live && g.minima[x]) => continue,
                Filter::Marks if !leader && !(live && g.minima[x]) => STREAM,
                _ => MASK | STREAM,
            };
            heads_left += usize::from(leader);
            ids.push(Candidate {
                id: x,
                leader,
                first,
                eligible,
                later: 0,
            });
        }
        // At x record which streams have another candidate of this same owner.
        // Its exposure is charged only on the next call after x.
        let mut later = HashMap::new();
        for v in ids.iter_mut().rev() {
            let key = g.owners[1 - dir][v.id];
            let seen = later.entry(key).or_insert(0);
            v.later = *seen;
            *seen |= v.eligible;
        }
        Self {
            ids,
            heads_left,
            ..Self::default()
        }
    }
}

#[derive(Default)]
struct Exposure {
    reads: usize,
    skipped: usize,
    heap: usize,
    peak: usize,
    stable: usize,
    row_peak: usize,
}

struct Totals {
    common: usize,
    modes: [Exposure; 2],
    ends: usize,
    heads: usize,
    openings: usize,
    max_gap: usize,
}

impl Totals {
    fn observe(&mut self) {
        for q in &mut self.modes {
            let visible = self.common + q.heap;
            q.stable = q.stable.max(visible);
            q.peak = q.peak.max(visible);
            q.row_peak = q.row_peak.max(visible);
        }
        let [m, s] = &self.modes;
        assert!(s.heap >= m.heap);
        self.max_gap = self.max_gap.max(s.heap - m.heap);
    }

    fn expose(&mut self, mask: u8, before_first: bool) {
        for (i, q) in self.modes.iter_mut().enumerate() {
            if mask & (1 << i) != 0 {
                q.heap += 1;
                q.reads += 1;
                if before_first {
                    q.peak = q.peak.max(self.common + q.heap);
                    q.row_peak = q.row_peak.max(self.common + q.heap);
                } else {
                    assert!(self.common + q.heap <= q.peak);
                }
            }
        }
    }
}

struct Cursor {
    dir: usize,
    mode: Filter,
    queue: VecDeque<usize>,
    current: Option<List>,
    discovered: HashSet<usize>,
    arrivals: HashSet<usize>,
    literals: HashSet<usize>,
    started: bool,
}

impl Cursor {
    fn new(dir: usize, root: usize, mode: Filter) -> Self {
        Self {
            dir,
            mode,
            queue: VecDeque::from([root]),
            current: None,
            discovered: HashSet::from([root]),
            arrivals: HashSet::new(),
            literals: HashSet::new(),
            started: false,
        }
    }

    fn acquire(&mut self, stats: &mut Totals) {
        if !self.started {
            self.started = true;
            stats.common += 3;
            stats.observe();
        }
    }

    fn event(&mut self, g: &Graph, meet: bool, stats: &mut Totals) {
        assert!(self.started);
        let row = self.current.get_or_insert_with(|| {
            stats.openings += 1;
            List::new(g, self.dir, self.queue.pop_front().unwrap(), self.mode)
        });
        stats.expose(row.previous, true);
        for item in &row.ids[row.at..] {
            row.at += 1;
            if item.leader {
                stats.heads += 1;
                row.heads_left -= 1;
            } else {
                for (i, q) in stats.modes.iter_mut().enumerate() {
                    if item.eligible & (1 << i) != 0 {
                        assert!(q.heap > 0);
                        q.heap -= 1;
                        q.skipped += usize::from(!item.first && self.mode == Filter::Marks);
                    }
                }
                if !item.first && self.mode == Filter::Marks {
                    stats.expose(item.eligible & item.later, false);
                    continue;
                }
            }
            assert_eq!(item.eligible, MASK | STREAM);
            row.previous = item.later;
            row.last_alias = !item.leader;
            if item.first {
                row.opened += 1;
                stats.common += 1;
            }
            let x = item.id;
            if self.arrivals.insert(self.mode.key(g, 1 - self.dir, x)) {
                stats.common += 1;
            }
            if meet && self.literals.insert(x) {
                stats.common += 1;
            }
            let next = self.mode.key(g, self.dir, x);
            let charge = !matches!(self.mode, Filter::Marks | Filter::Cells);
            if (next != DEAD || charge) && self.discovered.insert(next) {
                self.queue.push_back(next);
                stats.common += 2;
            }
            stats.observe();
            return;
        }
        stats.ends += 1;
        stats.common -= 1 + row.opened;
        self.current = None;
        stats.observe();
    }

    fn retained(&self, g: &Graph) -> [usize; 2] {
        // Count surviving owners directly from the unexamined suffix.
        let fixed = 1
            + self.queue.len()
            + self.arrivals.len()
            + self.discovered.len()
            + self.literals.len();
        let Some(row) = &self.current else {
            return [fixed; 2];
        };
        let x = row.ids[row.at - 1].id;
        let owners = &g.owners[1 - self.dir];
        std::array::from_fn(|i| {
            let mut pending = HashSet::new();
            for v in &row.ids[row.at..] {
                let j = owners[v.id];
                if j < x && j != owners[x] && v.eligible & (1 << i) != 0 {
                    pending.insert(j);
                }
            }
            fixed + 1 + row.opened + pending.len()
        })
    }
}

fn numbers<'a>(fields: &mut impl Iterator<Item = &'a str>, n: usize) -> Vec<u64> {
    (0..n)
        .map(|_| fields.next().unwrap().parse().unwrap())
        .collect()
}

fn run(g: &Graph, roots: &[Vec<usize>; 2], policy: &str, cuts: &[u64], profile: Option<Filter>) {
    let mode = profile.unwrap_or(Filter::Marks);
    let mut f: Vec<_> = roots[0].iter().map(|&x| Cursor::new(0, x, mode)).collect();
    let mut r: Vec<_> = roots[1].iter().map(|&x| Cursor::new(1, x, mode)).collect();
    let mut stats = Totals {
        common: 2 * (f.len() + r.len()),
        modes: [Exposure::default(), Exposure::default()],
        ends: 0,
        heads: 0,
        openings: 0,
        max_gap: 0,
    };
    stats.observe();
    assert_eq!(cuts.len(), 3 * f.len() * r.len());
    let meeting = policy == "Meeting";
    let mut events = [0, 0];
    let width = r.len();
    for (k, chunk) in cuts.as_chunks::<3>().0.iter().enumerate() {
        if k % width == 0 {
            for q in &mut stats.modes {
                q.row_peak = stats.common + q.heap;
            }
        }
        let left = &mut f[k / width];
        let right = &mut r[k % width];
        let &[open, a, b] = chunk;
        if open & 1 != 0 {
            left.acquire(&mut stats);
        }
        if open & 2 != 0 {
            right.acquire(&mut stats);
        }
        events[0] += a;
        events[1] += b;
        for step in 0..a.max(b) {
            if step < a {
                left.event(g, meeting, &mut stats);
            }
            if step < b {
                right.event(g, meeting, &mut stats);
            }
        }
        if profile.is_some() && (k + 1) % width == 0 {
            let end = left.retained(g);
            for (q, cost) in stats.modes.iter().zip(end) {
                print!("{} {} ", q.row_peak, cost);
            }
        }
    }
    if profile.is_some() {
        println!();
        return;
    }
    let open = f.iter().chain(&r).filter_map(|c| c.current.as_ref());
    let mut seeks = stats.heads + stats.ends;
    let mut positions = stats.heads;
    for list in open {
        if list.last_alias {
            seeks += 1;
            positions += usize::from(list.heads_left > 0);
        }
    }
    let [m, s] = &stats.modes;
    assert!(s.peak >= m.peak && s.peak <= m.peak + stats.max_gap + 1);
    for a in &stats.modes {
        assert!(a.peak >= a.stable && a.peak <= a.stable + 1);
        assert_eq!(
            a.reads + stats.heads + stats.ends,
            a.skipped + a.heap + events[0] as usize + events[1] as usize
        );
    }
    print!(
        "{policy} {} {} {} {seeks} {} {positions} {}",
        events[0], events[1], stats.ends, stats.openings, stats.max_gap
    );
    for a in &stats.modes {
        print!(
            " {} {} {} {} {}",
            a.reads, a.skipped, a.heap, a.peak, a.stable
        );
    }
    println!();
}

fn main() -> io::Result<()> {
    let mut data = String::new();
    io::stdin().read_to_string(&mut data)?;
    let mut lines = data.lines();
    let mut header = lines.next().unwrap().split_whitespace();
    let p = header.next().unwrap().parse().unwrap();
    let joint = header.next().unwrap().parse().unwrap();
    let g = Graph::read(&std::env::args().nth(1).expect("SPO file"), p, joint);
    let endpoints: [Vec<u64>; 2] = std::array::from_fn(|_| numbers(&mut header, 17));
    assert!(header.next().is_none());
    for line in lines {
        let mut fields = line.split_whitespace();
        let mut policy = fields.next().unwrap();
        if policy == "Individual" {
            let mode = fields.next().unwrap();
            let dir = fields.next().unwrap().parse().unwrap();
            let base = fields.next().unwrap().parse().unwrap();
            let limits: Vec<u64> = fields.map(|v| v.parse().unwrap()).collect();
            role_single::forecast(&g, mode, dir, base, &limits);
            continue;
        }
        let profile = if policy == "Rows" {
            let mode = match fields.next().unwrap() {
                "Marks" => Filter::Marks,
                "Cells" => Filter::Cells,
                "Coalesced" => Filter::Coalesced,
                "Group" => Filter::Group,
                "Raw" => Filter::Raw,
                _ => panic!("unexpected row projection"),
            };
            policy = fields.next().unwrap();
            Some(mode)
        } else {
            None
        };
        let roots =
            std::array::from_fn(|d| g.roots(d, &endpoints[d], profile.unwrap_or(Filter::Marks)));
        let cuts = numbers(&mut fields, 3 * roots[0].len() * roots[1].len());
        assert!(fields.next().is_none());
        run(&g, &roots, policy, &cuts, profile);
    }
    Ok(())
}
