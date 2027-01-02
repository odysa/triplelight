Predeclare the full 2x2x2x2 grid of unseen combinations over the same
Wikidata graph. A in {P1082,P625}, bridge B in {P17,P131}, type T in
{Q6256,Q35657}, guarded property R in {P36,P150}. Include empty
and sparse combinations. No template is the original /168. Report
the grid separately from WDBench. Same frozen implementation for
three policies, 3 rotated passes, 2 seconds, 16 MiB, compact short
and narrow delayed storage on. Normal keeps the direction. Repeat
uses #868's guarded-key bound. Volume requires the same bound and
a driver width sum above floor(min(|A|,|B|)/16). The 16 is a
preselected heuristic ratio of point to scan work, not a guarantee.
Use one relaxed pass for answer verification, one independent HDT
scan and a separate 168 control. Check all completed result bags,
sequence per direction, memory and all timeout prefixes.
