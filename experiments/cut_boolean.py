from itertools import permutations

from cover.library import LIBRARY
from cover.parser import postorder


def collect_vars(pat):
    if pat[0] == "VAR":
        return {pat[1]}
    if pat[0] == "INV":
        return collect_vars(pat[1])
    return collect_vars(pat[1]) | collect_vars(pat[2])


def eval_pat(pat, assign):
    if pat[0] == "VAR":
        return assign[pat[1]]
    if pat[0] == "INV":
        return 1 - eval_pat(pat[1], assign)
    return eval_pat(pat[1], assign) & eval_pat(pat[2], assign)


def build_boolean_library():
    # Map (num_inputs, truth_table_int) -> list of (cell_name, area, delay)
    table = {}
    for name, pat, area, delay in LIBRARY:
        vlist = sorted(collect_vars(pat))
        k = len(vlist)
        seen_tts = set()
        for perm in permutations(vlist):
            tt = 0
            for mask in range(1 << k):
                assign = {perm[i]: (mask >> i) & 1 for i in range(k)}
                if eval_pat(pat, assign):
                    tt |= 1 << mask
            if tt not in seen_tts:
                seen_tts.add(tt)
                table.setdefault((k, tt), []).append((name, area, delay))
    return table


BOOL_LIB = build_boolean_library()


def combine_and_tt(leaves1, tt1, leaves2, tt2, merged):
    idx1 = [merged.index(s) for s in leaves1]
    idx2 = [merged.index(s) for s in leaves2]
    k = len(merged)
    tt = 0
    for mask in range(1 << k):
        m1 = 0
        for i, pos in enumerate(idx1):
            if (mask >> pos) & 1:
                m1 |= 1 << i
        m2 = 0
        for i, pos in enumerate(idx2):
            if (mask >> pos) & 1:
                m2 |= 1 << i
        if ((tt1 >> m1) & 1) and ((tt2 >> m2) & 1):
            tt |= 1 << mask
    return tt


def solve_cut_boolean(tree, max_k=3):
    nodes = tree["nodes"]
    cuts = {}
    for inp in tree["inputs"]:
        cuts[inp] = {(inp,): 0b10}

    dp = {}  # u -> (area, cell_name, internal_inputs)
    total_cuts = 0

    for u in postorder(tree):
        op, children = nodes[u]
        non_trivial = {}

        if op == "INV":
            c = children[0]
            for leaves, tt in cuts[c].items():
                full_mask = (1 << (1 << len(leaves))) - 1
                non_trivial[leaves] = full_mask ^ tt
        else:
            c1, c2 = children
            for l1, tt1 in cuts[c1].items():
                s1 = set(l1)
                for l2, tt2 in cuts[c2].items():
                    merged_set = s1 | set(l2)
                    if len(merged_set) > max_k:
                        continue
                    merged = tuple(sorted(merged_set))
                    if merged not in non_trivial:
                        non_trivial[merged] = combine_and_tt(l1, tt1, l2, tt2, merged)

        best = None
        for leaves, tt in non_trivial.items():
            k = len(leaves)
            full_mask = (1 << (1 << k)) - 1

            # Constant 0 / 1 collapse (e.g., x & ~x) needs 0 gates
            if tt == 0 or tt == full_mask:
                cand = (0, "CONST", [])
                if best is None or cand[0] < best[0]:
                    best = cand
                continue

            # Wire / double-inverter collapse: f(x) = x needs 0 gates
            if k == 1 and tt == 0b10:
                c = leaves[0]
                cand_area = dp[c][0] if c in nodes else 0
                cand = (cand_area, "WIRE", [c] if c in nodes else [])
                if best is None or cand[0] < best[0]:
                    best = cand
                continue

            for name, cell_area, _ in BOOL_LIB.get((k, tt), []):
                internal = [s for s in leaves if s in nodes]
                cand_area = cell_area + sum(dp[c][0] for c in internal)
                cand = (cand_area, name, internal)
                if best is None or (cand[0], cand[1]) < (best[0], best[1]):
                    best = cand

        dp[u] = best
        node_cuts = dict(non_trivial)
        node_cuts[(u,)] = 0b10
        cuts[u] = node_cuts
        total_cuts += len(non_trivial)

    lines = []
    stack = [tree["root"]]
    while stack:
        u = stack.pop()
        area, name, internal = dp[u]
        if name not in ("WIRE", "CONST"):
            lines.append(f"{name} {u}")
        stack.extend(internal)
    lines.sort()
    return dp[tree["root"]][0], lines, {"avg_cuts": total_cuts / len(dp)}
