// Run alongside the original discovery meter on the same actual cuts. Keep
// every old price for validation. Add only the shadow carried by closed roots.
impl Cursor {
    fn terminal(&self, price: &mut Prices) {
        price[24 + self.d] = 1;
        if self.exhausted() {
            price[20] = 1;
            price[21] = self.seen.len() + self.literals.len();
            price[22] = 16 * self.seen.len() + 8 * self.literals.len();
            price[23] = 16 * slots(self.seen.len()) + 8 * slots(self.literals.len());
        }
    }
}

#[derive(Default)]
struct Body {
    width: usize,
    capacity: [usize; 2],
    ends: usize,
    refund: [usize; 3],
    peak: [usize; 20],
}

impl Body {
    fn observe(&mut self, live: &Prices, before: &Prices, after: &Prices) {
        let width = self.width;
        let compact = width <= 128;
        let hdr = match width {
            0..=32 => 8,
            33..=64 => 16,
            65..=128 => 32,
            _ => 16,
        };
        if after[20] > before[20] && before[19] != 0 {
            self.ends += 1;
            if compact {
                for (price, value) in self.refund.iter_mut().zip(&after[21..24]) {
                    *price += value;
                }
            }
        }
        let present = live[19];
        let closed = if compact { live[20] } else { 0 };
        let active = present - closed;
        let [records, occupied, reserved] = if compact {
            [live[21], live[22], live[23]]
        } else {
            [0; 3]
        };
        let b = if compact { 7 } else { 4 };
        let tables = live[b] - occupied;
        let usable = live[b + 1] - reserved;
        let pair = if compact { 16 + 336 + hdr } else { 424 };
        let small = if compact { 16 + hdr + 8 } else { pair };
        let body = if compact { active * 336 } else { 0 };
        let mut replaced = 0;
        for (s, size) in self.capacity.iter_mut().zip(&live[24..26]) {
            if *s < *size {
                replaced += *s;
                *s = slots(*size);
            }
        }
        let cap = self.capacity.iter().sum::<usize>();
        assert_eq!(live[24] + live[25], present);
        let rows = [
            present,
            active,
            closed,
            records,
            live[0] - records,
            live[1] - records,
            tables,
            usable,
            tables + present * hdr,
            usable + present * hdr,
            present * pair,
            present * small + body,
            tables + present * small + body,
            live[b] + present * pair,
            cap * pair,
            cap * small + body,
            usable + cap * small + body,
            live[b + 1] + cap * pair,
            (cap + replaced) * pair,
            (cap + replaced) * small + body,
        ];
        for (high, value) in self.peak.iter_mut().zip(rows) {
            *high = (*high).max(value);
        }
    }
}

impl Replay {
    pub(super) fn emit_bodies(&self) {
        print!(" {} {}", self.body.width, self.body.ends);
        for value in self.body.refund.iter().chain(&self.body.peak) {
            print!(" {}", value);
        }
    }
}
