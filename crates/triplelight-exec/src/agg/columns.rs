//! Contract a two-edge subject join directly in the predicates' local code spaces.
//! Key codes address accumulator lanes. The value dictionary is translated once
//! per request (integer, filter mask or subtree weight), never once per edge.
use super::{Ctx, Kind, Row, Spec, expr, storage_failure};
use crate::model::TermId;
use crate::storage::Snapshot;
use expr::Num;
use rayon::prelude::*;
use std::sync::Arc;
use triplelight_core::column::FunctionalColumn;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn column(&self, pred: TermId) -> Option<Arc<FunctionalColumn>> {
        if self.data.get().is_some() || self.budget.is_some() {
            return None;
        }
        self.snap
            .functional_column(pred, u64::MAX, &|| self.check())
            .unwrap_or_else(|e| storage_failure(e))
    }

    /// Request both columns even on the first touch, so they warm together.
    pub(super) fn column_pair(
        &self,
        key: TermId,
        val: TermId,
    ) -> Option<(Arc<FunctionalColumn>, Arc<FunctionalColumn>)> {
        self.column(key).zip(self.column(val))
    }

    pub(super) fn fold_aligned<T: Default + Copy + Send>(
        &self,
        keys: &FunctionalColumn,
        values: &FunctionalColumn,
        add: impl Fn(&mut T, usize) + Sync,
        merge: impl Fn(&mut T, T) + Sync,
    ) -> Vec<T> {
        let (k, v) = keys.aligned(values);
        let lanes = keys.lanes();
        let workers = rayon::current_num_threads()
            .min(k.len().div_ceil(32_768))
            .min((16 << 20) / (lanes * size_of::<T>()))
            .max(1);
        let interrupt = self.interrupt;
        (0..workers)
            .into_par_iter()
            .map(|w| {
                let mut local = vec![T::default(); lanes];
                let range = k.len() * w / workers..k.len() * (w + 1) / workers;
                for (ks, vs) in k[range.clone()].chunks(8192).zip(v[range].chunks(8192)) {
                    if let Some(i) = interrupt {
                        i.check();
                    }
                    for (&key, &value) in ks.iter().zip(vs) {
                        if key != 0 && value != 0 {
                            add(&mut local[key as usize], value as usize);
                        }
                    }
                }
                local
            })
            .reduce_with(|mut a, b| {
                for (dst, src) in a.iter_mut().zip(b) {
                    merge(dst, src);
                }
                a
            })
            .expect("at least one worker")
    }

    pub(super) fn integer_column_groups(
        &self,
        p_key: TermId,
        p_val: TermId,
        key_col: usize,
        specs: &[Spec<'_>],
    ) -> Option<Vec<Row>> {
        let (keys, values) = self.column_pair(p_key, p_val)?;
        // Decline high-cardinality grouping, floats, errors and any sum that
        // could overflow in *any* evaluation order.
        if keys.lanes() > 16_384 || values.lanes() > 65_536 {
            return None;
        }
        let n = keys.aligned(&values).0.len() as u64;
        let numbers = values.translate(|id| {
            self.check();
            let mut num = None;
            self.snap
                .with_term(id, &mut |t| num = expr::term_ref_num(t))
                .unwrap_or_else(|e| storage_failure(e));
            let Some(Num::Int(x)) = num else { return None };
            if x.unsigned_abs().saturating_mul(n) > i64::MAX as u64 {
                return None;
            }
            Some(x)
        })?;
        let totals = self.fold_aligned::<(u64, i64)>(
            &keys,
            &values,
            |a, code| {
                a.0 += 1;
                a.1 += numbers[code];
            },
            |a, b| {
                a.0 += b.0;
                a.1 += b.1;
            },
        );
        let groups = keys
            .groups(totals)
            .filter(|(_, (n, _))| *n != 0)
            .map(|(key, (n, sum))| {
                let states = specs
                    .iter()
                    .map(|s| {
                        (
                            n,
                            matches!(s.kind, Kind::Sum | Kind::Avg).then_some(Num::Int(sum)),
                        )
                    })
                    .collect();
                (key, states)
            })
            .collect();
        Some(self.merge_and_materialize_exact_num_groups(vec![groups], key_col, specs))
    }
}
