"""Post hoc answer-cache comparison from receipts. No new worker invocations."""

import json
from pathlib import Path


def inspect(path):
    _, *body, _ = map(json.loads, path.read_text().splitlines())
    wins = losses = ties = 0
    for row in body:
        name = row["graph"]
        control = row["cases"]["stay"]["bill"]
        chosen = row["cases"]["window"]["bill"]
        q, repeat = row["records"], row["repeats"]
        posting = control["applied"]
        assert posting == chosen["posting"] and posting % repeat == 0
        price = posting // repeat + (4*q*repeat if repeat > 1 else 0)
        total = chosen["applied"] + chosen["planner_reads"] + chosen["planner_vectors"]
        print(name, q, repeat, price, total, total-price)
        wins += total < price
        ties += total == price
        losses += total > price
    print("orientation", wins, "ties", ties, "cache", losses)


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[2]/"results"/"staircase"
    print("graph Q repeats cache window_with_planning excess")
    for panel in ("controls", "unseen"):
        inspect(folder/f"window-{panel}.jsonl")
