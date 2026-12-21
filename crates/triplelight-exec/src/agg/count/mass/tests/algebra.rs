//! Cross-check complete short stars by constructing the bag of matches.
mod probes;

use super::super::*;
use crate::bgp::sorted_probe_tests::Triples;
use crate::model::{Perm, TripleBatch};
use crate::storage::{Dictionary, StorageError};
use crate::{Interrupt, QueryErrorKind};
use std::cell::Cell;
use triplelight_rdf::{Term, TermRef};

fn id(n: u64) -> Slot {
    Slot::Const(Some(TermId(n)))
}
fn outgoing(p: u64, g: u8) -> Spoke {
    Spoke::new([Slot::Var(0), id(p), Slot::Var(p as usize)], 0, g)
}
fn padded<T>(rows: Vec<T>) -> Vec<Option<T>> {
    if rows.is_empty() {
        vec![None]
    } else {
        rows.into_iter().map(Some).collect()
    }
}

fn check_probes(star: &Star<'_, impl Snapshot>, expected: u64) -> Work {
    let run = |mode| {
        let mut work = Work::default();
        let mass = route::count(star, mode, &mut work, &|| {});
        assert_eq!(mass.exact(), expected);
        work
    };
    let direct = run(Mode::Direct).probes();
    let extra = run(Mode::Exceptions).probes();
    run(Mode::Auto);
    run(Mode::Intersect);
    let combined = run(Mode::Union);
    let eager = run(Mode::Follow);
    probes::coupled(&combined, &eager);
    assert!(3 * eager.probes() <= 5 * direct);
    assert!(2 * eager.probes() <= 3 * extra);
    assert_eq!(run(Mode::Joined).probes(), combined.probes());
    if expected > 0 {
        assert_eq!(
            (combined.unions, combined.sources, combined.aliases),
            (1, 2, 0)
        );
        assert!(3 * combined.probes() <= 5 * direct);
        assert!(2 * combined.probes() <= 3 * extra);
    }
    let race = run(Mode::Race);
    let width = (star.mandatory.len() + star.optional.len()) as u128;
    assert!(race.probes() <= 2 * direct.min(extra) + width + 1);
    let winner = if race.exceptions > 0 { extra } else { direct };
    assert_eq!(race.probes() - race.abandoned, winner);
    race
}

#[test]
fn every_small_bag() {
    let roots = [1, u64::MAX];
    for state in 0..3u64.pow(6) {
        let mut facts = vec![[7, 11, 90], [7, 11, 91], [91, 12, 7], [92, 12, 7]];
        let mut separate = Vec::new();
        let mut together = Vec::new();
        for (i, root) in roots.into_iter().enumerate() {
            let witnesses = |j: u32| {
                (0..state / 3u64.pow(3 * i as u32 + j) % 3)
                    .map(|n| n + 90)
                    .collect::<Vec<_>>()
            };
            let a = witnesses(0);
            let b = witnesses(1);
            let c = witnesses(2);
            for &x in &a {
                facts.push([root, 10, x]);
            }
            for &x in &b {
                facts.push([root, 11, x]);
            }
            for &x in &c {
                facts.push([x, 12, root]);
            }
            for x in a {
                for y in padded(b.clone()) {
                    for z in padded(c.clone()) {
                        separate.push((root, x, y, z))
                    }
                }
                let pairs = b
                    .iter()
                    .flat_map(|&y| c.iter().map(move |&z| (y, z)))
                    .collect();
                for yz in padded(pairs) {
                    together.push((root, x, yz));
                }
            }
        }
        let graph = Triples::new(&facts);
        for (last, rows) in [(1, together.len()), (2, separate.len())] {
            let mandatory = [outgoing(10, 0)];
            let optional = [
                outgoing(11, 1),
                Spoke::new([Slot::Var(2), id(12), Slot::Var(0)], 0, last),
            ];
            let star = Star {
                graph: &graph,
                mandatory: &mandatory,
                optional: &optional,
            };
            check_probes(&star, rows as u64);
        }
    }
}

/// Each predicate has exactly one root. A virtual leaf range lets the
/// count reach the output boundary without enumerating its members.
struct Wide {
    sizes: [u64; 6],
    broken: Option<u64>,
}

impl Dictionary for Wide {
    fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> {
        unreachable!()
    }
    fn resolve(&self, _: TermId) -> Result<Term, StorageError> {
        unreachable!()
    }
    fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        unreachable!()
    }
}

impl Snapshot for Wide {
    fn scan<'a>(
        &'a self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        panic!("no triple materialization")
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        assert_eq!(perm, Perm::Pso);
        if self.broken == Some(prefix[0].0) && prefix.len() == 2 {
            return Err(StorageError::other("late count error"));
        }
        Ok(self.sizes[prefix[0].0 as usize])
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        Ok((self.count(perm, prefix)? != 0 && target.0 <= 1).then_some(TermId(1)))
    }
}

#[test]
fn overflow_survives_only_live_products() {
    let max = Mass::from(u64::MAX);
    assert_eq!(max.exact(), u64::MAX);
    assert_eq!(max.times(max).times(max).times(Mass::ZERO), Mass::ZERO);
    let huge = Wide {
        sizes: [0, 1, 1 << 32, 1 << 32, 0, 2],
        broken: None,
    };
    for mode in [
        Mode::Direct,
        Mode::Exceptions,
        Mode::Auto,
        Mode::Race,
        Mode::Intersect,
        Mode::Union,
        Mode::Joined,
        Mode::Follow,
    ] {
        let mandatory = [outgoing(1, 0), outgoing(1, 0)];
        let missing = [
            outgoing(2, 1),
            outgoing(3, 1),
            outgoing(4, 1),
            outgoing(5, 2),
        ];
        let run = |count: usize, optional: &[Spoke]| {
            route::count(
                &Star {
                    graph: &huge,
                    mandatory: &mandatory[..count],
                    optional,
                },
                mode,
                &mut Work::default(),
                &|| {},
            )
        };
        // The last zero annuls a product of 2^64 inside a single arm.
        for count in [1, 2] {
            assert_eq!(run(count, &missing).exact(), 2);
            let too_large = run(count, &missing[..2]);
            assert_eq!(too_large.times(Mass::ZERO).exact(), 0);
            let e = crate::catching_query_failure(|| Ok(too_large.exact())).unwrap_err();
            assert_eq!(e.kind, QueryErrorKind::Storage);
            assert!(e.to_string().contains("aggregate count overflow"));
        }
    }
}

#[test]
fn late_failure_or_interrupt_cannot_publish_a_partial_mass() {
    use crate::sparql::{NamedNodePattern, Query};
    let parsed = crate::parse_query(
        "SELECT * { ?k <urn:1> ?m OPTIONAL { ?k <urn:2> ?x } OPTIONAL { ?k <urn:3> ?y } }",
        Default::default(),
    )
    .unwrap();
    let Query::Select {
        pattern: GraphPattern::Project { inner, .. },
        ..
    } = parsed
    else {
        unreachable!()
    };
    let proof = Proof::recognize(&inner, |v| match v.as_str() {
        "k" => 0,
        "m" => 1,
        "x" => 2,
        _ => 3,
    })
    .unwrap();
    let compile = |p: &TriplePattern| {
        let NamedNodePattern::NamedNode(iri) = &p.predicate else {
            unreachable!()
        };
        let i = iri
            .as_str()
            .strip_prefix("urn:")
            .unwrap()
            .parse::<u64>()
            .unwrap();
        [Slot::Var(0), id(i), Slot::Var(i as usize)]
    };
    for mode in [
        Mode::Direct,
        Mode::Exceptions,
        Mode::Auto,
        Mode::Race,
        Mode::Intersect,
        Mode::Union,
        Mode::Joined,
        Mode::Follow,
    ] {
        for broken in [None, Some(3)] {
            let graph = Wide {
                sizes: [0, 1, 3, 2, 0, 0],
                broken,
            };
            let budget = MemoryBudget::new(4096).with_accounting();
            let interrupt = Interrupt::new();
            let calls = Cell::new(0);
            let e = crate::catching_query_failure(|| {
                let check = || {
                    calls.set(calls.get() + 1);
                    if broken.is_none() && calls.get() >= 3 {
                        interrupt.cancel();
                    }
                    interrupt.check();
                };
                Ok(execute(
                    &proof,
                    mode,
                    &graph,
                    Some(&budget),
                    compile,
                    &check,
                    &mut None,
                ))
            })
            .unwrap_err();
            assert_eq!(
                e.kind,
                if broken.is_some() {
                    QueryErrorKind::Storage
                } else {
                    QueryErrorKind::Cancelled
                }
            );
            assert_eq!(budget.used(), 0);
            assert!(budget.report().unwrap().unwound_bytes > 0);
        }
    }
}
