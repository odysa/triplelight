"""Price a worst-reset sweep and an integer credit from a separable maximizer together."""
from dataclasses import dataclass

from frame_transfer import CAP
from reset_whole import Common, reset
from sweep_keys import reductions


@dataclass(frozen=True)
class Coupled(Common):
    fewest: bool

    def options(self, word):
        """Tilt a mixed boundary only in a direction already maximizing per-use debit."""
        extra = word >> 36 & 255
        raw = (word >> 45 & 16383)+self.call+22-(word >> 23 & 8191)
        step = self.g*self.call
        offset = step if reset(word, self.call) else -step
        encoded = []
        for width, v, reward, bit in self.price.options(word):
            tie = not bit or raw == 0
            shift = 0 if self.fewest and tie else offset
            adjusted = reward + shift + extra*(max(v+shift, 0)-max(v, 0))
            encoded.append((width, v+shift, adjusted, bit))
        return encoded


def fewest_savings(words, mask, keys, call, cap=CAP):
    """At an indifferent first rank choose either legal start, minimizing primary savings."""
    saved = 0
    for (lo, _), (cold, clipped) in reductions(words, mask, keys, cap).items():
        word = words[lo]
        v = mask[lo]*((word >> 45 & 16383)+call+22-(word >> 23 & 8191))
        saved += cold if v > 0 else clipped if v < 0 else min(cold, clipped)
    return saved
