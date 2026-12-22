//! High tiles establish page precedence. Prefixes of length two have
//! an ordered tail already, including crossing-free mixed programs.
use super::{
    geometry::{address, high, range, Bounds, Geometry},
    group::Group,
    tiles::Tiles,
    word::{low, KEY},
    Relation,
};
use crate::contract::{Order, Triple, Work};

fn lift(base: Triple, code: u64, w: &mut Work) -> Triple {
    w.decoded += 1;
    [
        base[0] | low(code, 0),
        base[1] | low(code, 1),
        base[2] | low(code, 2),
    ]
}

struct Request<'a> {
    order: Order,
    fixed: usize,
    bounds: Bounds,
    emit: Option<&'a mut dyn FnMut(Triple) -> bool>,
}

impl Request<'_> {
    fn sparse(&mut self, tiles: &Tiles, keys: &[Triple], work: &mut Work) -> u64 {
        let mut records = Vec::new();
        let mut count = 0;
        let tail = self.order[2];
        for (i, &base) in keys.iter().enumerate() {
            work.read_bytes += 24;
            if !self.bounds.overlaps(base) {
                continue;
            }
            let mut take = |x, w: &mut Work| {
                records.push(lift(base, x, w));
                w.buffered += 1;
                true
            };
            tiles.scan(
                i,
                self.bounds.clip(base),
                tail,
                work,
                &mut count,
                self.emit.is_some().then_some(&mut take),
            );
        }
        if let Some(emit) = self.emit.as_mut() {
            if records.len() > 1 {
                work.sorted += records.len() as u64;
                records.sort_unstable_by_key(|t| self.order.map(|i| t[i]));
            }
            for row in records {
                if !emit(row) {
                    break;
                }
            }
        }
        count
    }

    fn dense(&mut self, tiles: &Tiles, groups: &[Vec<u64>; 3], work: &mut Work) -> u64 {
        let [a, b, c] = self.order;
        let dims = groups.each_ref().map(Vec::len);
        let min = high(self.bounds.lo);
        let max = high(self.bounds.hi);
        let ranges: [_; 3] = std::array::from_fn(|i| range(&groups[i], min[i], max[i], work));
        if ranges.iter().any(|r| r.is_empty()) {
            return 0;
        }
        let known = self.fixed;
        let buffered = known < 2 && self.emit.is_some();
        let mut count = 0;
        let mut stripe = Group::default();
        let mut base = [0; 3];
        let mut ordinal = [0; 3];
        for aa in ranges[a].clone() {
            base[a] = groups[a][aa];
            ordinal[a] = aa;
            work.read_bytes += 8;
            for bb in ranges[b].clone() {
                base[b] = groups[b][bb];
                ordinal[b] = bb;
                work.read_bytes += 8;
                let start = stripe.len();
                for cc in ranges[c].clone() {
                    base[c] = groups[c][cc];
                    ordinal[c] = cc;
                    work.read_bytes += 8;
                    let id = address(ordinal, dims);
                    let marker = ((bb * dims[c] + cc) as u64) << 46;
                    let active = self.emit.is_some();
                    let mut take = |x, w: &mut Work| {
                        if buffered {
                            stripe.append(marker | x, w);
                            true
                        } else {
                            self.emit.as_mut().unwrap()(lift(base, x, w))
                        }
                    };
                    if !tiles.scan(
                        id,
                        self.bounds.clip(base),
                        c,
                        work,
                        &mut count,
                        active.then_some(&mut take),
                    ) {
                        return count;
                    }
                }
                if buffered {
                    stripe.arrange(start, b, work);
                    if known == 1 && !self.flush(&mut stripe, groups, base[a], work) {
                        return count;
                    }
                }
            }
            if buffered && known == 0 {
                stripe.arrange(0, a, work);
                if !self.flush(&mut stripe, groups, base[a], work) {
                    return count;
                }
            }
        }
        count
    }

    fn flush(
        &mut self,
        buffer: &mut Group,
        groups: &[Vec<u64>; 3],
        primary: u64,
        w: &mut Work,
    ) -> bool {
        let [a, b, c] = self.order;
        let mut base = [0; 3];
        base[a] = primary;
        let width = groups[c].len();
        let emit = self.emit.as_mut().unwrap();
        buffer.flush(|value| {
            let encoded = (value >> 46) as usize;
            base[b] = groups[b][encoded / width];
            base[c] = groups[c][encoded % width];
            w.read_bytes += 16;
            emit(lift(base, value & KEY, w))
        })
    }
}

impl Relation {
    pub(super) fn request(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: Option<&mut dyn FnMut(Triple) -> bool>,
    ) -> u64 {
        let Some(bounds) = Bounds::new(order, prefix, lo, hi) else {
            return 0;
        };
        if emit.is_none() && prefix.is_empty() && lo == 0 && hi.is_none() {
            work.read_bytes += 8;
            return self.rows;
        }
        let mut request = Request {
            order,
            fixed: prefix.len(),
            bounds,
            emit,
        };
        match &self.geometry {
            Geometry::Dense(groups) => request.dense(&self.tiles, groups, work),
            Geometry::Sparse(keys) => request.sparse(&self.tiles, keys, work),
        }
    }
}
