//! The SPO stream already has subject and secondary object order inside
//! each predicate. Assign object ranks once and retain this order.
use super::{
    Limits, Result,
    incidence::Side,
    index::{self, Image, Relation},
    packed::Codec,
};
use std::{
    collections::{BTreeMap, HashMap},
    hash::Hash,
    path::Path,
};

enum Pairs {
    Small(Vec<(u32, u32)>),
    Wide(Vec<(u64, u64)>),
}
impl Default for Pairs {
    fn default() -> Self {
        Self::Small(Vec::new())
    }
}
impl Pairs {
    fn push(&mut self, a: u64, b: u64) {
        match self {
            Self::Small(v) if (a | b) <= u32::MAX as u64 => v.push((a as u32, b as u32)),
            Self::Small(v) => {
                let mut pairs = Vec::with_capacity(v.len() + 1);
                pairs.extend(v.iter().map(|&(s, o)| (u64::from(s), u64::from(o))));
                pairs.push((a, b));
                *self = Self::Wide(pairs)
            }
            Self::Wide(v) => v.push((a, b)),
        }
    }
    fn finish(self, codec: Codec) -> ([Side; 2], usize) {
        match self {
            Self::Small(v) => cluster(v, codec),
            Self::Wide(v) => cluster(v, codec),
        }
    }
}

pub struct Builder {
    relations: BTreeMap<u64, Pairs>,
    limits: Limits,
}
impl Builder {
    pub fn ingest(src: &Path, limits: Limits) -> Result<Self> {
        let mut relations = BTreeMap::<u64, Pairs>::new();
        index::stream(src, limits, |s, p, o| {
            relations.entry(p).or_default().push(s, o);
            relations.len()
        })?;
        Ok(Self { relations, limits })
    }
    pub fn finish(self, codec: Codec) -> Image {
        let parts = self.relations.into_iter().map(|(p, data)| {
            let (sides, rows) = data.finish(codec);
            Relation::object_stars(p, rows, sides)
        });
        Image::from_sorted(parts, self.limits)
    }
}

fn cluster<T: Into<u64> + Copy + Ord + Hash>(
    pairs: Vec<(T, T)>,
    codec: Codec,
) -> ([Side; 2], usize) {
    let n = pairs.len();
    let mut terms: Vec<_> = pairs.iter().map(|pair| pair.1).collect();
    terms.sort_unstable();
    terms.dedup();
    let distinct = terms.len();
    let objects = Side::anchors(terms.iter().map(|&x| x.into()), codec);
    // Where most objects are distinct the sorted domain itself is a
    // rank dictionary. Avoid a hash table more expensive than the pairs.
    let labels: Vec<u32> = if distinct <= n / 16 {
        let dict: HashMap<_, _> = terms.into_iter().zip(0u32..).collect();
        pairs.iter().map(|t| dict[&t.1]).collect()
    } else {
        let ids = pairs
            .iter()
            .map(|t| terms.binary_search(&t.1).unwrap() as u32)
            .collect();
        drop(terms);
        ids
    };
    let keys = super::packed::Column::encode(pairs.iter().map(|x| x.0.into()), codec);
    drop(pairs);
    (
        [Side::memberships(keys, &labels, distinct, codec), objects],
        n,
    )
}

#[test]
fn same_image_for_compact_input_and_full_domain() {
    use std::collections::BTreeSet;
    for n in [0, 1, 2, 32, 65, 128, 4096] {
        for fanout in [1, 2, 3, 51, 200, 8192] {
            for last in [0, u32::MAX as u64, u64::MAX] {
                let mut list: BTreeSet<_> =
                    (0..n).map(|i| (i / 3, (13 * i + 11) % fanout)).collect();
                if n != 0 {
                    list.insert((last, last));
                }
                let mut facts = index::Facts::new();
                if !list.is_empty() {
                    facts.insert(0, list.into_iter().collect());
                }
                for codec in [Codec::Plain, Codec::Unit, Codec::Pages(7), Codec::Auto] {
                    let base = Image::write(&facts, "dual-stars", codec).unwrap();
                    let mut b = Builder {
                        relations: BTreeMap::new(),
                        limits: Limits::default(),
                    };
                    for (&p, rows) in &facts {
                        for &(s, o) in rows {
                            b.relations.entry(p).or_default().push(s, o)
                        }
                    }
                    let img = b.finish(codec);
                    assert_eq!(img.pack(), base.pack());
                    assert_eq!(Image::read(&img.pack()).unwrap().pack(), img.pack());
                }
            }
        }
    }
}
