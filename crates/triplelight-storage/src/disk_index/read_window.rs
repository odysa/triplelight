use std::ops::Range;

/// A single read covering one or more complete adjacent index blocks.
#[derive(Debug, PartialEq, Eq)]
pub(super) struct ReadWindow {
    first_block: usize,
    end_block: usize,
    offset: u64,
    end_offset: u64,
}

impl ReadWindow {
    /// The caller supplies the exclusive end of the resolved block range and
    /// looks up byte spans in the immutable directory. The lookup returns None
    /// for an unavailable page without issuing I/O. The cache presence check
    /// leaves the eviction state alone.
    pub(super) fn plan(
        first_block: usize,
        scan_end: usize,
        data_end: u64,
        byte_limit: usize,
        span_at: impl Fn(usize) -> Option<(u64, usize)>,
        needs_read: impl Fn(usize) -> bool,
    ) -> Option<Self> {
        if first_block >= scan_end || byte_limit == 0 || !needs_read(first_block) {
            return None;
        }
        let (offset, mut block_len) = span_at(first_block)?;
        let byte_limit = u64::try_from(byte_limit).ok()?;
        let mut end_block = first_block;
        let mut end_offset = offset;

        loop {
            let next_offset = end_offset.checked_add(u64::try_from(block_len).ok()?)?;
            if block_len == 0 || next_offset > data_end {
                return None;
            }
            if next_offset.checked_sub(offset)? > byte_limit {
                break;
            }
            end_block += 1;
            end_offset = next_offset;
            if end_block == scan_end || !needs_read(end_block) {
                break;
            }
            let Some((next_start, next_len)) = span_at(end_block) else {
                break;
            };
            if next_start < end_offset {
                return None;
            }
            if next_start != end_offset {
                break;
            }
            block_len = next_len;
        }

        (end_block > first_block).then_some(Self {
            first_block,
            end_block,
            offset,
            end_offset,
        })
    }

    pub(super) fn offset(&self) -> u64 {
        self.offset
    }

    pub(super) fn len(&self) -> usize {
        // The planner checked the span against a usize byte limit.
        (self.end_offset - self.offset) as usize
    }

    pub(super) fn block_range(&self) -> Range<usize> {
        self.first_block..self.end_block
    }

    /// Keep the slab scan-local. Only the demand path may admit a validated
    /// block to the cache, using its own reservation and owned allocation.
    pub(super) fn block_bytes<'a>(
        &self,
        block: usize,
        bytes: &'a [u8],
        span_at: impl Fn(usize) -> Option<(u64, usize)>,
    ) -> Option<&'a [u8]> {
        if bytes.len() != self.len() || !self.block_range().contains(&block) {
            return None;
        }
        let (offset, len) = span_at(block)?;
        if len == 0 {
            return None;
        }
        let first = usize::try_from(offset.checked_sub(self.offset)?).ok()?;
        bytes.get(first..first.checked_add(len)?)
    }
}

#[cfg(test)]
mod tests {
    use super::ReadWindow;

    #[test]
    fn byte_limit_and_scan_end_include_only_complete_blocks() {
        let spans = [(100, 3), (103, 4), (107, 2)];
        let lookup = |block| spans.get(block).copied();
        let window = ReadWindow::plan(0, 3, 109, 8, lookup, |_| true).unwrap();

        assert_eq!(window.offset(), 100);
        assert_eq!(window.len(), 7);
        assert_eq!(window.block_range(), 0..2);
        assert_eq!(window.block_bytes(1, b"abcdefg", lookup), Some(&b"defg"[..]));
        assert_eq!(window.block_bytes(1, b"abcdef", lookup), None);
        assert_eq!(window.block_bytes(2, b"abcdefg", lookup), None);
        assert_eq!(
            ReadWindow::plan(1, 2, 109, 20, lookup, |_| true)
                .unwrap()
                .block_range(),
            1..2
        );
    }

    #[test]
    fn invalid_directory_and_missing_page_leave_work_to_demand() {
        let lookup = |block| [(100, 3), (102, 1)].get(block).copied();
        assert_eq!(ReadWindow::plan(0, 2, 109, 20, lookup, |_| true), None);
        assert_eq!(
            ReadWindow::plan(
                0,
                2,
                109,
                20,
                |block| [(100, 3)].get(block).copied(),
                |_| true,
            )
            .unwrap()
            .block_range(),
            0..1
        );
        assert_eq!(ReadWindow::plan(0, 1, 109, 2, lookup, |_| true), None);
        assert_eq!(ReadWindow::plan(0, 1, 102, 20, lookup, |_| true), None);
    }

    #[test]
    fn cached_block_ends_the_contiguous_window() {
        let spans = [(100, 3), (103, 4), (107, 2)];
        let lookup = |block| spans.get(block).copied();
        let needs_read = |block| block != 1;

        let window = ReadWindow::plan(0, 3, 109, 20, lookup, needs_read).unwrap();
        assert_eq!(window.block_range(), 0..1);
        assert_eq!(ReadWindow::plan(1, 3, 109, 20, lookup, needs_read), None);
    }

    #[test]
    fn a_gap_in_file_offsets_ends_the_window() {
        let spans = [(100, 3), (106, 2)];
        let lookup = |block| spans.get(block).copied();
        let window = ReadWindow::plan(0, 2, 108, 20, lookup, |_| true).unwrap();

        assert_eq!(window.block_range(), 0..1);
        assert_eq!(window.len(), 3);
    }
}
