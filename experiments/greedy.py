from cover.library import LIBRARY
from cover.matcher import match_pattern


def pattern_size(pat):
    if pat[0] == "VAR":
        return 0
    if pat[0] == "INV":
        return 1 + pattern_size(pat[1])
    return 1 + pattern_size(pat[1]) + pattern_size(pat[2])


PATTERN_SIZES = {name: pattern_size(pat) for name, pat, _, _ in LIBRARY}


def solve_greedy(tree):
    nodes = tree["nodes"]
    total_area = 0
    lines = []
    stack = [tree["root"]]

    while stack:
        u = stack.pop()
        best = None
        for name, pattern, cell_area, _ in LIBRARY:
            size = PATTERN_SIZES[name]
            for match in match_pattern(nodes, u, pattern):
                internal_inputs = []
                for sig in match.values():
                    if sig in nodes and sig not in internal_inputs:
                        internal_inputs.append(sig)
                # Prefer largest pattern (most nodes absorbed), then smallest cell area, then name
                key = (-size, cell_area, name)
                if best is None or key < best[0]:
                    best = (key, cell_area, name, internal_inputs)

        _, cell_area, name, internal_inputs = best
        total_area += cell_area
        lines.append(f"{name} {u}")
        stack.extend(internal_inputs)

    lines.sort()
    return total_area, lines
