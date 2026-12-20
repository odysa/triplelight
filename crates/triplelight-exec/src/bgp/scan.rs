//! Project one index scan incrementally, preserving its order and bag
//! multiplicities even when the projection omits a key column.
use crate::{Ctx, GraphPattern, IdSolutions, Perm, Slot, Snapshot, TermId, Variable, model::TripleBatch};
use std::io;

pub(crate) struct Projection {
    perm: Perm,
    prefix: Vec<TermId>,
    vars: Vec<Variable>,
    columns: Vec<usize>,
    rows: u64,
}

impl Projection {
    /// A single direct scan with no filters or repeated variables has
    /// exactly one output per matching triple. A result that already fits
    /// the consumer's first window stays on its existing eager path.
    pub(crate) fn plan<S: Snapshot>(ctx: &Ctx<'_, S>, pattern: &GraphPattern, window: usize) -> Option<Self> {
        let GraphPattern::Project { inner, variables } = pattern else { return None };
        let GraphPattern::Bgp { patterns } = inner.as_ref() else { return None };
        let [t] = patterns.as_slice() else { return None };
        #[cfg(feature = "rdf-12")]
        if crate::triple_term::has_triple_term(t) { return None }
        if ctx.data.get().is_some() || variables.is_empty() || variables.len() > 3 { return None }
        let slots = ctx.slots(t);
        if !crate::pattern::no_repeated_var(&slots) || slots.contains(&Slot::Const(None)) { return None }
        let fixed = slots.map(|s| if let Slot::Const(c) = s { c } else { None });
        // On a four-index store the only derived choice is SOP with
        // both s and o fixed, a direct remap to OSP without regrouping.
        let (perm, prefix, n) = super::choose_perm(&fixed);
        let columns = variables.iter().map(|v| {
            perm.order().iter().position(|&i| slots[i] == Slot::Var(ctx.var(v)))
        }).collect::<Option<Vec<_>>>()?;
        let rows = ctx.count(perm, &prefix[..n]);
        if rows <= window as u64 { return None }
        Some(Self { perm, prefix: prefix[..n].to_vec(), vars: variables.clone(), columns, rows })
    }

    pub(crate) fn open(self, snap: &impl Snapshot) -> Cursor<'_> {
        Cursor {
            input: snap.scan(self.perm, &self.prefix),
            columns: self.columns,
            remaining: self.rows,
            batch: Default::default(),
            offset: 0,
            output: IdSolutions { vars: self.vars, ids: Vec::new(), scratch: Default::default(), rows: 0 },
        }
    }
}

pub(crate) struct Cursor<'a> {
    input: Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a>,
    columns: Vec<usize>,
    remaining: u64,
    batch: TripleBatch,
    offset: usize,
    output: IdSolutions,
}

impl Cursor<'_> {
    /// Reuse one ID buffer. Only a partially consumed storage batch can
    /// straddle two windows. Stop on failure even at a window boundary.
    pub(crate) fn next_rows(&mut self, limit: usize) -> io::Result<Option<&IdSolutions>> {
        let out = &mut self.output;
        out.ids.clear();
        out.ids.reserve(limit * self.columns.len());
        out.rows = 0;
        while out.rows < limit {
            if self.offset == self.batch.len() {
                let Some(batch) = self.input.next() else {
                    if self.remaining != 0 { return Err(io::Error::other("short result scan")) }
                    break;
                };
                self.batch = batch?;
                self.remaining = self.remaining.checked_sub(self.batch.len() as u64)
                    .ok_or_else(|| io::Error::other("long result scan"))?;
                self.offset = 0;
            }
            let n = (limit - out.rows).min(self.batch.len() - self.offset);
            if let [col] = self.columns.as_slice() {
                out.ids.extend_from_slice(&self.batch.cols[*col][self.offset..self.offset + n]);
            } else {
                for row in self.offset..self.offset + n {
                    for &col in &self.columns { out.ids.push(self.batch.cols[col][row]); }
                }
            }
            self.offset += n;
            out.rows += n;
        }
        Ok((out.rows != 0).then_some(out))
    }
}
