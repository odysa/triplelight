//! Validate the work bound against calls observed at the snapshot boundary.
mod defer;
mod follow;
mod intersection;
mod joined;
mod union;

use super::*;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

pub(super) fn coupled(ordered: &Work, eager: &Work) {
    assert_eq!(ordered.seeks, eager.seeks + eager.point_hits);
    assert_eq!(
        ordered.counts + eager.point_reads,
        eager.counts + eager.point_hits
    );
    assert_eq!(
        (ordered.meetings, ordered.repeated, ordered.corrections),
        (eager.meetings, eager.repeated, eager.corrections)
    );
    assert_eq!(
        (ordered.live, ordered.base_probes),
        (eager.live, eager.base_probes)
    );
    if eager.joined == 0 {
        assert!(eager.point_reads <= eager.credits + 2 * eager.point_hits);
    }
}

struct Meter {
    facts: Triples,
    counts: AtomicU64,
    seeks: AtomicU64,
    fail: Option<u64>,
}

impl Meter {
    fn new(facts: &[[u64; 3]]) -> Self {
        Self {
            facts: Triples::new(facts),
            counts: AtomicU64::new(0),
            seeks: AtomicU64::new(0),
            fail: None,
        }
    }
    fn tick(&self, counter: &AtomicU64) -> Result<(), StorageError> {
        counter.fetch_add(1, Relaxed);
        if self.fail == Some(self.counts.load(Relaxed) + self.seeks.load(Relaxed)) {
            return Err(StorageError::other("failed speculative call"));
        }
        Ok(())
    }
    fn match_log(&self, work: &Work) {
        assert_eq!(work.seeks, u128::from(self.seeks.swap(0, Relaxed)));
        assert_eq!(work.counts, u128::from(self.counts.swap(0, Relaxed)));
    }
}
impl Dictionary for Meter {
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
impl Snapshot for Meter {
    fn scan<'a>(
        &'a self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        panic!("the race must use the same probes as forced arms")
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.tick(&self.counts)?;
        self.facts.count(perm, prefix)
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.tick(&self.seeks)?;
        self.facts.seek(perm, prefix, target)
    }
    fn intersect_tails(
        &self,
        lists: &[(Perm, [TermId; 2])],
        check: &dyn Fn(),
        mut emit: Option<&mut dyn FnMut(TermId)>,
    ) -> Result<Option<u64>, StorageError> {
        let [(perm, prefix), others @ ..] = lists else {
            return Ok(None);
        };
        let mut count = 0;
        for batch in self.facts.scan(*perm, prefix) {
            for &key in &batch?.cols[2] {
                check();
                if others
                    .iter()
                    .all(|(p, [a, b])| self.facts.count(*p, &[*a, *b, key]).unwrap() == 1)
                {
                    if let Some(visit) = &mut emit {
                        visit(key);
                    }
                    count += 1;
                }
            }
        }
        Ok(Some(count))
    }
}

#[test]
fn dense_sparse_and_disjoint_sources_across_all_widths() {
    let mut winners = [0; 2];
    for width in 2..=MAX_ATOMS {
        for base in 1..=2.min(width - 1) {
            for family in 0..5 {
                let mut facts = Vec::new();
                let mut expected = 0u64;
                for k in 1..=23 {
                    let degree = 1 + k % 3;
                    for i in 0..degree {
                        facts.push([k, 10, 100 + i]);
                    }
                    if k % 2 == 0 {
                        facts.push([k, 11, 51]);
                    }
                    let n = match family {
                        0 => 0,
                        1 => u64::from(k == 22) * 2,
                        2 => 2,
                        3 => u64::from(k % 2 == 1) * 2,
                        _ => k % 3,
                    };
                    for i in 0..n {
                        facts.push([k, 12, 100 + i]);
                    }
                    if base == 1 || k % 2 == 0 {
                        expected += degree * n.max(1).pow((width - base) as u32);
                    }
                }
                facts.extend([[99, 12, 101], [99, 12, 102]]);
                let graph = Meter::new(&facts);
                let mandatory = [
                    outgoing(10, 0),
                    Spoke::new([Slot::Var(0), id(11), id(51)], 0, 0),
                ];
                let optional: Vec<_> = (base..width)
                    .map(|i| {
                        Spoke::new(
                            [Slot::Var(0), id(12), Slot::Var(20 + i)],
                            0,
                            (i + 1 - base) as u8,
                        )
                    })
                    .collect();
                let star = Star {
                    graph: &graph,
                    mandatory: &mandatory[..base],
                    optional: &optional,
                };
                let run = |mode| {
                    let mut work = Work::default();
                    assert_eq!(
                        route::count(&star, mode, &mut work, &|| {}).exact(),
                        expected
                    );
                    graph.match_log(&work);
                    work
                };
                let direct = run(Mode::Direct).probes();
                let extra = run(Mode::Exceptions).probes();
                let race = run(Mode::Race);
                let combined = run(Mode::Union);
                let joined = run(Mode::Joined);
                let eager = run(Mode::Follow);
                coupled(&joined, &eager);
                assert!(2 * eager.probes() <= 3 * extra);
                if base == 2 {
                    assert!(6 * eager.probes() <= 7 * joined.probes());
                }
                if base == 2 {
                    assert_eq!((joined.joined, joined.live), (1, 11));
                    assert!(joined.probes() <= extra);
                    if width >= 4 {
                        assert!(joined.probes() <= direct);
                    } else {
                        assert!(3 * joined.probes() <= 4 * direct);
                    }
                } else {
                    assert_eq!(joined.probes(), combined.probes());
                }
                if base == 1 && width > 2 {
                    assert_eq!(
                        (combined.unions, combined.sources, combined.aliases),
                        (1, 1, width - 2)
                    );
                    assert!(combined.probes() <= direct);
                    assert!(2 * combined.probes() <= 3 * extra);
                } else {
                    assert_eq!(combined.unions, 0);
                }
                assert_eq!(race.races, 1);
                winners[race.exceptions] += 1;
                assert!(race.probes() <= 2 * direct.min(extra) + width as u128 + 1);
                assert_eq!(
                    race.probes() - race.abandoned,
                    if race.exceptions > 0 { extra } else { direct }
                );
            }
        }
    }
    assert!(winners.iter().all(|&n| n > 0));
}

#[test]
fn neither_failed_prefix_can_be_rescued_by_the_other_route() {
    let mut facts: Vec<_> = (1..=40).map(|k| [k, 10, 100]).collect();
    facts.extend([[1, 11, 91], [1, 11, 92], [2, 11, 93]]);
    let star = |graph: &Meter| {
        let mandatory = [outgoing(10, 0)];
        let optional = [outgoing(11, 1)];
        let mut work = Work::default();
        let answer = route::count(
            &Star {
                graph,
                mandatory: &mandatory,
                optional: &optional,
            },
            Mode::Race,
            &mut work,
            &|| {},
        );
        (answer.exact(), work)
    };
    let meter = Meter::new(&facts);
    let (answer, work) = star(&meter);
    meter.match_log(&work);
    assert_eq!(answer, 41);
    assert_eq!(work.exceptions, 1);
    assert!(work.abandoned > 0);
    for i in 1..=work.probes() {
        let mut graph = Meter::new(&facts);
        graph.fail = Some(i as u64);
        let result = crate::catching_query_failure(|| Ok(star(&graph).0));
        assert_eq!(result.unwrap_err().kind, QueryErrorKind::Storage);
    }
}
