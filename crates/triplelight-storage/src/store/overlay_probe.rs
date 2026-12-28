//! Direct base access is valid only on ranges left intact by this overlay.
//! A scan declares one range up front. A probe can switch ranges on each call.

use super::{Delta, Overlay, slot, untouched};
use crate::model::{Perm, TermId};
use crate::{Probe, Snapshot, StorageError};
use triplelight_core::storage::FrameAccess;

impl Delta {
    /// Every order describes the same updates. The whole order is
    /// eligible only when there are no pending changes.
    fn leaves_intact(&self, perm: Perm, prefix: &[TermId]) -> bool {
        if prefix.len() > 3 {
            return false;
        }
        if self.is_empty() {
            return true;
        }
        let i = slot(perm);
        !prefix.is_empty() && untouched(&self.adds[i], &self.dels[i], prefix)
    }
}

impl Overlay {
    /// Metadata and data must describe the same range (#111).
    pub(super) fn base_for_prefix(&self, perm: Perm, prefix: &[TermId]) -> Option<&dyn Snapshot> {
        self.delta.leaves_intact(perm, prefix).then_some(&*self.base)
    }

    /// A probe may reserve retained frame memory only for a clean order.
    /// Otherwise check each prefix against this same snapshot.
    pub(super) fn open_probe(
        &self,
        perm: Perm,
        frame: Option<(FrameAccess, &mut dyn FnMut(usize) -> bool)>,
    ) -> Box<dyn Probe + '_> {
        if let Some(base) = self.base_for_prefix(perm, &[]) {
            return match frame {
                Some((access, reserve)) => base.frame_probe(perm, access, reserve),
                None => base.probe(perm),
            };
        }
        Box::new(OverlayProbe {
            view: self,
            delta: &self.delta,
            perm,
            base: self.base.probe(perm),
        })
    }
}

struct OverlayProbe<'a> {
    view: &'a dyn Snapshot,
    delta: &'a Delta,
    perm: Perm,
    base: Box<dyn Probe + 'a>,
}

impl Probe for OverlayProbe<'_> {
    fn visit(
        &mut self,
        prefix: &[TermId; 2],
        emit: &mut dyn FnMut(TermId),
    ) -> Result<(), StorageError> {
        if self.delta.leaves_intact(self.perm, prefix) {
            return self.base.visit(prefix, emit);
        }
        for batch in self.view.scan(self.perm, prefix) {
            for &id in &batch?.cols[2] {
                emit(id);
            }
        }
        Ok(())
    }
    fn collect_tail(
        &mut self,
        prefix: &[TermId; 2],
        limit: usize,
        out: &mut Vec<TermId>,
    ) -> Result<bool, StorageError> {
        if self.delta.leaves_intact(self.perm, prefix) {
            return self.base.collect_tail(prefix, limit, out);
        }
        out.clear();
        if self.view.count(self.perm, prefix)? > limit as u64 {
            return Ok(false);
        }
        self.visit(prefix, &mut |id| out.push(id))?;
        Ok(true)
    }
    fn intersect_tail(
        &mut self,
        prefix: &[TermId; 2],
        keys: &[TermId],
        emit: &mut dyn FnMut(TermId),
    ) -> Result<bool, StorageError> {
        if !self.delta.leaves_intact(self.perm, prefix) {
            return Ok(false);
        }
        self.base.intersect_tail(prefix, keys, emit)
    }
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.view.count(self.perm, prefix)
    }
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        self.view.seek(self.perm, prefix, target)
    }
}

#[cfg(all(unix, test))]
mod tests {
    use super::*;
    use crate::model::Change;
    use crate::store::Overlay;
    use crate::{Dictionary, MemorySnapshot};
    use std::sync::Arc;
    use triplelight_rdf::{NamedNode, Triple};

    #[test]
    fn fused_intersections_decline_only_the_prefix_changed_by_an_overlay() {
        let dir =
            std::env::temp_dir().join(format!("rdf-overlay-intersect-{}", std::process::id()));
        let t = |s: &str, o: &str| {
            Triple::new(
                NamedNode::new(s).unwrap(),
                NamedNode::new("urn:p").unwrap(),
                NamedNode::new(o).unwrap(),
            )
        };
        let deleted = t("urn:a", "urn:o");
        let kept = t("urn:b", "urn:o");
        let base = MemorySnapshot::from_triples([deleted.clone(), kept.clone()]);
        crate::write_disk_snapshot(&dir, &base).unwrap();
        let original = Overlay::from_base(Arc::new(crate::DiskSnapshot::open(&dir).unwrap()));
        let old = original.lookup(&kept.object).unwrap().unwrap();
        let id = |s: &str| {
            original
                .lookup(&NamedNode::new(s).unwrap().into())
                .unwrap()
                .unwrap()
        };
        let predicate = id("urn:p");
        let inserted = t("urn:a", "urn:new");
        let (edited, _) = original
            .with_changes(&[
                (Change::Insert, inserted.clone()),
                (Change::Delete, deleted),
            ])
            .unwrap();
        let new = edited.lookup(&inserted.object).unwrap().unwrap();
        let mut probe = edited.probe(Perm::Pso);
        let mut out = Vec::new();
        let changed = [predicate, id("urn:a")];
        for access in [FrameAccess::Predicate, FrameAccess::Continuation] {
            let mut frame = edited.frame_probe(Perm::Pso, access, &mut |_| panic!("stale frame"));
            assert_eq!(frame.seek(&changed, TermId(0)).unwrap(), Some(new));
            assert_eq!(frame.count(&changed).unwrap(), 1);
            assert!(edited.prefix_profile(Perm::Pso, &changed).is_none());
            assert!(
                edited
                    .prefix_profile(Perm::Pso, &[predicate, id("urn:b")])
                    .is_some()
            );
        }
        assert!(
            !probe
                .intersect_tail(&changed, &[old, new], &mut |x| out.push(x))
                .unwrap()
        );
        assert!(out.is_empty());
        assert!(probe.collect_tail(&changed, 1, &mut out).unwrap());
        assert_eq!(out, [new]);
        out.clear();
        assert!(
            probe
                .intersect_tail(&[predicate, id("urn:b")], &[old, new], &mut |x| out.push(x))
                .unwrap()
        );
        assert_eq!(out, [old]);
        out.clear();
        assert!(
            original
                .probe(Perm::Pso)
                .intersect_tail(&changed, &[old, new], &mut |x| out.push(x))
                .unwrap()
        );
        assert_eq!(out, [old]);
        std::fs::remove_dir_all(dir).unwrap();
    }
}
