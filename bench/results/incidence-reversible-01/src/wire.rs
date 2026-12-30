//! Exact byte counts and little-endian self-reload of trusted in-process builds.
//! There is deliberately no decoder exposed to arbitrary external packets.
pub(super) struct Reader<'a>(pub &'a [u8]);

impl Reader<'_> {
    pub fn word(&mut self) -> u64 {
        let (h, t) = self.0.split_at(8);
        self.0 = t;
        u64::from_le_bytes(h.try_into().unwrap())
    }
    pub fn small(&mut self) -> u32 {
        let (h, t) = self.0.split_at(4);
        self.0 = t;
        u32::from_le_bytes(h.try_into().unwrap())
    }
    pub fn copy_words(&mut self, dst: &mut [u64]) {
        for w in dst {
            *w = self.word();
        }
    }
}

pub(super) fn words(out: &mut Vec<u8>, ws: &[u64]) {
    for &v in ws {
        out.extend(v.to_le_bytes());
    }
}

pub(super) fn smalls(out: &mut Vec<u8>, ws: &[u32]) {
    for &v in ws {
        out.extend(v.to_le_bytes());
    }
}
