//! A raw predicate is a strictly ordered list of HDT subject/object pairs.
//! The high half of a key is the lookup column. An absent endpoint has no edges.
use std::{collections::HashMap, path::PathBuf, rc::Rc};

pub type Table = Rc<Vec<u64>>;

pub struct Slice {
    root: PathBuf,
    tables: HashMap<String, (Table, Table)>,
}
impl Slice {
    pub fn new(root: PathBuf) -> Self {
        Self {
            root,
            tables: HashMap::new(),
        }
    }

    pub fn get(&mut self, name: &str) -> (Table, Table) {
        self.tables
            .entry(name.to_owned())
            .or_insert_with(|| {
                assert!(
                    name == "any"
                        || name
                            .strip_prefix('P')
                            .is_some_and(|s| s.parse::<u32>().is_ok())
                );
                let bytes = std::fs::read(self.root.join(format!("{name}.pairs"))).unwrap();
                assert_eq!(bytes.len() % 8, 0);
                let f: Vec<u64> = bytes
                    .as_chunks::<8>()
                    .0
                    .iter()
                    .copied()
                    .map(u64::from_le_bytes)
                    .collect();
                assert!(f.windows(2).all(|w| w[0] < w[1]));
                let mut r: Vec<_> = f.iter().map(|v| v.rotate_left(32)).collect();
                r.sort_unstable();
                (Rc::new(f), Rc::new(r))
            })
            .clone()
    }
}

pub fn adjacent(table: &[u64], id: u32) -> &[u64] {
    let first = table.partition_point(|&v| (v >> 32) < u64::from(id));
    let n = table[first..]
        .iter()
        .take(16)
        .take_while(|&&v| (v >> 32) == u64::from(id))
        .count();
    let rest = if n == 16 {
        table[first + n..].partition_point(|&v| (v >> 32) == u64::from(id))
    } else {
        0
    };
    &table[first..first + n + rest]
}

pub fn contains(table: &[u64], a: u32, b: u32) -> bool {
    table
        .binary_search(&(u64::from(a) << 32 | u64::from(b)))
        .is_ok()
}

#[derive(Default)]
struct Marks(Vec<u64>);

impl Marks {
    fn new_id(&mut self, v: u32) -> bool {
        let word = (v >> 6) as usize;
        if self.0.len() <= word {
            self.0.resize(word + 1, 0);
        }
        let bit = 1u64 << (v % 64);
        let first = self.0[word] & bit == 0;
        self.0[word] |= bit;
        first
    }
}

pub struct Expansion {
    pub forward: Vec<Table>,
    pub reverse: Vec<Table>,
    pub quantifier: char,
}

impl Expansion {
    pub fn links(&self, back: bool) -> &[Table] {
        if back { &self.reverse } else { &self.forward }
    }

    /// Set-valued path operators. A '+' seed is inserted only if revisited.
    pub fn endpoints(&self, back: bool, id: u32) -> Vec<u32> {
        use std::collections::HashSet;
        let mut out = Vec::new();
        let mut seen = HashSet::new();
        let mut bits = None;
        let mut add = |x, out: &mut Vec<u32>| {
            if out.len() == 4096 && bits.is_none() {
                let mut marks = Marks::default();
                for &v in out.iter() {
                    marks.new_id(v);
                }
                bits = Some(marks);
            }
            let fresh = match &mut bits {
                Some(m) => m.new_id(x),
                None => seen.insert(x),
            };
            if fresh {
                out.push(x);
            }
        };
        let links = self.links(back);
        let mut cursor = 0;
        if matches!(self.quantifier, '?' | '*') {
            add(id, &mut out);
        } else {
            assert_eq!(self.quantifier, '+');
            for table in links {
                for &pair in adjacent(table, id) {
                    add(pair as u32, &mut out);
                }
            }
        }
        if self.quantifier == '?' {
            for table in links {
                for &pair in adjacent(table, id) {
                    add(pair as u32, &mut out);
                }
            }
        } else {
            while cursor < out.len() {
                for table in links {
                    for &pair in adjacent(table, out[cursor]) {
                        add(pair as u32, &mut out);
                    }
                }
                cursor += 1;
            }
        }
        out.sort_unstable();
        out
    }
}

/// Two passes over the directed relation. Vertices in nontrivial strongly
/// connected components and singleton self-edges are exactly the '+' diagonal.
pub fn cyclic(f: &[u64], r: &[u64]) -> Vec<u32> {
    let mut seen = Marks::default();
    let mut finish = Vec::new();
    let mut path = Vec::new();
    for root in f.iter().map(|&v| (v >> 32) as u32) {
        if !seen.new_id(root) {
            continue;
        }
        path.push((root, adjacent(f, root)));
        while let Some((v, rest)) = path.last_mut() {
            if let Some((&p, tail)) = rest.split_first() {
                *rest = tail;
                let w = p as u32;
                if seen.new_id(w) {
                    path.push((w, adjacent(f, w)));
                }
            } else {
                finish.push(*v);
                path.pop();
            }
        }
    }
    let mut marked = Marks::default();
    let mut comp = Vec::new();
    let mut result = Vec::new();
    for root in finish.into_iter().rev() {
        if !marked.new_id(root) {
            continue;
        }
        comp.clear();
        comp.push(root);
        let mut cursor = 0;
        while cursor < comp.len() {
            for &p in adjacent(r, comp[cursor]) {
                if marked.new_id(p as u32) {
                    comp.push(p as u32);
                }
            }
            cursor += 1;
        }
        if comp.len() > 1 || contains(f, root, root) {
            result.extend_from_slice(&comp);
        }
    }
    result.sort_unstable();
    result
}
