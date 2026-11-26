import sys

from cover.area_dp import solve_area
from cover.parser import parse_tree


def main():
    cmd = sys.argv[1]
    path = sys.argv[2]

    if cmd == "map":
        tree = parse_tree(path)
        area, lines = solve_area(tree)
        print(f"AREA {area}")
        for line in lines:
            print(line)


if __name__ == "__main__":
    main()
