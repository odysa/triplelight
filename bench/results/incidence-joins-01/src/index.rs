//! Equal-neighborhood rectangles. Grouping is local to each predicate.
use super::{
    Result, ensure,
    incidence::Side,
    invalid,
    limits::Limits,
    packed::{Codec, put, take},
};
use std::{
    collections::{BTreeMap, HashMap},
    fs::File,
    io::{BufReader, Read},
    path::Path,
};

pub type Facts = BTreeMap<u64, Vec<(u64, u64)>>;
pub fn input(path: &Path, limits: Limits) -> Result<Facts> {
    let mut db = Facts::new();
    stream(path, limits, |s, p, o| {
        db.entry(p).or_default().push((s, o));
        db.len()
    })?;
    Ok(db)
}

pub fn stream(
    path: &Path,
    limits: Limits,
    mut add: impl FnMut(u64, u64, u64) -> usize,
) -> Result<()> {
    let file = File::open(path)?;
    let size = file.metadata()?.len();
    ensure(
        size.is_multiple_of(24) && size / 24 <= limits.rows as u64,
        "wrong row size or test limit",
    )?;
    let mut f = BufReader::with_capacity(1 << 20, file);
    let mut prev = None;
    let mut row = [0u8; 24];
    for _ in 0..size / 24 {
        f.read_exact(&mut row)?;
        let mut r = row.as_slice();
        let t = (take(&mut r)?, take(&mut r)?, take(&mut r)?);
        ensure(
            prev.is_none_or(|p| p < t),
            "source must be sorted strictly by SPO",
        )?;
        ensure(add(t.0, t.1, t.2) <= 1_000_000, "predicate limit")?;
        prev = Some(t);
    }
    ensure(f.read(&mut row)? == 0, "source changed length")?;
    Ok(())
}

pub struct Relation {
    id: u64,
    rows: usize,
    groups: usize,
    mode: usize,
    endpoints: [Side; 2],
}

impl Relation {
    pub fn object_stars(id: u64, rows: usize, endpoints: [Side; 2]) -> Self {
        Self {
            id,
            rows,
            mode: 3,
            groups: endpoints[1].len(),
            endpoints,
        }
    }
    pub fn id(&self) -> u64 {
        self.id
    }
    pub fn side(&self, object: bool) -> &Side {
        &self.endpoints[object as usize]
    }
    fn build(id: u64, pairs: &[(u64, u64)], mode: usize, codec: Codec) -> Self {
        let mut swapped;
        let pairs = if mode >= 2 {
            swapped = pairs.iter().map(|&(x, y)| (y, x)).collect::<Vec<_>>();
            swapped.sort_unstable();
            &swapped[..]
        } else {
            pairs
        };
        let fold = matches!(mode, 1 | 2);
        let mut groups = 0;
        let mut seen = HashMap::new();
        let mut anchors = Vec::new();
        let mut other = Vec::new();
        for list in pairs.chunk_by(|a, b| a.0 == b.0) {
            let mut label = groups;
            if fold {
                let terms: Vec<_> = list.iter().map(|p| p.1).collect();
                // Equality checks the full sorted list, including its length.
                label = *seen.entry(terms).or_insert(groups);
            }
            if label == groups {
                other.extend(list.iter().map(|p| (p.1, label)));
                groups += 1;
            }
            anchors.push((list[0].0, label));
        }
        drop(seen);
        let mut endpoints = [
            Side::build(anchors, groups, codec),
            Side::build(other, groups, codec),
        ];
        if mode >= 2 {
            endpoints.swap(0, 1);
        }
        Self {
            id,
            rows: pairs.len(),
            groups,
            mode,
            endpoints,
        }
    }
    fn bytes(&self) -> usize {
        32 + self.endpoints.iter().map(Side::bytes).sum::<usize>()
    }
    fn pack(&self, out: &mut Vec<u8>) {
        for x in [
            self.id,
            self.rows as u64,
            self.groups as u64,
            self.mode as u64,
        ] {
            put(out, x)
        }
        for s in &self.endpoints {
            s.pack(out)
        }
    }

    fn read(src: &mut &[u8], remaining: usize, scratch: usize) -> Result<Self> {
        let id = take(src)?;
        let rows = take(src)? as usize;
        let groups = take(src)? as usize;
        let mode = take(src)? as usize;
        ensure(
            groups > 0 && groups <= rows && rows <= remaining && mode < 4,
            "bad relation header",
        )?;
        let left = Side::read(src, rows, groups, mode < 2, mode == 0, scratch)?;
        let right = Side::read(src, rows, groups, mode >= 2, mode == 3, scratch)?;
        let computed = (0..groups)
            .map(|i| left.group(i).len() as u128 * right.group(i).len() as u128)
            .sum::<u128>();
        ensure(computed == rows as u128, "cardinality mismatch")?;
        Ok(Self {
            id,
            rows,
            groups,
            mode,
            endpoints: [left, right],
        })
    }
}

pub struct Image {
    relations: Vec<Relation>,
    pub limits: Limits,
    rows: usize,
}

impl Image {
    pub fn from_sorted(parts: impl Iterator<Item = Relation>, limits: Limits) -> Self {
        let relations: Vec<_> = parts.collect();
        let rows = relations.iter().map(|r| r.rows).sum();
        Self {
            relations,
            rows,
            limits,
        }
    }
    #[cfg(test)]
    pub fn build(facts: &Facts, policy: &str) -> Result<Self> {
        Self::write(facts, policy, Codec::Auto)
    }
    pub fn write(facts: &Facts, policy: &str, codec: Codec) -> Result<Self> {
        let picks = policy.strip_prefix("pick-");
        if let Some(s) = picks {
            ensure(
                s.len() == facts.len() && s.bytes().all(|b| (b'0'..=b'3').contains(&b)),
                "invalid per-predicate choices",
            )?;
        }
        let candidates: &[usize] = match policy {
            "stars" => &[0],
            "forward" => &[1],
            "reverse" => &[2],
            "dual-stars" => &[3],
            "smallest" => &[0, 1, 2, 3],
            _ if picks.is_some() => &[],
            _ => return Err(invalid("unknown layout")),
        };
        let mut rows = 0usize;
        let mut relations = Vec::new();
        for (&p, edges) in facts {
            ensure(
                !edges.is_empty() && edges.is_sorted() && edges.windows(2).all(|x| x[0] != x[1]),
                "unique sorted edges required",
            )?;
            rows = rows
                .checked_add(edges.len())
                .ok_or_else(|| invalid("too many facts"))?;
            ensure(rows <= u32::MAX as usize, "row limit")?;
            let choice;
            let options = if let Some(v) = picks {
                choice = [(v.as_bytes()[relations.len()] - b'0') as usize];
                &choice[..]
            } else {
                candidates
            };
            let best = options
                .iter()
                .map(|&m| Relation::build(p, edges, m, codec))
                .min_by_key(|r| (r.bytes(), r.mode))
                .unwrap();
            relations.push(best);
        }
        Ok(Self {
            relations,
            rows,
            limits: Limits::default(),
        })
    }
    pub fn relations(&self) -> &[Relation] {
        &self.relations
    }
    pub fn lookup(&self, p: u64) -> Option<&Relation> {
        self.relations
            .binary_search_by_key(&p, Relation::id)
            .ok()
            .map(|i| &self.relations[i])
    }
    pub fn check_grouping(&self) -> Result<()> {
        for rel in &self.relations {
            if matches!(rel.mode, 1 | 2) {
                rel.side(rel.mode == 1).check_distinct(self.limits.cells)?;
            }
        }
        Ok(())
    }

    #[cfg(test)]
    pub fn pack(&self) -> Vec<u8> {
        self.encode(self.limits.bytes).unwrap()
    }

    pub fn encode(&self, limit: usize) -> Result<Vec<u8>> {
        let bytes = 24 + self.relations.iter().map(Relation::bytes).sum::<usize>();
        ensure(bytes <= limit, "image exceeds byte limit")?;
        let mut out = Vec::with_capacity(bytes);
        out.extend_from_slice(b"TLRECT02");
        put(&mut out, self.relations.len() as u64);
        put(&mut out, self.rows as u64);
        for rel in &self.relations {
            rel.pack(&mut out)
        }
        debug_assert_eq!(out.len(), bytes);
        Ok(out)
    }

    #[cfg(test)]
    pub fn read(input: &[u8]) -> Result<Self> {
        Self::admit(input, Limits::default())
    }
    pub fn admit(input: &[u8], limits: Limits) -> Result<Self> {
        ensure(input.len() <= limits.bytes, "image byte limit")?;
        let mut src = input
            .strip_prefix(b"TLRECT02")
            .ok_or_else(|| invalid("expected TLRECT02"))?;
        let n = take(&mut src)? as usize;
        let rows = take(&mut src)? as usize;
        ensure(
            rows <= limits.rows && n <= 1_000_000,
            "row or predicate limit",
        )?;
        ensure(n <= rows && n <= src.len() / 224, "bad image dimensions")?;
        let mut remaining = rows;
        let mut relations = Vec::with_capacity(n);
        let mut prev = None;
        for _ in 0..n {
            let rel = Relation::read(&mut src, remaining, limits.cells)?;
            ensure(prev.is_none_or(|p| p < rel.id), "predicate order")?;
            prev = Some(rel.id);
            remaining -= rel.rows;
            relations.push(rel);
        }
        ensure(
            src.is_empty() && remaining == 0,
            "trailing bytes or missing rows",
        )?;
        Ok(Self {
            relations,
            rows,
            limits,
        })
    }
    pub fn describe(&self) {
        let mut nav = 0;
        let mut total = 24;
        let mut members = 0;
        let mut groups = 0;
        let mut modes = [0; 4];
        for r in &self.relations {
            modes[r.mode] += 1;
            groups += r.groups;
            total += r.bytes();
            for side in &r.endpoints {
                nav += side.navigation();
                members += side.len();
            }
        }
        let headers = 24 + 32 * self.relations.len();
        println!(
            "image\trows={}\tpredicates={}\tgroups={groups}\tmembers={members}\tbytes={total}\theaders={headers}\tnavigation={nav}\tincidence={}\tmodes={},{},{},{}",
            self.rows,
            self.relations.len(),
            total - headers - nav,
            modes[0],
            modes[1],
            modes[2],
            modes[3]
        );
    }
}
