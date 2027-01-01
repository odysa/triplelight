//! Shared types between storage, optimizer and executor.

/// The values of a [`TermId`]'s top four bits. Every tag in use is listed here, so a new one cannot silently reuse
/// an existing value (`tags_are_distinct` checks the list).
pub mod id_tag {
    /// An IRI in a stored dictionary (disk bases and the in-memory store).
    pub const IRI: u64 = 1;
    /// A blank node in a stored dictionary.
    pub const BLANK_NODE: u64 = 2;
    /// A literal in a stored dictionary (directional literals included).
    pub const LITERAL: u64 = 3;
    /// An RDF 1.2 triple term in a stored dictionary.
    pub const TRIPLE_TERM: u64 = 4;
    /// Canonical boolean, integer, decimal, double, date and dateTime values.
    /// See [`crate::value_id`] for domains and payload ordering.
    pub const INLINE_BOOL: u64 = 5;
    pub const INLINE_INT: u64 = 6;
    pub const INLINE_DEC: u64 = 7;
    pub const INLINE_DBL: u64 = 8;
    pub const INLINE_DATE: u64 = 9;
    pub const INLINE_DATETIME: u64 = 0xa;
    /// Explicitly signed decimal with a lexical scale suffix (embedded experiment).
    pub const SIGNED_DECIMAL: u64 = 0xb;
    /// A term first seen in a write-ahead-log delta; it can be of any kind.
    pub const DELTA: u64 = 0xd;
    /// A term computed during one query (the executor's scratch table); it can be of any kind.
    pub const SCRATCH: u64 = 0xe;
    /// A short string literal encoded in the ID itself (in-memory store).
    pub const INLINE: u64 = 0xf;
    /// Every tag in use, with its name.
    pub const ALL: [(u64, &str); 14] = [(IRI, "iri"), (BLANK_NODE, "blank node"), (LITERAL, "literal"),
        (TRIPLE_TERM, "triple term"), (INLINE_BOOL, "boolean"), (INLINE_INT, "integer"),
        (INLINE_DEC, "decimal"), (INLINE_DBL, "double"), (INLINE_DATE, "date"),
        (INLINE_DATETIME, "dateTime"), (SIGNED_DECIMAL, "signed decimal"), (DELTA, "delta"), (SCRATCH, "scratch"), (INLINE, "inline")];
    /// The tag of `id`.
    pub const fn of(id: super::TermId) -> u64 { id.0 >> 60 }

    #[cfg(test)]
    #[test]
    fn tags_are_distinct() {
        for (i, (a, _)) in ALL.iter().enumerate() {
            assert!(*a < 16);
            for (b, _) in &ALL[i + 1..] { assert_ne!(a, b, "two ID kinds share tag {a}") }
        }
    }
}

/// Dictionary-encoded term. The top 4 bits tag the kind (see [`id_tag`]); inline kinds carry their value in the low
/// 60 bits.
#[derive(Copy, Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct TermId(pub u64);

impl TermId {
    /// Whether every ID continues the dense range starting at this ID,
    /// after exactly `skip` values. Checking the endpoints alone would
    /// miss a repeated ID followed by a hole in the same batch.
    pub fn continues(self, skip: usize, ids: &[TermId]) -> bool {
        if ids.is_empty() { return true; }
        let Some(next) = self.0.checked_add(skip as u64) else { return false };
        if next.checked_add((ids.len() - 1) as u64).is_none() { return false; }
        // An OR reduction lets the compiler check multiple lanes at once.
        ids.iter().enumerate().fold(0, |diff, (i, s)| diff | (s.0 ^ (next + i as u64))) == 0
    }
}

/// The six orderings of (subject, predicate, object).
#[derive(Copy, Clone, Debug, PartialEq, Eq, Hash)]
pub enum Perm { Spo, Sop, Pso, Pos, Osp, Ops }

impl Perm {
    pub const ALL: [Perm; 6] = [Perm::Spo, Perm::Sop, Perm::Pso, Perm::Pos, Perm::Osp, Perm::Ops];
    /// Positions of S=0, P=1, O=2 in this ordering's key.
    pub fn order(self) -> [usize; 3] {
        match self {
            Perm::Spo => [0, 1, 2], Perm::Sop => [0, 2, 1], Perm::Pso => [1, 0, 2],
            Perm::Pos => [1, 2, 0], Perm::Osp => [2, 0, 1], Perm::Ops => [2, 1, 0],
        }
    }
}

/// Columnar batch of triples in a permutation's key order (col[0] = first key component).
#[derive(Default, Debug, Clone)]
pub struct TripleBatch { pub cols: [Vec<TermId>; 3] }

impl TripleBatch {
    pub fn len(&self) -> usize { self.cols[0].len() }
    pub fn is_empty(&self) -> bool { self.len() == 0 }
}

/// One change of a write: insert or delete a triple.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Change { Insert, Delete }

/// The graph a change applies to (task #36). Named graphs are given as IRIs, not IDs: a graph the dictionary has not
/// seen yet is interned in the same commit as its first quads.
#[derive(Clone, PartialEq, Eq, Hash, Debug)]
pub enum GraphTarget { Default, Named(triplelight_rdf::NamedNode) }

/// The graphs a `DROP` or `CLEAR` applies to, as in SPARQL 1.1 Update.
#[derive(Clone, PartialEq, Eq, Debug)]
pub enum GraphScope {
    Graph(triplelight_rdf::NamedNode),
    /// The default graph, which always exists: dropping it only empties it.
    Default,
    /// Every named graph.
    Named,
    /// The default graph and every named graph.
    All,
}

/// One step of a dataset update. A list of steps is applied in order and atomically (all or none), against the
/// state the previous steps left.
///
/// Existence rules, checked against that state: `Create` of a graph in the catalog fails unless `silent`;
/// `Drop`/`Clear` of `GraphScope::Graph` naming an absent graph fails unless `silent` (and then does nothing).
/// `Clear` keeps the graph in the catalog, `Drop` removes it. Inserting into an absent named graph adds it to the
/// catalog; deleting its last triple keeps it there.
#[derive(Clone, PartialEq, Eq, Debug)]
pub enum DatasetChange {
    Quad(GraphTarget, Change, triplelight_rdf::Triple),
    Create { graph: triplelight_rdf::NamedNode, silent: bool },
    Drop { target: GraphScope, silent: bool },
    Clear { target: GraphScope, silent: bool },
}
