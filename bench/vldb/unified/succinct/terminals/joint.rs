//! Price every admitted whole-object prefix jointly with every residual
//! transposition plan. During this experiment the residual object alphabet
//! keeps its original ordinals, so removing an object never renumbers others.
mod loss;
mod support;
#[cfg(test)]
mod tests;

use super::super::{
    bands::Bands,
    bits::{width, Bits},
    codes::{Direct, MAX_SLOTS},
};
use super::{members::Form, Pair, Policy, Terminals};
use crate::contract::Triple;
use loss::Counts;
use std::collections::HashMap;
use support::Set;

type Key = (Pair, usize);

enum Goal {
    LongestUnder(u32),
    AuditRows(usize),
}

impl Goal {
    fn parse(value: &str) -> Option<Self> {
        if let Some(rows) = value.strip_prefix("rows:") {
            Some(Self::AuditRows(rows.parse().ok()?))
        } else {
            Some(Self::LongestUnder(value.parse().ok()?))
        }
    }
}

pub(super) struct Mode {
    goal: Goal,
    pruned: bool,
    trace: bool,
}

impl Mode {
    pub(super) fn active(policy: Policy, chain: &str, budget: usize) -> Option<Self> {
        if !matches!(policy, Policy::Priced) || chain != "optimal" {
            return None;
        }
        let goal = Goal::parse(&std::env::var("TL_SUCCINCT_JOINT").ok()?)?;
        let pruned = match std::env::var("TL_SUCCINCT_DIRECTORY").as_deref() {
            Ok("pruned") if budget <= 256 => true,
            Ok("off") | Err(_) => false,
            _ => return None,
        };
        Some(Self {
            goal,
            pruned,
            trace: std::env::var("TL_SUCCINCT_TRACE_CHOICE").as_deref() == Ok("1"),
        })
    }
}

struct Roles {
    counts: Counts,
    subjects: Vec<Set>,
    predicates: Vec<Set>,
    selected: Vec<Set>,
    objects: Set,
}

impl Roles {
    fn measure(input: &[Triple], ids: &[u64], rank: &HashMap<u64, usize>) -> Self {
        let k = rank.len();
        let direct = if Direct::enabled("plan") {
            Direct::prepare(ids)
        } else {
            None
        };
        let by_code = direct
            .as_ref()
            .filter(|_| ids.len() <= MAX_SLOTS)
            .map(|table| {
                let mut ranks = vec![u16::try_from(k).unwrap(); ids.len()];
                for (&id, &r) in rank {
                    ranks[table.get(id)] = u16::try_from(r).unwrap();
                }
                ranks
            });
        let mut counts = Counts::new(width(ids.len()), k);
        let mut subjects = vec![Set::default(); k + 1];
        let mut selected = vec![Set::default(); k + 1];
        let mut last_predicate = HashMap::new();
        for subject in input.chunk_by(|a, b| a[0] == b[0]) {
            let (mut first, mut last) = (k, 0);
            for row in subject.chunk_by(|a, b| a[1] == b[1]) {
                let mut survives = 0;
                for duplicates in row.chunk_by(|a, b| a[2] == b[2]) {
                    let id = duplicates[0][2];
                    let code = match &direct {
                        Some(table) => table.get(id),
                        None => ids.binary_search(&id).unwrap(),
                    };
                    let r = match &by_code {
                        Some(ranks) => ranks[code] as usize,
                        None => rank.get(&id).copied().unwrap_or(k),
                    };
                    counts.push(code, r);
                    first = first.min(r);
                    survives = survives.max(r);
                }
                counts.end_row();
                last = last.max(survives);
                let prior = last_predicate.entry(row[0][1]).or_insert(0);
                *prior = survives.max(*prior);
            }
            let s = subject[0][0];
            subjects[last].add(s);
            selected[first].add(s);
        }
        let mut predicates = vec![Set::default(); k + 1];
        for (p, last) in last_predicate {
            predicates[last].add(p);
        }
        let mut objects = Set::default();
        for &id in ids {
            objects.add(id);
        }
        Self {
            counts,
            subjects: Set::residual(subjects),
            predicates: Set::residual(predicates),
            selected,
            objects,
        }
    }
}

#[derive(Clone, Copy)]
struct Candidate {
    prefix: usize,
    support: usize,
    edges: usize,
    cuts: u64,
    bytes: u128,
}

struct Plans {
    keys: Vec<Key>,
    options: Vec<Candidate>,
}

fn side(keys: &[Key], subjects: Set, pruned: bool) -> u128 {
    if keys.is_empty() {
        return 0;
    }
    let mut total = 16 + subjects.bytes();
    for &(_, degree) in keys {
        total += 24 + 8 * Form::best(subjects.n, degree).0 as u128;
    }
    if pruned && keys.len() >= 4 && keys.iter().all(|k| k.0[1] == keys[0].0[1]) {
        // At most 256 rows implies at most 256 distinct positive degrees.
        total += 8 * subjects.n.div_ceil(8) as u128;
    }
    total
}

impl Plans {
    fn new(input: &[Triple], ids: &[u64], mut keys: Vec<Key>, pruned: bool) -> Self {
        let mut degrees = HashMap::new();
        for &([o, _], count) in &keys {
            *degrees.entry(o).or_insert(0usize) += count;
        }
        let mut labels: Vec<_> = degrees.into_iter().collect();
        labels.sort_unstable_by_key(|&(o, d)| (std::cmp::Reverse(d), o));
        let rank: HashMap<_, _> = labels
            .into_iter()
            .enumerate()
            .map(|(i, (o, _))| (o, i))
            .collect();
        keys.sort_unstable_by_key(|&([o, p], _)| (rank[&o], p));
        let Roles {
            counts,
            subjects,
            predicates,
            selected,
            objects,
        } = Roles::measure(input, ids, &rank);
        let mut support = Set::default();
        let mut options = Vec::with_capacity(rank.len() + 1);
        let mut end = 0;
        counts.sweep(|prefix, lengths| {
            if prefix > 0 {
                support.merge(selected[prefix - 1]);
            }
            while end < keys.len() && rank[&keys[end].0[0]] < prefix {
                end += 1;
            }
            let n = lengths[0];
            // Existing images cap alphabet size by the number of edges.
            // Empty residuals discard all roles. Skip other unencodable plans.
            if n != 0 && n < objects.n {
                return;
            }
            let groups = *lengths.last().unwrap();
            let alphabet = if n == 0 { Set::default() } else { objects };
            let roles = subjects[prefix].bytes() + predicates[prefix].bytes() + alphabet.bytes();
            let sp = Bits::stream_bytes(groups) * (1 + width(predicates[prefix].n) as u128);
            let (chain, cuts) = Bands::quote(lengths);
            let bytes = 32 + roles + sp + chain + side(&keys[..end], support, pruned);
            options.push(Candidate {
                prefix: end,
                support: support.n,
                edges: n,
                cuts,
                bytes,
            });
        });
        Self { keys, options }
    }

    fn choose(&self, mode: Mode) -> Candidate {
        let selected = match mode.goal {
            Goal::LongestUnder(extra) => {
                let minimum = self.options.iter().map(|p| p.bytes).min().unwrap();
                let limit = minimum + minimum * u128::from(extra) / 100;
                *self
                    .options
                    .iter()
                    .rev()
                    .find(|p| p.bytes <= limit)
                    .unwrap()
            }
            Goal::AuditRows(rows) => *self
                .options
                .iter()
                .find(|p| p.prefix == rows)
                .expect("ineligible audited whole-object prefix"),
        };
        if mode.trace {
            for c in &self.options {
                eprintln!(
                    "choice rows={} support={} residual={} mask={} bytes={} selected={}",
                    c.prefix,
                    c.support,
                    c.edges,
                    c.cuts,
                    c.bytes,
                    usize::from(c.prefix == selected.prefix)
                );
            }
        }
        selected
    }

    fn keys(&self, choice: Candidate) -> Vec<Key> {
        let mut keys = self.keys[..choice.prefix].to_vec();
        keys.sort_unstable();
        keys
    }
}

pub(super) fn build(
    input: &[Triple],
    objects: &mut Vec<u64>,
    budget: usize,
    mode: Mode,
) -> (Option<Terminals>, Vec<u64>, Option<u128>) {
    let (keys, _) = Policy::Priced.choose(input, budget, Some(objects));
    objects.dedup();
    // With no choices, materialize the sole graph immediately unless
    // diagnostics require its independently predicted cost.
    if keys.is_empty()
        && !mode.trace
        && Direct::enabled("plan")
        && !matches!(mode.goal, Goal::AuditRows(_))
    {
        return (None, Vec::new(), None);
    }
    let plans = Plans::new(input, objects, keys, mode.pruned);
    let choice = plans.choose(mode);
    let keys = plans.keys(choice);
    if choice.edges == 0 {
        objects.clear();
    }
    drop(plans);
    let (leaves, removed) = Terminals::materialize(input, keys, choice.support, true);
    (leaves, removed, Some(choice.bytes))
}
