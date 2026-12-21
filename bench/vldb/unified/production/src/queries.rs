//! Common ordered-ID adapter. Each native request uses DiskSnapshot directly.
use crate::{
    contract::{Index, Order, Size, Triple, Work},
    image::{self, Inventory, Scratch},
    model::{Perm, TermId},
    orders::{self, Orders},
    storage::Snapshot,
};
use std::{
    io,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering::Relaxed},
};
use triplelight_storage::DiskSnapshot;

pub type Production = Adapter<b'A'>;
pub type Independent = Adapter<b'B'>;
pub type Shared = Adapter<b'C'>;

pub struct Adapter<const MODE: u8> {
    view: Box<dyn Snapshot>,
    root: PathBuf,
    inventory: Inventory,
    hole: u64,
    direct: AtomicU64,
    fallback: AtomicU64,
    scratch: Option<Scratch>,
}

fn perm(order: Order) -> Perm {
    Perm::ALL
        .into_iter()
        .find(|p| p.order() == order)
        .expect("invalid permutation")
}

impl<const MODE: u8> Adapter<MODE> {
    /// Attach a verified, immutable, default-graph base directory. No WAL or overlay.
    pub fn attach(base: impl AsRef<Path>) -> io::Result<Self> {
        let base = base.as_ref();
        let view = DiskSnapshot::open(base)?;
        let inventory = crate::native::inspect(base, MODE)?;
        Ok(Self {
            view: Box::new(view),
            inventory,
            root: base.to_owned(),
            hole: 0,
            direct: AtomicU64::new(0),
            fallback: AtomicU64::new(0),
            scratch: None,
        })
    }

    fn raw(scratch: Scratch, hole: u64) -> io::Result<Self> {
        let root = scratch.root();
        let view = Orders::open(root, MODE)?;
        let inventory = Inventory::inspect(root, MODE)?;
        Ok(Self {
            view: Box::new(view),
            inventory,
            root: root.to_owned(),
            hole,
            direct: AtomicU64::new(0),
            fallback: AtomicU64::new(0),
            scratch: Some(scratch),
        })
    }

    pub fn from_sorted(sorted: &[Triple]) -> io::Result<Self> {
        let scratch = Scratch::new()?;
        let hole = orders::hole(sorted);
        orders::build(scratch.root(), MODE, sorted, hole)?;
        Self::raw(scratch, hole)
    }

    /// Actual local projection format and count of physical OSP references.
    /// The builder may decline projection under its memory limit.
    pub fn projection(&self) -> (bool, u64) {
        (self.inventory.shared, self.inventory.references)
    }

    /// Cumulative accepted packed counts and ordinary fallback counts.
    pub fn packed_counts(&self) -> (u64, u64) {
        (self.direct.load(Relaxed), self.fallback.load(Relaxed))
    }

    /// Process-wide physical pread counters and cache events, if tracing.
    /// Per order: hits, misses, reads, requested bytes, evictions.
    pub fn cache_trace(&self) -> Option<[[u64; 5]; 6]> {
        let totals = if self.scratch.is_some() {
            crate::disk_index::cache_trace_enabled()
                .then(crate::disk_index::cache_trace_snapshot)?
        } else {
            triplelight_storage::disk_index::cache_trace_enabled()
                .then(triplelight_storage::disk_index::cache_trace_snapshot)?
        };
        Some(std::array::from_fn(|i| totals[i]))
    }

    /// Drain process-wide derived-order counters between untimed probes.
    pub fn take_derived_trace(&self) -> Option<String> {
        if self.scratch.is_some() {
            crate::derived_order::trace::enabled().then(crate::derived_order::trace::take)
        } else {
            triplelight_storage::derived_trace::enabled()
                .then(triplelight_storage::derived_trace::take)
        }
    }

    fn prefix(&self, prefix: &[u64]) -> Option<[TermId; 3]> {
        if prefix.contains(&self.hole) {
            return None;
        }
        let mut key = [TermId(0); 3];
        for (dest, &value) in key.iter_mut().zip(prefix) {
            *dest = orders::encode(value, self.hole);
        }
        Some(key)
    }

    fn lower(&self, lo: u64) -> TermId {
        if lo == self.hole {
            TermId(lo.saturating_add(1))
        } else {
            orders::encode(lo, self.hole)
        }
    }

    fn original(&self, id: TermId) -> u64 {
        id.0 - u64::from(id.0 <= self.hole)
    }
}

impl<const MODE: u8> Index for Adapter<MODE> {
    const NAME: &'static str = match MODE {
        b'A' => "A-production",
        b'B' => "B-independent",
        b'C' => "C-shared",
        _ => panic!("unknown production layout"),
    };

    // The production block cache does not publish nominal bytes inspected
    // on hits or all reconstructed donor rows. Expose partial batch work
    // here and full process-wide physical diagnostics separately.
    const METERED: bool = false;

    fn build(sorted: &[Triple]) -> Self {
        Self::from_sorted(sorted).expect("build ordered index")
    }
    fn size(&self) -> Size {
        self.inventory.bundle()
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        self.inventory.write(&self.root, MODE, self.hole, out)
    }
    fn open(image: &[u8]) -> io::Result<Self> {
        let (scratch, hole) = image::restore(image, MODE)?;
        Self::raw(scratch, hole)
    }

    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let Some(key) = self.prefix(prefix) else {
            return;
        };
        let n = prefix.len();
        let p = perm(order);
        if n < 3 && hi.is_some_and(|end| end <= lo) {
            return;
        }
        let rows = if lo == 0 || n == 3 {
            self.view.scan(p, &key[..n])
        } else {
            self.view.scan_from(p, &key[..n], self.lower(lo))
        };
        for batch in rows {
            let batch = batch.expect("production scan");
            work.decoded += batch.len() as u64;
            work.buffered += batch.len() as u64;
            for i in 0..batch.len() {
                if n < 3 && hi.is_some_and(|end| self.original(batch.cols[n][i]) >= end) {
                    return;
                }
                let mut spo = [0; 3];
                for j in 0..3 {
                    spo[order[j]] = self.original(batch.cols[j][i]);
                }
                if !emit(spo) {
                    return;
                }
            }
        }
    }

    fn count(&self, order: Order, prefix: &[u64], _: &mut Work) -> u64 {
        let Some(key) = self.prefix(prefix) else {
            return 0;
        };
        self.view
            .count(perm(order), &key[..prefix.len()])
            .expect("production count")
    }

    fn seek(&self, order: Order, prefix: &[u64], lo: u64, work: &mut Work) -> Option<Triple> {
        let mut key = self.prefix(prefix)?;
        if prefix.len() == 3 && self.count(order, prefix, work) == 0 {
            return None;
        }
        let p = perm(order);
        let mut target = self.lower(lo);
        for i in prefix.len()..3 {
            key[i] = self
                .view
                .seek(p, &key[..i], target)
                .expect("production seek")?;
            target = TermId(0);
        }
        let mut spo = [0; 3];
        for j in 0..3 {
            spo[order[j]] = self.original(key[j]);
        }
        work.decoded += 1;
        Some(spo)
    }

    fn intersect_count(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        work: &mut Work,
    ) -> u64 {
        if left.1.contains(&self.hole) || right.1.contains(&self.hole) {
            return 0;
        }
        let lists = [left, right]
            .map(|(order, key)| (perm(order), key.map(|v| orders::encode(v, self.hole))));
        if let Some(count) = self
            .view
            .intersect_tails(&lists, &|| {}, None)
            .expect("production posting intersection")
        {
            self.direct.fetch_add(1, Relaxed);
            return count;
        }
        self.fallback.fetch_add(1, Relaxed);
        let mut n = 0;
        self.intersect(left, right, work, &mut |_| {
            n += 1;
            true
        });
        n
    }
}
