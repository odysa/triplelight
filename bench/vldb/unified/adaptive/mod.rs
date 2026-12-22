//! Experimental predicate-local, bidirectional edge ownership. The only
//! dependency is the shared ID relation contract.
mod bands;
pub(crate) use bands::{Expansion, Flow};
pub(crate) mod cut;
mod image;
mod matrix;
mod packed;
pub(crate) use streamed::{BuildBill, Projection, SortPlan};
mod query;
pub(crate) use query::{
    Access, Delivery, Exchange, OrderedRequest, Owners, Registry, Residency, Stored, Sweep,
    SweepBill, SweepPlan, Totals,
};
mod routing;
mod streamed;
pub(crate) use packed::{Grouping, Natural, RunOrder, Synthesis, Traversal};

use crate::contract::{Index, Order, Size, Triple, Work};
use image::{guard, Field, Input, Sink};
use matrix::Matrix;
use packed::{Axis, Endpoints};
use std::io;

/// The two ablations separate the cost of choosing an order from
/// the cost of storing and consuming adjacent equal displacements.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Coalescing {
    Joint,
    AfterPlacement,
    Unpacked,
}

/// Owner selection and order restrictions for a storage-first build.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Compression {
    /// Minimum bytes, then best range cost at that byte count.
    MinBytes,
    /// Require the most repeated slots even if padding absorbs the difference.
    MaxRepeats,
    /// Local control retaining the former occurrence owner.
    KeepOwner,
    /// Private coordinate substitutions within a single leaf.
    PrivateLabels,
    PrivateEvents,
    PrivateBoth,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Strategy {
    Auto,
    Sparse,
    Tiled,
    Masked,
    Adjacent,
    Matched,
    Margins,
    Cover,
    Dual,
    Bands,
    Balanced,
    Anchors,
    Pruned,
    Positions,
    Products,
    Aligned,
    Repaired,
    Occurrences,
    /// Price of one reverse run in native-interval units.
    Turned(u16),
    /// Subject and object full scans, then exact subject and object
    /// prefixes. The optional restriction forces cyclic choices only.
    Prefixes {
        prices: [u16; 4],
        cyclic_only: bool,
    },
    /// Local occurrence ownership only. Prices cover ranges and
    /// the fee multiplies actual encoded displacement bytes.
    Coalesced {
        prices: [u16; 4],
        fee: u16,
        mode: Coalescing,
    },
    Minimum {
        prices: [u16; 4],
        policy: Compression,
    },
}

#[derive(Clone, Copy)]
pub(crate) enum OccurrenceOrder {
    Price(u16),
    Prefixes {
        prices: [u16; 4],
        cyclic_only: bool,
    },
    Coalesced {
        prices: [u16; 4],
        fee: u16,
        mode: Coalescing,
    },
    Minimum {
        prices: [u16; 4],
        policy: Compression,
    },
}

impl Strategy {
    pub(crate) fn occurrence_order(self) -> Option<OccurrenceOrder> {
        match self {
            Self::Occurrences => Some(OccurrenceOrder::Price(0)),
            Self::Turned(price) => Some(OccurrenceOrder::Price(price)),
            Self::Minimum { prices, policy } => Some(OccurrenceOrder::Minimum { prices, policy }),
            Self::Coalesced { prices, fee, mode } => {
                Some(OccurrenceOrder::Coalesced { prices, fee, mode })
            }
            Self::Prefixes {
                prices,
                cyclic_only,
            } => Some(OccurrenceOrder::Prefixes {
                prices,
                cyclic_only,
            }),
            _ => None,
        }
    }

    /// Late encoding can invalidate a quoted saving. A private
    /// dictionary already pays for local access to that coordinate.
    /// Neither family participates in sibling page selection.
    pub(crate) fn local_only(self) -> bool {
        match self {
            Self::Coalesced { .. } => true,
            Self::Minimum { policy, .. } => {
                !matches!(policy, Compression::MinBytes | Compression::MaxRepeats)
            }
            _ => false,
        }
    }

    fn addressed(self) -> bool {
        [Self::Anchors, Self::Pruned].contains(&self)
    }
}

/// Common units for comparing tile and band ownership decisions.
#[derive(Clone, Copy, Debug)]
pub struct Prices {
    pub stored_byte: u16,
    pub build_record: u16,
    pub read_byte: u16,
    pub decode_word: u16,
    pub cache_line: u16,
    pub page_io: u16,
}

impl Default for Prices {
    fn default() -> Self {
        Self {
            stored_byte: 32,
            build_record: 8,
            read_byte: 1,
            decode_word: 4,
            cache_line: 16,
            page_io: 0,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Policy {
    pub strategy: Strategy,
    pub replicas: bool,
    pub prices: Prices,
    pub band_bits: Option<u8>,
    pub route_fragments: bool,
}

impl Default for Policy {
    fn default() -> Self {
        Self {
            strategy: Strategy::Auto,
            replicas: false,
            prices: Prices::default(),
            band_bits: None,
            route_fragments: false,
        }
    }
}

struct Part {
    predicate: u64,
    count: usize,
    axes: Endpoints,
    grid: Matrix,
}

impl Part {
    fn build(
        predicate: u64,
        edges: Vec<[u64; 2]>,
        policy: Policy,
        demand: &impl Fn(u64, bool, u64) -> u16,
    ) -> Self {
        let count = edges.len();
        assert!(
            u32::try_from(count).is_ok(),
            "one predicate exceeds u32 slots"
        );
        let (labels, pairs) = streamed::coordinates(edges.iter().copied());
        drop(edges);
        if let Some(order) = policy.strategy.occurrence_order() {
            if let Some((axes, grid)) = Matrix::owned(&labels, &pairs, order) {
                return Self {
                    predicate,
                    count,
                    axes,
                    grid,
                };
            }
        }
        let grid = Matrix::build(
            labels.each_ref().map(Vec::len),
            pairs,
            policy,
            |side, rank| demand(predicate, side == 1, labels[side][rank]),
        );
        Self {
            predicate,
            count,
            axes: Endpoints::new(&labels, None),
            grid,
        }
    }

    fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.put(&self.predicate.to_le_bytes(), Field::Data)?;
        sink.u32(self.count)?;
        self.axes.save(sink)?;
        self.grid.save(sink)
    }

    fn open(src: &mut Input, usage: &mut Synthesis) -> io::Result<Self> {
        let predicate = src.u64()?;
        let count = src.u32()?;
        let (axes, recovered) = Endpoints::open(src, count, usage)?;
        let dims = axes.both().each_ref().map(Axis::len);
        let grid = Matrix::open(src, dims, count, recovered.map(|r| (r, usage)))?;
        Ok(Self {
            predicate,
            count,
            axes,
            grid,
        })
    }
}

pub struct Relation {
    parts: Vec<Part>,
    fragmented: bool,
    routes: Option<routing::Routes>,
    count: u64,
}

impl Relation {
    pub(crate) fn restore(
        image: &[u8],
        work: &mut Work,
        usage: &mut Synthesis,
    ) -> io::Result<Self> {
        let (mut src, fragmented, routed) = Input::new(image)?;
        let n = src.u32()?;
        let count = src.u64()?;
        guard(n as u64 <= count && n <= image.len() / 12)?;
        let mut local = Synthesis::default();
        let mut parts = Vec::<Part>::new();
        let mut observed = 0;
        let mut repeated = false;
        for _ in 0..n {
            let part = Part::open(&mut src, &mut local)?;
            if let Some(prior) = parts.last() {
                if prior.predicate == part.predicate {
                    guard(fragmented && prior.strictly_precedes(&part))?;
                    repeated = true;
                } else {
                    guard(prior.predicate < part.predicate)?;
                }
            }
            observed += part.count as u64;
            parts.push(part);
        }
        guard(observed == count && repeated == fragmented)?;
        let routes = if routed {
            Some(routing::Routes::open(&mut src, &parts)?)
        } else {
            None
        };
        src.finish()?;
        usage.charge(local, work);
        Ok(Self {
            routes,
            parts,
            count,
            fragmented,
        })
    }

    /// Use only training demands. The callback takes the predicate, the
    /// reverse direction flag and the ID from that direction's fixed axis.
    pub fn with_policy(
        sorted: &[Triple],
        policy: Policy,
        demand: impl Fn(u64, bool, u64) -> u16,
    ) -> Self {
        let unique = sorted.chunk_by(|a, b| a == b).map(|rows| Ok(rows[0]));
        Self::streamed(unique, None, usize::MAX, policy, demand).expect("expected ascending SPO")
    }

    fn image(&self, dest: Option<&mut dyn io::Write>) -> io::Result<Size> {
        let mut sink = Sink::start(dest, self.fragmented, self.routes.is_some())?;
        sink.u32(self.parts.len())?;
        sink.put(&self.count.to_le_bytes(), Field::Frame)?;
        for part in &self.parts {
            part.save(&mut sink)?;
        }
        if let Some(routes) = &self.routes {
            routes.save(&mut sink)?;
        }
        sink.finish()
    }
}

impl Index for Relation {
    const NAME: &'static str = "adaptive";
    const METERED: bool = true;

    fn build(sorted: &[Triple]) -> Self {
        Self::with_policy(sorted, Policy::default(), |_, _, _| 1)
    }

    fn size(&self) -> Size {
        self.image(None).unwrap()
    }

    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        self.image(Some(out)).map(|_| ())
    }

    fn open(image: &[u8]) -> io::Result<Self> {
        Self::restore(image, &mut Work::default(), &mut Synthesis::default())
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
        self.scan(order, prefix, lo, hi, work, emit)
    }

    fn count(&self, order: Order, prefix: &[u64], work: &mut Work) -> u64 {
        self.cardinality(order, prefix, work)
    }

    fn intersect(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        work: &mut Work,
        emit: &mut dyn FnMut(u64) -> bool,
    ) {
        self.match_tails(left, right, work, Some(emit));
    }

    fn intersect_count(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        work: &mut Work,
    ) -> u64 {
        self.match_tails(left, right, work, None)
    }
}
