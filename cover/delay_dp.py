from cover.library import LIBRARY
from cover.matcher import match_pattern
from cover.parser import postorder


def get_inputs(match, nodes, arrivals):
    internal = []
    pi_arrival = 0
    for sig in match.values():
        if sig in nodes:
            if sig not in internal:
                internal.append(sig)
        else:
            a = arrivals.get(sig, 0)
            if a > pi_arrival:
                pi_arrival = a
    return internal, pi_arrival


def solve_delay_table(tree):
    nodes = tree["nodes"]
    arrivals = tree["arrivals"]
    dp = {}
    for u in postorder(tree):
        table = {}
        for name, pattern, cell_area, cell_delay in LIBRARY:
            for match in match_pattern(nodes, u, pattern):
                internal_inputs, pi_arrival = get_inputs(match, nodes, arrivals)
                states = {pi_arrival: (cell_area, [], [])}
                for c in internal_inputs:
                    next_states = {}
                    for cur_arrival, (cur_area, cur_sigs, cur_picks) in states.items():
                        for d, entry in dp[c].items():
                            c_area, c_sig = entry[0], entry[1]
                            next_arrival = max(cur_arrival, d)
                            next_area = cur_area + c_area
                            next_sigs = sorted(cur_sigs + [c_sig])
                            next_picks = cur_picks + [(c, d)]
                            prev = next_states.get(next_arrival)
                            if prev is None or (next_area, next_sigs) < (prev[0], prev[1]):
                                next_states[next_arrival] = (next_area, next_sigs, next_picks)
                    states = next_states
                for max_in_arrival, (total_area, child_sigs, picks) in states.items():
                    out_arrival = cell_delay + max_in_arrival
                    signature = f"{name}({','.join(child_sigs)})"
                    prev = table.get(out_arrival)
                    if prev is None or (total_area, signature) < (prev[0], prev[1]):
                        table[out_arrival] = (total_area, signature, name, picks)
        dp[u] = table
    return dp


def solve_delay(tree):
    dp = solve_delay_table(tree)
    root = tree["root"]
    best_delay = min(dp[root])
    best_area = dp[root][best_delay][0]
    lines = []
    stack = [(root, best_delay)]
    while stack:
        u, d = stack.pop()
        area, signature, name, picks = dp[u][d]
        lines.append(f"{name} {u}")
        stack.extend(picks)
    lines.sort()
    return best_delay, best_area, lines
