//! Canonical class hierarchy over one source support. A tier is emitted
//! exactly once, even when several predicates depend on its entire partition.
use crate::defect::Pivot;
use crate::{
    Axis, Input, KEY, LIMIT, Lanes, MAX, Out, Profile, Result, Stage, check, crc, encode,
    encode_direct, offset,
};
use std::ops::Range;
const MAGIC: &[u8; 8] = b"FAM133.1";
const K: usize = 16;
enum Origin {
    Independent(Axis),
    WithUnit(Pivot),
}
struct Role {
    p: u64,
    stage: usize,
    arity: usize,
    width: usize,
    y: Axis,
    map: Lanes,
}
impl Role {
    fn emit(out: &mut Out, profile: &Profile, tier: usize, labels: &[usize]) -> Result<()> {
        let d = profile.arity;
        let n = labels.len() * d;
        let mut values = vec![0; n];
        for (old, &assigned) in labels.iter().enumerate() {
            let start = assigned * d;
            values[start..start + d].copy_from_slice(&profile.values[old * d..old * d + d]);
        }
        out.long(profile.p);
        out.number(tier);
        out.number(d);
        Axis::emit(out, &values)?;
        let mut order: Vec<_> = (0..n as u32).collect();
        order.sort_unstable_by_key(|&v| values[v as usize]);
        Lanes::emit(out, &values, false, order);
        Ok(())
    }
    fn read(b: &mut Input<'_>, n: usize, stages: &[Stage]) -> Result<Self> {
        let p = b.long()?;
        let stage = b.number()?;
        let arity = b.number()?;
        check(p <= KEY && stage <= stages.len() && (1..=K).contains(&arity) && n * arity <= MAX)?;
        let width = if stage == 0 {
            n
        } else {
            stages[stage - 1].width()
        };
        let labels = n / width * arity;
        let y = Axis::read(b, labels)?;
        check(y.at(labels - 1) <= KEY)?;
        let map = Lanes::read(b, labels)?;
        if arity > 1 {
            for base in (0..labels).step_by(arity) {
                let mut prev = map.forward(base, labels);
                for k in base + 1..base + arity {
                    let v = map.forward(k, labels);
                    check(v > prev)?;
                    prev = v
                }
            }
        }
        Ok(Self {
            p,
            stage,
            arity,
            width,
            y,
            map,
        })
    }
    fn node(&self, y: usize) -> usize {
        self.map.reverse(y) / self.arity * self.width
    }
    fn labels(&self, n: usize) -> usize {
        n / self.width * self.arity
    }
}
pub struct Family {
    n: usize,
    origin: Origin,
    stages: Vec<Stage>,
    roles: Vec<Role>,
}
pub struct JoinStats {
    pub ordinals: usize,
    pub ranks: usize,
    pub contradictions: usize,
}
impl Family {
    pub fn repaired(a: &Profile, b: &Profile, flat: bool) -> Result<Vec<u8>> {
        let raw = Pivot::repair(a, b, flat)?;
        let mut out = Out(MAGIC.to_vec());
        out.number(a.x.len());
        out.number(0);
        out.number(raw.len());
        out.0.extend_from_slice(&raw);
        out.number(0);
        let c = crc(&out.0);
        out.number(c as usize);
        check(out.0.len() <= LIMIT)?;
        Ok(out.0)
    }
    pub fn edits(&self) -> usize {
        self.core().map_or(0, Pivot::len)
    }
    pub fn emit(unit: &[&Profile], group: &[&Profile], flat: bool) -> Result<Vec<u8>> {
        let count = unit.len() + group.len();
        check((1..=K).contains(&count) && unit.len() <= 2)?;
        let seed = unit.first().or(group.first()).unwrap();
        let subjects = &seed.x;
        let n = subjects.len();
        check((1..=MAX).contains(&n) && unit.iter().all(|x| x.unit()))?;
        if !unit.iter().chain(group).all(|a| a.x == *subjects) {
            return Err("different subjects");
        }
        let mut out = Out(MAGIC.to_vec());
        out.number(n);
        out.number(group.len());
        if unit.is_empty() {
            out.number(0);
            Axis::emit(&mut out, subjects)?
        } else {
            let a = unit[0];
            let other = unit.get(1).map(|b| (b.p, b.values.as_slice()));
            let raw = match encode_direct(subjects, a.p, &a.values, other, flat) {
                Err("direct extent") => encode(subjects, a.p, &a.values, other, flat)?,
                v => v?,
            };
            out.number(raw.len());
            out.0.extend_from_slice(&raw)
        }
        let mut families = group.to_vec();
        families.sort_unstable_by_key(|p| (n - p.width, p.p));
        let mut roles = Out(Vec::new());
        let mut order: Vec<u32> = if families.is_empty() {
            Vec::new()
        } else {
            (0..n as u32).collect()
        };
        let mut parent = n;
        let mut count = 0usize;
        let slot = out.0.len();
        out.number(0);
        for q in families {
            let width = q.width;
            if parent % width != 0 {
                return Err("nondivisor");
            }
            let mut translate = vec![usize::MAX; n / width];
            let mut labels = Vec::with_capacity(n);
            let mut next = 0;
            for (at, &s) in order.iter().enumerate() {
                let group = q.class(s as usize);
                if translate[group] == usize::MAX {
                    translate[group] = next;
                    next += 1
                }
                let code = translate[group];
                if code * width / parent != at / parent {
                    return Err("crossing class");
                }
                labels.push(code as u32)
            }
            check(next == n / width)?;
            if width != parent {
                let mut dest = vec![0u32; n];
                let mut tail: Vec<_> = (0..n / width).map(|x| x * width).collect();
                for (i, &x) in order.iter().enumerate() {
                    let code = labels[i] as usize;
                    let q = &mut tail[code];
                    check(*q < (code + 1) * width)?;
                    dest[*q] = x;
                    *q += 1
                }
                Stage::emit(&mut out, parent, width, labels)?;
                order = dest;
                count += 1;
                parent = width;
            }
            Role::emit(&mut roles, q, count, &translate)?;
        }
        out.0[slot..slot + 4].copy_from_slice(&(count as u32).to_le_bytes());
        out.0.extend_from_slice(&roles.0);
        let c = crc(&out.0);
        out.number(c as usize);
        check(out.0.len() <= LIMIT)?;
        Ok(out.0)
    }
    pub fn read(raw: &[u8]) -> Result<Self> {
        check((28..=LIMIT).contains(&raw.len()))?;
        let (body, tail) = raw.split_at(raw.len() - 4);
        check(crc(body) == u32::from_le_bytes(tail.try_into().unwrap()))?;
        let mut b = Input(body);
        check(b.take(8)? == MAGIC)?;
        let n = b.number()?;
        let count = b.number()?;
        let bytes = b.number()?;
        check((1..=MAX).contains(&n) && count <= K)?;
        let mut used = Vec::with_capacity(K);
        let origin = if bytes == 0 {
            let x = Axis::read(&mut b, n)?;
            check(x.at(n - 1) <= KEY)?;
            Origin::Independent(x)
        } else {
            let origin = Pivot::read(b.take(bytes)?)?;
            let r = &origin.body;
            check(
                r.rows() == n
                    && r.sx + (r.x.len() - 1) as u64 <= KEY
                    && r.oy + (r.y.len() - 1) as u64 <= KEY,
            )?;
            used.extend_from_slice(r.predicates());
            check(used.iter().all(|&p| p <= KEY))?;
            Origin::WithUnit(origin)
        };
        let m = b.number()?;
        check(m <= count && (1..=K).contains(&(count + used.len())))?;
        let mut parent = n;
        let mut stages = Vec::with_capacity(m);
        for _ in 0..m {
            let a = Stage::read(&mut b, n, parent)?;
            parent = a.width();
            stages.push(a)
        }
        let mut roles = Vec::with_capacity(count);
        let mut level = 0;
        for _ in 0..count {
            let r = Role::read(&mut b, n, &stages)?;
            check(!used.contains(&r.p) && r.stage >= level && r.stage <= level + 1)?;
            level = r.stage;
            used.push(r.p);
            roles.push(r)
        }
        check(b.0.is_empty() && level == m)?;
        Ok(Self {
            n,
            origin,
            stages,
            roles,
        })
    }
    pub fn retained(&self) -> usize {
        size_of::<Self>()
            + match &self.origin {
                Origin::Independent(a) => a.heap(),
                Origin::WithUnit(r) => r.retained(),
            }
            + self.stages.capacity() * size_of::<Stage>()
            + self.roles.capacity() * size_of::<Role>()
            + self.stages.iter().map(Stage::heap).sum::<usize>()
            + self
                .roles
                .iter()
                .map(|r| r.y.heap() + r.map.heap())
                .sum::<usize>()
    }
    pub fn shape(&self) -> Vec<(usize, usize)> {
        self.stages
            .iter()
            .map(|s| (s.width(), s.planes()))
            .collect()
    }
    fn core(&self) -> Option<&Pivot> {
        match &self.origin {
            Origin::Independent(_) => None,
            Origin::WithUnit(r) => Some(r),
        }
    }
    fn units(&self) -> usize {
        self.core().map_or(0, |x| x.body.predicates().len())
    }
    fn x(&self, i: usize) -> u64 {
        match &self.origin {
            Origin::Independent(a) => a.at(i),
            Origin::WithUnit(r) => r.body.sx + r.body.x.select(i, true) as u64,
        }
    }
    fn prefix(&self, u: u64) -> usize {
        match &self.origin {
            Origin::Independent(a) => a.lower(u),
            Origin::WithUnit(r) => r.body.x.prefix(offset(r.body.sx, &r.body.x, u)),
        }
    }
    pub fn owners(&self) -> Vec<(u64, usize)> {
        let mut owners = Vec::new();
        if let Some(r) = self.core() {
            owners.extend(r.body.predicates().iter().map(|&p| (p, self.n)))
        }
        owners.extend(self.roles.iter().map(|r| (r.p, r.arity * self.n)));
        owners
    }
    fn group(&self, r: &Role, mut x: usize) -> usize {
        for t in &self.stages[..r.stage] {
            x = t.forward(x)
        }
        x / r.width
    }
    fn original(&self, r: &Role, mut x: usize) -> usize {
        for t in self.stages[..r.stage].iter().rev() {
            x = t.reverse(x)
        }
        x
    }
    fn local(&self, r: &Role, start: usize, mut bound: usize) -> usize {
        for t in &self.stages[..r.stage] {
            bound = t.prefix(start, bound)
        }
        bound - start
    }
    pub fn at(&self, slot: usize, reverse: bool, j: usize) -> [u64; 2] {
        let units = self.units();
        if slot < units {
            return self.core().unwrap().at(slot == 1, reverse, j);
        }
        let r = &self.roles[slot - units];
        if reverse {
            let o = j / r.width;
            let x = self.original(r, r.node(o) + j % r.width);
            [r.y.at(o), self.x(x)]
        } else {
            let x = j / r.arity;
            let a = self.group(r, x) * r.arity + j % r.arity;
            [self.x(x), r.y.at(r.map.forward(a, r.labels(self.n)))]
        }
    }
    pub fn lower(&self, slot: usize, reverse: bool, pair: [u64; 2]) -> usize {
        let units = self.units();
        if slot < units {
            return self.core().unwrap().lower(slot == 1, reverse, pair);
        }
        let r = &self.roles[slot - units];
        if reverse {
            let o = r.y.lower(pair[0]);
            let mut i = o * r.width;
            if o < r.labels(self.n) && r.y.at(o) == pair[0] {
                i += self.local(r, r.node(o), self.prefix(pair[1]))
            }
            i
        } else {
            let x = self.prefix(pair[0]);
            let mut i = x * r.arity;
            if x < self.n && self.x(x) == pair[0] {
                let at = self.group(r, x) * r.arity;
                let y = r.y.lower(pair[1]);
                for j in at..at + r.arity {
                    if r.map.forward(j, r.labels(self.n)) >= y {
                        break;
                    }
                    i += 1
                }
            }
            i
        }
    }
    pub fn conjunction(
        &self,
        filters: &[(usize, u64)],
        bounds: Range<u64>,
        stats: &mut JoinStats,
    ) -> usize {
        if bounds.is_empty() {
            return 0;
        }
        let mut singleton = None;
        let mut left = 0;
        let mut right = self.n;
        let mut layer = None;
        let units = self.units();
        for &(slot, o) in filters {
            if slot < units {
                let Some(s) = self.core().unwrap().subject(slot == 1, o) else {
                    return 0;
                };
                if singleton.is_some_and(|c| c != s) {
                    stats.contradictions += 1;
                    return 0;
                }
                singleton = Some(s);
            } else {
                let r = &self.roles[slot - units];
                let k = r.y.lower(o);
                if k == r.labels(self.n) || r.y.at(k) != o {
                    return 0;
                }
                let start = r.node(k);
                stats.ordinals += 1;
                if start >= right || start + r.width <= left {
                    stats.contradictions += 1;
                    return 0;
                }
                if r.width < right - left {
                    left = start;
                    right = start + r.width;
                    layer = Some(r)
                }
            }
        }
        if let Some(s) = singleton {
            if !bounds.contains(&s) {
                return 0;
            }
            let i = self.prefix(s);
            return usize::from(layer.is_none_or(|r| self.group(r, i) == left / r.width));
        }
        let lo = self.prefix(bounds.start);
        let hi = self.prefix(bounds.end);
        if let Some(r) = layer {
            if lo == 0 && hi == self.n {
                return right - left;
            }
            stats.ranks += 2 * r.stage;
            self.local(r, left, hi) - self.local(r, left, lo)
        } else {
            hi - lo
        }
    }
    pub fn compressed_box(
        &self,
        a: Range<u64>,
        b: Range<u64>,
        c: Range<u64>,
        stats: &mut crate::Visits,
    ) -> Result<usize> {
        self.core().ok_or("absent pivot")?.count(a, b, c, stats)
    }
}

// Source sharing is admitted only after full axis equality. The planner
// charges the exact retained and wire dimensions from the two checked
// constituent images. The final composite is independently read again.
impl Family {
    pub fn share_price(&self, raw: &[u8]) -> Result<(usize, usize)> {
        let Origin::Independent(axis) = &self.origin else {
            return Err("not a grouped origin");
        };
        let mut b = Input(raw);
        check(
            b.take(8)? == MAGIC
                && b.number()? == self.n
                && b.number()? == self.roles.len()
                && b.number()? == 0,
        )?;
        let before = b.0.len();
        Axis::read(&mut b, self.n)?;
        let axis_bytes = before - b.0.len();
        // Group loses header (20), original support and CRC (4). Unit loses
        // empty stage count (4). One copy of the Family handle survives.
        Ok((28 + axis_bytes, size_of::<Self>() + axis.heap()))
    }
    pub fn combine(core: &[u8], hierarchy: &[u8]) -> Result<Vec<u8>> {
        let unit = Self::read(core)?;
        let levels = Self::read(hierarchy)?;
        check(
            unit.n == levels.n && unit.roles.is_empty() && unit.units() > 0 && levels.units() == 0,
        )?;
        let (saved, _) = levels.share_price(hierarchy)?;
        for i in 0..unit.n {
            if unit.x(i) != levels.x(i) {
                return Err("axis identity");
            }
        }
        let mut out = Out(core[..core.len() - 8].to_vec());
        out.0[12..16].copy_from_slice(&hierarchy[12..16]);
        out.0
            .extend_from_slice(&hierarchy[saved - 8..hierarchy.len() - 4]);
        let k = crc(&out.0);
        out.number(k as usize);
        check(out.0.len() == core.len() + hierarchy.len() - saved)?;
        Ok(out.0)
    }
}
