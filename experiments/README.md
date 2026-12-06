# Alternatives Study & Report Experiments

This folder implements and benchmarks five alternatives to the main tree-covering mapper in `run.py` — plus an industrial **Yosys 0.52 / `yosys-abc`** comparison using an exact 9-cell Liberty library — along with the scripts used to generate the figures and tables for `slides.pdf` and `presentation.pdf`.

## Implemented Alternatives

1. **`greedy.py` — Top-Down Greedy (Largest-Pattern-First)** *(Area mode)*
   - Contrasts classic pre-DAGON greedy matching against bottom-up DP (`cover/area_dp.py`).
   - Always picks the matching cell that absorbs the most internal nodes at the current root and recurses on its boundary inputs.
2. **`pareto_delay.py` — Pareto-Pruned Timing DP** *(Timing mode, Chaudhary & Pedram, DAC 1992)*
   - Same timing DP as `cover/delay_dp.py`, but prunes dominated `(arrival, area, signature)` entries at every node so each node keeps only its Pareto frontier.
3. **`cut_boolean.py` — ABC-Style 3-Feasible Cut Boolean Mapping** *(Area mode, Chatterjee et al., TCAD 2006 / Mishchenko et al., TCAD 2007)*
   - Enumerates $\le 3$-input cuts bottom-up and matches each cut's exact 8-bit Boolean truth table against all input permutations of the 9 library cells (plus zero-cost wire/constant collapse), eliminating local structural bias.
4. **`slack_delay.py` — ABC-Style Linear-Time Required-Time / Slack Area Recovery** *(Timing mode, Mishchenko et al., TCAD 2007)*
   - Runs three linear $O(N)$ passes without arrival-time tables: minimum arrival per node, minimum-area lower-bound guide, and top-down required-time budget propagation. Also includes a naive fastest-per-node baseline (no area recovery).
5. **`egraph_map.py` — E-Graph Equality Saturation Technology Mapping** *(Area & Timing modes, inspired by E-Syn, DAC 2024 & EqMap, ICCAD 2025)*
   - Loads the subject tree into an equivalence graph (e-graph) with Union-Find congruence closure and applies non-destructive Boolean rewrite rules (associativity, commutativity, arrival-aware Huffman balancing, dual-phase `INV(INV(c))` bubble choices, idempotence, absorption, distributivity/factoring, and XOR equivalence).
   - Runs exact fixed-point 9-cell Area DP and Pareto-frontier Timing DP directly over the saturated e-graph and verifies 100% functional equivalence against the input `.txt` tree.
6. **`cells9.lib` + `yosys_bench.py` — Industrial Yosys 0.52 / `yosys-abc` Validation** *(Area & Timing modes)*
   - Defines the exact 9-cell library in Synopsys Liberty (`.lib`) and ABC `genlib` format, converts subject trees to Verilog/BLIF (preserving `.input_arrival`), runs Yosys (`techmap; opt; abc -liberty cells9.lib`) and `yosys-abc` (`map -a`, `map`, and `balance; dch; map`), verifies functional equivalence of every output netlist, and compares head-to-head against `run.py`, `cut_boolean.py`, and `egraph_map.py`.

## How to Run

From the repository root:

```bash
# Run Alts 1–4 on public cases, structurally-biased trees, and 50..1000-node random trees
python3 experiments/run_benchmarks.py

# Run Alt 5 (E-Graph Equality Saturation) + Yosys 0.52 / ABC head-to-head benchmark (requires Yosys/ABC via WSL or PATH)
python3 experiments/yosys_bench.py

# Generate the 4 Report items (late.txt SVGs, late.txt area-delay curve, commutativity comparison)
python3 experiments/report_figures.py
```

Outputs (SVG visualizations and PNG plots) are saved to `experiments/results/`.
Requires Python 3.10+, `matplotlib` / `numpy` for plot generation, and Yosys 0.52 (`yosys` + `yosys-abc`) for `yosys_bench.py`.

## Optional C++ core for the E-Graph mapper

`egraph_core.cpp` implements the two hot stages of `egraph_map.py` in C++: matching the 9 library patterns against every e-class, and the area (Bellman–Ford) and delay (Pareto) extraction fixed points. Saturation and all rewrite rules stay in Python. `egraph_fast.py` loads the library with `ctypes`; `solve_egraph_area` / `solve_egraph_delay` use it automatically and fall back to pure Python if it is missing (force the fallback with `EGRAPH_NO_CPP=1`).

- Windows: a prebuilt 64-bit `egraph_core_lib.dll` is included (needs only the Universal C Runtime that ships with Windows 10/11).
- Rebuild on any platform: `python experiments/build_core.py` (tries `g++`, `clang++`, then MSVC `cl`).

Both paths give identical results to the original pure-Python code (same area, delay, netlist, e-class and e-node counts on all 18 benchmarks, checked under several `PYTHONHASHSEED` values). The pure-Python path also gained an O(1) e-node counter and a bit-parallel equivalence check (same exhaustive / 1,024-random-vector test, all vectors simulated at once).
