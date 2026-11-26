from cover.library import LIBRARY
from cover.matcher import match_pattern
from cover.parser import postorder


def solve_area(tree):
    nodes = tree["nodes"]
    dp = {}  # node -> (area, signature, cell_name, internal_inputs)

    for u in postorder(tree):
        best = None

        for name, pattern, cell_area, _ in LIBRARY:
            for env in match_pattern(nodes, u, pattern):
                internal_inputs = []
                seen = set()
                for sig in env.values():
                    if sig in nodes and sig not in seen:
                        internal_inputs.append(sig)
                        seen.add(sig)

                total_area = cell_area + sum(dp[c][0] for c in internal_inputs)
                child_sigs = sorted(dp[c][1] for c in internal_inputs)
                sig_str = f"{name}({','.join(child_sigs)})"

                cand = (total_area, sig_str, name, internal_inputs)
                if best is None or (cand[0], cand[1]) < (best[0], best[1]):
                    best = cand

        dp[u] = best

    lines = []
    stack = [tree["root"]]
    while stack:
        u = stack.pop()
        _, _, name, internal_inputs = dp[u]
        lines.append(f"{name} {u}")
        stack.extend(internal_inputs)

    lines.sort()
    return dp[tree["root"]][0], lines
