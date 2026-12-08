# A struct's generated destructor is copied into every raising call's cleanup path

A struct that declares no `__deinit__` is destroyed field by field, the
destruction expanded in place wherever a value dies. Every call that can
raise has its own error exit, and each exit destroys the live locals
separately. So a function that holds a struct with many heap-owning fields
across calls that can raise gets one full copy of the struct's destructor
per raising call. Code size is fields × raising calls per function, and
compile time and memory grow at least that fast. In a real project
(a 270-field app struct held across a test suite's asserts) that was 78% of
the module's LLVM instructions. The suite took 188 s and 8.3 GB to build;
with the workaround below it took 42 s and 3.9 GB.

## Run it

```sh
pixi run python3 gen.py              # 200 fields, 20 functions, 30 calls each
pixi run python3 measure.py
pixi run python3 gen.py 400 20 30    # FIELDS FUNCS CALLS
```

`gen.py` writes four programs into `gen/` that differ in one thing each:

| variant | the calls can raise | `Big`'s destructor |
|---|---|---|
| `inline.mojo` | yes | none declared (generated) |
| `noraise.mojo` | no | none declared (generated) |
| `explicit.mojo` | yes | `def __deinit__(deinit self): pass` |
| `outofline.mojo` | yes | `@no_inline def __deinit__(deinit self): pass` |

Each has a `struct Big` of FIELDS fields (alternately `String` and
`List[Int]`) and FUNCS functions shaped like a unit test:

```mojo
@no_inline
def check(ok: Bool) raises:
    if not ok:
        raise Error("check failed")

def f0() raises:
    var b = Big()
    check(b.s0.byte_length() < 100)
    check(len(b.l1) < 100)
    ...                                   # CALLS calls in all
```

`measure.py` builds each variant with an empty `MODULAR_CACHE_DIR`. It
reports the build's wall time and peak memory, and from
`--emit llvm`, the module's instruction count, `f0`'s, and the calls to
`KGEN_CompilerRT_AlignedFree` in `f0`.

## Results

Mojo 1.3.0.dev2026120405 on an Apple M4 Pro (14 cores, 24 GB), macOS 15.8.1:

| fields | functions | calls | variant | build | peak memory | module instrs | `f0` instrs | frees in `f0` |
|---|---|---|---|---|---|---|---|---|
| 200 | 20 | 30 | inline | 19.7 s | 2,685 MB | 2,608,896 | 130,185 | 6,000 |
| 200 | 20 | 30 | noraise | 1.9 s | 460 MB | 105,880 | 5,166 | 200 |
| 200 | 20 | 30 | explicit | 1.0 s | 375 MB | 25,197 | 760 | 0 |
| 200 | 20 | 30 | outofline | 1.0 s | 382 MB | 25,197 | 760 | 0 |
| 200 | 40 | 30 | inline | 40.2 s | 4,590 MB | 5,212,816 | 130,185 | 6,000 |
| 200 | 20 | 60 | inline | 52.0 s | 5,046 MB | 5,202,696 | 259,875 | 12,000 |
| 200 | 20 | 60 | outofline | 1.2 s | 385 MB | 40,497 | 1,525 | 0 |
| 400 | 20 | 30 | inline | 48.4 s | 5,278 MB | 5,200,996 | 259,685 | 12,000 |
| 400 | 20 | 30 | outofline | 1.2 s | 380 MB | 32,097 | 760 | 0 |

Mojo 1.2.0, same machine, 200 / 20 / 30: inline 21.2 s, noraise 2.2 s,
outofline 1.3 s, with the same IR counts. So this isn't new in the nightly.

## What it shows

- **One full copy of the destructor per raising call.** The frees in `f0`
  are exactly fields × calls: 200 × 30 = 6,000, and 12,000 when either
  doubles. Without raising calls it's one copy (200 frees).
- **Only the generated destructor is expanded.** An empty declared
  `__deinit__`, even without `@no_inline`, is a call: no frees in `f0`, and
  the same IR as with `@no_inline`. The destruction of the fields then
  happens once, inside it.
- **Build time grows faster than code size.** Doubling the calls or the
  fields doubles each function and multiplies build time by about 2.5
  (19.7 s to 48–52 s). Doubling the number of functions, at the same
  function size, doubles it (40.2 s).
- **The time is outside the MLIR passes, on one thread.** For `inline` at
  the defaults, `--mlir-timing --mlir-timing-display=list` gives a total
  of 19.8 s wall, 30.4 s user. The KGEN pipeline is 2.5 s wall; the rest,
  16.3 s wall against 17.0 s user (82%), is the untimed "Rest" line.
  Presumably that is LLVM optimizing and generating code for the huge
  functions.

## Expected

Cleanup paths that destroy the same set of live values share one block, or
the generated destructor is a function that is called, like a declared one,
once it is large. The cost would then be roughly that
of `noraise`, not fields × raising calls.

## Workaround

Declare a destructor on every large struct. It still destroys the fields;
they are just destroyed inside that one function. An empty one is enough
today; `@no_inline` keeps the inliner from ever expanding it again:

```mojo
    @no_inline
    def __deinit__(deinit self):
        pass
```
