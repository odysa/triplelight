//! Reuse a base probe only where a frozen overlay left the prefix intact.
//! Changed tails use the merged snapshot and can decline fused access.

use super::Delta;
use crate::model::{Perm, TermId};
use crate::{Probe, Snapshot, StorageError};
use triplelight_core::storage::FrameAccess;

/// A probe can cross prefix boundaries. Only a completely unchanged
/// order may use a base frame directly or reserve retained frame memory.
/// With edits, one merged cursor controls both kinds of request.
pub(super) fn open<'a>(
    view: &'a dyn Snapshot,
    base: &'a dyn Snapshot,
    delta: &'a Delta,
    perm: Perm,
    frame: Option<(FrameAccess, &mut dyn FnMut(usize) -> bool)>,
) -> Box<dyn Probe + 'a> {
    if delta.untouched(perm, &[]) {
        return match frame {
            Some((access, reserve)) => base.frame_probe(perm, access, reserve),
            None => base.probe(perm),
        };
    }
    Box::new(OverlayProbe {
        view,
        perm,
        delta,
        base: base.probe(perm),
    })
}

struct OverlayProbe<'a> {
    view: &'a dyn Snapshot,
    perm: Perm,
    delta: &'a Delta,
    base: Box<dyn Probe + 'a>,
}

impl Probe for OverlayProbe<'_> {
    fn visit(
        &mut self,
        prefix: &[TermId; 2],
        emit: &mut dyn FnMut(TermId),
    ) -> Result<(), StorageError> {
        if self.delta.untouched(self.perm, prefix) {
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
        if self.delta.untouched(self.perm, prefix) {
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
        if !self.delta.untouched(self.perm, prefix) {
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
