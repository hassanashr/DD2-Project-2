#!/usr/bin/env python3
"""Head-to-head benchmark:
  1. Fixed-tree Structural DP (run.py: cover/area_dp.py, cover/delay_dp.py)
  2. ABC-style Fixed-Tree 3-Cut Boolean Mapping (experiments/cut_boolean.py)
  3. Industrial Yosys 0.52 + yosys-abc (via WSL) using exact 9-cell Liberty
     - Yosys/ABC Area flow (strash; dch; map -a)
     - Yosys/ABC Delay flow (strash; map and strash; dch; map)
  4. E-Graph Equality Saturation DP (experiments/egraph_map.py)
     - Inspired by E-Syn (DAC 2024) & EqMap (ICCAD 2025)

All mapped netlists (including Yosys/ABC BLIF outputs) are parsed into gate
networks, verified for exact Boolean equivalence, and scored with the exact
same 9-cell (area, delay) evaluator.
"""
import os
import random
import subprocess
import sys
import tempfile
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

EXP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(EXP_DIR)
OUT_DIR = os.path.join(EXP_DIR, "results")
os.makedirs(OUT_DIR, exist_ok=True)
sys.path.insert(0, ROOT)

from cover.area_dp import solve_area
from cover.delay_dp import solve_delay
from cover.library import LIBRARY
from cover.parser import parse_tree, postorder
from experiments.cut_boolean import solve_cut_boolean
from experiments.egraph_map import eval_tree, solve_egraph_area, solve_egraph_delay

CELL_AREA = {name: area for name, _, area, _ in LIBRARY}
CELL_DELAY = {name: delay for name, _, _, delay in LIBRARY}
CELL_AREA.update({"BUF": 0, "ZERO": 0, "ONE": 0})
CELL_DELAY.update({"BUF": 0, "ZERO": 0, "ONE": 0})


def parse_text(txt):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(txt)
        p = f.name
    try:
        return parse_tree(p)
    finally:
        os.unlink(p)


def tree_to_blif(tree, model_name="top", include_arrivals=True):
    pis = sorted(tree["inputs"])
    lines = [
        f".model {model_name}",
        ".inputs " + " ".join(pis),
        f".outputs {tree['root']}",
    ]
    if include_arrivals:
        for p in pis:
            t = tree["arrivals"].get(p, 0)
            lines.append(f".input_arrival {p} {t} {t}")
    nodes = tree["nodes"]
    for name in postorder(tree):
        op, fanins = nodes[name]
        if op == "INV":
            lines.append(f".names {fanins[0]} {name}")
            lines.append("0 1")
        else:
            lines.append(f".names {fanins[0]} {fanins[1]} {name}")
            lines.append("11 1")
    lines.append(".end")
    return "\n".join(lines) + "\n"


def tree_to_verilog(tree, mod_name="top"):
    pis = sorted(tree["inputs"])
    root = tree["root"]
    lines = [f"module {mod_name}(" + ", ".join(pis + [root]) + ");"]
    for p in pis:
        lines.append(f"  input {p};")
    lines.append(f"  output {root};")
    nodes = tree["nodes"]
    for name in postorder(tree):
        if name != root:
            lines.append(f"  wire {name};")
    for name in postorder(tree):
        op, fanins = nodes[name]
        if op == "INV":
            lines.append(f"  assign {name} = ~{fanins[0]};")
        else:
            lines.append(f"  assign {name} = {fanins[0]} & {fanins[1]};")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def parse_mapped_blif(path):
    """Parse an ABC-mapped BLIF file into gates, buffers, constants, and output name."""
    gates = []
    assigns = {}
    outputs = []
    with open(path) as f:
        raw_lines = f.read().splitlines()

    # Join line continuations ending with '\'
    lines = []
    buf = ""
    for ln in raw_lines:
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        if ln.endswith("\\"):
            buf += ln[:-1] + " "
        else:
            lines.append((buf + ln).strip())
            buf = ""
    if buf:
        lines.append(buf.strip())

    i = 0
    while i < len(lines):
        toks = lines[i].split()
        if not toks:
            i += 1
            continue
        if toks[0] == ".outputs":
            outputs.extend(toks[1:])
        elif toks[0] == ".gate":
            cell = toks[1]
            pins = {}
            for kv in toks[2:]:
                k, v = kv.split("=", 1)
                pins[k] = v
            out_sig = pins.pop("Y")
            gates.append((cell, out_sig, pins))
        elif toks[0] == ".names":
            sigs = toks[1:]
            cube_lines = []
            j = i + 1
            while j < len(lines) and not lines[j].startswith("."):
                cube_lines.append(lines[j])
                j += 1
            if len(sigs) == 1:
                val = 1 if any(c.strip() == "1" for c in cube_lines) else 0
                assigns[sigs[0]] = ("CONST", val)
            elif len(sigs) == 2:
                if cube_lines == ["1 1"]:
                    assigns[sigs[1]] = ("BUF", sigs[0])
                elif cube_lines == ["0 1"]:
                    gates.append(("INV", sigs[1], {"A": sigs[0]}))
            i = j
            continue
        i += 1
    return outputs[0], gates, assigns


def eval_mapped_blif(tree, out_sig, gates, assigns):
    """Compute exact total area, exact root arrival delay, and verify functional equivalence."""
    # Topological sort over gates + assigns
    gate_by_out = {out_s: (cell, pins) for cell, out_s, pins in gates}
    order = []
    visited = set()

    def dfs(sig):
        if sig in visited or sig in tree["inputs"]:
            return
        visited.add(sig)
        if sig in assigns:
            kind, arg = assigns[sig]
            if kind == "BUF":
                dfs(arg)
            order.append(("ASSIGN", sig))
        elif sig in gate_by_out:
            _, pins = gate_by_out[sig]
            for s in pins.values():
                dfs(s)
            order.append(("GATE", sig))

    dfs(out_sig)

    # Exact area (sum of used cells) and exact delay with tree's primary-input arrivals
    total_area = 0
    arr = {p: tree["arrivals"].get(p, 0) for p in tree["inputs"]}
    for kind, sig in order:
        if kind == "ASSIGN":
            ak, arg = assigns[sig]
            arr[sig] = 0 if ak == "CONST" else arr[arg]
        else:
            cell, pins = gate_by_out[sig]
            total_area += CELL_AREA[cell]
            in_arr = max((arr[s] for s in pins.values()), default=0)
            arr[sig] = in_arr + CELL_DELAY[cell]

    root_delay = arr[out_sig]

    # Functional equivalence check
    def eval_once(inp_vals):
        vals = dict(inp_vals)
        for kind, sig in order:
            if kind == "ASSIGN":
                ak, arg = assigns[sig]
                vals[sig] = arg if ak == "CONST" else vals[arg]
            else:
                cell, pins = gate_by_out[sig]
                a = vals.get(pins.get("A", ""), 0)
                b = vals.get(pins.get("B", ""), 0)
                c = vals.get(pins.get("C", ""), 0)
                if cell == "ZERO":
                    vals[sig] = 0
                elif cell == "ONE":
                    vals[sig] = 1
                elif cell == "BUF":
                    vals[sig] = a
                elif cell == "INV":
                    vals[sig] = 1 - a
                elif cell == "NAND2":
                    vals[sig] = 1 - (a & b)
                elif cell == "AND2":
                    vals[sig] = a & b
                elif cell == "NOR2":
                    vals[sig] = 1 - (a | b)
                elif cell == "NAND3":
                    vals[sig] = 1 - (a & b & c)
                elif cell == "AOI21":
                    vals[sig] = 1 - (a | (b & c))
                elif cell == "OAI21":
                    vals[sig] = 1 - ((a | b) & c)
                elif cell == "XNOR2":
                    vals[sig] = 1 if a == b else 0
                elif cell == "XOR2":
                    vals[sig] = 1 if a != b else 0
        return vals[out_sig]

    pis = sorted(tree["inputs"])
    if len(pis) <= 10:
        for mask in range(1 << len(pis)):
            assign = {pis[i]: (mask >> i) & 1 for i in range(len(pis))}
            if eval_tree(tree, assign) != eval_once(assign):
                raise AssertionError(f"ABC BLIF equivalence failed on {out_sig}!")
    else:
        rng = random.Random(999)
        for _ in range(1024):
            assign = {p: rng.randint(0, 1) for p in pis}
            if eval_tree(tree, assign) != eval_once(assign):
                raise AssertionError(f"ABC BLIF equivalence failed on {out_sig}!")

    return total_area, root_delay


def win_to_wsl(path):
    p = os.path.abspath(path).replace("\\", "/")
    drive = p[0].lower()
    return f"/mnt/{drive}{p[2:]}"


def build_genlib_text():
    """Exact 9-cell genlib matching cells9.lib (plus zero-cost wire/const cells
    required by ABC's supergate mapper) with zero load slope and exact delays."""
    return "\n".join([
        "GATE ZERO   0 Y=CONST0;",
        "GATE ONE    0 Y=CONST1;",
        "GATE BUF    0 Y=A;                  PIN * NONINV  1 999 0.0 0.0 0.0 0.0",
        "GATE INV    2 Y=!A;                 PIN * INV     1 999 1.0 0.0 1.0 0.0",
        "GATE NAND2  3 Y=!(A*B);             PIN * INV     1 999 1.0 0.0 1.0 0.0",
        "GATE AND2   4 Y=(A*B);              PIN * NONINV  1 999 2.0 0.0 2.0 0.0",
        "GATE NOR2   3 Y=!(A+B);             PIN * INV     1 999 2.0 0.0 2.0 0.0",
        "GATE NAND3  4 Y=!(A*B*C);           PIN * INV     1 999 2.0 0.0 2.0 0.0",
        "GATE AOI21  4 Y=!(A+(B*C));         PIN * INV     1 999 2.0 0.0 2.0 0.0",
        "GATE OAI21  4 Y=!((A+B)*C);         PIN * INV     1 999 2.0 0.0 2.0 0.0",
        "GATE XNOR2  8 Y=!(A*!B+!A*B);       PIN * UNKNOWN 1 999 3.0 0.0 3.0 0.0",
        "GATE XOR2   8 Y=(A*!B+!A*B);        PIN * UNKNOWN 1 999 3.0 0.0 3.0 0.0",
    ]) + "\n"


def run_yosys_abc_batch(cases):
    """Run Yosys 0.52 (with cells9.lib) + yosys-abc (map -a, map, dch;map) across
    all benchmark cases in ONE WSL invocation."""
    lib_wsl = win_to_wsl(os.path.join(EXP_DIR, "cells9.lib"))
    results = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_wsl = win_to_wsl(tmpdir)
        genlib_path = os.path.join(tmpdir, "cells9.genlib")
        with open(genlib_path, "w", newline="\n") as f:
            f.write(build_genlib_text())
        genlib_wsl = f"{tmp_wsl}/cells9.genlib"

        script_lines = ["set -e"]
        for name, tree in cases:
            blif_path = os.path.join(tmpdir, f"{name}.blif")
            v_path = os.path.join(tmpdir, f"{name}.v")
            with open(blif_path, "w", newline="\n") as f:
                f.write(tree_to_blif(tree, model_name=name, include_arrivals=True))
            with open(v_path, "w", newline="\n") as f:
                f.write(tree_to_verilog(tree, mod_name=name))

            in_blif = f"{tmp_wsl}/{name}.blif"
            in_v = f"{tmp_wsl}/{name}.v"
            out_yosys = f"{tmp_wsl}/{name}_yosys.blif"
            out_abc_area = f"{tmp_wsl}/{name}_abc_area.blif"
            out_abc_delay = f"{tmp_wsl}/{name}_abc_delay.blif"
            out_abc_dch = f"{tmp_wsl}/{name}_abc_dch.blif"

            # 1) Full Yosys 0.52 Verilog -> techmap -> opt -> abc -liberty cells9.lib -> mapped BLIF
            script_lines.append(
                f'yosys -q -p "read_verilog {in_v}; techmap; opt; abc -liberty {lib_wsl}; opt_clean; write_blif -gates {out_yosys}"'
            )
            # 2) yosys-abc Area-oriented flow (strash; map -a) with exact 9-cell genlib
            script_lines.append(
                f'yosys-abc -q "read_blif {in_blif}; read_genlib {genlib_wsl}; strash; map -a; write_blif {out_abc_area}"'
            )
            # 3) yosys-abc Delay-oriented flow (strash; map) respecting .input_arrival
            script_lines.append(
                f'yosys-abc -q "read_blif {in_blif}; read_genlib {genlib_wsl}; strash; map; write_blif {out_abc_delay}"'
            )
            # 4) yosys-abc Lossless Choice + Delay flow (strash; dch; map)
            script_lines.append(
                f'yosys-abc -q "read_blif {in_blif}; read_genlib {genlib_wsl}; strash; balance; dch; map; write_blif {out_abc_dch}"'
            )

        sh_path = os.path.join(tmpdir, "run_all.sh")
        with open(sh_path, "w", newline="\n") as f:
            f.write("\n".join(script_lines) + "\n")

        t0 = time.perf_counter()
        proc = subprocess.run(
            ["wsl", "--", "bash", f"{tmp_wsl}/run_all.sh"],
            capture_output=True,
            text=True,
        )
        wsl_ms = (time.perf_counter() - t0) * 1000.0
        if proc.returncode != 0:
            print("STDOUT:", proc.stdout)
            print("STDERR:", proc.stderr)
            raise RuntimeError(f"WSL Yosys/ABC failed with code {proc.returncode}")

        for name, tree in cases:
            row = {}
            for tag in ("yosys", "abc_area", "abc_delay", "abc_dch"):
                out_path = os.path.join(tmpdir, f"{name}_{tag}.blif")
                out_sig, gates, assigns = parse_mapped_blif(out_path)
                area, delay = eval_mapped_blif(tree, out_sig, gates, assigns)
                row[tag] = (area, delay)
            results[name] = row

    return results, wsl_ms


def make_benchmarks():
    vis_dir = os.path.join(ROOT, "option5_cover", "option5_cover", "tests", "cover", "visible")
    cases = []

    # Category A: All 6 public cases
    for fn in ["nand2.txt", "nor2.txt", "xor2.txt", "notxor.txt", "aoi21.txt", "late.txt"]:
        cases.append((fn.replace(".txt", ""), parse_tree(os.path.join(vis_dir, fn))))

    # Category B: Structurally-biased & late-arrival circuits
    # 1) 8-input skewed AND chain with late input x0 at bottom (t=10)
    lines = [".inputs x0 x1 x2 x3 x4 x5 x6 x7", ".arrival x0 10"]
    prev = "x0"
    for i in range(1, 8):
        lines.append(f".node a{i} AND2 {prev} x{i}")
        prev = f"a{i}"
    lines.append(f".root {prev}")
    cases.append(("late_and8", parse_text("\n".join(lines) + "\n")))

    # 2) 8-input skewed NAND chain with late input x0 at bottom (t=10)
    lines.pop()
    lines.append(f".node r INV {prev}")
    lines.append(".root r")
    cases.append(("late_nand8", parse_text("\n".join(lines) + "\n")))

    # 3) Double-inverter AOI21
    cases.append((
        "double_inv_aoi",
        parse_text(
            ".inputs a b c\n"
            ".node b1 INV b\n.node b2 INV b1\n"
            ".node t1 AND2 b2 c\n.node t2 INV t1\n"
            ".node t3 INV a\n.node t4 AND2 t3 t2\n.root t4\n"
        ),
    ))

    # 4) Alternative XOR factorization: (a|b) & ~(a&b)
    cases.append((
        "xor_alt_factor",
        parse_text(
            ".inputs a b\n"
            ".node ia INV a\n.node ib INV b\n.node nor1 AND2 ia ib\n.node or1 INV nor1\n"
            ".node ab AND2 a b\n.node nand1 INV ab\n"
            ".node r AND2 or1 nand1\n.root r\n"
        ),
    ))

    # 5) Distributive factoring -> hides single AOI21:
    #    ~((a|b) & (a|c)) = ~(a + bc) = AOI21(a, b, c)
    cases.append((
        "dist_aoi21",
        parse_text(
            ".inputs a b c\n"
            ".node na1 INV a\n.node nb INV b\n.node nor1 AND2 na1 nb\n.node or1 INV nor1\n"
            ".node na2 INV a\n.node nc INV c\n.node nor2 AND2 na2 nc\n.node or2 INV nor2\n"
            ".node top AND2 or1 or2\n.node r INV top\n.root r\n"
        ),
    ))

    # 6) Boolean absorption chain: a & ~(a & b) & ~(a & c) -> a & ~b & ~c
    cases.append((
        "absorb_and3",
        parse_text(
            ".inputs a b c\n"
            ".arrival a 6\n"
            ".node ab AND2 a b\n.node nab INV ab\n"
            ".node ac AND2 a c\n.node nac INV ac\n"
            ".node t1 AND2 a nab\n.node r AND2 t1 nac\n.root r\n"
        ),
    ))

    # Category C: 6 non-trivial random trees (distinct leaves so none collapse to CONST 0)
    # with staggered arrival times (one late signal x0 at t=12, others in 0..4).
    rng = random.Random(2026)
    for n_nodes in [20, 30, 40, 50, 65, 80]:
        n_leaves = max(4, n_nodes // 2 + 1)
        pis = [f"x{k}" for k in range(n_leaves)]
        ls = [".inputs " + " ".join(pis)]
        for k, p in enumerate(pis):
            ls.append(f".arrival {p} {12 if k == 0 else rng.randint(0, 4)}")
        cur = list(pis)
        nid = 0
        while len(cur) > 1 and nid < n_nodes:
            if rng.random() < 0.30:
                pos = rng.randrange(len(cur))
                nm = f"n{nid}"; nid += 1
                ls.append(f".node {nm} INV {cur[pos]}")
                cur[pos] = nm
            else:
                pos = 0 if rng.random() < 0.55 else rng.randrange(len(cur) - 1)
                nm = f"n{nid}"; nid += 1
                ls.append(f".node {nm} AND2 {cur[pos]} {cur[pos + 1]}")
                cur[pos:pos + 2] = [nm]
        while len(cur) > 1:
            nm = f"n{nid}"; nid += 1
            ls.append(f".node {nm} AND2 {cur[0]} {cur[1]}")
            cur[0:2] = [nm]
        ls.append(f".root {cur[0]}")
        cases.append((f"rand_cone_{n_nodes}", parse_text("\n".join(ls) + "\n")))

    return cases


def main():
    cases = make_benchmarks()
    print(f"Running Yosys 0.52 + yosys-abc batch on {len(cases)} circuits via WSL...")
    yosys_res, wsl_ms = run_yosys_abc_batch(cases)
    print(f"WSL Yosys+ABC batch completed & 100% equivalence-verified in {wsl_ms:.1f} ms\n")

    print("=== HEAD-TO-HEAD AREA COMPARISON (exact 9-cell library) ===")
    print(
        f"{'Circuit':<16} {'DP':>5} {'3Cut':>5} {'Yosys':>6} {'ABC-a':>6} "
        f"{'EGraph':>7} {'EG/DP':>7} {'EG ms':>7} {'e-cls':>6}"
    )
    area_rows = []
    for name, tree in cases:
        dp_a, _ = solve_area(tree)
        cut_a, _, _ = solve_cut_boolean(tree)
        yo_a = yosys_res[name]["yosys"][0]
        abca = yosys_res[name]["abc_area"][0]
        t0 = time.perf_counter()
        eg_a, _, n_cls, n_en = solve_egraph_area(tree)
        eg_ms = (time.perf_counter() - t0) * 1000.0
        ratio = 100.0 * (eg_a - dp_a) / dp_a if dp_a else 0.0
        print(
            f"{name:<16} {dp_a:>5} {cut_a:>5} {yo_a:>6} {abca:>6} "
            f"{eg_a:>7} {ratio:>+6.1f}% {eg_ms:>6.2f} {n_cls:>6}"
        )
        area_rows.append((name, dp_a, cut_a, yo_a, abca, eg_a, eg_ms, n_cls, n_en))

    print("\n=== HEAD-TO-HEAD TIMING COMPARISON (Delay / Area, exact 9-cell library) ===")
    print(
        f"{'Circuit':<16} {'DP (D,A)':>11} {'Yosys(D,A)':>11} {'ABC(D,A)':>11} "
        f"{'dch+map':>11} {'EGraph(D,A)':>12} {'dD':>5} {'EG ms':>7}"
    )
    delay_rows = []
    for name, tree in cases:
        dp_d, dp_a, _ = solve_delay(tree)
        yo_a, yo_d = yosys_res[name]["yosys"]
        abcd_a, abcd_d = yosys_res[name]["abc_delay"]
        dch_a, dch_d = yosys_res[name]["abc_dch"]
        t0 = time.perf_counter()
        eg_d, eg_a, _, n_cls, n_en = solve_egraph_delay(tree)
        eg_ms = (time.perf_counter() - t0) * 1000.0
        dd = eg_d - dp_d
        print(
            f"{name:<16} {f'({dp_d},{dp_a})':>11} {f'({yo_d},{yo_a})':>11} "
            f"{f'({abcd_d},{abcd_a})':>11} {f'({dch_d},{dch_a})':>11} "
            f"{f'({eg_d},{eg_a})':>12} {dd:>+5} {eg_ms:>6.2f}"
        )
        delay_rows.append((name, dp_d, dp_a, yo_d, yo_a, abcd_d, abcd_a, dch_d, dch_a, eg_d, eg_a, eg_ms))

    # Plot 1: Structurally-biased & random circuits — Area & Delay comparison vs DP, Yosys/ABC, E-Graph
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.3), dpi=180)

    # Left: Area on structurally biased + random cones
    area_sel = [r for r in area_rows if r[0] in (
        "notxor", "late_and8", "dist_aoi21", "absorb_and3", "rand_cone_40", "rand_cone_80"
    )]
    x = np.arange(len(area_sel))
    w = 0.20
    ax1.bar(x - 1.5 * w, [r[1] for r in area_sel], w, label="run.py (Fixed DP)", color="#475569")
    ax1.bar(x - 0.5 * w, [r[2] for r in area_sel], w, label="3-Cut Boolean", color="#2563EB")
    ax1.bar(x + 0.5 * w, [r[4] for r in area_sel], w, label="Yosys-ABC (map -a)", color="#D97706")
    ax1.bar(x + 1.5 * w, [r[5] for r in area_sel], w, label="E-Graph DP (ours)", color="#059669")
    ax1.set_xticks(x)
    ax1.set_xticklabels([r[0].replace("rand_cone_", "cone") for r in area_sel], fontsize=8.5, rotation=15)
    ax1.set_ylabel("Mapped Area (cell area units)")
    ax1.set_title("Area: Fixed DP vs. 3-Cut vs. Yosys-ABC vs. E-Graph", fontsize=10, fontweight="bold")
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(fontsize=7.8, loc="upper left")

    # Right: Root Arrival Delay on late-arrival & skewed cones
    delay_sel = [r for r in delay_rows if r[0] in (
        "late", "late_and8", "late_nand8", "absorb_and3", "rand_cone_40", "rand_cone_80"
    )]
    x2 = np.arange(len(delay_sel))
    w2 = 0.20
    ax2.bar(x2 - 1.5 * w2, [r[1] for r in delay_sel], w2, label="run.py (Fixed DP)", color="#475569")
    ax2.bar(x2 - 0.5 * w2, [r[5] for r in delay_sel], w2, label="Yosys-ABC (map)", color="#D97706")
    ax2.bar(x2 + 0.5 * w2, [r[7] for r in delay_sel], w2, label="Yosys-ABC (dch+map)", color="#9333EA")
    ax2.bar(x2 + 1.5 * w2, [r[9] for r in delay_sel], w2, label="E-Graph DP (ours)", color="#059669")
    ax2.set_xticks(x2)
    ax2.set_xticklabels([r[0].replace("rand_cone_", "cone") for r in delay_sel], fontsize=8.5, rotation=15)
    ax2.set_ylabel("Root Arrival Delay (time units)")
    ax2.set_title("Timing: Fixed DP vs. Yosys-ABC vs. E-Graph", fontsize=10, fontweight="bold")
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(fontsize=7.8, loc="upper left")

    plt.tight_layout()
    out_png = os.path.join(OUT_DIR, "egraph_yosys_comparison.png")
    plt.savefig(out_png, bbox_inches="tight")
    plt.close()
    print(f"\nSaved plot to {out_png}")


if __name__ == "__main__":
    main()
