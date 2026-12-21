//! Same-process reverse-access comparison. Link the production adapter as
//! an external crate. The succinct implementation itself remains std-only.
use production::{contract, Production};
mod frontier;
#[path = "mod.rs"]
pub mod succinct;

use contract::{Index, Order, Triple, Work};
use std::collections::{BTreeMap, BTreeSet};
use std::hint::black_box;
use std::time::Instant;
use succinct::Relation;

const POS: Order = [1, 2, 0];
const SPO: Order = [0, 1, 2];
type Pair = [u64; 2];

/// A specialized, fully materialized sorted POS index. Its two kernels
/// share the same arrays. Neither is a general-purpose RDF store.
struct Postings {
    keys: Vec<(Pair, usize)>,
    subjects: Vec<u64>,
}

impl Postings {
    fn build(rows: &[Triple]) -> Self {
        let mut sorted = rows.to_vec();
        sorted.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
        let mut subjects = Vec::with_capacity(rows.len());
        let mut keys = Vec::new();
        for group in sorted.chunk_by(|a, b| a[1..] == b[1..]) {
            keys.push(([group[0][1], group[0][2]], subjects.len()));
            subjects.extend(group.iter().map(|t| t[0]));
        }
        keys.shrink_to_fit();
        Self { keys, subjects }
    }
    fn bytes(&self) -> usize {
        std::mem::size_of_val(self)
            + self.keys.capacity() * std::mem::size_of::<(Pair, usize)>()
            + self.subjects.capacity() * 8
    }
    fn list(&self, key: Pair) -> &[u64] {
        let Ok(i) = self.keys.binary_search_by_key(&key, |x| x.0) else {
            return &[];
        };
        let end = self.keys.get(i + 1).map_or(self.subjects.len(), |x| x.1);
        &self.subjects[self.keys[i].1..end]
    }
}

fn gallop(list: &[u64], lo: u64) -> &[u64] {
    let (mut l, mut h) = (0, 1);
    while h < list.len() && list[h] < lo {
        l = h + 1;
        h = 2 * h + 1;
    }
    let last = h.min(list.len());
    &list[l + list[l..last].partition_point(|&x| x < lo)..]
}

fn common(mut a: &[u64], mut b: &[u64], skip: bool) -> u64 {
    let mut n = 0;
    while let (Some(&x), Some(&y)) = (a.first(), b.first()) {
        match x.cmp(&y) {
            std::cmp::Ordering::Less => a = if skip { gallop(a, y) } else { &a[1..] },
            std::cmp::Ordering::Greater => b = if skip { gallop(b, x) } else { &b[1..] },
            std::cmp::Ordering::Equal => {
                n += 1;
                a = &a[1..];
                b = &b[1..];
            }
        }
    }
    n
}

#[derive(Clone, Copy, Debug)]
enum Query {
    Seek(Pair, u64),
    Count(Pair, Pair),
    Degree(Pair),
}

impl Query {
    fn reference(self, oracle: &BTreeMap<Pair, BTreeSet<u64>>) -> Option<u64> {
        match self {
            Self::Degree(key) => Some(oracle.get(&key).map_or(0, |r| r.len() as u64)),
            Self::Seek(key, lo) => oracle.get(&key)?.range(lo..).next().copied(),
            Self::Count(a, b) => Some(match (oracle.get(&a), oracle.get(&b)) {
                (Some(x), Some(y)) => x.intersection(y).count() as u64,
                _ => 0,
            }),
        }
    }

    fn index(self, index: &impl Index, order: Order, w: &mut Work) -> Option<u64> {
        match self {
            Self::Degree(key) => Some(index.count(order, &key, w)),
            Self::Seek(key, lo) => index.seek(order, &key, lo, w).map(|row| row[order[2]]),
            Self::Count(a, b) => Some(index.intersect_count((order, a), (order, b), w)),
        }
    }

    fn plain(self, lists: &Postings, skip: bool) -> Option<u64> {
        match self {
            Self::Degree(key) => Some(lists.list(key).len() as u64),
            Self::Seek(key, lo) => {
                let list = lists.list(key);
                list.get(list.partition_point(|&x| x < lo)).copied()
            }
            Self::Count(a, b) => Some(common(lists.list(a), lists.list(b), skip)),
        }
    }
}

struct Group {
    name: &'static str,
    probes: Vec<(Query, Option<u64>)>,
}

/// Queries are generated once, outside every measured region. All answers
/// use independently populated ordered sets, including absent lower bounds.
fn workload(rows: &[Triple], count: usize, ranked: bool, forward: bool) -> Vec<Group> {
    let mut reference = BTreeMap::<_, BTreeSet<_>>::new();
    for &[s, p, o] in rows {
        reference.entry([p, o]).or_default().insert(s);
    }
    let mut heavy: Vec<Pair> = reference.keys().copied().collect();
    heavy.sort_unstable_by_key(|k| (std::cmp::Reverse(reference[k].len()), *k));
    let ranked_rows = ranked.then(|| heavy.clone());
    heavy.truncate(64);
    assert!(heavy.len() > 1);
    let stars: Vec<_> = rows
        .chunk_by(|a, b| a[0] == b[0])
        .filter(|r| r.len() > 1)
        .collect();
    let mut seed = 0xc01d_5e1e_c7ed_cafeu64;
    let mut choose = |n: usize| {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        seed as usize % n
    };
    let mut batches = BTreeMap::<&str, Vec<Query>>::new();
    let mut append = |name: &'static str, q: Query| batches.entry(name).or_default().push(q);
    for _ in 0..count {
        let [s, p, o] = rows[choose(rows.len())];
        let [t, q, u] = rows[choose(rows.len())];
        let a = [p, o];
        let b = [q, u];
        let i = choose(heavy.len());
        let big = heavy[i];
        let other = heavy[(i + 1 + choose(heavy.len() - 1)) % heavy.len()];
        if forward {
            append("degree_edge", Query::Degree(a));
            append("degree_heavy", Query::Degree(big));
        }
        append("seek_hit", Query::Seek(a, s));
        append("seek_bound", Query::Seek(a, t));
        append("seek_heavy", Query::Seek(big, s));
        append("seek_after", Query::Seek(a, u64::MAX));
        append("seek_missing", Query::Seek([p, 0], s));
        append("count_edge", Query::Count(a, b));
        append("count_heavy", Query::Count(big, other));
        append("count_skew", Query::Count(big, b));
        append("count_self", Query::Count(a, a));
        if !stars.is_empty() {
            let star = stars[choose(stars.len())];
            let i = choose(star.len());
            let [_, p, o] = star[i];
            let [_, q, u] = star[(i + 1 + choose(star.len() - 1)) % star.len()];
            append("count_overlap", Query::Count([p, o], [q, u]));
        }
    }
    if let Some(ranks) = ranked_rows {
        frontier::strata(&ranks, rows, count, &mut choose, &mut append);
        batches.retain(|name, _| !matches!(*name, "seek_after" | "seek_missing" | "count_self"));
    }
    batches
        .into_iter()
        .map(|(name, queries)| Group {
            name,
            probes: queries
                .into_iter()
                .map(|q| (q, q.reference(&reference)))
                .collect(),
        })
        .collect()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Projection {
    OldRank,
    OldPlan,
    FixedPlan,
    NewRank,
    NewPlan,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Detachment {
    Ternary,
    Ordinal64,
    Free,
    Toll64,
    Toll512,
    Local0,
    Local64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Strategy {
    Closure(Detachment),
    Prefix(Projection),
    Native,
    Succinct,
    Array,
    Gallop,
    Dense,
    Leaves16,
    Leaves64,
    Leaves256,
    Degree,
    Uniform,
    Adaptive,
    Pruned,
    Shared,
    All,
    Optimal,
    Near,
    Route,
    Fused,
    Greedy,
    PackedOne,
    LiftedOne,
    LiftedThree,
    Ordinal,
    Signed,
    SignedOrdinal,
    SharedRanks,
    Lattice,
    Objects,
    ObjectRanks,
    ObjectDirect,
    SignedDirect,
    Pair6,
    PairBalanced,
    Pair12,
    Pair15,
    Binary,
    Branch,
    BranchPrice,
    BranchCombined,
    ForkRank,
    ForkFull,
    ForkLocal,
    ForkMerge,
    ForkPlan,
}

struct Panel {
    native: Production,
    order: Order,
    variants: &'static [Strategy],
    succinct: Relation,
    lists: Postings,
    expanded: Option<frontier::Study>,
}

impl Panel {
    fn answer(&self, arm: Strategy, image: Option<usize>, q: Query, w: &mut Work) -> Option<u64> {
        match arm {
            Strategy::Native => q.index(&self.native, self.order, w),
            Strategy::Succinct => q.index(&self.succinct, self.order, w),
            Strategy::Array => q.plain(&self.lists, false),
            Strategy::Gallop => q.plain(&self.lists, true),
            _ => self
                .expanded
                .as_ref()
                .unwrap()
                .answer(image, q, self.order, w),
        }
    }

    fn run(&self, arm: Strategy, group: &Group, round: usize, slot: usize) {
        // The file order belongs to this study, independent of the order
        // of enum declarations. Resolve it once outside every timer.
        let image = self.variants.iter().position(|&variant| variant == arm);
        assert_eq!(
            image.is_none(),
            matches!(
                arm,
                Strategy::Dense
                    | Strategy::Native
                    | Strategy::Succinct
                    | Strategy::Array
                    | Strategy::Gallop
            )
        );
        let n = group.probes.len();
        let mut samples = Vec::with_capacity(n);
        let mut work = Work::default();
        let offset = round * 997 % n;
        let (direct, fallback) = self.native.packed_counts();
        let mut nonempty = 0;
        let mut matched = 0;
        for step in 0..n {
            let (q, expected) = group.probes[(step + offset) % n];
            let timer = Instant::now();
            let actual = black_box(self.answer(arm, image, black_box(q), &mut work));
            samples.push(timer.elapsed().as_nanos());
            assert_eq!(actual, expected, "{arm:?} {q:?}");
            let hits = match q {
                Query::Seek(..) => actual.is_some() as u64,
                Query::Count(..) | Query::Degree(_) => actual.unwrap(),
            };
            nonempty += (hits != 0) as u64;
            matched += hits;
        }
        let (d, f) = self.native.packed_counts();
        let total = samples.iter().sum::<u128>();
        samples.sort_unstable();
        let q = |p: usize| samples[(n * p).div_ceil(100) - 1];
        let metrics = match arm {
            Strategy::Native | Strategy::Array | Strategy::Gallop | Strategy::Dense => {
                String::from(",,,")
            }
            _ => format!(
                "{},{},{},{}",
                work.read_bytes, work.buffered, work.decoded, work.sorted
            ),
        };
        println!(
            "{round},{slot},{},{arm:?},{n},{nonempty},{matched},{total},{},{},{},{},{metrics},{},{}",
            group.name,
            q(50),
            q(95),
            q(99),
            q(100),
            d - direct,
            f - fallback
        );
    }

    /// Round 0 is an explicitly reported primer. Complete rotations are
    /// counted per group because the galloping control only applies to COUNT.
    fn exercise(&self, groups: &[Group], rounds: usize) {
        println!("round,slot,group,strategy,calls,nonempty,matched,ns,p50_ns,p95_ns,p99_ns,max_ns,read_bytes,buffered,decoded,sorted,native_direct,native_fallback");
        let last = if self.expanded.is_some() {
            (5 + self.variants.len()) * rounds
        } else {
            rounds
        };
        for round in 0..=last {
            for (i, group) in groups.iter().enumerate() {
                let mut arms = vec![Strategy::Native, Strategy::Succinct, Strategy::Array];
                if matches!(group.probes[0].0, Query::Count(..)) {
                    arms.push(Strategy::Gallop);
                }
                if self.expanded.is_some() {
                    arms.push(Strategy::Dense);
                    arms.extend(self.variants);
                    if round > rounds * arms.len() {
                        continue;
                    }
                }
                let first = (round + i) % arms.len();
                arms.rotate_left(first);
                for (slot, arm) in arms.into_iter().enumerate() {
                    self.run(arm, group, round, slot);
                }
            }
        }
    }
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    use Strategy::*;
    let variants: &[Strategy] = match (args.len(), args.get(5).map(String::as_str)) {
        (5, None) | (6, Some("frontier")) => &[Leaves16, Leaves64, Leaves256],
        (10, Some("forward")) => &[Degree, Uniform, Adaptive],
        (10, Some("pruned")) => &[Pruned, Uniform, Adaptive],
        (10, Some("envelope")) => &[Pruned, Shared, All],
        (8, Some("chain-spo" | "chain-pos")) => &[Optimal, Near, Route, Fused],
        (8, Some("forkjoin-pos")) => &[ForkRank, ForkFull, ForkLocal, ForkMerge, ForkPlan],
        (12, Some("local-pos" | "local-spo")) => &[
            Closure(Detachment::Ternary),
            Closure(Detachment::Free),
            Closure(Detachment::Local0),
            Closure(Detachment::Toll64),
            Closure(Detachment::Local64),
        ],
        (12, Some("closure-pos" | "closure-spo")) => &[
            Closure(Detachment::Ternary),
            Closure(Detachment::Ordinal64),
            Closure(Detachment::Free),
            Closure(Detachment::Toll64),
            Closure(Detachment::Toll512),
        ],
        (12, Some("ternary-pos"|"ternary-spo"))=> &[
            Prefix(Projection::OldRank),Prefix(Projection::OldPlan),Prefix(Projection::FixedPlan),
            Prefix(Projection::NewRank),Prefix(Projection::NewPlan)],
        (11, Some("quotient-pos")) => &[Greedy, PackedOne, LiftedOne, LiftedThree],
        (12, Some("aligned-pos")) => &[Ordinal, Signed, SignedOrdinal, SharedRanks, Lattice],
        (12, Some("objects-pos"|"objects-spo"))=>&[Ordinal,Objects,ObjectRanks,ObjectDirect,SignedDirect],
        (12, Some("paired-pos" | "paired-spo")) => &[Pair6, PairBalanced, Pair12, ObjectDirect, Pair15],
        (12, Some("fork-pos" | "fork-spo")) => &[Binary, Branch, BranchPrice, ObjectDirect, BranchCombined],
        _ => panic!(concat!(
            "reverse_bench rows.bin db probes rounds [frontier | forward off degree uniform adaptive",
            " | pruned off pruned uniform adaptive | envelope off pruned shared all",
            " | chain-spo flat optimal | chain-pos flat optimal",
            " | forkjoin-pos flat branch",
            " | local-pos/local-spo flat ternary free local0 toll64 local64",
            " | closure-pos/closure-spo flat ternary toll64 free toll64 toll512",
            " | ternary-pos/ternary-spo flat branch branch fixed priced priced",
            " | quotient-pos stable greedy packed1 lifted1 lifted3",
            " | aligned-pos flat flat signed signed signed signed",
            " | objects-pos/objects-spo flat flat objects objects objects signed-objects",
            " | paired-pos/paired-spo flat shift6 balanced shift12 objects shift15",
            " | fork-pos/fork-spo flat binary branch branch-price objects combined]"
        )),
    };
    for (i, arm) in variants.iter().enumerate() {
        assert!(!variants[..i].contains(arm), "duplicate study variant");
    }
    let from_images = args.len() >= 8;
    let forward = from_images && !args[5].ends_with("-pos");
    let frontier = args.len() > 5;
    let q: usize = args[3].parse().unwrap();
    let rounds: usize = args[4].parse().unwrap();
    assert!(q > 0 && rounds > 0 && (frontier || rounds.is_multiple_of(12)));
    production::set_cache_budget_mb(32).unwrap();
    let bytes = std::fs::read(&args[1]).unwrap();
    assert!(bytes.len().is_multiple_of(24));
    let rows: Vec<Triple> = bytes
        .as_chunks::<24>()
        .0
        .iter()
        .map(|t| {
            std::array::from_fn(|i| u64::from_le_bytes(t[i * 8..i * 8 + 8].try_into().unwrap()))
        })
        .collect();
    drop(bytes);
    assert!(rows.windows(2).all(|w| w[0] < w[1]) && rows.iter().flatten().all(|&x| x != 0));
    // The reference and one-direction controls always store (tail, key0, key1).
    // The actual relation and native adapter retain their canonical IDs.
    let rows = if forward {
        let mut transposed = rows;
        for row in &mut transposed {
            *row = [row[2], row[0], row[1]];
        }
        transposed.sort_unstable();
        transposed
    } else {
        rows
    };
    let groups = workload(&rows, q, frontier, forward);
    let image = if from_images {
        std::fs::read(&args[6]).unwrap()
    } else {
        let index = if frontier {
            Relation::construct(&rows, 0)
        } else {
            Relation::build(&rows)
        };
        let mut bytes = Vec::new();
        index.write(&mut bytes).unwrap();
        bytes
    };
    let lists = Postings::build(&rows);
    let succinct = Relation::open(&image).unwrap();
    let expanded = if from_images {
        Some(frontier::Study::images(
            &rows,
            &lists,
            &succinct,
            &args[7..],
            variants,
            forward,
        ))
    } else {
        frontier.then(|| frontier::Study::new(&rows, &lists))
    };
    let panel = Panel {
        native: Production::attach(&args[2]).unwrap(),
        order: if forward { SPO } else { POS },
        variants,
        succinct,
        lists,
        expanded,
    };
    let axis = if forward { "spo" } else { "pos" };
    println!("# triples={} succinct_bytes={} {axis}_only_allocated={} cache_mib=32 queries={q} rounds={rounds}",rows.len(),image.len(),panel.lists.bytes());
    drop(image);
    drop(rows);
    panel.exercise(&groups, rounds);
}

#[cfg(test)]
mod controls {
    use super::*;
    #[test]
    fn binary_and_galloping_match_independent_sets() {
        for a in 0..128u32 {
            let values = |mask: u32| {
                (0..7)
                    .filter_map(|i| (mask & (1 << i) != 0).then_some(i as u64 * 3))
                    .collect::<Vec<_>>()
            };
            let left = values(a);
            for x in 0..=21 {
                assert_eq!(gallop(&left, x), &left[left.partition_point(|&v| v < x)..]);
            }
            for b in 0..128u32 {
                let right = values(b);
                let expected = (a & b).count_ones() as u64;
                assert_eq!(common(&left, &right, false), expected);
                assert_eq!(common(&left, &right, true), expected);
            }
        }
    }
}

#[test]
fn both_control_axes_match_original_reference() {
    let mut rows: Vec<_> = (0..313).map(|i| [i * 7 % 97, i % 3, i % 101]).collect();
    rows.sort_unstable();
    let relation = Relation::construct(&rows, 0);
    for axis in [POS, SPO] {
        let mut view: Vec<_> = rows
            .iter()
            .map(|r| [r[axis[2]], r[axis[0]], r[axis[1]]])
            .collect();
        view.sort_unstable();
        let lists = Postings::build(&view);
        for group in workload(&view, 24, false, axis == SPO) {
            for (q, expected) in group.probes {
                assert_eq!(q.index(&relation, axis, &mut Work::default()), expected);
                assert_eq!(q.plain(&lists, true), expected);
            }
        }
    }
}
