#!/usr/bin/env python3
"""Run all 4 alternatives against main Area DP and Delay DP, print comparison
tables, and save plots to experiments/results/."""
import os
import random
import sys
import tempfile
import time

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
from cover.parser import parse_tree
from experiments.cut_boolean import solve_cut_boolean
from experiments.greedy import solve_greedy
from experiments.pareto_delay import solve_delay_pareto
from experiments.slack_delay import solve_fastest_no_recovery, solve_slack_recovery


def parse_text(txt):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(txt)
        p = f.name
    try:
        return parse_tree(p)
    finally:
        os.unlink(p)


def gen_tree(rng, n_nodes, balanced=True, n_inputs=12, max_arr=10):
    pis = [f"x{i}" for i in range(n_inputs)]
    lines = [".inputs " + " ".join(pis)]
    for p in pis:
        lines.append(f".arrival {p} {rng.randint(0, max_arr)}")

    if balanced:
        cur = [rng.choice(pis) for _ in range(max(2, n_nodes // 2 + 2))]
        idx = 0
        while len(cur) > 1 and idx < n_nodes:
            if rng.random() < 0.35:
                i = rng.randrange(len(cur))
                nm = f"n{idx}"; idx += 1
                lines.append(f".node {nm} INV {cur[i]}")
                cur[i] = nm
            else:
                i = rng.randrange(len(cur) - 1)
                nm = f"n{idx}"; idx += 1
                lines.append(f".node {nm} AND2 {cur[i]} {cur[i + 1]}")
                cur[i : i + 2] = [nm]
        while len(cur) > 1:
            nm = f"n{idx}"; idx += 1
            lines.append(f".node {nm} AND2 {cur[0]} {cur[1]}")
            cur[0:2] = [nm]
        while idx < n_nodes:
            nm = f"n{idx}"; idx += 1
            lines.append(f".node {nm} INV {cur[0]}")
            cur[0] = nm
        lines.append(f".root {cur[0]}")
    else:
        prev = pis[0]
        for idx in range(n_nodes):
            nm = f"n{idx}"
            if idx % 3 == 0:
                lines.append(f".node {nm} INV {prev}")
            else:
                lines.append(f".node {nm} AND2 {prev} {rng.choice(pis)}")
            prev = nm
        lines.append(f".root {prev}")
    return "\n".join(lines) + "\n"


def time_fn(fn, tree, repeats=3):
    best_t = float("inf")
    res = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        res = fn(tree)
        dt = (time.perf_counter() - t0) * 1000.0
        if dt < best_t:
            best_t = dt
    return res, best_t


def run_area_study():
    print("=== AREA STUDY: Structural DP vs Greedy vs ABC 3-Cut Boolean ===")
    vis_dir = os.path.join(ROOT, "option5_cover", "option5_cover", "tests", "cover", "visible")
    named_cases = []
    for fn in ["nand2.txt", "nor2.txt", "xor2.txt", "notxor.txt", "aoi21.txt", "late.txt"]:
        named_cases.append((fn.replace(".txt", ""), parse_tree(os.path.join(vis_dir, fn))))

    # Handout Figure 1
    named_cases.append((
        "fig1_nor_inv",
        parse_text(".inputs a b\n.node i1 INV a\n.node i2 INV b\n.node a1 AND2 i1 i2\n.node r INV a1\n.root r\n"),
    ))
    # Structurally biased XOR: (a | b) & ~(a & b) = AND2(INV(AND2(INV(a), INV(b))), INV(AND2(a, b)))
    named_cases.append((
        "xor_alt_factor",
        parse_text(
            ".inputs a b\n"
            ".node ia INV a\n.node ib INV b\n.node nor1 AND2 ia ib\n.node or1 INV nor1\n"
            ".node ab AND2 a b\n.node nand1 INV ab\n"
            ".node r AND2 or1 nand1\n.root r\n"
        ),
    ))
    # Double-inverter redundant chain
    named_cases.append((
        "double_inv_aoi",
        parse_text(
            ".inputs a b c\n"
            ".node b1 INV b\n.node b2 INV b1\n"
            ".node t1 AND2 b2 c\n.node t2 INV t1\n"
            ".node t3 INV a\n.node r AND2 t3 t2\n.root r\n"
        ),
    ))

    print(f"{'Case':16s} {'DP Area':>8s} {'Greedy':>8s} {'CutBool':>8s} {'Greedy%':>9s} {'CutBool%':>9s}")
    for label, tree in named_cases:
        dp_a, _ = solve_area(tree)
        gr_a, _ = solve_greedy(tree)
        cb_a, _, _ = solve_cut_boolean(tree)
        gr_pct = (gr_a - dp_a) / dp_a * 100
        cb_pct = (cb_a - dp_a) / dp_a * 100
        print(f"{label:16s} {dp_a:8d} {gr_a:8d} {cb_a:8d} {gr_pct:+8.1f}% {cb_pct:+8.1f}%")

    # Scaling on random balanced trees 50..600 nodes
    rng = random.Random(7)
    sizes = [50, 100, 200, 350, 500, 750]
    dp_areas, gr_areas, cb_areas = [], [], []
    dp_ms, gr_ms, cb_ms = [], [], []
    print("\n--- Random Balanced Trees (Area & Runtime) ---")
    print(f"{'N':>5s} {'DP':>7s} {'Greedy':>7s} {'CutBool':>8s} {'DP ms':>8s} {'Gr ms':>8s} {'CB ms':>8s}")
    for n in sizes:
        tree = parse_text(gen_tree(rng, n, balanced=True))
        (a_dp, _), t_dp = time_fn(solve_area, tree)
        (a_gr, _), t_gr = time_fn(solve_greedy, tree)
        (a_cb, _, _), t_cb = time_fn(solve_cut_boolean, tree)
        dp_areas.append(a_dp); gr_areas.append(a_gr); cb_areas.append(a_cb)
        dp_ms.append(t_dp); gr_ms.append(t_gr); cb_ms.append(t_cb)
        print(f"{n:5d} {a_dp:7d} {a_gr:7d} {a_cb:8d} {t_dp:8.2f} {t_gr:8.2f} {t_cb:8.2f}")

    # Plot Area Quality & Runtime
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.3), dpi=160)
    ax1.plot(sizes, dp_areas, "o-", label="Structural DP (run.py)", linewidth=2)
    ax1.plot(sizes, gr_areas, "s--", label="Greedy (largest-first)", linewidth=2)
    ax1.plot(sizes, cb_areas, "^-", label="ABC 3-Cut Boolean", linewidth=2)
    ax1.set_title("Area vs. tree size (generated balanced trees, seed=7)")
    ax1.set_xlabel("Subject tree size (nodes)")
    ax1.set_ylabel("Total mapped area (area units)")
    ax1.grid(True, alpha=0.3)
    ax1.legend()

    ax2.plot(sizes, dp_ms, "o-", label="Structural DP (run.py)", linewidth=2)
    ax2.plot(sizes, gr_ms, "s--", label="Greedy (largest-first)", linewidth=2)
    ax2.plot(sizes, cb_ms, "^-", label="ABC 3-Cut Boolean", linewidth=2)
    ax2.set_title("Runtime vs. tree size (generated balanced trees, seed=7)")
    ax2.set_xlabel("Subject tree size (nodes)")
    ax2.set_ylabel("Runtime (ms)")
    ax2.grid(True, alpha=0.3)
    ax2.legend()

    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "alt_area_comparison.png"))
    plt.close(fig)


def run_timing_study():
    print("\n=== TIMING STUDY: Unpruned DP vs Pareto DP vs ABC Slack Recovery vs No-Recovery ===")
    rng = random.Random(123)
    sizes = [50, 100, 200, 350, 500, 750, 1000]

    for kind, balanced in [("balanced", True), ("skewed", False)]:
        t_unp, t_par, t_slk, t_map = [], [], [], []
        k_unp, k_par = [], []
        a_unp, a_par, a_slk, a_nr = [], [], [], []

        print(f"\n--- {kind.upper()} TREES ---")
        print(
            f"{'N':>5s} {'Delay':>6s} {'DP_A':>6s} {'Par_A':>6s} {'Slk_A':>6s} {'NoRec':>6s} "
            f"{'DP ms':>8s} {'Par ms':>8s} {'Slk ms':>8s} {'K_unp':>7s} {'K_par':>7s}"
        )
        for n in sizes:
            tree = parse_text(gen_tree(rng, n, balanced=balanced))
            _, tm = time_fn(solve_area, tree)
            (d1, a1, _), tu = time_fn(solve_delay, tree, repeats=2)
            dp_tab = solve_delay_table(tree)
            avg_k_unp = sum(len(v) for v in dp_tab.values()) / len(dp_tab)

            (d2, a2, _, pstats), tp = time_fn(solve_delay_pareto, tree, repeats=2)
            (d3, a3, _), ts = time_fn(solve_slack_recovery, tree, repeats=2)
            (d4, a4, _), _ = time_fn(solve_fastest_no_recovery, tree, repeats=1)

            assert (d1, a1) == (d2, a2), f"Pareto mismatch on {kind} {n}!"
            assert d1 == d3 == d4, f"Delay mismatch on {kind} {n}!"

            t_map.append(tm); t_unp.append(tu); t_par.append(tp); t_slk.append(ts)
            k_unp.append(avg_k_unp); k_par.append(pstats["avg_states"])
            a_unp.append(a1); a_par.append(a2); a_slk.append(a3); a_nr.append(a4)

            print(
                f"{n:5d} {d1:6d} {a1:6d} {a2:6d} {a3:6d} {a4:6d} "
                f"{tu:8.2f} {tp:8.2f} {ts:8.2f} {avg_k_unp:7.1f} {pstats['avg_states']:7.1f}"
            )

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.3), dpi=160)
        ax1.plot(sizes, t_unp, "o-", label="Unpruned Delay DP (run.py)", linewidth=2)
        ax1.plot(sizes, t_par, "s-", label="Pareto Delay DP (Chaudhary-Pedram)", linewidth=2)
        ax1.plot(sizes, t_slk, "^--", label="ABC Slack Recovery (O(N))", linewidth=2)
        ax1.plot(sizes, t_map, "d:", label="Area DP (map)", linewidth=1.8)
        ax1.set_title(f"Timing runtime ({kind} trees, seed=123)", fontsize=10.5)
        ax1.set_xlabel("Subject tree size (nodes)")
        ax1.set_ylabel("Runtime (ms)")
        ax1.grid(True, alpha=0.3)
        ax1.legend()

        ax2.plot(sizes, k_unp, "o-", label="Unpruned DP avg states/node", linewidth=2)
        ax2.plot(sizes, k_par, "s-", label="Pareto DP avg states/node", linewidth=2)
        ax2.set_title(f"Arrival states/node ({kind} trees, seed=123)", fontsize=10.5)
        ax2.set_xlabel("Subject tree size (nodes)")
        ax2.set_ylabel("Average arrival states per node (entries)")
        ax2.grid(True, alpha=0.3)
        ax2.legend()

        fig.tight_layout()
        fig.savefig(os.path.join(OUT_DIR, f"alt_timing_{kind}.png"))
        plt.close(fig)


if __name__ == "__main__":
    run_area_study()
    run_timing_study()
    print(f"\nSaved plots to {OUT_DIR}")
