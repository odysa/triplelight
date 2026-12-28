//! Both grouped probes and weighted preimages speculate on ordered
//! postings. No input cursor can be advanced after a refusal.
use crate::{
    model::TermId,
    path::physical::Scope,
    storage::{Probe, Snapshot, StorageError},
    storage_failure,
};

// Bound the borrowed syntax before resolving IDs or constructing an
// owned expression. One negated property set can contain arbitrarily
// many names, and none of these three reducers accepts such a set.
pub(super) fn eligible(
    path: &crate::path::Ppe,
    first: Option<&crate::sparql::GraphPattern>,
) -> bool {
    use crate::path::Ppe;

    fn visit(p: &Ppe, left: &mut usize) -> bool {
        if *left == 0 {
            return false;
        }
        *left -= 1;
        match p {
            Ppe::NamedNode(_) => true,
            Ppe::NegatedPropertySet(_) => false,
            Ppe::Reverse(q) | Ppe::ZeroOrMore(q) | Ppe::OneOrMore(q) | Ppe::ZeroOrOne(q) => {
                visit(q, left)
            }
            Ppe::Sequence(a, b) | Ppe::Alternative(a, b) => visit(a, left) && visit(b, left),
        }
    }

    let mut left = 128;
    visit(path, &mut left)
        && match first {
            None => true,
            Some(crate::sparql::GraphPattern::Path { path, .. }) => visit(path, &mut left),
            Some(_) => false,
        }
}

// Count empty and terminal requests too. A high-degree posting can decline
// halfway through. Storage errors and cancellation are never declines.
pub(super) fn posting<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    probe: &mut dyn Probe,
    prefix: [TermId; 2],
    work: &mut usize,
    mut emit: impl FnMut(TermId) -> Option<()>,
) -> Option<()> {
    let mut from = TermId(1);
    let mut previous = None;
    loop {
        *work = work.checked_sub(1)?;
        if work.is_multiple_of(128) {
            scope.check()
        }
        let cached = previous.and_then(|id| probe.next_in_frame(&prefix, id));
        let Some(y) = cached.unwrap_or_else(|| {
            probe
                .seek(&prefix, from)
                .unwrap_or_else(|e| storage_failure(e))
        }) else {
            break;
        };
        if y < from {
            storage_failure(StorageError::other("nonmonotone path posting"));
        }
        emit(y)?;
        let Some(next) = y.0.checked_add(1) else {
            break;
        };
        from = TermId(next);
        previous = Some(y);
    }
    Some(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{MemoryBudget, bgp::sorted_probe_tests::Triples};

    #[test]
    fn bound_syntax_before_dictionary_work() {
        use crate::path::Ppe;
        use triplelight_rdf::NamedNode;

        let name = NamedNode::new_unchecked("urn:test");
        let mut p = Ppe::NamedNode(name.clone());
        for _ in 0..127 {
            p = Ppe::Reverse(Box::new(p));
        }
        assert!(eligible(&p, None));
        assert!(!eligible(&Ppe::ZeroOrMore(Box::new(p)), None));
        let nested = Ppe::Alternative(
            Box::new(Ppe::NamedNode(name.clone())),
            Box::new(Ppe::NegatedPropertySet(vec![name; 512])),
        );
        assert!(!eligible(&nested, None));
    }

    struct Count {
        seeks: usize,
        next: usize,
    }

    impl Probe for Count {
        fn count(&mut self, _: &[TermId]) -> Result<u64, StorageError> {
            unreachable!()
        }

        fn seek(&mut self, _: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            self.seeks += 1;
            Ok(Some(target))
        }

        fn next_in_frame(&mut self, _: &[TermId; 2], id: TermId) -> Option<Option<TermId>> {
            self.next += 1;
            Some(Some(TermId(id.0 + 1)))
        }
    }

    #[test]
    fn check_remaining_work_before_touching_a_resident_frame() {
        let graph = Triples::new(&[]);
        let scope = Scope {
            graph: &graph,
            budget: None,
            interrupt: None,
        };
        for steps in 0usize..7 {
            let mut probe = Count { seeks: 0, next: 0 };
            let mut calls = 0;
            let mut left = steps;
            let result = posting(&scope, &mut probe, [TermId(9); 2], &mut left, |_| {
                calls += 1;
                Some(())
            });
            assert!(result.is_none());
            assert_eq!((calls, left), (steps, 0));
            assert_eq!(probe.seeks, usize::from(steps > 0));
            assert_eq!(probe.next, steps.saturating_sub(1));
        }
    }

    #[test]
    fn non_power_of_two_limit_caps_retained_capacity() {
        let graph = Triples::new(&[]);
        let budget = MemoryBudget::new(1 << 10).with_accounting();
        let scope = Scope {
            graph: &graph,
            budget: Some(&budget),
            interrupt: None,
        };
        let mut buffer = scope.list::<u64>(8);
        for i in 0..9 {
            assert!(buffer.stage_bounded(9, || i).is_some());
            assert!(buffer.values.capacity() <= 9);
        }
        assert_eq!(buffer.values.capacity(), 9);
        assert_eq!(budget.used(), 72);
        assert!(buffer.stage_bounded(9, || panic!("past limit")).is_none());
        assert_eq!(buffer.len(), 9);
        drop(buffer);
        assert_eq!(budget.used(), 0);
    }
}
