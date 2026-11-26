def INV(x):
    return ("INV", x)


def AND2(x, y):
    return ("AND2", x, y)


a = ("VAR", "a")
b = ("VAR", "b")
c = ("VAR", "c")

# (name, pattern, area, delay)
LIBRARY = [
    ("INV",   INV(a), 2, 1),
    ("NAND2", INV(AND2(a, b)), 3, 1),
    ("AND2",  AND2(a, b), 4, 2),
    ("NOR2",  AND2(INV(a), INV(b)), 3, 2),
    ("NAND3", INV(AND2(AND2(a, b), c)), 4, 2),
    ("AOI21", AND2(INV(a), INV(AND2(b, c))), 4, 2),
    ("OAI21", INV(AND2(INV(AND2(INV(a), INV(b))), c)), 4, 2),
    ("XNOR2", AND2(INV(AND2(a, INV(b))), INV(AND2(INV(a), b))), 8, 3),
    ("XOR2",  INV(AND2(INV(AND2(a, INV(b))), INV(AND2(INV(a), b)))), 8, 3),
]
