"""Small public proof controls. Larger asymptotic cases use the formulas only."""
import json

from .family import Family
from .game import Arena
from .report import measure


if __name__ == "__main__":
    for family, caps in ((Family(2, 1, 7), (40, 41, 46, 47)),
                         (Family(5, 7, 85), (169, 170, 212, 319, 320)),
                         (Family(8, 32, 169), ())):
        print(json.dumps(measure(family, Arena(), caps), sort_keys=True, default=str))
