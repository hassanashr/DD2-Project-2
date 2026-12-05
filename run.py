import sys

from cover.area_dp import solve_area
from cover.delay_dp import solve_delay
from cover.draw import render_svg
from cover.parser import parse_tree


def main():
    cmd = sys.argv[1]
    path = sys.argv[2]
    tree = parse_tree(path)

    if cmd == "map":
        area, lines = solve_area(tree)
        print(f"AREA {area}")
        for line in lines:
            print(line)
    elif cmd == "delay":
        delay, area, lines = solve_delay(tree)
        print(f"DELAY {delay}")
        print(f"AREA {area}")
        for line in lines:
            print(line)
    elif cmd == "draw":
        mapping_path = sys.argv[3]
        print(render_svg(tree, mapping_path))


if __name__ == "__main__":
    main()
