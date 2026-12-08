#!/usr/bin/env python3
"""Generate the repro programs into gen/.

One struct, ``Big``, with FIELDS heap-owning fields (String / List[Int]),
and FUNCS functions that each make a ``Big`` and then make CALLS calls
while it is alive. Three variants differ in one thing each:

  inline.mojo       the calls can raise; Big has the default destructor
  noraise.mojo      the same calls, but they can't raise
  explicit.mojo     the calls can raise; Big declares an empty __deinit__
  outofline.mojo    the calls can raise; Big has a @no_inline __deinit__

Usage: gen.py [FIELDS FUNCS CALLS]   (default 200 20 30)
"""
import pathlib
import sys

_args = " ".join(sys.argv[1:]).split()
if len(_args) not in (0, 3):
    sys.exit(__doc__)
FIELDS, FUNCS, CALLS = (int(a) for a in _args) if _args else (200, 20, 30)


def program(raising, deinit):
    r = " raises" if raising else ""
    out = []
    out.append("struct Big(Movable):")
    for i in range(FIELDS):
        out.append(f"    var s{i}: String" if i % 2 == 0 else f"    var l{i}: List[Int]")
    out.append("")
    out.append("    def __init__(out self):")
    for i in range(FIELDS):
        out.append(f"        self.s{i} = String(\"x\")" if i % 2 == 0 else f"        self.l{i} = List[Int]()")
    if deinit:
        out += [""] + (["    @no_inline"] if deinit == "no_inline" else [])
        out += ["    def __deinit__(deinit self):", "        pass"]
    out += ["", "",
            "@no_inline",
            f"def check(ok: Bool){r}:",
            "    if not ok:"]
    out.append("        raise Error(\"check failed\")" if raising else "        print(\"check failed\")")
    for f in range(FUNCS):
        out += ["", "", f"def f{f}(){r}:", "    var b = Big()"]
        for c in range(CALLS):
            field = (f * CALLS + c) % FIELDS
            name = f"s{field}" if field % 2 == 0 else f"l{field}"
            size = f"b.{name}.byte_length()" if field % 2 == 0 else f"len(b.{name})"
            out.append(f"    check({size} < 100)")
    out += ["", "", f"def main(){r}:"]
    out += [f"    f{f}()" for f in range(FUNCS)]
    out.append("    print(\"ok\")")
    return "\n".join(out) + "\n"


gen = pathlib.Path(__file__).parent / "gen"
gen.mkdir(exist_ok=True)
for name, raising, deinit in [("inline", True, None), ("noraise", False, None),
                              ("explicit", True, "plain"), ("outofline", True, "no_inline")]:
    (gen / f"{name}.mojo").write_text(program(raising, deinit))
summary = f"{FIELDS} fields, {FUNCS} functions, {CALLS} calls each"
(gen / "README").write_text(summary + "\n")
print("gen/:", summary)
