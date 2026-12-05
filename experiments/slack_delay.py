from cover.area_dp import solve_area
from cover.delay_dp import get_inputs
from cover.library import LIBRARY
from cover.matcher import match_pattern
from cover.parser import postorder


def compute_min_arrival(tree):
    nodes = tree["nodes"]
    arrivals = tree["arrivals"]
    min_arr = {}
    fastest_choice = {}  # u -> (delay, area, name, internal_inputs)

    for u in postorder(tree):
        best = None
        for name, pattern, cell_area, cell_delay in LIBRARY:
            for match in match_pattern(nodes, u, pattern):
                internal, pi_arrival = get_inputs(match, nodes, arrivals)
                max_in = pi_arrival
                for c in internal:
                    if min_arr[c] > max_in:
                        max_in = min_arr[c]
                out_arrival = cell_delay + max_in
                est_area = cell_area + sum(fastest_choice[c][1] for c in internal)
                cand = (out_arrival, est_area, name, internal)
                if best is None or (cand[0], cand[1], cand[2]) < (best[0], best[1], best[2]):
                    best = cand
        min_arr[u] = best[0]
        fastest_choice[u] = best

    return min_arr, fastest_choice


def solve_fastest_no_recovery(tree):
    min_arr, fastest_choice = compute_min_arrival(tree)
    root = tree["root"]
    lines = []
    total_area = 0
    stack = [root]
    while stack:
        u = stack.pop()
        _, _, name, internal = fastest_choice[u]
        for cname, _, carea, _ in LIBRARY:
            if cname == name:
                total_area += carea
                break
        lines.append(f"{name} {u}")
        stack.extend(internal)
    lines.sort()
    return min_arr[root], total_area, lines


def solve_slack_recovery(tree):
    """3-pass O(N) industrial-style required-time / slack area recovery:
    Pass 1: bottom-up minimum arrival time per node (O(N)).
    Pass 2: bottom-up minimum area guide per node (O(N)).
    Pass 3: top-down required-time budget propagation picking lowest-area feasible match (O(N)).
    """
    nodes = tree["nodes"]
    arrivals = tree["arrivals"]

    # Pass 1: minimum arrival per node
    min_arr, fastest_choice = compute_min_arrival(tree)

    # Pass 2: minimum area lower-bound guide per node
    area_guide = {}
    for u in postorder(tree):
        best_a = None
        for _, pattern, cell_area, _ in LIBRARY:
            for match in match_pattern(nodes, u, pattern):
                internal, _ = get_inputs(match, nodes, arrivals)
                a = cell_area + sum(area_guide[c] for c in internal)
                if best_a is None or a < best_a:
                    best_a = a
        area_guide[u] = best_a

    # Pass 3: top-down selection within required-time budget
    root = tree["root"]
    root_delay = min_arr[root]
    total_area = 0
    lines = []
    stack = [(root, root_delay)]

    while stack:
        u, req_time = stack.pop()
        best = None
        for name, pattern, cell_area, cell_delay in LIBRARY:
            for match in match_pattern(nodes, u, pattern):
                internal, pi_arrival = get_inputs(match, nodes, arrivals)
                max_in = pi_arrival
                for c in internal:
                    if min_arr[c] > max_in:
                        max_in = min_arr[c]
                if cell_delay + max_in > req_time:
                    continue
                est_area = cell_area + sum(area_guide[c] for c in internal)
                child_budget = req_time - cell_delay
                cand = (est_area, cell_area, name, internal, child_budget)
                if best is None or (cand[0], cand[1], cand[2]) < (best[0], best[1], best[2]):
                    best = cand

        _, cell_area, name, internal, child_budget = best
        total_area += cell_area
        lines.append(f"{name} {u}")
        for c in internal:
            stack.append((c, child_budget))

    lines.sort()
    return root_delay, total_area, lines
