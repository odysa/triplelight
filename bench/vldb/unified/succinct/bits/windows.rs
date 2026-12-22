//! Reverse an interval of a matrix using two temporary symbol planes.
//! Prefix recursion visits numeric labels in order. Inverting only the
//! prefix recovers source positions without a complete inverse per edge.
use super::{inspect, Bits, Matrix, Span};
use crate::contract::Work;

impl Matrix {
    pub fn partitions(
        &self,
        r: Span,
        capacity: usize,
        w: &mut Work,
        emit: &mut dyn FnMut(Span, usize, u32, &mut Work) -> bool,
    ) -> bool {
        debug_assert!(!self.lsd);
        fn walk(
            layers: &[Bits],
            r: Span,
            capacity: usize,
            base: u32,
            w: &mut Work,
            emit: &mut dyn FnMut(Span, usize, u32, &mut Work) -> bool,
        ) -> bool {
            if r.is_empty() {
                return true;
            }
            if r.len() <= capacity || layers.is_empty() {
                return emit(r, layers.len(), base, w);
            }
            let [l, h] = layers[0].split(r, w);
            let rest = &layers[1..];
            walk(rest, l, capacity, base, w, emit)
                && walk(rest, h, capacity, base + (1 << rest.len()), w, emit)
        }
        walk(&self.layers, r, capacity, 0, w, emit)
    }

    pub fn source(&self, mut position: usize, remaining: usize, w: &mut Work) -> usize {
        for layer in self.layers[..self.layers.len() - remaining].iter().rev() {
            let z = layer.n - layer.ones;
            let one = position >= z;
            position = layer.select(one, if one { position - z } else { position }, w);
        }
        position
    }

    pub fn remaining(&self) -> usize {
        self.layers.len()
    }

    pub fn symbols(&self, r: Span, remaining: usize, base: u32, w: &mut Work) -> Vec<u32> {
        let mut out = vec![0; r.len()];
        let mut tmp = vec![0; r.len()];
        self.decode_window(r, remaining, base, &mut out, &mut tmp, w);
        out
    }

    pub(in super::super) fn decode_window(
        &self,
        r: Span,
        remaining: usize,
        base: u32,
        out: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) {
        self.decode_by(r, (remaining, base), out, tmp, w, |x, _, _| x)
    }

    /// Apply a terminal operation while the high digit and its exact
    /// terminal position are both available, before merging children.
    pub(in super::super) fn decode_by(
        &self,
        r: Span,
        (remaining, base): (usize, u32),
        out: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
        mut symbol: impl FnMut(u32, usize, &mut Work) -> u32,
    ) {
        debug_assert!(!self.lsd);
        debug_assert_eq!(out.len(), r.len());
        debug_assert_eq!(tmp.len(), r.len());
        fn decode(
            layers: &[Bits],
            r: Span,
            base: u32,
            out: &mut [u32],
            tmp: &mut [u32],
            w: &mut Work,
            symbol: &mut impl FnMut(u32, usize, &mut Work) -> u32,
        ) {
            if r.is_empty() {
                return;
            }
            w.buffered += r.len() as u64;
            if layers.is_empty() {
                for (slot, i) in out.iter_mut().zip(r) {
                    *slot = symbol(base, i, w);
                }
                return;
            }
            if out.len() <= 8 {
                for (slot, mut i) in out.iter_mut().zip(r) {
                    let mut code = base;
                    for (d, layer) in layers.iter().enumerate() {
                        let (b, next) = layer.forward(i, w);
                        code |= (b as u32) << (layers.len() - 1 - d);
                        i = next;
                    }
                    *slot = symbol(code, i, w);
                }
                return;
            }
            let head = &layers[0];
            let rest = &layers[1..];
            let [zero, one] = head.split(r.clone(), w);
            let n = zero.len();
            decode(rest, zero, base, &mut tmp[..n], &mut out[..n], w, symbol);
            decode(
                rest,
                one,
                base + (1 << rest.len()),
                &mut tmp[n..],
                &mut out[n..],
                w,
                symbol,
            );
            let mut next = [0, n];
            let mut i = r.start;
            while i < r.end {
                let mut bits = inspect(&head.words, i / 64, w) >> (i % 64);
                let limit = r.end.min(i + (64 - i % 64));
                while i < limit {
                    let branch = (bits & 1) as usize;
                    out[i - r.start] = tmp[next[branch]];
                    next[branch] += 1;
                    i += 1;
                    bits >>= 1;
                }
            }
        }
        decode(
            &self.layers[self.layers.len() - remaining..],
            r,
            base,
            out,
            tmp,
            w,
            &mut symbol,
        );
    }
}
