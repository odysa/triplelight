Use the prior eight generated queries, five passes per reader,
four rotations, two-second cutoff. Compare 128 MiB graph only short
rows, 120+8 and 112+16 adaptive, 115 MiB graph plus the ~13 MB
hand-picked packed columns. Limit the sum of charged graph bytes
and projection vector bytes to 128 MiB. Exclude common table, terms,
allocator, stack and query costs. Check answer hashes against #870.
