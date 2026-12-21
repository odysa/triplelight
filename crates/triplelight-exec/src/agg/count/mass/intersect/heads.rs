//! The minimum of the current ordered posting heads is the next key
//! that can supply an extra OPTIONAL copy. Use each aligned posting
//! degree once, including when a predicate occurs several times.
use super::{Lookahead, Mass, Read, Star, TermId, Work};
use crate::storage::Snapshot;
use crate::{UNBOUND, storage_failure};

enum Head {
    Guard,
    InitialRead,
    Alias(usize),
    Pending(TermId),
    Exhausted,
    Degree(u64),
    Ready(u64),
}

pub(super) struct Heads(Vec<Head>);

impl Heads {
    pub(super) fn bytes(width: usize) -> u64 {
        // Shape recognition caps width at MAX_ATOMS.
        (width * size_of::<Head>()) as u64
    }

    pub(super) fn new<S: Snapshot + ?Sized>(
        star: &Star<'_, S>,
        work: &mut Work,
        defer: bool,
    ) -> Self {
        let mut start_with_read = false;
        let mut heads = Vec::with_capacity(star.optional.len());
        for (i, s) in star.optional.iter().enumerate() {
            let state = if !s.can_repeat() {
                Head::Guard
            } else if let Some(j) = star.optional[..i]
                .iter()
                .position(|other| s.same_posting(*other))
            {
                work.aliases += 1;
                Head::Alias(j)
            } else {
                work.sources += 1;
                // Alternate only distinct, resolved physical postings.
                // The first one starts with an ordered seek.
                let point = start_with_read;
                start_with_read = !start_with_read;
                if defer && point {
                    Head::InitialRead
                } else {
                    Head::Pending(UNBOUND)
                }
            };
            heads.push(state);
        }
        work.unions += 1;
        Self(heads)
    }

    pub(super) fn seek<S: Snapshot + ?Sized>(
        &mut self,
        star: &Star<'_, S>,
        target: TermId,
        live: bool,
        next: &mut Lookahead,
        work: &mut Work,
        check: &dyn Fn(),
    ) -> Option<TermId> {
        let mut first = None;
        let mut revisit = false;
        for (head, spoke) in self.0.iter_mut().zip(star.optional) {
            // A stored degree belongs to the previous consumed key.
            let matched = matches!(head, Head::Degree(_) | Head::InitialRead);
            if matched || matches!(head, Head::Pending(k) if *k < target) {
                if matches!(head, Head::Pending(k) if *k != UNBOUND) {
                    next.grant(1, work);
                }
                check();
                if live {
                    if matches!(head, Head::InitialRead) {
                        work.initial_reads += 1;
                    }
                    match next.point(matched, work, |work| spoke.degree(star.graph, target, work)) {
                        Read::Degree(n) => {
                            *head = Head::Ready(n);
                            first = Some(target);
                            continue;
                        }
                        Read::Absent => {
                            // Zero is known at this key only. An unrelated
                            // high head cannot certify any later gap.
                            *head = Head::Pending(UNBOUND);
                            revisit = true;
                            continue;
                        }
                        Read::Seek => {}
                    }
                }
                *head = spoke
                    .seek(star.graph, target, work)
                    .map_or(Head::Exhausted, Head::Pending);
            }
            if let Head::Pending(k) = *head {
                first = Some(first.map_or(k, |v: TermId| v.min(k)));
            }
        }
        if revisit && first != Some(target) {
            // Revisit at the next live key even when every other
            // posting is exhausted or already positioned above it.
            Some(UNBOUND)
        } else {
            first
        }
    }

    pub(super) fn correction<S: Snapshot + ?Sized>(
        &mut self,
        star: &Star<'_, S>,
        key: TermId,
        weight: Option<Mass>,
        next: &mut Lookahead,
        work: &mut Work,
    ) -> Mass {
        let mut repeated = false;
        let mut aligned = 0;
        for (head, spoke) in self.0.iter_mut().zip(star.optional) {
            let n = match *head {
                Head::Pending(k) if k == key => spoke.degree(star.graph, key, work),
                Head::Ready(n) => n,
                _ => continue,
            };
            if n == 0 {
                storage_failure(std::io::Error::other("empty union source after root seek"))
            }
            *head = Head::Degree(n);
            aligned += 1;
            if n > 1 {
                work.repeated += 1;
                repeated = true;
            }
        }
        // One mandatory seek serves every aligned posting. Reserve the
        // final collision for the case with no terminal optional seek.
        if key.0 != u64::MAX {
            next.grant(aligned - 1, work);
        }
        if !repeated {
            return Mass::ZERO;
        }
        if weight.is_some() {
            next.grant(1, work);
        }
        let weight = weight.unwrap_or_else(|| star.weight(key, None, work));
        let multiplier = star.groups(|i, spoke| {
            let head = match self.0[i] {
                Head::Alias(j) => &self.0[j],
                ref head => head,
            };
            Some(match *head {
                Head::Guard => spoke.degree(star.graph, key, work),
                Head::Degree(n) => n,
                Head::Pending(_) | Head::Exhausted => 0,
                Head::Alias(_) | Head::Ready(_) | Head::InitialRead => {
                    unreachable!("unresolved posting state")
                }
            })
        });
        Star::<S>::excess(weight, multiplier, work)
    }
}
