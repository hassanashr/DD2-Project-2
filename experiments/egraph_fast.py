"""ctypes binding for egraph_core.cpp (pattern matching + area/delay extraction in C++).

egraph_map.solve_egraph_area / solve_egraph_delay call this automatically when the
compiled library is present; otherwise they fall back to the pure-Python code.
Build the library with:  python experiments/build_core.py
Force pure Python with:  EGRAPH_NO_CPP=1
"""
import ctypes
import os
import sys

EXP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(EXP_DIR)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cover.library import LIBRARY  # noqa: E402

if sys.platform == "win32":
    LIB_NAME = "egraph_core_lib.dll"
elif sys.platform == "darwin":
    LIB_NAME = "egraph_core_lib.dylib"
else:
    LIB_NAME = "egraph_core_lib.so"
LIB_PATH = os.path.join(EXP_DIR, LIB_NAME)

_lib = None
_load_error = None

OP_CODES = {"VAR": 0, "CONST": 1, "INV": 2, "AND2": 3}
VAR_INDEX = {"a": 0, "b": 1, "c": 2}


def _load():
    global _lib, _load_error
    if _lib is not None or _load_error is not None:
        return _lib
    if not os.path.exists(LIB_PATH):
        _load_error = f"{LIB_NAME} not built"
        return None
    try:
        lib = ctypes.CDLL(LIB_PATH)
    except OSError as e:  # wrong architecture, missing runtime, ...
        _load_error = str(e)
        return None
    I = ctypes.c_int
    PI = ctypes.POINTER(ctypes.c_int)
    PL = ctypes.POINTER(ctypes.c_longlong)
    lib.egm_version.restype = I
    lib.egm_create.restype = ctypes.c_void_p
    lib.egm_create.argtypes = [I, PI, PI, PI, PI, PI, PL, PI, PI, PI, I, PI, PI, PI, PI, PI]
    lib.egm_num_matches.argtypes = [ctypes.c_void_p]
    lib.egm_num_matches.restype = I
    lib.egm_extract_area.argtypes = [ctypes.c_void_p, I]
    lib.egm_extract_area.restype = ctypes.c_longlong
    lib.egm_extract_delay.argtypes = [ctypes.c_void_p, I, PL, PL]
    lib.egm_extract_delay.restype = None
    lib.egm_netlist_size.argtypes = [ctypes.c_void_p]
    lib.egm_netlist_size.restype = I
    lib.egm_get_netlist.argtypes = [ctypes.c_void_p, PI, PI, PI]
    lib.egm_get_netlist.restype = None
    lib.egm_destroy.argtypes = [ctypes.c_void_p]
    lib.egm_destroy.restype = None
    if lib.egm_version() != 1:
        _load_error = "egraph_core library version mismatch; rebuild it"
        return None
    _lib = lib
    return _lib


def available():
    return _load() is not None


def load_error():
    _load()
    return _load_error


def _int_array(values):
    return (ctypes.c_int * max(1, len(values)))(*values)


def _encode_pattern(pat, out):
    kind = pat[0]
    if kind == "VAR":
        out.append(VAR_INDEX[pat[1]])
    elif kind == "INV":
        out.append(-1)
        _encode_pattern(pat[1], out)
    else:  # AND2
        out.append(-2)
        _encode_pattern(pat[1], out)
        _encode_pattern(pat[2], out)


_LIB_ARRAYS = None


def _library_arrays():
    global _LIB_ARRAYS
    if _LIB_ARRAYS is None:
        areas, delays, arity, offs, toks = [], [], [], [], []
        for _, pat, area, delay in LIBRARY:
            offs.append(len(toks))
            _encode_pattern(pat, toks)
            areas.append(area)
            delays.append(delay)
            vars_seen = {t for t in toks[offs[-1]:] if t >= 0}
            arity.append(len(vars_seen))
        _LIB_ARRAYS = (len(LIBRARY), _int_array(areas), _int_array(delays),
                       _int_array(arity), _int_array(offs), _int_array(toks))
    return _LIB_ARRAYS


def _create(eg, pi_classes, const_classes, arrivals):
    """Export the e-graph in Python's own iteration order (classes and e-nodes),
    so the C++ matcher and extractors break ties exactly like the Python code."""
    lib = _load()
    order = list(eg.classes.keys())
    index = {cid: i for i, cid in enumerate(order)}
    find = eg.find
    off, op, ea, eb = [0], [], [], []
    for cid in order:
        for enode in eg.classes[cid]:
            kind = enode[0]
            op.append(OP_CODES[kind])
            if kind == "INV":
                ea.append(index[find(enode[1])])
                eb.append(-1)
            elif kind == "AND2":
                ea.append(index[find(enode[1])])
                eb.append(index[find(enode[2])])
            else:
                ea.append(-1)
                eb.append(-1)
        off.append(len(op))
    n = len(order)
    names = []
    name_idx = {}
    is_pi = [0] * n
    pi_name = [-1] * n
    pi_arr = [0] * n
    for cid, name in pi_classes.items():
        i = index[cid]
        if name not in name_idx:
            name_idx[name] = len(names)
            names.append(name)
        is_pi[i] = 1
        pi_name[i] = name_idx[name]
        pi_arr[i] = (arrivals or {}).get(name, 0)
    is_const = [0] * n
    const_val = [0] * n
    for cid, val in const_classes.items():
        is_const[index[cid]] = 1
        const_val[index[cid]] = int(val)
    n_cells, areas, delays, arity, poffs, ptoks = _library_arrays()
    h = lib.egm_create(
        n, _int_array(off), _int_array(op), _int_array(ea), _int_array(eb),
        _int_array(is_pi), (ctypes.c_longlong * max(1, n))(*pi_arr), _int_array(pi_name),
        _int_array(is_const), _int_array(const_val),
        n_cells, areas, delays, arity, poffs, ptoks,
    )
    return lib, h, index, names


def _read_netlist(lib, h, names):
    size = lib.egm_netlist_size(h)
    if size < 0:
        raise RuntimeError("egraph_core: extraction produced no valid netlist")
    kind = (ctypes.c_int * max(1, size))()
    val = (ctypes.c_int * max(1, size))()
    nch = (ctypes.c_int * max(1, size))()
    lib.egm_get_netlist(h, kind, val, nch)
    pos = 0

    def build():
        nonlocal pos
        k, v, c = kind[pos], val[pos], nch[pos]
        pos += 1
        if k == 0:
            return ("PI", names[v])
        if k == 1:
            return ("CONST", v)
        children = tuple(build() for _ in range(c))
        return ("GATE", LIBRARY[v][0], children)

    return build()


def extract_area(eg, root_cid, pi_classes, const_classes):
    lib, h, index, names = _create(eg, pi_classes, const_classes, None)
    try:
        area = lib.egm_extract_area(h, index[eg.find(root_cid)])
        net = _read_netlist(lib, h, names)
    finally:
        lib.egm_destroy(h)
    return area, net


def extract_delay(eg, root_cid, pi_classes, const_classes, arrivals):
    lib, h, index, names = _create(eg, pi_classes, const_classes, arrivals)
    try:
        t = ctypes.c_longlong()
        a = ctypes.c_longlong()
        lib.egm_extract_delay(h, index[eg.find(root_cid)], ctypes.byref(t), ctypes.byref(a))
        net = _read_netlist(lib, h, names)
    finally:
        lib.egm_destroy(h)
    return t.value, a.value, net
