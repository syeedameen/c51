"""Compile errors must be caught with a clear message; 8051 features must work."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import c51, asm51, sim51

ERRORS = [
    ("int main(void) { x = 1; return 0; }", "'x' is not declared", 1),
    ("int main(void) { int a = 1 return a; }", "expected ';'", 1),
    ("int f(int a) { return a; }\nint main(void) { return f(1, 2); }", "takes 1 argument(s), 2 given", 2),
    ("code char t[] = {1,2};\nint main(void) { t[0] = 5; return 0; }", "read-only", 2),
    ("int main(void) { int *p; p = 5; return 0; }", "without a cast", 1),
    ("void f(void) { return 3; }\nint main(void) { return 0; }", "cannot return a value", 1),
    ("int main(void) { break; return 0; }", "'break' outside", 1),
    ("long x;\nint main(void) { return 0; }", "'long' is not supported", 1),
    ("struct s { int a; };", "'struct' is not supported", 1),
    ("int a;\nint a;\nint main(void) { return 0; }", "already defined", 2),
    ("char big[300];\nint main(void) { return 0; }", "out of internal RAM", 1),
    ("void isr(int x) interrupt 1 { }\nint main(void) { return 0; }", "void name(void)", 1),
    ("int f(void) { return 1; }", "no main()", None),
    ("#include <stdio.h>\nint main(void) { return 0; }", "cannot find header", 1),
    ("int main(void) { goto x; }", "'goto' is not supported", 1),
    ("int main(void) {\n  int a;\n  a = 3 +;\n  return 0;\n}", "expected an expression", 3),
    ("int f(void);\nint main(void) { return f(); }", "never defined", 1),
    ("int main(void) { int a[3]; a = 0; return 0; }", "as a whole", 1),
    ("int main(void) { char c = 'ab'; return 0; }", "one character", 1),
    ("int main(void) { return 1 / 0; }", "division by zero", 1),
    ("int main(void) { int x; switch (x) { case 1: case 1: break; } return 0; }", "duplicate case", 1),
    ("int main(void) { int a[2][3]; return 0; }", "multi-dimensional", 1),
    ("void f(void) {}\nint main(void) { int x = f(); return 0; }", "void value", 2),
]

def build(src):
    asm, warnings = c51.compile_c(src)
    a = asm51.Assembler()
    assert a.assemble(asm.split("\n")), a.errors
    code = bytearray(65536)
    for k, v in a.memory.items():
        code[k] = v
    cpu = sim51.CPU(code)
    assert cpu.run(max_cycles=5_000_000) == "halt"
    return cpu, asm

def main():
    bad = 0
    for src, frag, line in ERRORS:
        try:
            c51.compile_c(src)
            print(f"FAIL (no error): {src!r}")
            bad += 1
        except c51.CompileError as e:
            if frag not in e.msg or (line is not None and e.line != line):
                print(f"FAIL: {src!r}\n  got line {e.line}: {e.msg}\n  want line {line}: ...{frag}...")
                bad += 1

    # SDCC syntax, port output, sbit via P1^n, code arrays, signed char, static
    cpu, asm = build(r'''
__sfr __at(0x90) PORT1;
__sbit __at(0x97) TOP;
sfr P2 = 0xA0;
sbit LED = P2^3;
__code unsigned char pattern[] = {0x01, 0x02, 0x04, 0x08};
void main(void) {
    unsigned char i;
    for (i = 0; i < 4; i++) PORT1 = pattern[i];
    TOP = 1;
    LED = 0;
    PORT1 |= 0x10;
    P2 ^= 0x01;
}
''')
    writes = [(hex(p), v) for _, p, v in cpu.port_log]
    want = [("0x90", 1), ("0x90", 2), ("0x90", 4), ("0x90", 8), ("0x90", 0x88),
            ("0xa0", 0xF7), ("0x90", 0x98), ("0xa0", 0xF6)]
    if writes != want:
        print(f"FAIL port writes {writes}\n            want {want}")
        bad += 1

    # interrupt vectors land at 8n+3
    cpu, asm = build("#include <reg51.h>\nvoid t1(void) __interrupt(3) { P1 = 0; }\n"
                     "void ex0(void) interrupt 0 { P1 = 1; }\nvoid main(void) { }")
    if "ORG\t001BH\n\tLJMP\t_t1" not in asm or "ORG\t0003H\n\tLJMP\t_ex0" not in asm:
        print("FAIL interrupt vectors")
        bad += 1
    if cpu.code[0x1B] != 0x02 or cpu.code[0x03] != 0x02:
        print("FAIL interrupt vector bytes")
        bad += 1

    print(f"{len(ERRORS)} error cases, port/sbit/SDCC/vector checks: "
          + ("all passed" if not bad else f"{bad} failed"))
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
