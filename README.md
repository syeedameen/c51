# c51 – a C compiler for the 8051, written in Python

A complete toolchain in three Python files, using only the standard library:

| File | What it does |
| --- | --- |
| `c51.py` | C compiler: C source → 8051 assembly, then calls asm51 to make the HEX file |
| `asm51.py` | Two-pass 8051 assembler: assembly → Intel HEX (and an optional listing) |
| `sim51.py` | 8051 simulator: runs a HEX file and shows serial output, port writes and timing |

```
prog.c  --c51.py-->  prog.asm  --asm51.py-->  prog.hex  --sim51.py / programmer-->  runs
```

## Quick start

```
python3 c51.py examples/hello.c            # -> hello.asm and hello.hex
python3 c51.py examples/hello.c --run      # also run it in the simulator
python3 c51.py examples/blink.c --run --ports --max-cycles 1000000
python3 c51.py prog.c -S                   # stop at the .asm file
python3 c51.py prog.c -l                   # also write the asm51 listing (.lst)
python3 c51.py prog.c --ram 128            # plain 8051 with 128 bytes of RAM (default 256, 8052)
python3 sim51.py prog.hex --dump           # run a HEX file and dump RAM afterwards
```

Load the `.hex` file into your programmer (for example with an AT89S52 board), or into a simulator such as Proteus or EdSim51.

## The C you can use

- **Types:** `char` (unsigned 8-bit, as in SDCC), `signed char`, `int` (signed 16-bit), `unsigned int`, `short` (same as `int`), `void`, pointers, and one-dimensional arrays.
- **Variables:** globals (with initializers), locals, `static` locals, and function parameters.
- **Statements:** `if`/`else`, `while`, `do`-`while`, `for`, `switch`/`case`/`default`, `break`, `continue`, `return`, and blocks; declarations can go anywhere.
- **Operators:** all of them, including `?:`, the comma operator, compound assignment, `++`/`--`, pointer arithmetic, casts and `sizeof`.
- **Constants:** `123`, `0x7F`, `0b1010`, `017`, `'A'`, `'\n'`, `'\x41'`, and `"strings"`, including joining adjacent strings.
- **Preprocessor:** `#include` of the built-in register headers, `#define` with or without parameters, `#undef`, `#ifdef`/`#ifndef`/`#else`/`#endif`. The macro `__C51__` is always defined.

### 8051 extensions (Keil and SDCC syntax both work)

```c
#include <reg51.h>               /* also 8051.h, reg52.h, 8052.h, at89x51.h, at89x52.h */

sfr  P1 = 0x90;                  /* Keil */          __sfr  __at(0x90) P1;   /* SDCC */
sbit LED = P1^0;                                     __sbit __at(0x90) LED;

code unsigned char table[] = {0x3F, 0x06, 0x5B};    /* in program memory: read with table[i] */

void timer0(void) interrupt 1 { ... }               /* or __interrupt(1) */
```

The interrupt vector is placed automatically at 8n + 3. The interrupt routine saves and restores ACC, B, DPTR, PSW and R0–R7.

### Not supported

`long`, `float`, `struct`/`union`/`enum`, `typedef`, `goto`, function pointers, multi-dimensional arrays, variadic functions (no `printf`), `#if` with expressions, multiple source files, and a standard library. The compiler gives a clear error message for each of these.

## How the generated code works

- **Memory:** everything is in internal RAM. Globals start at 09H, and the hardware stack follows them. The stack holds return addresses, arguments, local variables and temporary values. The frame pointer is kept at 08H (`__bp`). Pointers are 16-bit, but address internal RAM. Strings used in expressions are copied into RAM at startup, so keep them short.
- **Startup:** clears RAM, copies initial values of globals, sets SP, calls `main`, then stops at `SJMP $`.
- **Calls:** arguments are pushed right to left, 2 bytes each. The return value is in R7:R6 (high:low).
- **Arithmetic:** inline for `+ - & | ^`, comparisons and conditions. Small runtime routines handle `* / % << >>`, and are included only when they are used.
- **RAM is tight:** 256 bytes on an 8052, 128 on an 8051. The `.asm` header shows how many bytes are free for the stack. Deep recursion or large local arrays can overflow the stack.

## Tests

```
python3 tests/run_tests.py            # 8 programs: c51 + sim51 output must equal gcc's output
python3 tests/fuzz_expr.py 800 1      # random 16-bit expressions vs an independent C model
python3 tests/check_model.py 7        # that model vs clang --target=msp430 (16-bit int)
python3 tests/test_errors_features.py # 23 error messages, ports, sbit, SDCC syntax, vectors
```

Results when this was delivered:
- All 8 test programs produce the same output as gcc. They cover arithmetic, pointers and strings, control flow, recursion, sorting and a prime sieve, code-memory tables, macros, and a timer interrupt running 250+ times during heavy calculation.
- 6,000 random expressions matched the model, and the model matched clang on 3,000 out of 3,000.

The `run_tests.py` and `check_model.py` scripts need `gcc` and `clang` installed. `fuzz_expr.py` and `test_errors_features.py` need only Python.

## Simulator notes

`sim51.py` runs all 255 opcodes and counts machine cycles (12 clocks each). It also simulates timers 0 and 1 (modes 0–2) and the timer and serial interrupts. A byte written to `SBUF` is printed straight away and sets `TI`. It does not simulate external interrupts, counter mode or serial input.
