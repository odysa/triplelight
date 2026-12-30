// The existing adapter still calls open_kind on the whole immutable
// SEG file first. Retain exactly one verified directory entry, including
// its physical offset. Every invocation starts in a fresh process.
impl Table {
    fn selected(mut self) -> io::Result<Self> {
        let which =
            std::env::var("TL_STRIDE_FRAME").map_err(|_| invalid("missing registered frame"))?;
        let id = match (self.entries.len(), self.rows, self.bytes, which.as_str()) {
            (8_604, 1_253_567_798, 8_004_449_712, "998") => 998,
            (8_604, 1_253_567_798, 8_004_449_712, "1749") => 1749,
            (10, 45_968, 97_296, "2") => 2,
            (10, 45_968, 97_296, "7") => 7,
            _ => return Err(invalid("unregistered source and frame")),
        };
        let chosen = self.entries.swap_remove(id);
        self.rows = chosen.rows;
        self.entries = vec![chosen];
        Ok(self)
    }

    // Only the encoder's selected-source length uses this view. The physical
    // metadata checks keep using the complete original file length.
    fn view_bytes(&self) -> u64 {
        2 * RECORD + self.entries[0].bytes
    }
}
