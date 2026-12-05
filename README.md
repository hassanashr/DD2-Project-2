# CSCE 3304 — Project 2 (Option 5: Tree-Covering Technology Mapper)

Tree-covering technology mapper for subject trees of `AND2` and `INV` gates mapped onto a 9-cell standard library (`INV`, `NAND2`, `AND2`, `NOR2`, `NAND3`, `AOI21`, `OAI21`, `XNOR2`, `XOR2`).

## Repository Structure

```text
run.py             # CLI entry point (map, delay, draw)
cover/
  parser.py        # Subject tree parser and iterative postorder traversal
  library.py       # 9-cell pattern library (area, delay)
  matcher.py       # Commutative pattern matcher with variable binding
  area_dp.py       # Bottom-up dynamic programming solver for minimum area
  delay_dp.py      # Timing-mode DP with global area recovery
  draw.py          # Pure-stdlib SVG tree cover visualizer
experiments/       # Alternatives study implementations, benchmarks, plots, and README
slides.pdf         # Full slide deck
presentation.pdf   # 10-minute presentation deck
```

## Usage (Python 3.10+, Standard Library Only)

Minimum-area mapping:

```bash
python3 run.py map path/to/input.txt
```

Minimum-delay mapping with global area recovery:

```bash
python3 run.py delay path/to/input.txt
```

SVG visualization (accepts output from either `map` or `delay`):

```bash
python3 run.py draw path/to/input.txt path/to/mapping.out > cover.svg
```

## Alternatives Study

See `experiments/README.md` for details on the implemented alternatives (top-down greedy, Pareto-pruned timing DP, ABC-style 3-cut Boolean mapping, linear-time slack area recovery, E-Graph equality saturation mapping, and Yosys 0.52 / ABC 9-cell Liberty validation) and how to reproduce the benchmark tables and figures.
