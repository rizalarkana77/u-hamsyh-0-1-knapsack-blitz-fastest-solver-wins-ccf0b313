"""Exact 0/1 knapsack solver (Python 3.13, standard library only).

Reads one batch from /input/<id>.in and writes one answer per case to
/output/<id>.out.  MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR override the
directories when set (used for local testing).

Per case the cheapest exact method is chosen from the guaranteed bounds:
all usable items fit, DP over capacities, DP over values, or
meet-in-the-middle for n <= 30.  Items are sorted ascending by the DP
dimension so the reachable frontier grows as slowly as possible, and
when there are far more items than the dimension, only the items that
can appear in some feasible set are kept (for each weight, the best
cap//weight values; for each value, the lightest ones that can fit).
"""

import os
from operator import itemgetter


def dp_capacity(items, cap):
    """Maximum value with total weight <= cap; items sorted by weight."""
    dp = [0] * (cap + 1)
    reach = 0  # largest total weight reachable with the items seen so far
    if cap <= 512:
        for w, v in items:
            reach += w
            if reach > cap:
                reach = cap
            for c in range(reach, w - 1, -1):
                nv = dp[c - w] + v
                if nv > dp[c]:
                    dp[c] = nv
    else:
        for w, v in items:
            reach += w
            if reach > cap:
                reach = cap
            # Slices are copies, so the comprehension cannot see cells
            # updated for this item: each item is taken at most once.
            # dp[c] may lag the best value within c for c beyond the
            # reachable weight, but dp[s] always reaches the value of
            # every subset weighing exactly s, so max(dp) is exact.
            src = dp[:reach + 1 - w]
            dp[w:reach + 1] = [a if a >= b + v else b + v
                               for a, b in zip(dp[w:reach + 1], src)]
    return max(dp)


def dp_value(items, total_value, cap):
    """Maximum value whose minimum weight is <= cap.

    Items are (weight, value) sorted by value ascending.
    """
    big = cap + 1  # sentinel: any weight above cap is equally useless
    dp = [big] * (total_value + 1)
    dp[0] = 0
    reach = 0  # largest total value reachable with the items seen so far
    if total_value <= 8192:
        for w, v in items:
            reach += v
            for x in range(reach, v - 1, -1):
                nw = dp[x - v] + w
                if nw < dp[x]:
                    dp[x] = nw
    else:
        for w, v in items:
            reach += v
            src = dp[:reach + 1 - v]
            dp[v:reach + 1] = [a if a <= b + w else b + w
                               for a, b in zip(dp[v:reach + 1], src)]
    for value in range(total_value, -1, -1):
        if dp[value] <= cap:
            return value
    return 0


def _pareto(states):
    """States are (weight, -value); drop those beaten on both, sort by weight."""
    states.sort()
    kept_w = []
    kept_v = []
    best = 1  # -value of the best kept state so far; values are >= 0
    for w, neg_v in states:
        if neg_v < best:
            kept_w.append(w)
            kept_v.append(-neg_v)
            best = neg_v
    return kept_w, kept_v


def _subsets(items, cap):
    """Pareto-pruned (weight, -value) subset sums of items within cap."""
    states = [(0, 0)]
    for w, v in items:
        states += [(sw + w, sv - v) for sw, sv in states if sw + w <= cap]
        if len(states) > 2048:
            ws, vs = _pareto(states)
            states = list(zip(ws, [-v for v in vs]))
    return states


def meet_in_middle(items, cap):
    from bisect import bisect_right

    half = len(items) // 2
    left = _subsets(items[:half], cap)
    right_w, right_v = _pareto(_subsets(items[half:], cap))
    best = 0
    for w, neg_v in left:
        total = right_v[bisect_right(right_w, cap - w) - 1] - neg_v
        if total > best:
            best = total
    return best


def frontier(items, cap):
    """Exact Pareto-frontier DP; fallback if no bound method applies."""
    states = [(0, 0)]
    for w, v in items:
        merged = states + [(sw + w, sv - v) for sw, sv in states
                           if sw + w <= cap]
        ws, vs = _pareto(merged)
        states = list(zip(ws, [-v for v in vs]))
    return -states[-1][1]


def _prune_by_weight(items, cap):
    """Keep, per weight w, only the cap//w most valuable items.

    A feasible set holds at most cap//w items of weight w, and swapping
    in the most valuable ones never hurts, so an optimum survives.
    """
    groups = {}
    for w, v in items:
        group = groups.get(w)
        if group is None:
            groups[w] = [v]
        else:
            group.append(v)
    kept = []
    for w, values in groups.items():
        limit = cap // w
        if len(values) > limit:
            values.sort(reverse=True)
            del values[limit:]
        kept += [(w, v) for v in values]
    return kept


def _prune_by_value(items, cap):
    """Keep, per value v, only the lightest items that can fit together."""
    groups = {}
    for w, v in items:
        group = groups.get(v)
        if group is None:
            groups[v] = [w]
        else:
            group.append(w)
    kept = []
    for v, weights in groups.items():
        weights.sort()
        limit = cap // weights[0]
        if len(weights) > limit:
            del weights[limit:]
        kept += [(w, v) for w in weights]
    return kept


def solve_case(weights, values, cap):
    if sum(weights) <= cap:
        return sum(values)
    items = [(w, v) for w, v in zip(weights, values) if w <= cap and v]
    if not items:
        return 0
    usable_w = sum(map(itemgetter(0), items))
    total_v = sum(map(itemgetter(1), items))
    if usable_w <= cap:
        return total_v
    n = len(items)
    if n == 1:
        return items[0][1]

    eff_cap = cap if cap < usable_w else usable_w
    # Pruning caps the effective item count when n dwarfs the dimension.
    cap_cost = min(n, 5 * eff_cap + 16) * eff_cap
    val_cost = min(n, 5 * total_v + 16) * total_v
    # Meet-in-the-middle enumerates about 2**(n/2) states per half with
    # Python-level work per state, while a DP cell is far cheaper, so
    # weight the MITM estimate much more heavily per unit.
    mitm_cost = (1 << ((n + 1) // 2)) * 64 if n <= 34 else None

    if mitm_cost is not None and mitm_cost <= cap_cost and mitm_cost <= val_cost:
        return meet_in_middle(items, cap)
    if cap_cost <= val_cost and eff_cap <= 4_000_000:
        if n > 8 * eff_cap:
            items = _prune_by_weight(items, cap)
        items.sort()
        return dp_capacity(items, eff_cap)
    if total_v <= 4_000_000:
        if n > 8 * total_v:
            items = _prune_by_value(items, cap)
            total_v = sum(map(itemgetter(1), items))
        items.sort(key=itemgetter(1))
        return dp_value(items, total_v, cap)
    if n <= 34:
        return meet_in_middle(items, cap)
    return frontier(items, cap)


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    name = None
    for entry in os.listdir(in_dir):
        if entry.endswith(".in"):
            name = entry
            break
    if name is None:
        return
    with open(os.path.join(in_dir, name), "rb") as fh:
        nums = list(map(int, fh.read().split()))
    answers = []
    if nums:
        pos = 1
        for _ in range(nums[0]):
            n = nums[pos]
            cap = nums[pos + 1]
            pos += 2
            weights = nums[pos:pos + 2 * n:2]
            values = nums[pos + 1:pos + 2 * n:2]
            pos += 2 * n
            answers.append(str(solve_case(weights, values, cap)))
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, name[:-3] + ".out"), "w") as fh:
        if answers:
            fh.write("\n".join(answers) + "\n")


if __name__ == "__main__":
    main()
