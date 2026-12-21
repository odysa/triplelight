//! Successful projection work, separate from whole-query physical I/O.
//! Preserve the cost of shared frames even when a speculative projection
//! declines a mixed donor and the checked decoder must read both again.
use super::{
    super::shared,
    TailSource,
    certified::Proof,
    donor::Credit,
};
use std::sync::OnceLock;

pub(super) enum Delivery {
    Mask,
    Gaps(usize, usize),
    Lane(TailSource),
    Rows,
}

#[derive(Default)]
pub(super) struct Work {
    frames: u64,
    payload_bytes: u64,
    matched_rows: u64,
    frame_rows: u64,
    decoded_rows: u64,
    mask_rows: u64,
    gap_mask_rows: u64,
    gap_widths: [u64; 4],
    anchors: u64,
    lane_rows: u64,
    gap_frames: u64,
    shared_frames: u64,
    references: u64,
    donor_retries: u64,
    donor_bytes: u64,
    donor_rows: u64,
    donor_decoded_rows: u64,
    reused_donors: u64,
    avoided_bytes: u64,
    grouped_calls: u64,
    raw_overlap: u64,
    boundary_frames: u64,
    boundary_payload: u64,
    boundary_matches: u64,
    boundary_rows: u64,
    boundary_references: u64,
    published: u64,
    reused_ranks: u64,
    patched: u64,
    reused_patches: u64,
}

impl Work {
    pub(super) fn start() -> Option<Self> {
        static ENABLED: OnceLock<bool> = OnceLock::new();
        ENABLED
            .get_or_init(|| std::env::var_os("TL_PACKED_TRACE").is_some())
            .then(Self::default)
    }

    pub(super) fn add(
        &mut self,
        bytes: &[u8],
        n: usize,
        matched: usize,
        attempted: bool,
        path: Delivery,
        credit: Credit,
    ) {
        self.frames += 1;
        self.payload_bytes += bytes.len() as u64;
        self.matched_rows += matched as u64;
        self.frame_rows += n as u64;
        match path {
            Delivery::Rows => self.decoded_rows += n as u64,
            Delivery::Mask => self.mask_rows += n as u64,
            Delivery::Gaps(width, anchors) => {
                self.mask_rows += n as u64;
                self.gap_mask_rows += n as u64;
                self.gap_widths[width - 1] += 1;
                self.anchors += anchors as u64;
            }
            Delivery::Lane(kind) => {
                self.lane_rows += n as u64;
                self.shared_frames += u64::from(kind == TailSource::Shared);
                self.gap_frames += u64::from(kind == TailSource::Gap);
            }
        }
        if bytes.len() == shared::REFERENCE {
            let (size, rows) = shared::donor_work(bytes, n);
            let ordinary = matches!(path, Delivery::Rows);
            let retry = u64::from(ordinary && attempted);
            self.references += 1;
            self.donor_retries += retry;
            self.donor_bytes += size as u64 * (1 + retry);
            self.donor_rows += rows as u64 * (1 + retry);
            if ordinary {
                self.donor_decoded_rows += rows as u64;
            }
            self.reused(credit.lane);
            self.grouped(credit.overlap, credit.lane);
        }
    }

    /// Account for the omitted first donor of a speculative projection.
    /// A mixed second donor still causes a full ordinary retry.
    fn reused(&mut self, bytes: usize) {
        if bytes != 0 {
            self.reused_donors += 1;
            self.avoided_bytes += bytes as u64;
            self.donor_bytes -= bytes as u64;
            self.donor_rows -= super::BLOCK_ROWS;
        }
    }

    /// A grouped successor eliminates a positional call. Count its byte
    /// overlap separately only when no lane certificate was available.
    fn grouped(&mut self, overlap: usize, reused: usize) {
        if overlap != 0 {
            self.grouped_calls += 1;
            if reused == 0 {
                self.raw_overlap += overlap as u64;
                self.donor_bytes -= overlap as u64;
            } else {
                debug_assert_eq!(overlap, reused);
            }
        }
    }

    /// Memoized endpoints represent logical rows without issuing any
    /// positional request. The prefix lookup paid its actual read cost.
    pub(super) fn boundary(&mut self, rows: usize, matched: usize, bytes: usize) {
        self.boundary_frames += 1;
        self.boundary_rows += rows as u64;
        self.boundary_matches += matched as u64;
        self.boundary_payload += bytes as u64;
        self.boundary_references += u64::from(bytes == shared::REFERENCE);
    }

    pub(super) fn certified(&mut self, proof: Proof, reused: bool) {
        match (proof, reused) {
            (Proof::Dense, true) => self.reused_ranks += 1,
            (Proof::Dense, false) => self.published += 1,
            (Proof::Patched, true) => self.reused_patches += 1,
            (Proof::Patched, false) => self.patched += 1,
        }
    }

    pub(super) fn report(self) {
        if self.patched != 0 || self.reused_patches != 0 {
            eprintln!(
                "packed_patches published={} reused={}",
                self.patched, self.reused_patches,
            );
        }
        if self.published != 0 || self.reused_ranks != 0 {
            eprintln!(
                "packed_certificate published={} reused={}",
                self.published, self.reused_ranks,
            );
        }
        if self.boundary_frames != 0 {
            eprintln!(
                "packed_boundary frames={} payload_bytes={} matched_rows={} frame_rows={} references={}",
                self.boundary_frames,
                self.boundary_payload,
                self.boundary_matches,
                self.boundary_rows,
                self.boundary_references,
            );
        }
        if self.grouped_calls != 0 {
            eprintln!(
                "packed_run avoided_calls={} extra_bytes={}",
                self.grouped_calls, self.raw_overlap,
            );
        }
        if self.reused_donors != 0 {
            eprintln!(
                "packed_donor reused={} avoided_bytes={} avoided_rows={}",
                self.reused_donors,
                self.avoided_bytes,
                self.reused_donors * super::BLOCK_ROWS
            );
        }
        if self.gap_mask_rows != 0 {
            let [w1, w2, w3, w4] = self.gap_widths;
            eprintln!(
                "packed_gap_mask rows={} anchors={} width1={w1} width2={w2} width3={w3} width4={w4}",
                self.gap_mask_rows, self.anchors
            );
        }
        eprintln!(
            "packed_access frames={} payload_bytes={} matched_rows={} frame_rows={} decoded_rows={} mask_rows={} lane_rows={} gap_frames={} shared_frames={} references={} donor_retries={} donor_bytes={} donor_rows={} donor_decoded_rows={}",
            self.frames,
            self.payload_bytes,
            self.matched_rows,
            self.frame_rows,
            self.decoded_rows,
            self.mask_rows,
            self.lane_rows,
            self.gap_frames,
            self.shared_frames,
            self.references,
            self.donor_retries,
            self.donor_bytes,
            self.donor_rows,
            self.donor_decoded_rows,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reuse_saves_the_first_donor_even_when_the_second_declines() {
        let mut work = Work::default();
        let mut reference = [0; shared::REFERENCE];
        reference[8] = 7;
        reference[9] = 255;
        reference[10..12].copy_from_slice(&61u16.to_le_bytes());
        reference[16..18].copy_from_slice(&87u16.to_le_bytes());
        work.add(
            &reference,
            256,
            256,
            true,
            Delivery::Lane(TailSource::Shared),
            Credit {
                lane: 61,
                overlap: 0,
            },
        );
        assert_eq!((work.donor_bytes, work.donor_rows), (87, 256));
        assert_eq!(work.donor_decoded_rows, 0);
        work.add(
            &reference,
            256,
            256,
            true,
            Delivery::Rows,
            Credit {
                lane: 61,
                overlap: 61,
            },
        );
        assert_eq!((work.donor_bytes, work.donor_rows), (322, 1024));
        assert_eq!(work.donor_decoded_rows, 512);
        assert_eq!((work.reused_donors, work.avoided_bytes), (2, 122));
        assert_eq!((work.references, work.donor_retries), (2, 1));
        assert_eq!((work.grouped_calls, work.raw_overlap), (1, 0));
        // Prior donor mixed, its raw bytes are still in the group. The
        // input must be visited again, despite omitting the physical read.
        work.add(
            &reference,
            256,
            256,
            true,
            Delivery::Rows,
            Credit {
                lane: 0,
                overlap: 61,
            },
        );
        assert_eq!((work.grouped_calls, work.raw_overlap), (2, 61));
        assert_eq!((work.donor_bytes, work.donor_rows), (557, 2048));
    }

    #[test]
    fn count_mixed_donors_twice_but_only_one_decoded_projection() {
        let mut work = Work::default();
        let mut reference = [0u8; shared::REFERENCE];
        reference[8] = 192;
        reference[9] = 63;
        reference[10..12].copy_from_slice(&300u16.to_le_bytes());
        reference[16..18].copy_from_slice(&87u16.to_le_bytes());
        work.add(
            &reference,
            127,
            127,
            true,
            Delivery::Rows,
            Credit::default(),
        );
        assert_eq!(work.donor_retries, 1);
        assert_eq!(work.donor_bytes, 774);
        assert_eq!((work.donor_rows, work.donor_decoded_rows), (640, 320));
        work.add(
            &reference,
            127,
            127,
            true,
            Delivery::Lane(TailSource::Shared),
            Credit::default(),
        );
        work.add(
            &reference,
            127,
            82,
            false,
            Delivery::Rows,
            Credit::default(),
        );
        work.add(
            &[0; 90],
            256,
            256,
            true,
            Delivery::Lane(TailSource::Gap),
            Credit::default(),
        );
        work.add(
            &[0; 283],
            256,
            256,
            false,
            Delivery::Mask,
            Credit::default(),
        );
        assert_eq!((work.frames, work.payload_bytes), (5, 439));
        assert_eq!((work.matched_rows, work.frame_rows), (848, 893));
        assert_eq!(
            (work.decoded_rows, work.mask_rows, work.lane_rows),
            (254, 256, 383)
        );
        assert_eq!(
            (work.shared_frames, work.gap_frames, work.references),
            (1, 1, 3)
        );
        assert_eq!((work.donor_rows, work.donor_decoded_rows), (1280, 640));
        assert_eq!(work.donor_bytes, 1548);
    }
}
