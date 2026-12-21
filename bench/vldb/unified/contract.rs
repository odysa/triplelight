//! Logical boundary shared by the isolated, experimental RDF indexes.
//! All IDs are opaque u64, including 0 and u64::MAX. Rows are always [S,P,O].
use std::io;

pub type Triple = [u64; 3];
/// Field offsets in ascending lexicographic priority. Example: OSP = [2,0,1].
pub type Order = [usize; 3];
pub const ORDERS: [Order; 6] = [
    [0, 1, 2],
    [0, 2, 1],
    [1, 0, 2],
    [1, 2, 0],
    [2, 0, 1],
    [2, 1, 0],
];

/// Disjoint byte counts for the entire serialized image, without the external
/// term dictionary. Charge every framing byte and all padding.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Size {
    pub payload: u64,
    pub navigation: u64,
    pub replicas: u64,
    pub framing: u64,
}

/// Cumulative logical work, never reset inside a call. Report what was
/// inspected, including rescans. These are not hardware cache measurements.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Work {
    pub read_bytes: u64, // nominal index bytes inspected (including repeated reads)
    pub decoded: u64,    // full triples reconstructed (including emitted triples)
    pub sorted: u64,     // rows or positions submitted to query-time sorting
    pub buffered: u64,   // transient rows or positions appended at query time
}

pub trait Index: Sized {
    const NAME: &'static str;
    /// Set true when all Work counters have a documented accounting rule.
    const METERED: bool = false;

    /// Ascending SPO. May contain duplicates. The stored relation is a set.
    fn build(sorted: &[Triple]) -> Self;
    fn size(&self) -> Size;
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()>;
    /// Opening must restore the index from its image alone. Time, memory and
    /// any rebuild are charged separately. Inputs come from the same version.
    fn open(image: &[u8]) -> io::Result<Self>;

    /// Emit canonical SPO triples, strictly increasing in the specified order.
    /// Prefix values are in order priority, length 0..=3. The first unfixed
    /// coordinate must be >= lo and < hi (None is unbounded). For length 3
    /// callers supply (0, None). Empty ranges emit nothing. Stop immediately
    /// when the sink returns false. Do not retain a result in the index.
    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    );

    fn count(&self, order: Order, prefix: &[u64], work: &mut Work) -> u64 {
        let mut n = 0;
        self.visit(order, prefix, 0, None, work, &mut |_| {
            n += 1;
            true
        });
        n
    }

    fn seek(&self, order: Order, prefix: &[u64], lo: u64, work: &mut Work) -> Option<Triple> {
        let mut first = None;
        self.visit(order, prefix, lo, None, work, &mut |row| {
            first = Some(row);
            false
        });
        first
    }

    /// Intersection of the final ID streams of two length-2 prefixes. Orders
    /// may differ, including their final coordinates. The sink sees distinct
    /// IDs in increasing order. Keeping this method optional allows a genuine
    /// direct compressed operator and a fully charged, shared fallback.
    fn intersect(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        work: &mut Work,
        emit: &mut dyn FnMut(u64) -> bool,
    ) {
        let mut ids = Vec::new();
        self.visit(left.0, &left.1, 0, None, work, &mut |row| {
            ids.push(row[left.0[2]]);
            true
        });
        work.buffered += ids.len() as u64;
        if ids.is_empty() {
            return;
        }
        let mut i = 0;
        self.visit(right.0, &right.1, 0, None, work, &mut |row| {
            let v = row[right.0[2]];
            while i < ids.len() && ids[i] < v {
                i += 1;
            }
            i < ids.len() && (v != ids[i] || emit(v))
        });
    }

    fn intersect_count(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        work: &mut Work,
    ) -> u64 {
        let mut n = 0;
        self.intersect(left, right, work, &mut |_| {
            n += 1;
            true
        });
        n
    }
}
