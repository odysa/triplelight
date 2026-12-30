// Included in the pinned census SEG reader solely to expose the retained axes.
impl Table {
    pub(super) fn coarse(path: &Path) -> io::Result<Self> {
        Self::open_kind(path, true)
    }

    pub(super) fn dimensions(&self, i: usize) -> (usize, usize) {
        let e = &self.entries[i];
        (e.rows as usize, e.bytes as usize)
    }

    pub(super) fn unchanged(&self) -> io::Result<()> {
        self.check_file()
    }

    pub(super) fn packet(&self, i: usize) -> io::Result<(Axes, [u64; 8], Take<impl BufRead + '_>)> {
        self.check_file()?;
        let e = &self.entries[i];
        let reader = Window {
            table: self,
            at: e.offset,
            end: e.offset + e.bytes,
        };
        let mut input = BufReader::with_capacity(65536, reader).take(e.bytes);
        let [magic, parts, count, id, n, g, tag] = header(&mut input)?;
        check(
            magic == IMAGE
                && parts == 1
                && count == n
                && id == e.id
                && n == e.rows
                && (1..=n).contains(&g)
                && tag == crate::FORMAT,
            "wrong coarse frame",
        )?;
        let info = header::<8>(&mut input)?;
        let axes = Axes {
            subjects: Column::read(&mut input, n as usize, false)?,
            ends: Column::read(&mut input, g as usize, false)?,
            objects: Column::read(&mut input, g as usize, false)?,
        };
        axes.verify()?;
        let unit = if g > 1 { 65 } else { 0 };
        check(
            header::<9>(&mut input)? == [g, 0, unit, g, 1, unit, 0, 0, 0],
            "noncanonical singleton axes",
        )?;
        check(
            e.bytes == 192 + axes.bytes() as u64 + input.limit(),
            "axes extent",
        )?;
        Ok((axes, info, input))
    }
}
impl Column {
    fn store(&self, out: &mut impl io::Write) -> io::Result<()> {
        crate::words(out, &[self.n as u64, self.base, self.code as u64])?;
        crate::words(out, self.pages.as_flattened())?;
        crate::words(out, &self.words)
    }
}
impl Axes {
    pub(super) fn store(
        &self,
        p: u64,
        info: &[u64; 8],
        out: &mut impl io::Write,
    ) -> io::Result<()> {
        let g = self.groups() as u64;
        let n = self.len() as u64;
        let unit = if g > 1 { 65 } else { 0 };
        crate::words(out, &[IMAGE, 1, n, p, n, g, crate::FORMAT])?;
        crate::words(out, info)?;
        self.subjects.store(out)?;
        self.ends.store(out)?;
        self.objects.store(out)?;
        crate::words(out, &[g, 0, unit, g, 1, unit, 0, 0, 0])
    }
}
