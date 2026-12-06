#!/usr/bin/env python3
"""Compile experiments/egraph_core.cpp into the shared library egraph_fast.py loads.

Tries g++, then clang++, then MSVC's cl (run from a "x64 Native Tools" prompt).
On Windows the easiest compiler is MinGW-w64 g++ (e.g. from MSYS2 or WinLibs);
it must be the 64-bit version to match 64-bit Python.
"""
import os
import shutil
import subprocess
import sys

EXP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EXP_DIR)
from egraph_fast import LIB_NAME, LIB_PATH  # noqa: E402

SRC = os.path.join(EXP_DIR, "egraph_core.cpp")


def commands():
    win = sys.platform == "win32"
    for cxx in ("g++", "clang++"):
        if shutil.which(cxx):
            cmd = [cxx, "-O2", "-std=c++17", "-shared", "-o", LIB_PATH, SRC]
            cmd += ["-static"] if win else ["-fPIC"]
            yield cmd
    if win and shutil.which("cl"):
        yield ["cl", "/nologo", "/O2", "/EHsc", "/LD", SRC, f"/Fe:{LIB_PATH}",
               f"/Fo:{os.path.join(EXP_DIR, '')}"]


def main():
    tried = False
    for cmd in commands():
        tried = True
        print(" ".join(cmd))
        if subprocess.run(cmd, cwd=EXP_DIR).returncode == 0 and os.path.exists(LIB_PATH):
            print(f"Built {LIB_PATH}")
            return 0
    if not tried:
        print("No C++ compiler found (g++, clang++ or cl). Install MinGW-w64 or use a "
              "Visual Studio x64 Native Tools prompt; the Python fallback keeps working.")
    else:
        print("Build failed; the Python fallback keeps working.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
