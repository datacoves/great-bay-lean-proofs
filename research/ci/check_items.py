"""Research CI: check Experiment 16's results for the "items" model (Phase 10c).

Passes when every scenario behaves as research/lean/GreatBay/Items.lean predicts:
  item_refunded, item_edited   equal to a full refresh, every check passes; after the refund
                               exp11-b counts 1 item with a $5.00 subtotal
  item_edited_unstamped        differs from a full refresh (an edit must be restamped)
  item_hard_deleted            differs from a full refresh (a removal must be a status)
With --expect-failure (the broken copy, status filter removed) it passes only if the refunded
item is still counted.

Usage: python check_items.py results.json [--expect-failure]
"""
import json, sys

CLEAN = ["item_refunded", "item_edited"]
BROKEN_RULE = ["item_edited_unstamped", "item_hard_deleted"]


def exp11_b(r):
    rows = r["comparison"]["exp11_orders"]["i"]
    return next((row for row in rows if row[0] == "exp11-b"), None)


def problems(results):
    out = []
    for name, res in results.items():
        r = res.get("items")
        if r is None:
            out.append(f"{name}: no items result")
            continue
        differ = r["comparison"]["rows_differing"]
        failed = [f for b in r["builds"] for f in b["failed"]]
        if name in CLEAN:
            if differ or failed:
                out.append(f"{name}: {differ} rows differ, checks failed: {failed}")
        if name == "item_refunded":
            b = exp11_b(r)
            if not b or b[2] != 1 or round(b[3], 2) != 5.0:
                out.append(f"{name}: the refunded item is still counted: {b}")
        if name in BROKEN_RULE and differ == 0:
            out.append(f"{name}: expected the table to differ from a full refresh")
    return out


def main():
    results = json.load(open(sys.argv[1]))
    if "--expect-failure" in sys.argv:
        b = exp11_b(results["item_refunded"]["items"])
        if b and b[2] == 2:
            print("PASS: with the status filter removed, the refunded item is still counted")
            return 0
        print(f"FAIL: the broken copy did not count the refunded item: {b}")
        return 1
    out = problems(results)
    for p in out:
        print("FAIL:", p)
    if not out:
        print(f"PASS: {len(results)} scenarios behave as Items.lean predicts")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
