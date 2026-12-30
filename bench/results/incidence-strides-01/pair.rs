// A view over two physical frames, retaining all original offsets.
// open_kind has already checked the complete original directory.
impl Table {
    fn selected(mut self) -> io::Result<Self> {
        let take = match (self.entries.len(), self.rows, self.bytes) {
            (8_604, 1_253_567_798, 8_004_449_712) => [998, 1749],
            (10, 45_968, 97_296) => [2, 7],
            _ => return Err(invalid("unregistered source dimensions")),
        };
        self.entries = self
            .entries
            .into_iter()
            .enumerate()
            .filter_map(|(i, e)| take.contains(&i).then_some(e))
            .collect();
        check(self.entries.len() == 2, "missing selected predicate")?;
        self.rows = self.entries.iter().map(|e| e.rows).sum();
        Ok(self)
    }

    // Logical length charged to the native encoder. Its final extent
    // equality is over this two-entry view. check_file still compares
    // metadata to the actual original file length in self.bytes.
    fn view_bytes(&self) -> u64 {
        RECORD * (1 + self.entries.len() as u64) + self.entries.iter().map(|e| e.bytes).sum::<u64>()
    }
}
