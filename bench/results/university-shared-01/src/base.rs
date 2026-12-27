//! Immutable functional, injective RDF predicate owners over a shared ID
//! domain. The joint format only admits a proved noncrossing endpoint join.
#![forbid(unsafe_code)]
mod lanes;
mod nest;
mod plane;
use lanes::Lanes;
pub use lanes::Visits;
use nest::Nest;
use plane::Plane;
use std::ops::Range;
pub type Result<T> = std::result::Result<T, &'static str>;
const MAX: usize = 1 << 22;
const LIMIT: usize = 64 << 20;
const MARK: &[u8; 8] = b"ORD132.1";
fn check(ok: bool) -> Result<()> {
    if ok { Ok(()) } else { Err("invalid structure") }
}
struct Out(Vec<u8>);
impl Out {
    fn number(&mut self, k: usize) {
        self.0
            .extend_from_slice(&u32::try_from(k).unwrap().to_le_bytes())
    }
    fn long(&mut self, k: u64) {
        self.0.extend_from_slice(&k.to_le_bytes())
    }
}
struct Input<'a>(&'a [u8]);
impl<'a> Input<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        check(n <= self.0.len())?;
        let (b, t) = self.0.split_at(n);
        self.0 = t;
        Ok(b)
    }
    fn number(&mut self) -> Result<usize> {
        Ok(u32::from_le_bytes(self.take(4)?.try_into().unwrap()) as usize)
    }
    fn long(&mut self) -> Result<u64> {
        Ok(u64::from_le_bytes(self.take(8)?.try_into().unwrap()))
    }
}
fn crc(data: &[u8]) -> u32 {
    let mut v = !0u32;
    for &b in data {
        v ^= u32::from(b);
        for _ in 0..8 {
            v = (v >> 1) ^ if v & 1 != 0 { 0x82f63b78 } else { 0 }
        }
    }
    !v
}
fn mask(base: u64, ids: &[u64], span: usize) -> Result<Vec<u64>> {
    let mut b = vec![0u64; span.div_ceil(64)];
    for &x in ids {
        let d = x.checked_sub(base).ok_or("axis base")?;
        check(d < span as u64)?;
        let d = d as usize;
        let m = 1 << (d % 64);
        check(b[d / 64] & m == 0)?;
        b[d / 64] |= m;
    }
    Ok(b)
}
fn limits(v: &[u64]) -> Result<(u64, usize)> {
    let lo = *v.iter().min().ok_or("empty")?;
    let hi = *v.iter().max().unwrap();
    if hi - lo >= (2 * MAX) as u64 {
        return Err("sparse axis");
    }
    Ok((lo, (hi - lo) as usize + 1))
}
/// For a pair the primary role always occupies closing positions.
/// The caller may price either orientation. A successful result includes
/// a full proof that each subject owns its matching two endpoints.
pub fn encode(
    x: &[u64],
    p: u64,
    y: &[u64],
    other: Option<(u64, &[u64])>,
    flat: bool,
) -> Result<Vec<u8>> {
    build(x, p, y, other, flat, false)
}
/// Same wire format without sorting any edge keys. The joint witness
/// supplies close order as it checks the identity of every popped row.
/// A single owner only takes this path if its extent is at most 2n.
pub fn encode_direct(
    x: &[u64],
    p: u64,
    y: &[u64],
    other: Option<(u64, &[u64])>,
    flat: bool,
) -> Result<Vec<u8>> {
    build(x, p, y, other, flat, true)
}
fn build(
    x: &[u64],
    p: u64,
    y: &[u64],
    other: Option<(u64, &[u64])>,
    flat: bool,
    direct: bool,
) -> Result<Vec<u8>> {
    let n = x.len();
    check(n > 0 && n <= MAX && y.len() == n && x.windows(2).all(|s| s[0] < s[1]))?;
    let (sx, sw) = limits(x)?;
    let (mut oy, mut ow) = limits(y)?;
    let mut order = Vec::new();
    if let Some((q, z)) = other {
        check(p != q && z.len() == n)?;
        let (lo, k) = limits(z)?;
        let high = (oy + (ow - 1) as u64).max(lo + (k - 1) as u64);
        oy = oy.min(lo);
        if high - oy != (2 * n - 1) as u64 {
            return Err("union not contiguous");
        }
        ow = 2 * n;
        let mut endpoint = vec![0i32; ow];
        for (i, (&a, &b)) in y.iter().zip(z).enumerate() {
            let j = (a - oy) as usize;
            let k = (b - oy) as usize;
            if j <= k || endpoint[j] != 0 || endpoint[k] != 0 {
                return Err("not disjoint ordered roles");
            }
            endpoint[j] = i as i32 + 1;
            endpoint[k] = -(i as i32) - 1;
        }
        if direct {
            order.reserve_exact(n)
        }
        let mut stack = Vec::with_capacity(nest::LIMIT);
        let mut lengths = Vec::with_capacity(nest::LIMIT);
        for code in endpoint {
            if code < 0 {
                if stack.len() == nest::LIMIT {
                    return Err("height pressure");
                }
                stack.push(-code)
            } else if code == 0 || stack.pop() != Some(code) {
                return Err("crossing or unmatched endpoints");
            } else {
                let i = code as usize - 1;
                if direct {
                    order.push(i as u32)
                }
                let len = y[i] - z[i];
                if !lengths.contains(&len) {
                    if lengths.len() == nest::LIMIT {
                        return Err("length pressure");
                    }
                    lengths.push(len)
                }
            }
        }
        check(stack.is_empty())?
    } else if direct {
        if ow > 2 * n {
            return Err("direct extent");
        }
        order = vec![u32::MAX; ow];
        for (j, &v) in y.iter().enumerate() {
            let slot = &mut order[(v - oy) as usize];
            check(*slot == u32::MAX)?;
            *slot = j as u32;
        }
        order.retain(|&q| q != u32::MAX);
    }
    if !direct {
        order = (0..n as u32).collect();
        order.sort_unstable_by_key(|&i| y[i as usize]);
    }
    let mut out = Out(MARK.to_vec());
    out.number(n);
    out.number(usize::from(other.is_some()));
    out.long(p);
    out.long(other.map_or(0, |x| x.0));
    out.long(sx);
    out.long(oy);
    Plane::emit(&mut out, sw, &mask(sx, x, sw)?);
    Plane::emit(&mut out, ow, &mask(oy, y, ow)?);
    Lanes::emit(&mut out, y, flat, order);
    let digest = crc(&out.0);
    out.number(digest as usize);
    if out.0.len() > LIMIT {
        return Err("image cap");
    }
    Ok(out.0)
}
#[derive(Debug)]
pub struct Relation {
    n: usize,
    p: [u64; 2],
    sx: u64,
    oy: u64,
    x: Plane,
    y: Plane,
    perm: Lanes,
    nest: Option<Nest>,
}
fn offset(base: u64, axis: &Plane, v: u64) -> usize {
    v.saturating_sub(base).min(axis.len() as u64) as usize
}
impl Relation {
    pub fn open(raw: &[u8]) -> Result<Self> {
        check((52..=LIMIT).contains(&raw.len()))?;
        let (body, last) = raw.split_at(raw.len() - 4);
        check(u32::from_le_bytes(last.try_into().unwrap()) == crc(body))?;
        let mut b = Input(body);
        check(b.take(8)? == MARK)?;
        let n = b.number()?;
        let pair = b.number()?;
        let p = [b.long()?, b.long()?];
        let sx = b.long()?;
        let oy = b.long()?;
        check(n > 0 && n <= MAX && (pair == 0 && p[1] == 0 || pair == 1 && p[0] != p[1]))?;
        let x = Plane::read(&mut b, 2 * MAX)?;
        let y = Plane::read(&mut b, 2 * MAX)?;
        check(
            x.ones() == n
                && x.bit(0)
                && x.bit(x.len() - 1)
                && y.ones() == n
                && sx.checked_add((x.len() - 1) as u64).is_some()
                && oy.checked_add((y.len() - 1) as u64).is_some(),
        )?;
        let nest = if pair == 1 {
            check(y.len() == 2 * n)?;
            Some(Nest::read(&y)?)
        } else {
            check(y.bit(0) && y.bit(y.len() - 1))?;
            None
        };
        let perm = Lanes::read(&mut b, n)?;
        check(b.0.is_empty())?;
        Ok(Self {
            n,
            p,
            sx,
            oy,
            x,
            y,
            perm,
            nest,
        })
    }
    /// Return no usable image if the emitted wire or resident body
    /// exceeds credit. Optional accelerators are derived only after a
    /// successful checked read. No hard allocator/RSS guarantee.
    pub fn admitted(raw: &[u8], wire: usize, resident: usize, prefer_guide: bool) -> Result<Self> {
        if raw.len() > wire {
            return Err("wire credit");
        }
        let mut r = Self::open(raw)?;
        let core = r.size();
        if core > resident {
            return Err("resident credit");
        }
        let extra = r.x.guide_cost() + r.y.guide_cost() + r.perm.guide_cost();
        if prefer_guide && extra <= resident - core {
            r.x.guide();
            r.y.guide();
            r.perm.guide();
            if r.size() > resident {
                return Err("guide allocation");
            }
        }
        Ok(r)
    }
    pub fn size(&self) -> usize {
        size_of::<Self>()
            + self.x.size()
            + self.y.size()
            + self.perm.heap()
            + self.nest.as_ref().map_or(0, Nest::heap)
    }
    pub fn stats(&self) -> [usize; 8] {
        let [h, k, a] = self.nest.as_ref().map_or([0; 3], Nest::shape);
        [
            self.perm.runs(self.n),
            self.x.size(),
            self.y.size(),
            self.perm.heap(),
            self.nest.as_ref().map_or(0, Nest::heap),
            h,
            k,
            a,
        ]
    }
    pub fn predicates(&self) -> &[u64] {
        &self.p[..1 + usize::from(self.nest.is_some())]
    }
    pub fn rows(&self) -> usize {
        self.n
    }
    fn mate(&self, pos: usize) -> usize {
        self.nest.as_ref().unwrap().mate(&self.y, pos)
    }
    fn prefix(&self, other: bool, reverse: bool, key: u64) -> usize {
        if !reverse {
            return self.x.prefix(offset(self.sx, &self.x, key));
        }
        let i = offset(self.oy, &self.y, key);
        let r = self.y.prefix(i);
        if other { i - r } else { r }
    }
    pub fn at(&self, other: bool, reverse: bool, ord: usize) -> Option<[u64; 2]> {
        if ord >= self.n || other && self.nest.is_none() {
            return None;
        }
        if reverse {
            let y = self.y.select(ord, !other);
            let rank = if other {
                self.y.prefix(self.mate(y))
            } else {
                ord
            };
            let x = self.x.select(self.perm.reverse(rank), true);
            Some([self.oy + y as u64, self.sx + x as u64])
        } else {
            let x = self.x.select(ord, true);
            let close = self.y.select(self.perm.forward(ord, self.n), true);
            let y = if other { self.mate(close) } else { close };
            Some([self.sx + x as u64, self.oy + y as u64])
        }
    }
    pub fn seek(&self, other: bool, reverse: bool, key: u64, target: u64) -> Option<u64> {
        let i = self.prefix(other, reverse, key);
        let [k, x] = self.at(other, reverse, i)?;
        (key == k && x >= target).then_some(x)
    }
    pub fn posting(&self, other: bool, reverse: bool, key: u64) -> usize {
        usize::from(self.seek(other, reverse, key, 0).is_some())
    }
    pub fn lower(&self, other: bool, reverse: bool, pair: [u64; 2]) -> Option<usize> {
        if other && self.nest.is_none() {
            return None;
        }
        let n = self.prefix(other, reverse, pair[0]);
        Some(n + usize::from(self.at(other, reverse, n).is_some_and(|x| x < pair)))
    }
    /// Count a conjunctive projection restricted to three half-open ID
    /// ranges. Only arcs crossing the two endpoint fences require correction.
    pub fn conjunction(
        &self,
        subject: Range<u64>,
        first: Range<u64>,
        second: Option<Range<u64>>,
        stats: &mut Visits,
    ) -> Result<usize> {
        if second.is_some() && self.nest.is_none() {
            return Err("missing companion");
        }
        let lo = self.prefix(false, false, subject.start);
        let hi = self.prefix(false, false, subject.end);
        let span = lo..hi;
        let in_axis = |v| offset(self.oy, &self.y, v);
        let a = in_axis(first.start);
        let b = in_axis(first.end);
        if lo >= hi || a >= b {
            return Ok(0);
        }
        let ordinary = |l, h, stats: &mut Visits| {
            self.perm.count(
                self.n,
                span.clone(),
                self.y.prefix(l)..self.y.prefix(h),
                stats,
            )
        };
        let Some(second) = second else {
            return Ok(ordinary(a, b, stats));
        };
        let nesting = self.nest.as_ref().ok_or("missing companion")?;
        let c = in_axis(second.start);
        let d = in_axis(second.end);
        if c >= d {
            return Ok(0);
        }
        let mut answer = ordinary(a.max(c), b.min(d), stats);
        let keep =
            |pos| pos >= a && pos < b && span.contains(&self.perm.reverse(self.y.prefix(pos)));
        nesting.boundary(&self.y, c, |_, close| {
            stats.boundaries += 1;
            if close < d && keep(close) {
                answer -= 1
            }
        });
        nesting.boundary(&self.y, d, |open, close| {
            stats.boundaries += 1;
            if open >= c && keep(close) {
                answer += 1
            }
        });
        Ok(answer)
    }
}

const WORD: usize = 22;
const KEY: u64 = (1 << WORD) - 1;
mod axis;
mod defect;
mod family;
mod pages;
mod planner;
mod profile;
mod segments;
mod store;
mod tier;
use axis::Axis;
use family::{Family, JoinStats};
use pages::{Source, Twin};
use profile::Profile;
use segments::Segments;
use store::Store;
use tier::Stage;
#[cfg(not(test))]
mod trial;
#[cfg(not(test))]
fn main() {
    trial::run()
}
#[cfg(test)]
mod tests;
