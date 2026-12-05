# AI Use Log

## 2026-11-26

- **Date:** 2026-11-26
- **Tool:** Antigravity (Gemini)
- **What was asked:**
  - Explain the Option 5 tree-covering technology mapping problem, locate and summarize foundational papers (Keutzer 1987 *DAGON*, Rudell 1989, Chaudhary & Pedram 1992), discuss optimal solution strategies found in the industry.
  - Draft `README.md`, `.gitignore`, and this `AI_Use.md`.
- **What was kept:**
  - `cover/__init__.py` — package marker
  - `cover/parser.py` — subject tree parser and iterative `postorder()` traversal
  - `cover/library.py` — 9-cell pattern library definitions
  - `README.md`
  
## 2026-12-04

- **Date:** 2026-12-04
- **Tool:** Antigravity (Gemini)
- **What was asked:**
  - Help design, implement, refactor, and verify pure-stdlib SVG tree cover visualization (`cover/draw.py`), and CLI wiring for `delay` and `draw` in `run.py`.
- **What was kept:**
  - `cover/draw.py` — pure-stdlib SVG cover visualizer with top-down ownership propagation
  - `run.py` — full CLI wiring for `map`, `delay`, and `draw`

## 2026-12-05

- **Date:** 2026-12-05
- **Tool:** Antigravity (Gemini)
- **What was asked:**
  - Research published alternatives (Chaudhary & Pedram 1992, Chatterjee et al. 2005/2006, Mishchenko et al. / ABC 2007, E-Syn DAC 2024, EqMap ICCAD 2025) and implement, benchmark, and verify alternatives in `experiments/` (top-down greedy, Pareto-pruned timing DP, ABC-style 3-cut Boolean mapping, linear-time slack area recovery, E-Graph equality saturation, and Yosys 0.52 / `yosys-abc` 9-cell Liberty validation).
  - Generate the Report figures, benchmark plots, `slides.pdf`, `presentation.pdf`, and update `README.md` and `experiments/README.md`.
- **What was kept:**
  - `experiments/greedy.py`, `experiments/pareto_delay.py`, `experiments/cut_boolean.py`, `experiments/slack_delay.py`, `experiments/egraph_map.py`, `experiments/cells9.lib`, `experiments/yosys_bench.py`, `experiments/run_benchmarks.py`, `experiments/report_figures.py`, `experiments/README.md`, and generated figures in `experiments/results/`
  - `slides.pdf`, `presentation.pdf`, and updated `README.md`
