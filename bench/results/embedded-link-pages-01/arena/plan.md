Fix 512 direct-mapped slots. Compare fixed 256-ID offsets to pools of
8192 and 32768 IDs packed by observed length. On exhaustion invalidate
all long entries before recycling any IDs. No partial list may survive.
The target is to preserve six /137 and /138 successes below 512 KiB
tracked peak. Same panel, rotation and budgets as the placement study.
Report negative results and check all successes, including hashes.
