//! A small exact cover over bounded, measured candidates. A decline always
//! retains the two committed page streams. Subset construction is capped.
use crate::{Family, MAX, Profile, Result, Segments, Source, Store, Twin, check};
const OWNER_LIMIT: usize = 12;
const CLASS_LIMIT: u32 = 6;
const BANK: usize = 96 << 20;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Method {
    Pages,
    Units,
    Single,
    Group,
    Fused,
}
impl Method {
    pub fn name(self) -> &'static str {
        match self {
            Self::Pages => "pages",
            Self::Units => "units",
            Self::Single => "single",
            Self::Group => "group",
            Self::Fused => "fused",
        }
    }
    pub const ALL: [Self; 5] = [
        Self::Pages,
        Self::Units,
        Self::Single,
        Self::Group,
        Self::Fused,
    ];
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Shape {
    Pages,
    Strip,
    Unit,
    Flat,
    Joint,
    JointFlat,
    Repair,
    RepairFlat,
    Single,
    Group,
    Fused,
}
impl Shape {
    fn pivot(self) -> bool {
        matches!(
            self,
            Self::Unit
                | Self::Flat
                | Self::Joint
                | Self::JointFlat
                | Self::Repair
                | Self::RepairFlat
        )
    }
    fn permitted(self, m: Method) -> bool {
        if self == Self::Pages {
            return true;
        }
        match m {
            Method::Pages => false,
            Method::Units => self.pivot() && !matches!(self, Self::Repair | Self::RepairFlat),
            Method::Single => matches!(self, Self::Unit | Self::Flat | Self::Single | Self::Strip),
            Method::Group => !matches!(self, Self::Fused | Self::Repair | Self::RepairFlat),
            Method::Fused => true,
        }
    }
}
struct Price {
    shape: Shape,
    mask: usize,
    n: usize,
    wire: usize,
    live: usize,
    eligible: bool,
    body: Vec<u8>,
    scope: Option<(usize, usize)>,
}
impl Price {
    fn score(&self) -> (usize, usize) {
        (self.wire, self.live + crate::store::body_slot())
    }
}
pub struct Part {
    pub mask: usize,
    pub kind: usize,
    pub split: usize,
    pub body: Vec<u8>,
}
pub struct Planner<'a> {
    source: &'a [Source],
    prices: Vec<Price>,
    held: usize,
    groups: Vec<Option<Profile>>,
    noisy: bool,
}
impl<'a> Planner<'a> {
    pub fn new(source: &'a [Source], noisy: bool) -> Result<Self> {
        Self::build(source, noisy, false)
    }
    pub fn quick(source: &'a [Source], noisy: bool) -> Result<Self> {
        Self::build(source, noisy, true)
    }
    fn build(source: &'a [Source], noisy: bool, quick: bool) -> Result<Self> {
        check(!source.is_empty() && source.len() <= OWNER_LIMIT)?;
        let mut s = Self {
            source,
            prices: vec![],
            held: 0,
            groups: Vec::new(),
            noisy,
        };
        for (i, o) in source.iter().enumerate() {
            let mask = 1usize << i;
            let c = o.credit();
            s.prices.push(Price {
                shape: Shape::Pages,
                mask,
                n: o.pso.len(),
                wire: c,
                live: size_of::<Twin>() + c,
                eligible: true,
                body: Vec::new(),
                scope: None,
            });
            let desc = Profile::detect(o.p, &o.pso, &o.pos);
            if !quick || desc.is_err() {
                s.offer(mask, Shape::Strip, Segments::emit(o.p, &o.pso))?
            }
            if noisy {
                match &desc {
                    Ok(a) => println!("PROFILE {i} {} {} {}", a.x.len(), a.width, a.arity),
                    Err(msg) => println!("PROFILE {i} deny {msg}"),
                }
            }
            s.groups.push(desc.ok());
        }
        if quick {
            s.maximal()?
        } else {
            let mut classes = 0;
            for i in 0..source.len() {
                let Some(g) = &s.groups[i] else { continue };
                if g.unit() {
                    for j in 0..source.len() {
                        if i == j {
                            continue;
                        }
                        if s.groups[j]
                            .as_ref()
                            .is_some_and(|k| k.unit() && k.x == s.groups[i].as_ref().unwrap().x)
                        {
                            let mask = 1usize << i | 1usize << j;
                            for flat in [false, true] {
                                let result = Family::emit(&[s.profile(i), s.profile(j)], &[], flat);
                                let needed = result.is_err();
                                s.offer(
                                    mask,
                                    if flat { Shape::JointFlat } else { Shape::Joint },
                                    result,
                                )?;
                                if needed {
                                    let attempt =
                                        Family::repaired(s.profile(i), s.profile(j), flat);
                                    s.offer(
                                        mask,
                                        if flat {
                                            Shape::RepairFlat
                                        } else {
                                            Shape::Repair
                                        },
                                        attempt,
                                    )?
                                }
                            }
                        }
                    }
                    for flat in [false, true] {
                        let result = Family::emit(&[s.profile(i)], &[], flat);
                        s.offer(
                            1usize << i,
                            if flat { Shape::Flat } else { Shape::Unit },
                            result,
                        )?;
                    }
                } else {
                    classes |= 1usize << i
                }
            }
            for mask in 1usize..1usize << source.len() {
                if mask & classes != mask || mask.count_ones() > CLASS_LIMIT {
                    continue;
                }
                let group: Vec<_> = (0..source.len())
                    .filter(|&i| mask >> i & 1 == 1)
                    .map(|i| s.profile(i))
                    .collect();
                if group.iter().all(|x| x.x == group[0].x) {
                    let v = Family::emit(&[], &group, false);
                    s.offer(
                        mask,
                        if mask.is_power_of_two() {
                            Shape::Single
                        } else {
                            Shape::Group
                        },
                        v,
                    )?;
                }
            }
        }
        let prior = s.prices.len();
        for i in 0..prior {
            if !s.prices[i].shape.pivot() {
                continue;
            }
            for j in 0..prior {
                let a = &s.prices[i];
                let b = &s.prices[j];
                if !matches!(b.shape, Shape::Single | Shape::Group) || a.n != b.n {
                    continue;
                }
                let (x, y) = (
                    a.mask.trailing_zeros() as usize,
                    b.mask.trailing_zeros() as usize,
                );
                if s.profile(x).x != s.profile(y).x {
                    continue;
                }
                let (disk, ram) = b.scope.unwrap();
                let (wire, live) = (a.wire + b.wire - disk, a.live + b.live - ram);
                let mask = a.mask | b.mask;
                if wire > crate::LIMIT {
                    continue;
                }
                let eligible = wire.max(live) <= s.credit(mask);
                s.prices.push(Price {
                    shape: Shape::Fused,
                    mask,
                    n: a.n,
                    wire,
                    live,
                    eligible,
                    body: Vec::new(),
                    scope: Some((i, j)),
                });
            }
        }
        if noisy {
            for (i, q) in s.prices.iter().enumerate() {
                println!(
                    "PRICE {i} {:?} {} {} {} {} {}",
                    q.shape,
                    q.mask,
                    q.wire,
                    q.live,
                    s.credit(q.mask),
                    usize::from(q.eligible)
                )
            }
            let profile_bytes = s
                .groups
                .iter()
                .flatten()
                .map(|v| 8 * (v.x.capacity() + v.values.capacity()) + 4 * v.labels.capacity())
                .sum::<usize>();
            let ref_bytes = source
                .iter()
                .map(|v| {
                    8 * (v.pso.capacity() + v.pos.capacity())
                        + v.raw[0].capacity()
                        + v.raw[1].capacity()
                })
                .sum::<usize>();
            println!(
                "BANK {} {} {} {}",
                s.prices.len(),
                s.held,
                profile_bytes,
                ref_bytes
            );
        }
        Ok(s)
    }
    // In the short path, try one coarsening chain per exact support.
    // An incomparable partition can force every member back to pages.
    // This bounds candidate creation, not the optimality gap.
    fn maximal(&mut self) -> Result<()> {
        let mut visited = 0usize;
        for i in 0..self.groups.len() {
            if visited >> i & 1 == 1 || self.groups[i].is_none() {
                continue;
            }
            let mut same = 0usize;
            for j in i..self.groups.len() {
                if visited >> j & 1 == 0
                    && self.groups[j].as_ref().is_some_and(|v| {
                        v.unit() == self.profile(i).unit() && v.x == self.profile(i).x
                    })
                {
                    same |= 1 << j;
                    if same.count_ones() == CLASS_LIMIT {
                        break;
                    }
                }
            }
            if self.profile(i).unit() {
                let mut accepted = false;
                for j in i + 1..self.groups.len() {
                    if same >> j & 1 == 0 {
                        continue;
                    }
                    let (mut a, mut b) = (self.profile(i), self.profile(j));
                    // A valid support begins with an opener. The opposite
                    // orientation fails even when ownership patches are allowed.
                    if a.values.iter().min() < b.values.iter().min() {
                        std::mem::swap(&mut a, &mut b)
                    }
                    let mask = 1usize << i | 1usize << j;
                    let (kind, v) = match Family::emit(&[a, b], &[], false) {
                        Ok(body) => (Shape::Joint, Ok(body)),
                        Err(_) => (Shape::Repair, Family::repaired(a, b, false)),
                    };
                    let before = self.prices.len();
                    self.offer(mask, kind, v)?;
                    if self.prices.len() > before && self.prices[before].eligible {
                        accepted = true;
                        visited |= mask;
                        break;
                    }
                }
                if !accepted {
                    let v = Family::emit(&[self.profile(i)], &[], false);
                    self.offer(1 << i, Shape::Unit, v)?;
                    visited |= 1 << i;
                }
            } else {
                let group: Vec<_> = (0..self.groups.len())
                    .filter(|&j| same >> j & 1 == 1)
                    .map(|j| self.profile(j))
                    .collect();
                let v = Family::emit(&[], &group, false);
                self.offer(
                    same,
                    if same.is_power_of_two() {
                        Shape::Single
                    } else {
                        Shape::Group
                    },
                    v,
                )?;
                visited |= same;
            }
        }
        Ok(())
    }
    fn profile(&self, i: usize) -> &Profile {
        self.groups[i].as_ref().unwrap()
    }
    fn credit(&self, mask: usize) -> usize {
        self.source
            .iter()
            .enumerate()
            .filter(|(j, _)| mask >> j & 1 != 0)
            .map(|(_, s)| s.credit())
            .sum()
    }
    fn offer(&mut self, mask: usize, shape: Shape, out: Result<Vec<u8>>) -> Result<()> {
        let body = match out {
            Ok(v) if v.capacity() <= BANK - self.held => v,
            Ok(_) => {
                if self.noisy {
                    println!("DENY {shape:?} {mask} bank")
                }
                return Ok(());
            }
            Err(why) => {
                if self.noisy {
                    println!("DENY {shape:?} {mask} {why}")
                }
                return Ok(());
            }
        };
        let (n, live, scope) = if shape == Shape::Strip {
            let r = Segments::read(&body)?;
            (r.owner().1, r.retained(), None)
        } else {
            let r = Family::read(&body)?;
            let scope = if shape.pivot() {
                None
            } else {
                Some(r.share_price(&body)?)
            };
            if self.noisy {
                println!("TIERS {shape:?} {mask} {} {:?}", r.edits(), r.shape())
            }
            (
                self.profile(mask.trailing_zeros() as usize).x.len(),
                r.retained(),
                scope,
            )
        };
        check(n <= MAX)?;
        let wire = body.len();
        let eligible = wire.max(live) <= self.credit(mask);
        self.held += body.capacity();
        self.prices.push(Price {
            shape,
            mask,
            n,
            wire,
            live,
            eligible,
            body,
            scope,
        });
        Ok(())
    }
    fn materialize(&self, p: &Price) -> Result<Part> {
        let mask = p.mask;
        let mut cut = 0;
        let mut kind = 1;
        let body = match p.shape {
            Shape::Pages => {
                let s = &self.source[mask.trailing_zeros() as usize];
                kind = 0;
                cut = s.raw[0].len();
                [s.raw[0].as_slice(), s.raw[1].as_slice()].concat()
            }
            Shape::Fused => {
                let (a, b) = p.scope.unwrap();
                let raw = Family::combine(&self.prices[a].body, &self.prices[b].body)?;
                check(Family::read(&raw)?.retained() == p.live)?;
                raw
            }
            Shape::Strip => {
                kind = 2;
                p.body.clone()
            }
            _ => p.body.clone(),
        };
        check(body.len() == p.wire)?;
        Ok(Part {
            mask,
            kind,
            body,
            split: cut,
        })
    }
    pub fn select(&self, m: Method) -> Result<Vec<u8>> {
        let all = (1usize << self.source.len()) - 1;
        let mut dp = vec![(usize::MAX, usize::MAX, usize::MAX); all + 1];
        dp[0] = (0, 0, 0);
        for rem in 1..=all {
            let bit = rem & rem.wrapping_neg();
            for (i, p) in self.prices.iter().enumerate() {
                if p.mask & bit == 0
                    || p.mask & rem != p.mask
                    || !p.eligible
                    || !p.shape.permitted(m)
                {
                    continue;
                }
                let (a, b, _) = dp[rem ^ p.mask];
                let (w, r) = p.score();
                dp[rem] = dp[rem].min((a + w, b + r, i))
            }
        }
        let mut mask = all;
        let mut picked = Vec::new();
        let mut parts = Vec::new();
        while mask != 0 {
            let id = dp[mask].2;
            let p = &self.prices[id];
            picked.push(id);
            parts.push(self.materialize(p)?);
            mask ^= p.mask
        }
        if self.noisy {
            println!("PICK {} {} {} {:?}", m.name(), dp[all].0, dp[all].1, picked)
        }
        Store::emit(self.source, &parts, dp[all].0, dp[all].1)
    }
}
