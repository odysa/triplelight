After the first two /138 trials of span, compare direct 512 pages
to eight choices with 32 or 128 total pages. Keep the same 27 trees,
three rotations, 2 s interrupt and 16 MiB request budget. Prefer a
free slot, otherwise replace the primary slot. No growing, relocating
or dropping an existing entry on a hit. Aim to retain /137 and /138
at lower memory. Keep every request, including losses outside those
two queries. Check against the 120 s short-cache-only control and
independent HDT cardinalities. No adaptive policy or default change.
