//! Read-only TripleLight execution over a single experimental ID relation.
//! Terms come from a separately verified, stripped dictionary directory.
//! No native ordered index is opened by this crate.
mod embedded;
mod http;
mod meter;
mod ordered;

pub use embedded::{Limits, run_ids, run_ids_measured, run_owned, run_owned_measured};
pub use http::serve;
use http::{entailment_arg, load};
use meter::Meter;
pub use meter::Totals;
pub use ordered::Windows;
use ordered::{Read, Relation};
use production::{
    Terms,
    contract::{Index, Work},
};
use std::{io, path::Path};
use triplelight::{
    model::{Perm, TermId, TripleBatch},
    rdf::{Term, TermRef},
    storage::{Dictionary, FrameAccess, Probe, Snapshot},
};

pub struct Bridge {
    terms: Terms,
    relation: Box<dyn Relation>,
    name: &'static str,
    metered: bool,
    startup: Work,
    meter: Option<Meter>,
    windows: Option<Windows>,
}

impl Bridge {
    /// A complete SPO pass is required before query access. It can warm
    /// candidate pages and is separate from every subsequent query.
    pub fn open<T: Index + Send + Sync + 'static>(
        index: T,
        directory: impl AsRef<Path>,
        receipt: &production::Receipt,
    ) -> io::Result<Self> {
        let terms = Terms::open(directory, receipt)?;
        let startup = terms.verify_relation(&index)?;
        Ok(Self {
            terms,
            relation: Box::new(index),
            name: T::NAME,
            metered: T::METERED,
            startup,
            meter: None,
            windows: None,
        })
    }

    /// Allow a path probe to retain bounded successor intervals after admission.
    pub fn with_windows(mut self, policy: Windows) -> Self {
        self.windows = Some(policy);
        self
    }

    pub fn name(&self) -> &'static str {
        self.name
    }
    pub fn metered(&self) -> bool {
        self.metered
    }
    pub fn startup(&self) -> Work {
        self.startup
    }
    pub fn rows(&self) -> u64 {
        self.terms.rows()
    }

    /// Diagnostics are opt-in only. Totals are shared across concurrent
    /// requests. Use serial requests when attributing work to one query.
    pub fn with_diagnostics(mut self) -> Self {
        self.meter = Some(Meter::default());
        self
    }
    pub fn totals(&self) -> Option<Totals> {
        self.meter.as_ref().map(Meter::totals)
    }
    pub fn dictionary_trace(&self) -> Option<[[u64; 5]; 2]> {
        self.terms.cache_trace()
    }

    fn read(&self, order: Perm) -> Read<'_> {
        Read {
            source: self.relation.as_ref(),
            meter: self.meter.as_ref(),
            rows: self.rows(),
            order,
        }
    }
}

impl Dictionary for Bridge {
    fn lookup(&self, term: &Term) -> io::Result<Option<TermId>> {
        self.terms.lookup(term)
    }
    fn resolve(&self, id: TermId) -> io::Result<Term> {
        self.terms.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> io::Result<()> {
        self.terms.with_term(id, f)
    }
    fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, TermRef<'_>)) -> io::Result<()> {
        self.terms.with_terms(ids, f)
    }
    fn iri_ids_in_text_order(&self) -> bool {
        self.terms.iri_ids_in_text_order()
    }
    fn literal_text_bound(&self, text: &str, strict: bool) -> io::Result<Option<TermId>> {
        self.terms.literal_text_bound(text, strict)
    }
}

impl Snapshot for Bridge {
    fn scan<'a>(
        &'a self,
        p: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a> {
        self.read(p).scan(prefix, TermId(0))
    }
    fn scan_from<'a>(
        &'a self,
        p: Perm,
        prefix: &[TermId],
        from: TermId,
    ) -> Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a> {
        self.read(p).scan(prefix, from)
    }
    fn count(&self, p: Perm, prefix: &[TermId]) -> io::Result<u64> {
        self.read(p).count(prefix)
    }
    fn seek(&self, p: Perm, prefix: &[TermId], lo: TermId) -> io::Result<Option<TermId>> {
        self.read(p).seek(prefix, lo)
    }
    fn probe(&self, p: Perm) -> Box<dyn Probe + '_> {
        Box::new(self.read(p))
    }

    fn frame_probe(
        &self,
        order: Perm,
        _: FrameAccess,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Box<dyn Probe + '_> {
        match self.windows {
            Some(policy) => policy.probe(self.read(order), reserve),
            None => self.probe(order),
        }
    }

    // Index::intersect may allocate the whole left input. With no
    // capability or admission guarantee in the common contract, leave
    // this optional optimization to the ordinary SPARQL execution path.
    fn intersect_tails(
        &self,
        _: &[(Perm, [TermId; 2])],
        _: &dyn Fn(),
        _: Option<&mut dyn FnMut(TermId)>,
    ) -> io::Result<Option<u64>> {
        if let Some(meter) = &self.meter {
            meter.refuse();
        }
        Ok(None)
    }
}

impl Probe for Read<'_> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        Read::count(self, prefix)
    }
    fn seek(&mut self, prefix: &[TermId], lo: TermId) -> io::Result<Option<TermId>> {
        Read::seek(self, prefix, lo)
    }
    fn visit(&mut self, prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> io::Result<()> {
        self.tail(prefix, emit)
    }
}
