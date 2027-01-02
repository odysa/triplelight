# Linked cache ablation

Select all 27 connected multi-center tree queries in the 240-request panel
by syntax only. Keep driver word and decimal experiments disabled.
Compare the original 4096-entry split memo to 4096 and 8192-entry compact
versions. The latter has the same nominal byte charge as the original.
Retain original binding delivery, two seconds, 16 MiB and all metadata.
Run three passes. Rotate reader launch order by pass and first position
by query so each query sees each arm in each position exactly once.
Measure completion, observed time, peak reservation and partial progress.
Check every success against independent counts and any previous ordered
ID and bag digests. Do not generalize this selected panel to the corpus.
