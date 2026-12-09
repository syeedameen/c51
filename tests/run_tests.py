"""
End-to-end tests for c51: each program in tests/progs is compiled twice -
by c51 (run in the sim51 simulator) and by gcc on the host - and the
printed output must be identical. Programs keep values inside 16 bits so
both give the same answer. tables.c has hand-checked expected output,
because sizeof differs (int is 2 bytes on the 8051, 4 on the PC).
"""
import os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import c51, asm51, sim51

C51_PRELUDE = r'''#include <reg51.h>
#define CODE code
void outc(char c) { SBUF = c; while (!TI) ; TI = 0; }
void outs(char *s) { while (*s) outc(*s++); }
void outu(unsigned u) { char b[6]; char i = 0; do { b[i++] = '0' + u % 10; u /= 10; } while (u); while (i) outc(b[--i]); outc(' '); }
void out(int n) { if (n < 0) { outc('-'); outu(-n); } else outu(n); }
'''
GCC_PRELUDE = r'''#include <stdio.h>
#define CODE const
void outc(char c) { putchar(c); }
void outs(char *s) { fputs(s, stdout); }
void outu(unsigned u) { printf("%u ", u); }
void out(int n) { printf("%d ", n); }
'''
EXPECTED = {
    "tables.c": "820 127 0 1 4 9 16 25 36 49 64 81 100 121 144 1000 -5 CODE TEXT 30 10 6 \n",
}

def run_c51(src):
    asm, warnings = c51.compile_c(C51_PRELUDE + src)
    a = asm51.Assembler()
    if not a.assemble(asm.split("\n")):
        raise RuntimeError("assembly failed:\n" + "\n".join(a.errors))
    code = bytearray(65536)
    for addr, b in a.memory.items():
        code[addr] = b
    cpu = sim51.CPU(code)
    result = cpu.run(max_cycles=20_000_000)
    if result != "halt":
        raise RuntimeError("program did not finish")
    run_c51.irqs = cpu.irq_count
    return bytes(cpu.serial).decode("latin-1"), len(a.memory), cpu.cycles

def run_gcc(src):
    with tempfile.TemporaryDirectory() as d:
        c, exe = os.path.join(d, "t.c"), os.path.join(d, "t")
        open(c, "w").write(GCC_PRELUDE + src)
        subprocess.run(["gcc", "-funsigned-char", "-w", "-o", exe, c], check=True)
        return subprocess.run([exe], capture_output=True, text=True).stdout

def main():
    failed = 0
    for name in sorted(os.listdir(os.path.join(HERE, "progs"))):
        src = open(os.path.join(HERE, "progs", name)).read()
        try:
            got, size, cycles = run_c51(src)
        except Exception as e:
            print(f"FAIL {name}: {e}")
            failed += 1
            continue
        want = EXPECTED.get(name) or run_gcc(src)
        ref = "hand-checked" if name in EXPECTED else "gcc"
        if got == want:
            extra = f", {run_c51.irqs} interrupts" if run_c51.irqs else ""
            print(f"ok   {name:<12} {size:5d} bytes {cycles:9d} cycles  matches {ref}{extra}")
        else:
            failed += 1
            print(f"FAIL {name}\n  c51: {got!r}\n  {ref}: {want!r}")
    print("all programs match" if not failed else f"{failed} failed")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
