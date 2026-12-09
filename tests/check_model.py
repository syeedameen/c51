"""Check fuzz_expr's 16-bit C model against clang --target=msp430 (16-bit int)."""
import random, re, subprocess, sys, tempfile, os
import fuzz_expr as F

def literalise(s):
    for name, (v, t) in F.VARS.items():
        s = re.sub(rf"\b{name}\b", f"(({t}){v})", s)
    return s

random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else 7)
bad = total = 0
for _ in range(10):
    src, want, exprs = F.batch(60)
    items = ",\n".join(f"(unsigned)({literalise(s)})" for s, v, t in exprs)
    with tempfile.TemporaryDirectory() as d:
        c = os.path.join(d, "m.c")
        open(c, "w").write(f"unsigned x[] = {{\n{items}\n}};\n")
        r = subprocess.run(["clang", "--target=msp430", "-funsigned-char", "-w", "-S", "-emit-llvm", "-o", "-", c],
                           capture_output=True, text=True)
    line = next((l for l in r.stdout.splitlines() if l.startswith("@x")), None)
    if not line:
        print(r.stderr[:2000]); sys.exit(1)
    vals = [int(v) & 0xFFFF for v in re.findall(r"i16 (-?\d+)", line.split("]", 1)[1])]
    assert len(vals) == len(exprs), (len(vals), line[:300])
    for (s, v, t), cv in zip(exprs, vals):
        total += 1
        if (v & 0xFFFF) != cv:
            bad += 1
            print(f"model {v & 0xFFFF} clang {cv}: {s}  {F.VARS}")
print(f"{total} expressions: model agrees with clang msp430 on {total - bad}")
