// The joint observer already tracks live payloads at every registration,
// advancement, exposure and release. Group simultaneous maxima by the
// number of live guard cursors. There is no data for an unobserved cut.
#[derive(Default)]
struct Cuts(Vec<[usize; 4]>);

impl Cuts {
    fn observe(&mut self, live: &Prices) {
        let k = live[19];
        if k == 0 {
            return;
        }
        if self.0.len() < k {
            self.0.resize(k, [0; 4]);
        }
        let record = &mut self.0[k - 1];
        for (max, i) in record.iter_mut().zip([4, 5, 7, 8]) {
            *max = (*max).max(live[i]);
        }
    }
}

impl Replay {
    pub(super) fn emit_cuts(&self) {
        assert_eq!(self.peak[19], self.cuts.0.len());
        for cut in &self.cuts.0 {
            for &bytes in cut {
                assert_eq!(bytes % 8, 0);
                print!(" {}", bytes / 8);
            }
        }
    }
}
