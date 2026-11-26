# CSCE 3304 — Project 2 (Option 5: Tree-Covering Technology Mapper)

Tree-covering technology mapper for subject trees of `AND2` and `INV` gates mapped onto a 9-cell standard library (`INV`, `NAND2`, `AND2`, `NOR2`, `NAND3`, `AOI21`, `OAI21`, `XNOR2`, `XOR2`).

## Repository Structure

```text
run.py             # CLI entry point
cover/
  parser.py        # Subject tree parser and iterative postorder traversal
  library.py       # 9-cell pattern library (area, delay)
  matcher.py       # Commutative pattern matcher with variable binding
  area_dp.py       # Bottom-up dynamic programming solver for minimum area
```

## Usage (Python 3.10+, Standard Library Only)

Run minimum-area technology mapping on a subject tree file:

```bash
python3 run.py map path/to/input.txt
```

Output format:

```text
AREA <total_area>
<PATTERN> <node>
...
```

## Status

- **Intermediate checkpoint (Area mode):** Implemented (`map` command passing all public core cases).
- **Upcoming (Final submission):** Timing mode (`delay`), SVG visualization (`draw`), alternatives study (`experiments/`), and slide decks.
