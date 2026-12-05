#!/usr/bin/env python3
"""Generate all 4 mandatory Report items (numbers, SVGs, and area-delay curve plot)
for slides.pdf and presentation.pdf into experiments/results/."""
import os
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

EXP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(EXP_DIR)
OUT_DIR = os.path.join(EXP_DIR, "results")
os.makedirs(OUT_DIR, exist_ok=True)
sys.path.insert(0, ROOT)

from cover.area_dp import solve_area
from cover.delay_dp import solve_delay, solve_delay_table
from cover.draw import render_svg
from cover.library import LIBRARY
from cover.parser import parse_tree, postorder


def match_non_commutative(nodes, sig, pat, env=None):
    """Same as cover.matcher.match_pattern, but ONLY tries AND2 children in one order."""
    if env is None:
        env = {}
    kind = pat[0]
    if kind == "VAR":
        var = pat[1]
        if var in env:
            if env[var] == sig:
                yield env
        else:
            new_env = dict(env)
            new_env[var] = sig
            yield new_env
        return
    if sig not in nodes:
        return
    op, children = nodes[sig]
    if op != kind:
        return
    if kind == "INV":
        yield from match_non_commutative(nodes, children[0], pat[1], env)
    elif kind == "AND2":
        c1, c2 = children
        p1, p2 = pat[1], pat[2]
        for e1 in match_non_commutative(nodes, c1, p1, env):
            yield from match_non_commutative(nodes, c2, p2, e1)


def solve_area_non_commutative(tree):
    nodes = tree["nodes"]
    dp = {}
    for u in postorder(tree):
        best = None
        for name, pattern, cell_area, _ in LIBRARY:
            for env in match_non_commutative(nodes, u, pattern):
                internal = []
                for sig in env.values():
                    if sig in nodes and sig not in internal:
                        internal.append(sig)
                total_area = cell_area + sum(dp[c][0] for c in internal)
                child_sigs = sorted(dp[c][1] for c in internal)
                sig_str = f"{name}({','.join(child_sigs)})"
                cand = (total_area, sig_str, name, internal)
                if best is None or (cand[0], cand[1]) < (best[0], best[1]):
                    best = cand
        dp[u] = best

    lines = []
    stack = [tree["root"]]
    while stack:
        u = stack.pop()
        _, _, name, internal = dp[u]
        lines.append(f"{name} {u}")
        stack.extend(internal)
    lines.sort()
    return dp[tree["root"]][0], lines


def arrival_of_area_cover(tree):
    # Compute root arrival time achieved by the area-mode cover
    area, lines = solve_area(tree)
    dp_tab = solve_delay_table(tree)
    # Match exact lines to find arrival
    for d, (a, _, _, _) in sorted(dp_tab[tree["root"]].items()):
        if a == area:
            return area, d, lines
    return area, None, lines


def write_svg(tree, mapping_text, out_name):
    with tempfile.NamedTemporaryFile("w", suffix=".out", delete=False) as f:
        f.write(mapping_text)
        mp = f.name
    try:
        svg = render_svg(tree, mp)
    finally:
        os.unlink(mp)
    out_path = os.path.join(OUT_DIR, out_name)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)
    return out_path


def main():
    vis_dir = os.path.join(ROOT, "option5_cover", "option5_cover", "tests", "cover", "visible")

    # Report Item 1 & 2: late.txt
    late_tree = parse_tree(os.path.join(vis_dir, "late.txt"))
    area_a, area_d, area_lines = arrival_of_area_cover(late_tree)
    del_d, del_a, del_lines = solve_delay(late_tree)

    print("=== REPORT ITEM 1: late.txt Area Mode vs Timing Mode ===")
    print(f"Area mode   : AREA={area_a}, ROOT_ARRIVAL={area_d}, cells={area_lines}")
    print(f"Timing mode : AREA={del_a}, ROOT_ARRIVAL={del_d}, cells={del_lines}")

    p1 = write_svg(late_tree, f"AREA {area_a}\n" + "\n".join(area_lines) + "\n", "late_area.svg")
    p2 = write_svg(late_tree, f"DELAY {del_d}\nAREA {del_a}\n" + "\n".join(del_lines) + "\n", "late_delay.svg")
    print(f"Saved SVGs  : {p1}, {p2}")

    # Report Item 2: full area-delay curve on late.txt
    dp_tab = solve_delay_table(late_tree)
    curve = sorted((d, v[0]) for d, v in dp_tab[late_tree["root"]].items())
    print("\n=== REPORT ITEM 2: late.txt Area-Delay Curve ===")
    for d, a in curve:
        print(f"  arrival={d:2d} -> min_area={a:2d}")

    delays = [p[0] for p in curve]
    areas = [p[1] for p in curve]
    fig, ax = plt.subplots(figsize=(6.5, 4.2), dpi=160)
    ax.plot(delays, areas, "o-", color="#2a78d6", linewidth=2, markersize=7, label="Best area per reachable arrival")
    ax.scatter([del_d], [del_a], color="#e34948", s=130, zorder=5, label=f"Timing-mode cover (d={del_d}, a={del_a})")
    ax.scatter([area_d], [area_a], color="#1baf7a", s=130, zorder=5, label=f"Area-mode cover (d={area_d}, a={area_a})")
    for d, a in curve:
        # Put the label of the area-optimal (lowest) point below-right so it does not sit on its marker.
        off = (9, -13) if (d, a) == (area_d, area_a) else (6, 7)
        ax.annotate(f"({d}, {a})", (d, a), textcoords="offset points", xytext=off, fontsize=9)
    ax.set_title("late.txt: Minimum area for every reachable root arrival")
    ax.set_xlabel("Root arrival time (time units)")
    ax.set_ylabel("Minimum total area (area units)")
    ax.set_xticks(delays)
    ax.set_xlim(7.6, 13.8)
    ax.set_ylim(10.0, 26.8)
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()
    curve_path = os.path.join(OUT_DIR, "late_area_delay_curve.png")
    fig.savefig(curve_path)
    plt.close(fig)
    print(f"Saved curve : {curve_path}")

    # Report Item 3: Commutative vs non-commutative AND2 matching
    print("\n=== REPORT ITEM 3: Commutative vs Non-Commutative AND2 Matching ===")
    aoi_tree = parse_tree(os.path.join(vis_dir, "aoi21.txt"))
    # Flip t4's children (t3 t2 -> t2 t3) to show single-order matching missing AOI21 at t4
    aoi_swapped = {
        "inputs": aoi_tree["inputs"],
        "arrivals": aoi_tree["arrivals"],
        "root": aoi_tree["root"],
        "nodes": dict(aoi_tree["nodes"]),
    }
    aoi_swapped["nodes"]["t4"] = ("AND2", ("t2", "t3"))

    for label, tr in [("aoi21.txt (original)", aoi_tree), ("aoi21_swapped (t4 = AND2 t2 t3)", aoi_swapped), ("late.txt", late_tree)]:
        comm_a, comm_l = solve_area(tr)
        non_a, non_l = solve_area_non_commutative(tr)
        print(f"  {label}: commutative={comm_a} {comm_l}  |  single-order={non_a} {non_l}")

    # Also render draw SVGs for public pattern examples
    for fn, out_svg in [("aoi21.txt", "aoi21_cover.svg"), ("xor2.txt", "xor2_cover.svg"), ("nor2.txt", "nor2_cover.svg")]:
        tr = parse_tree(os.path.join(vis_dir, fn))
        a, l = solve_area(tr)
        write_svg(tr, f"AREA {a}\n" + "\n".join(l) + "\n", out_svg)


if __name__ == "__main__":
    main()
