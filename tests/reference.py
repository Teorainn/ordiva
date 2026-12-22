"""Independent pencil-and-paper checks using integer and exact rational arithmetic.

No product imports and no simulation state. These values provide comparison
points for the production engine and the on-screen accounts.
"""
from fractions import Fraction as F
from math import ceil, floor
import json
import os
from pathlib import Path


def answer():
    result = {}
    # Tutorial, all fees are one credit. Material, loaded fuel and the
    # production action come from the same base, not its entire room.
    base, pocket, tokens, chips = 100 - 60 - 8 - 1, 8, 10, 10 - 2 * 2
    initial = [base, pocket, tokens, chips]
    base += 50
    pocket += 50 - 50 - 2 * 2 - 2
    first = [base, pocket, tokens, chips]
    resupply = 8 + 1 - pocket
    base -= resupply
    pocket += resupply - 1
    base += 50
    pocket -= 6
    second = [base, pocket, tokens, chips]
    assert [initial, first, second] == [[31, 8, 10, 6], [81, 2, 10, 6], [124, 2, 10, 6]]
    result["tutorial"] = {"initial": initial, "first": first, "second": second, "resupply": resupply}

    # Strict upper endpoint, no reduction of rejected orders.
    space = max(x for x in range(1000)) - 700
    quantities = [[700 + n, 400 - n] if n <= space else [700, 400] for n in (400, 300, 299)]
    assert quantities == [[700, 400], [700, 400], [999, 101]]
    result["capacity"] = dict(zip((400, 300, 299), quantities))
    assert [n < 257 for n in (256, 257)] == [True, False]

    balance, issued = 950, 0
    history = []
    for step in range(90, 311):
        if step % 100 == 0:
            n = min(999 - balance, 100)
            balance += n
            issued += n
        if step == 150:
            balance -= 200
        if step in (90, 100, 150, 151, 200, 300, 310):
            history.append([step, balance])
    assert [v for _, v in history] == [950, 999, 799, 799, 899, 999, 999]
    assert (balance, issued) == (999, 249)
    result["issue"] = {"history": history, "issued": issued, "collected": 200}

    clock = [37 + floor(F(t) - 20) for t in ("20", "25.8", "25.8", "26")]
    assert clock == [37, 42, 42, 43]
    result["time"] = clock
    result["resources"] = {"Token": 3 + 300 * 0, "Chip": 3 * 2 + 300 * 0, "executions": 300}
    assert (result["resources"]["Token"], result["resources"]["Chip"]) == (3, 6)

    def price(value, loss):
        buy = max(floor(value) + 1, ceil(value + loss))
        recover = max(0, min(ceil(value) - 1, floor(value - loss)))
        assert buy > value > recover
        return [ceil(value), floor(value), buy, recover]

    result["prices"] = {
        "1.50+0.60": price(F("1.50"), F("0.60")),
        "10+0.01": price(F(10), F("0.01")),
        "2x1.50+0.60": price(2 * F("1.50"), F("0.60")),
    }
    assert list(result["prices"].values()) == [[2, 1, 3, 0], [10, 10, 11, 9], [3, 3, 4, 2]]
    assert [95 + n < 100 for n in (4, 5, 6)] == [True, False, False]
    assert 240 - (2 + 2 + 4) + 4 - 7 == 229
    result["byproducts"] = [True, False, False]
    result["afterSalvage"] = 229
    return result


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    path = Path(os.getenv("ORDIVA_EVIDENCE", root / "out/evidence"))
    path.mkdir(parents=True, exist_ok=True)
    data = answer()
    (path / "reference.json").write_text(json.dumps(data, indent=2) + "\n")
    print("Independent calculations passed", ", ".join(data))
