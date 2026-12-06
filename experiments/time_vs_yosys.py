#!/usr/bin/env python3
"""Is the E-Graph mapper faster than Yosys / ABC?  Times both on the same circuits.

Three numbers per circuit (all in ms):
  egraph     E-Graph area + delay mapping, including the equivalence check
             (uses the C++ core if egraph_fast.available(), else pure Python)
  yosys_e2e  one full Yosys 0.52 run (read_verilog; techmap; opt; abc -liberty; write),
             wall clock from Python, minus the cost of an empty `wsl -- true` call
  abc_map    ABC's mapping alone (area flow `strash; map -a` plus delay flow
             `strash; balance; dch; map`), measured
             in-process by repeating it N times in one yosys-abc session:
             (time for N runs - time for 1 run) / (N - 1), so start-up cancels out

Requires the same WSL Yosys/ABC set-up as yosys_bench.py.  Run from the repo root:
    python experiments/time_vs_yosys.py
"""
import os
import statistics
import subprocess
import sys
import tempfile
import time

EXP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(EXP_DIR)
sys.path.insert(0, ROOT)

from experiments import egraph_fast  # noqa: E402
from experiments.egraph_map import solve_egraph_area, solve_egraph_delay  # noqa: E402
from experiments.yosys_bench import (  # noqa: E402
    build_genlib_text,
    make_benchmarks,
    tree_to_blif,
    tree_to_verilog,
    win_to_wsl,
)

CIRCUITS = ["notxor", "late", "late_and8", "late_nand8", "absorb_and3",
            "rand_cone_40", "rand_cone_80"]
REPEATS = 5        # best-of for every wall-clock measurement
ABC_N = 51         # mapping runs inside one ABC session


def wsl(cmd):
    t0 = time.perf_counter()
    p = subprocess.run(["wsl", "--", "bash", "-c", cmd], capture_output=True, text=True)
    dt = (time.perf_counter() - t0) * 1000.0
    if p.returncode != 0:
        raise RuntimeError(f"WSL command failed:\n{cmd}\n{p.stderr[:500]}")
    return dt


def best(fn, repeats=REPEATS):
    return min(fn() for _ in range(repeats))


def main():
    cases = dict(make_benchmarks())
    lib_wsl = win_to_wsl(os.path.join(EXP_DIR, "cells9.lib"))
    print(f"C++ core in use: {egraph_fast.available()}"
          + ("" if egraph_fast.available() else f" ({egraph_fast.load_error()})"))
    launch = best(lambda: wsl("true"))
    print(f"empty `wsl -- true` call: {launch:.0f} ms (subtracted from yosys_e2e)\n")

    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_wsl = win_to_wsl(tmp)
        with open(os.path.join(tmp, "cells9.genlib"), "w", newline="\n") as f:
            f.write(build_genlib_text())
        genlib = f"{tmp_wsl}/cells9.genlib"
        for name in CIRCUITS:
            tree = cases[name]
            with open(os.path.join(tmp, f"{name}.blif"), "w", newline="\n") as f:
                f.write(tree_to_blif(tree, model_name=name, include_arrivals=True))
            with open(os.path.join(tmp, f"{name}.v"), "w", newline="\n") as f:
                f.write(tree_to_verilog(tree, mod_name=name))
            blif, v = f"{tmp_wsl}/{name}.blif", f"{tmp_wsl}/{name}.v"

            def run_egraph():
                t0 = time.perf_counter()
                solve_egraph_area(tree)
                solve_egraph_delay(tree)
                return (time.perf_counter() - t0) * 1000.0

            eg_ms = best(run_egraph)
            ys = (f'yosys -q -p "read_verilog {v}; techmap; opt; abc -liberty {lib_wsl}; '
                  f'opt_clean; write_blif -gates {tmp_wsl}/{name}_y.blif"')
            ys_ms = best(lambda: wsl(ys)) - launch

            # area flow + delay flow, to match the E-Graph's area + delay runs
            one = (f"read_blif {blif}; strash; map -a; "
                   f"read_blif {blif}; strash; balance; dch; map; ")
            abc1 = f'yosys-abc -q "read_genlib {genlib}; {one}"'
            abcn = f'yosys-abc -q "read_genlib {genlib}; {one * ABC_N}"'
            t1 = best(lambda: wsl(abc1))
            tn = best(lambda: wsl(abcn))
            abc_ms = max(0.0, (tn - t1) / (ABC_N - 1))
            rows.append((name, eg_ms, ys_ms, abc_ms))
            print(f"{name:13} egraph {eg_ms:8.1f}   yosys_e2e {ys_ms:8.1f}   abc_map {abc_ms:7.2f}")

    print("\nmedian ratio egraph / yosys_e2e: "
          f"{statistics.median(r[1] / r[2] for r in rows if r[2] > 0):.2f}")
    print("median ratio egraph / abc_map:   "
          f"{statistics.median(r[1] / r[3] for r in rows if r[3] > 0):.1f}")


if __name__ == "__main__":
    main()
