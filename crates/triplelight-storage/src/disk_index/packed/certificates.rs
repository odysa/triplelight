//! Bound and account a single rank bitmap per immutable projected index.
//! The reader owns proof construction. This module only admits storage,
//! pins the allocation during a fold and drops it with the prior epoch.
use super::{Charge, DiskIndex, Key, Pool, Reservation, Residents, tracing};
use crate::disk_index::{
    certified::Marks,
    reader::{TailFrame, TailRange},
};
use std::{
    io,
    sync::{Arc, OnceLock},
};

pub(super) struct Checked {
    marks: Marks,
    _charge: Charge,
}

impl Residents {
    fn pin_marks(&self) -> Option<Arc<Checked>> {
        self.checked.clone()
    }

    // An epoch change invalidates competing allocations. Within one
    // epoch, all readers pin the winner and relinquish duplicate charges.
    fn install_marks(
        &mut self,
        generation: u64,
        init: impl FnOnce() -> Checked,
    ) -> Option<Arc<Checked>> {
        (generation == self.generation())
            .then(|| self.checked.get_or_insert_with(|| Arc::new(init())).clone())
    }
}

impl Pool {
    fn certificates(&self, owner: u64, ranks: usize) -> io::Result<Option<Arc<Checked>>> {
        let Some(bytes) = Marks::bytes(ranks)
            .and_then(|b| b.checked_add(size_of::<Checked>() + 64))
            .filter(|&b| b <= (self.limit / 8).min(1 << 20))
        else {
            return Ok(None);
        };
        if let Some(hit) = self.resident()?.pin_marks() {
            return Ok(Some(hit));
        }
        let Some((charge, generation)) = self.reserve(bytes, Reservation::Coverage)? else {
            return Ok(None);
        };
        let Some(marks) = Marks::new(owner, ranks) else {
            return Ok(None);
        };
        Ok(self.resident()?.install_marks(generation, || {
            if tracing() {
                eprintln!("packed_certificate_pool bytes={bytes} ranks={ranks}");
            }
            Checked {
                marks,
                _charge: charge,
            }
        }))
    }
}

impl DiskIndex<3> {
    pub(in crate::disk_index) fn fold_tail<'a>(
        &self,
        key: Key,
        span: impl Into<TailRange<'a>>,
        direct: bool,
        check: &dyn Fn(),
        accept: impl FnMut(TailFrame<'_>) -> io::Result<()>,
    ) -> io::Result<usize> {
        static ENABLED: OnceLock<bool> = OnceLock::new();
        let pin = if direct
            && self.osp.is_some()
            && self.supports_projected_tail()
            && let Some(pool) = &self.packed
            && *ENABLED
                .get_or_init(|| std::env::var("TL_PACKED_CERTIFICATE").as_deref() == Ok("ends"))
        {
            pool.certificates(self.instance, self.block_count())?
        } else {
            None
        };
        self.fold_frames(
            key,
            span,
            direct,
            pin.as_ref().map(|p| &p.marks),
            check,
            accept,
        )
    }
}

#[cfg(test)]
mod tests;
