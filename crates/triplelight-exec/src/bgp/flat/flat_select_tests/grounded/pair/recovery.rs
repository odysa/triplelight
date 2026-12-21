//! A reader with one triple per batch, empty interleaving pages and an
//! arbitrarily inflated capacity on one page. Seeks use the same data.
use super::*;
use crate::model::TripleBatch;
use triplelight_rdf::{Term, TermRef};

pub(super) struct Paged {
    pub(super) base: Triples,
    inflated: Option<(usize, usize)>,
}

impl Paged {
    pub(super) fn new(data: &[[u64; 3]]) -> Self {
        Self {
            base: Triples::new(data),
            inflated: None,
        }
    }

    pub(super) fn plan<'a>(&'a self, budget: &'a MemoryBudget) -> Bgp<'a, Self> {
        Bgp {
            snap: self,
            w: 3,
            budget: Some(budget),
            interrupt: None,
            sorted_probe: false,
            ranges: None,
        }
    }
}

impl Dictionary for Paged {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        self.base.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.base.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.base.with_term(id, f)
    }
}

impl Snapshot for Paged {
    fn scan<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        let data = self.base.scan(perm, prefix).next().unwrap().unwrap();
        let batches = (0..data.len()).flat_map(move |i| {
            let capacity = self.inflated.filter(|(j, _)| *j == i).map_or(1, |(_, n)| n);
            let cols = std::array::from_fn(|k| {
                let mut ids = Vec::with_capacity(capacity);
                ids.push(data.cols[k][i]);
                ids
            });
            [Ok(TripleBatch::default()), Ok(TripleBatch { cols })]
        });
        Box::new(batches)
    }

    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.base.count(perm, prefix)
    }

    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.base.seek(perm, prefix, target)
    }
}

pub(super) fn exercise() {
    ceiling_and_refusal();
    repeated_probes();
}

fn ceiling_and_refusal() {
    let top = u64::MAX;
    let edges = [
        [1, 10, 2],
        [1, 10, 3],
        [1, 10, top],
        [2, 10, 2],
        [2, 10, 4],
        [top, 10, 2],
        [top, 10, top],
        [2, 11, 100],
        [3, 11, 101],
        [4, 11, 102],
        [top, 11, top],
    ];
    let expected = [100, 101, top, 100, 102, 100, top];
    // 95 is one byte short of the first batch plus template. 143 is
    // one short after a prior survivor. A 144-byte batch on the third
    // prefix ties the original live input and needs no failed charge.
    for (inflated, limit, refusals, resumed) in [
        (Some((0, 3)), 95, 1, 7),
        (Some((1, 4)), 143, 1, 6),
        (Some((2, 6)), 4096, 0, 5),
        (None, 4096, 0, 0),
    ] {
        let snap = Paged {
            inflated,
            ..Paged::new(&edges)
        };
        let budget = MemoryBudget::new(limit).with_accounting();
        let plan = snap.plan(&budget);
        let mut trace = plan_trace::Trace::new(&[], 1);
        let mut seen = Vec::new();
        let mut choice: Option<Selection<'_>> = Some((
            2,
            Box::new(|x| {
                seen.push(x.0);
                limit >= 4096 || seen.len() == 1
            }),
        ));
        let out = plan
            .select_pair(
                &patterns(),
                [0, 1],
                &mut vec![UNBOUND; 3],
                &plain(),
                &mut choice,
                Some(&mut trace),
            )
            .unwrap();
        drop(choice);
        assert_eq!(seen, expected);
        let n = if limit >= 4096 { 7 } else { 1 };
        let rows: Vec<_> = edges[..n]
            .iter()
            .zip(expected)
            .flat_map(|(e, t)| [e[0], e[2], t].map(TermId))
            .collect();
        assert_eq!(out, rows);
        assert_eq!(budget.used(), 0);
        assert_eq!(budget.report().unwrap().refusals, refusals);
        let (_, lines) = plan_trace::capture(|| trace.finish("test", n));
        assert!(
            lines[0].contains(&format!("selection_resumed={resumed} ")),
            "{lines:?}"
        );
    }
}

fn repeated_probes() {
    // A highly nonselective join can still have a large output. Repeated
    // middle IDs must cause exactly the same test calls as before.
    let mut data: Vec<_> = (1..=97).map(|s| [s, 10, 500]).collect();
    data.extend((600..643).map(|o| [500, 11, o]));
    for keep in [true, false] {
        let snap = Paged::new(&data);
        let budget = MemoryBudget::new(1 << 20).with_accounting();
        let plan = snap.plan(&budget);
        let mut calls = Vec::new();
        let mut test: Option<Selection<'_>> = Some((
            2,
            Box::new(|x| {
                calls.push(x);
                keep
            }),
        ));
        let out = plan
            .select_pair(
                &patterns(),
                [0, 1],
                &mut vec![UNBOUND; 3],
                &plain(),
                &mut test,
                None,
            )
            .unwrap();
        drop(test);
        let stock_budget = MemoryBudget::new(1 << 20).with_accounting();
        let prior = bgp(&snap.base, Some(&stock_budget));
        let prefix = prior.extend(&patterns()[0], &[UNBOUND; 3]);
        let mut original = Vec::new();
        let mut test: Option<Selection<'_>> = Some((
            2,
            Box::new(|x| {
                original.push(x);
                keep
            }),
        ));
        let expected = prior
            .extend_selected(
                &patterns()[1],
                &prefix,
                &std::collections::HashSet::from([0, 1]),
                &mut test,
            )
            .unwrap();
        drop(test);
        assert_eq!(calls.len(), 97 * 43);
        assert_eq!(calls, original);
        assert_eq!(out, expected);
        assert_eq!(out.len(), if keep { 97 * 43 * 3 } else { 0 });
        assert_eq!((budget.used(), stock_budget.used()), (0, 0));
        assert_eq!(
            stock_budget.report().unwrap().peak_reserved_bytes
                - budget.report().unwrap().peak_reserved_bytes,
            (97 - 2) * 24
        );
    }
}
