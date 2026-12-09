"""
Random expression testing of c51's 16-bit arithmetic.

Builds random C expressions over int, unsigned, char and signed char
variables, works out the expected value with an independent Python model
of C with 16-bit int, compiles them with c51, runs them in sim51 and
compares. Usage: python3 fuzz_expr.py [count] [seed]
"""
import random, sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from run_tests import run_c51

TYPES = {"int": (16, True), "unsigned": (16, False), "char": (8, False), "signed char": (8, True)}

def wrap(v, t):
    bits, signed = TYPES[t]
    v &= (1 << bits) - 1
    if signed and v >> (bits - 1):
        v -= 1 << bits
    return v

def promote(t):
    return "int" if t in ("char", "signed char") else t

def common(a, b):
    a, b = promote(a), promote(b)
    return "unsigned" if "unsigned" in (a, b) else "int"

class UB(Exception):
    pass

VARS = {}

def gen(depth):
    """Return (c_text, value, type)."""
    if depth == 0 or random.random() < 0.25:
        if random.random() < 0.35:
            v = random.choice([0, 1, 2, 3, 7, 10, 100, 255, 1000, 32767, random.randint(0, 999)])
            return str(v), v, "int"
        name = random.choice(list(VARS))
        v, t = VARS[name]
        return name, v, t
    r = random.random()
    if r < 0.12:
        op = random.choice(["-", "~", "!"])
        s, v, t = gen(depth - 1)
        pt = promote(t)
        if op == "-":
            return f"(-{s})", wrap(-v, pt), pt
        if op == "~":
            return f"(~{s})", wrap(~v, pt), pt
        return f"(!{s})", int(v == 0), "int"
    if r < 0.20:
        ct = random.choice(list(TYPES))
        s, v, t = gen(depth - 1)
        return f"(({ct}){s})", wrap(v, ct), ct
    if r < 0.26:
        c, cv, ct = gen(depth - 1)
        a, av, at = gen(depth - 1)
        b, bv, bt = gen(depth - 1)
        rt = common(at, bt)
        return f"({c} ? {a} : {b})", wrap(av if cv else bv, rt), rt
    op = random.choice(["+", "-", "*", "/", "%", "<<", ">>", "&", "|", "^",
                        "<", ">", "<=", ">=", "==", "!=", "&&", "||"])
    a, av, at = gen(depth - 1)
    b, bv, bt = gen(depth - 1)
    if op in ("&&", "||"):
        v = int(bool(av) and bool(bv)) if op == "&&" else int(bool(av) or bool(bv))
        return f"({a} {op} {b})", v, "int"
    if op in ("<<", ">>"):
        lt = promote(at)
        if not 0 <= bv <= 15:
            raise UB
        if op == "<<":
            v = wrap(av << bv, lt)
        else:
            v = wrap((av & 0xFFFF if lt == "unsigned" else av) >> bv, lt)
        return f"({a} {op} {b})", v, lt
    ct = common(at, bt)
    x, y = wrap(av, ct), wrap(bv, ct)
    if op in ("/", "%"):
        if y == 0 or (ct == "int" and x == -32768 and y == -1):
            raise UB
        q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
        return f"({a} {op} {b})", wrap(q if op == "/" else x - q * y, ct), ct
    f = {"+": x + y, "-": x - y, "*": x * y, "&": x & y, "|": x | y, "^": x ^ y,
         "<": int(x < y), ">": int(x > y), "<=": int(x <= y), ">=": int(x >= y),
         "==": int(x == y), "!=": int(x != y)}[op]
    rt = "int" if op in ("<", ">", "<=", ">=", "==", "!=") else ct
    return f"({a} {op} {b})", wrap(f, rt), rt

def batch(n):
    VARS.clear()
    decls = []
    for name, t in [("a", "int"), ("b", "int"), ("c", "int"), ("u", "unsigned"), ("w", "unsigned"),
                    ("ch", "char"), ("sc", "signed char")]:
        bits, signed = TYPES[t]
        v = wrap(random.choice([random.randint(-40000, 70000), random.randint(-300, 300),
                                random.choice([0, 1, -1, 32767, -32768, 65535, 128, 255])]), t)
        VARS[name] = (v, t)
        decls.append(f"    {t} {name} = {v};")
    exprs = []
    while len(exprs) < n:
        try:
            s, v, t = gen(3)
        except UB:
            continue
        if random.random() < 0.4:          # also exercise conditional jumps
            s, v, t = f"(({s}) ? 7 : 3)", (7 if v else 3), "int"
        exprs.append((s, v, t))
    body = []
    for s, v, t in exprs:
        body.append(f"    outu((unsigned)({s}));")
    src = "int main(void) {\n" + "\n".join(decls) + "\n" + "\n".join(body) + "\n    return 0;\n}\n"
    want = "".join(f"{wrap(v, 'unsigned')} " for s, v, t in exprs)
    return src, want, exprs

def main():
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    random.seed(seed)
    done = bad = 0
    while done < total:
        src, want, exprs = batch(40)
        got, size, cycles = run_c51(src)
        g, w = got.split(), want.split()
        for (s, v, t), gv, wv in zip(exprs, g, w):
            if gv != wv:
                bad += 1
                if bad <= 10:
                    print(f"MISMATCH: {s}\n  vars {VARS}\n  c51 {gv}  expected {wv}")
        if len(g) != len(w):
            print("output length differs"); bad += 1
        done += len(exprs)
    print(f"{done} random expressions, {bad} mismatches")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
