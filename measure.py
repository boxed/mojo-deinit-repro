#!/usr/bin/env python3
"""Build each variant in gen/ and report what it costs.

For each: wall time of ``mojo build`` with an empty compile cache, its peak
memory, and from ``mojo build --emit llvm`` the instruction count of the
largest function and of the whole module, and the calls to free in one
``fN`` function. Run through pixi so ``mojo`` is the pinned one:

    pixi run python3 measure.py
"""
import os
import pathlib
import re
import resource
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
GEN, OUT = HERE / "gen", HERE / "out"
DEADLINE_S = 900


def build(src, extra):
    """Run one build in a child of a fresh Python, so its peak is its own."""
    out = subprocess.run([sys.executable, __file__, "--child", str(src), *extra],
                         capture_output=True, text=True, timeout=DEADLINE_S)
    if out.returncode != 0:
        sys.exit(f"{src.name}: build failed\n{out.stdout[-2000:]}{out.stderr[-2000:]}")
    secs, mb = out.stdout.split()[-2:]
    return float(secs), float(mb)


def child(src, extra):
    cache = OUT / "cache"
    shutil.rmtree(cache, ignore_errors=True)
    env = dict(os.environ, MODULAR_CACHE_DIR=str(cache))
    start = time.time()
    proc = subprocess.run(["mojo", "build", *extra, src], env=env)
    secs = time.time() - start
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    # bytes on macOS, KiB on Linux
    mb = peak / (1 << 20) if sys.platform == "darwin" else peak / 1024
    print(f"{secs:.2f} {mb:.0f}")
    sys.exit(proc.returncode)


def ir_stats(ll):
    sizes, frees, cur, n = {}, {}, None, 0
    for line in open(ll):
        if line.startswith("define "):
            cur, n = re.search(r'@("[^"]+"|[\w.$]+)', line).group(1), 0
            frees[cur] = 0
        elif cur and line.startswith("}"):
            sizes[cur], cur = n, None
        elif cur:
            n += 1
            if "AlignedFree" in line and " call " in line:
                frees[cur] += 1
    f0 = next(k for k in sizes if re.search(r"\bf0\(", k))
    return sum(sizes.values()), max(sizes.values()), sizes[f0], frees[f0]


def main():
    OUT.mkdir(exist_ok=True)
    print(subprocess.run(["mojo", "--version"], capture_output=True, text=True).stdout.strip())
    print((GEN / "README").read_text().strip() if (GEN / "README").exists() else "")
    print(f"{'variant':10s} {'build s':>8s} {'peak MB':>8s} {'module instrs':>14s} {'f0 instrs':>10s} {'frees in f0':>12s}")
    for name in ("inline", "noraise", "explicit", "outofline"):
        src = GEN / f"{name}.mojo"
        secs, mb = build(src, ["-o", str(OUT / name)])
        build(src, ["--emit", "llvm", "-o", str(OUT / f"{name}.ll")])
        total, _, f0, frees = ir_stats(OUT / f"{name}.ll")
        print(f"{name:10s} {secs:8.1f} {mb:8.0f} {total:14d} {f0:10d} {frees:12d}")
        (OUT / f"{name}.ll").unlink()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        child(sys.argv[2], sys.argv[3:])
    else:
        main()
