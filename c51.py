"""
Author: SYEED MOHD AMEEN 
email:  syeedmohdameen@gmail.com
Dated:  09.12.2026

c51.py - a C compiler for the MCS-51, written in Python 3.

Translates a C source file into 8051 assembly and then, using asm51.py,
into an Intel HEX file.

    python3 c51.py prog.c              -> prog.asm and prog.hex
    python3 c51.py prog.c -S           -> prog.asm only
    python3 c51.py prog.c -o out.hex   -> choose the HEX name
    python3 c51.py prog.c --run        -> also run it in sim51 and show serial output
    python3 c51.py prog.c -l           -> also write the asm51 listing (prog.lst)

The C subset ("teaching subset"):
  types        char (unsigned 8-bit), signed char, int (signed 16-bit),
               unsigned int, short (= int), void, pointers, 1-D arrays
  storage      globals, locals, static locals, function parameters
  statements   if/else, while, do-while, for, switch/case/default,
               break, continue, return, blocks, declarations anywhere
  expressions  all C operators: + - * / % << >> < <= > >= == != & | ^ ~ !
               && || ?: , = += -= *= /= %= <<= >>= &= |= ^= ++ --
               unary - + * &, [], function calls, casts, sizeof
  constants    decimal, 0x hex, 0b binary, octal, 'c' characters with
               escapes, "strings"
  8051         sfr/sbit (Keil:  sfr P1 = 0x90;  sbit LED = P1^0;
                         SDCC:  __sfr __at(0x90) P1;  __sbit __at(0x90) LED;)
               code/__code arrays in program memory (read by indexing)
               interrupt functions:  void t0(void) interrupt 1  /  __interrupt(1)
               #include <reg51.h> (also 8051.h, reg52.h, at89x51.h, at89x52.h)
  preprocessor #include of the built-in register headers, #define NAME value,
               function-like #define, #undef, #ifdef, #ifndef, #else, #endif

Not supported: long, float, struct/union/enum, typedef, goto, function
pointers, multi-dimensional arrays, variadic functions, a standard library.

Memory model: everything lives in the 8051's internal RAM (256 bytes on an
8052, 128 on an 8051). Globals are placed from 09H up, the hardware stack
follows them and holds return addresses, saved frame pointers, arguments,
locals and temporaries. Pointers are 16-bit values that address internal
RAM (the high byte is 0). Locals are addressed through a frame pointer
kept at 08H.
"""

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


class CompileError(Exception):
    def __init__(self, msg, line=None):
        super().__init__(msg)
        self.msg = msg
        self.line = line


# ==========================================================================
# Built-in register headers
# ==========================================================================

REG51 = """
sfr P0 = 0x80; sfr SP = 0x81; sfr DPL = 0x82; sfr DPH = 0x83; sfr PCON = 0x87;
sfr TCON = 0x88; sfr TMOD = 0x89; sfr TL0 = 0x8A; sfr TL1 = 0x8B; sfr TH0 = 0x8C;
sfr TH1 = 0x8D; sfr P1 = 0x90; sfr SCON = 0x98; sfr SBUF = 0x99; sfr P2 = 0xA0;
sfr IE = 0xA8; sfr P3 = 0xB0; sfr IP = 0xB8; sfr PSW = 0xD0; sfr ACC = 0xE0; sfr B = 0xF0;
sbit CY = 0xD7; sbit AC = 0xD6; sbit F0 = 0xD5; sbit RS1 = 0xD4; sbit RS0 = 0xD3;
sbit OV = 0xD2; sbit P = 0xD0;
sbit TF1 = 0x8F; sbit TR1 = 0x8E; sbit TF0 = 0x8D; sbit TR0 = 0x8C;
sbit IE1 = 0x8B; sbit IT1 = 0x8A; sbit IE0 = 0x89; sbit IT0 = 0x88;
sbit EA = 0xAF; sbit ES = 0xAC; sbit ET1 = 0xAB; sbit EX1 = 0xAA; sbit ET0 = 0xA9; sbit EX0 = 0xA8;
sbit PS = 0xBC; sbit PT1 = 0xBB; sbit PX1 = 0xBA; sbit PT0 = 0xB9; sbit PX0 = 0xB8;
sbit RD = 0xB7; sbit WR = 0xB6; sbit T1 = 0xB5; sbit T0 = 0xB4;
sbit INT1 = 0xB3; sbit INT0 = 0xB2; sbit TXD = 0xB1; sbit RXD = 0xB0;
sbit SM0 = 0x9F; sbit SM1 = 0x9E; sbit SM2 = 0x9D; sbit REN = 0x9C;
sbit TB8 = 0x9B; sbit RB8 = 0x9A; sbit TI = 0x99; sbit RI = 0x98;
"""
REG52_EXTRA = """
sfr T2CON = 0xC8; sfr RCAP2L = 0xCA; sfr RCAP2H = 0xCB; sfr TL2 = 0xCC; sfr TH2 = 0xCD;
sbit TF2 = 0xCF; sbit EXF2 = 0xCE; sbit RCLK = 0xCD; sbit TCLK = 0xCC;
sbit EXEN2 = 0xCB; sbit TR2 = 0xCA; sbit C_T2 = 0xC9; sbit CP_RL2 = 0xC8;
sbit ET2 = 0xAD; sbit PT2 = 0xBD;
"""
PORT_BITS = "".join(f"sbit P{p}_{b} = 0x{0x80 + 0x10 * p + b:02X};\n" for p in range(4) for b in range(8))
HEADERS = {
    "reg51.h": REG51, "8051.h": REG51 + PORT_BITS, "at89x51.h": REG51 + PORT_BITS,
    "reg52.h": REG51 + REG52_EXTRA, "8052.h": REG51 + REG52_EXTRA + PORT_BITS,
    "at89x52.h": REG51 + REG52_EXTRA + PORT_BITS,
}


# ==========================================================================
# Lexer and preprocessor
# ==========================================================================

KEYWORDS = {
    "void", "char", "int", "short", "long", "unsigned", "signed", "const", "volatile",
    "static", "extern", "register", "auto", "if", "else", "while", "do", "for", "break",
    "continue", "return", "sizeof", "switch", "case", "default", "goto", "typedef",
    "struct", "union", "enum", "float", "double",
    "sfr", "sbit", "code", "interrupt", "using",
    "__sfr", "__sbit", "__code", "__at", "__interrupt", "__using", "__data", "__idata",
    "__near", "data", "idata",
}
# words that are only keywords in declarations (keep usable as names elsewhere)
SOFT_KEYWORDS = {"data", "idata"}

TOKEN_RE = re.compile(r"""
    (?P<ws>[ \t\r\f\v]+)
  | (?P<num>0[xX][0-9A-Fa-f]+[uUlL]*|0[bB][01]+[uUlL]*|[0-9]+[uUlL]*)
  | (?P<id>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<chr>'(?:[^'\\\n]|\\.)+')
  | (?P<str>"(?:[^"\\\n]|\\.)*")
  | (?P<op>\.\.\.|<<=|>>=|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^!~<>=]=?|[?:;,.()\[\]{}#])
""", re.VERBOSE)

ESCAPES = {"n": 10, "t": 9, "r": 13, "0": 0, "a": 7, "b": 8, "f": 12, "v": 11,
           "\\": 92, "'": 39, '"': 34, "?": 63}


def unescape(body, line):
    out, i = [], 0
    while i < len(body):
        ch = body[i]
        if ch != "\\":
            out.append(ord(ch) & 0xFF)
            i += 1
            continue
        i += 1
        if i >= len(body):
            raise CompileError("bad escape sequence", line)
        e = body[i]
        if e == "x":
            m = re.match(r"[0-9A-Fa-f]{1,2}", body[i + 1:])
            if not m:
                raise CompileError("bad \\x escape", line)
            out.append(int(m.group(0), 16))
            i += 1 + len(m.group(0))
        elif e in "01234567":
            m = re.match(r"[0-7]{1,3}", body[i:])
            out.append(int(m.group(0), 8) & 0xFF)
            i += len(m.group(0))
        elif e in ESCAPES:
            out.append(ESCAPES[e])
            i += 1
        else:
            raise CompileError(f"unknown escape '\\{e}'", line)
    return out


class Tok:
    __slots__ = ("kind", "val", "line", "unsigned")

    def __init__(self, kind, val, line, unsigned=False):
        self.kind, self.val, self.line, self.unsigned = kind, val, line, unsigned

    def __repr__(self):
        return f"Tok({self.kind},{self.val!r},{self.line})"


def strip_comments(text):
    """Replace comments by spaces, keeping newlines so line numbers stay right."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" ")
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise CompileError("unterminated /* comment", text.count("\n", 0, i) + 1)
            out.append(re.sub(r"[^\n]", " ", text[i:j + 2]))
            i = j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def tokenize_line(text, line):
    toks, pos = [], 0
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m:
            raise CompileError(f"unexpected character '{text[pos]}'", line)
        pos = m.end()
        k = m.lastgroup
        v = m.group(k)
        if k == "ws":
            continue
        if k == "num":
            unsigned = "u" in v.lower()
            digits = v.rstrip("uUlL")
            if "l" in v.lower():
                raise CompileError("long constants are not supported (int is 16-bit)", line)
            if digits[:2].lower() == "0x":
                val = int(digits[2:], 16)
            elif digits[:2].lower() == "0b":
                val = int(digits[2:], 2)
            elif len(digits) > 1 and digits[0] == "0":
                try:
                    val = int(digits, 8)
                except ValueError:
                    raise CompileError(f"bad octal number '{v}'", line)
            else:
                val = int(digits)
            if val > 0xFFFF:
                raise CompileError(f"constant {v} does not fit in 16 bits", line)
            toks.append(Tok("num", val, line, unsigned or val > 0x7FFF))
        elif k == "chr":
            b = unescape(v[1:-1], line)
            if len(b) != 1:
                raise CompileError("character constant must hold one character", line)
            toks.append(Tok("num", b[0], line))
        elif k == "str":
            toks.append(Tok("str", unescape(v[1:-1], line), line))
        elif k == "id":
            toks.append(Tok("kw" if v in KEYWORDS else "id", v, line))
        else:
            toks.append(Tok("op", v, line))
    return toks


class Preprocessor:
    def __init__(self, defines=None):
        self.macros = {}             # name -> (params or None, tokens)
        for d in defines or []:
            name, _, val = d.partition("=")
            self.macros[name] = (None, tokenize_line(val or "1", 0))

    def run(self, text, filename="<input>", depth=0):
        if depth > 8:
            raise CompileError("#include nested too deeply")
        text = strip_comments(text)
        raw = text.split("\n")
        tokens = []
        cond = []                    # stack of [active, taken]
        i = 0
        while i < len(raw):
            lineno = i + 1
            line = raw[i]
            while line.endswith("\\") and i + 1 < len(raw):
                i += 1
                line = line[:-1] + raw[i]
            i += 1
            active = all(c[0] for c in cond)
            s = line.strip()
            if s.startswith("#"):
                self.directive(s[1:].strip(), lineno, cond, active, tokens, depth)
                continue
            if not active or not s:
                continue
            tokens.extend(self.expand(tokenize_line(line, lineno), set()))
        if cond:
            raise CompileError("missing #endif", len(raw))
        return tokens

    def directive(self, d, line, cond, active, tokens, depth):
        m = re.match(r"(\w+)\s*(.*)$", d)
        if not m:
            if d == "":
                return
            raise CompileError(f"bad preprocessor line '#{d}'", line)
        name, rest = m.group(1), m.group(2).strip()
        if name in ("ifdef", "ifndef"):
            defined = rest.split()[0] in self.macros if rest else False
            ok = defined if name == "ifdef" else not defined
            cond.append([active and ok, ok])
            return
        if name == "else":
            if not cond:
                raise CompileError("#else without #ifdef", line)
            parent = all(c[0] for c in cond[:-1])
            cond[-1][0] = parent and not cond[-1][1]
            return
        if name == "endif":
            if not cond:
                raise CompileError("#endif without #ifdef", line)
            cond.pop()
            return
        if name == "if":
            raise CompileError("#if is not supported; use #ifdef / #ifndef", line)
        if not active:
            return
        if name == "include":
            mm = re.match(r'[<"]([^>"]+)[>"]', rest)
            if not mm:
                raise CompileError("bad #include", line)
            hname = mm.group(1).lower()
            if hname in HEADERS:
                tokens.extend(self.run(HEADERS[hname], hname, depth + 1))
                return
            if rest.startswith('"') and os.path.exists(mm.group(1)):
                with open(mm.group(1), encoding="latin-1") as f:
                    tokens.extend(self.run(f.read(), mm.group(1), depth + 1))
                return
            raise CompileError(f"cannot find header '{mm.group(1)}' "
                               f"(built in: {', '.join(sorted(HEADERS))})", line)
        if name == "define":
            mm = re.match(r"([A-Za-z_]\w*)(\([^)]*\))?\s*(.*)$", rest)
            if not mm:
                raise CompileError("bad #define", line)
            params = None
            if mm.group(2):
                params = [p.strip() for p in mm.group(2)[1:-1].split(",") if p.strip()]
            self.macros[mm.group(1)] = (params, tokenize_line(mm.group(3), line))
            return
        if name == "undef":
            self.macros.pop(rest.split()[0] if rest else "", None)
            return
        if name in ("pragma", "error", "warning", "line"):
            if name == "error":
                raise CompileError(f"#error {rest}", line)
            return
        raise CompileError(f"unknown preprocessor directive '#{name}'", line)

    def expand(self, toks, hide):
        out, i = [], 0
        while i < len(toks):
            t = toks[i]
            if t.kind in ("id", "kw") and t.val in self.macros and t.val not in hide:
                params, body = self.macros[t.val]
                if params is None:
                    rep = [Tok(b.kind, b.val, t.line, b.unsigned) for b in body]
                    out.extend(self.expand(rep, hide | {t.val}))
                    i += 1
                    continue
                if i + 1 < len(toks) and toks[i + 1].val == "(":
                    args, depth, cur, j = [], 0, [], i + 2
                    while j < len(toks):
                        v = toks[j].val if toks[j].kind == "op" else None
                        if v == "(":
                            depth += 1
                        elif v == ")":
                            if depth == 0:
                                break
                            depth -= 1
                        elif v == "," and depth == 0:
                            args.append(cur)
                            cur = []
                            j += 1
                            continue
                        cur.append(toks[j])
                        j += 1
                    else:
                        raise CompileError(f"unterminated call of macro {t.val}", t.line)
                    if cur or args:
                        args.append(cur)
                    if len(args) != len(params):
                        raise CompileError(f"macro {t.val} expects {len(params)} arguments", t.line)
                    amap = dict(zip(params, args))
                    rep = []
                    for b in body:
                        if b.kind in ("id", "kw") and b.val in amap:
                            rep.extend(Tok(a.kind, a.val, t.line, a.unsigned) for a in amap[b.val])
                        else:
                            rep.append(Tok(b.kind, b.val, t.line, b.unsigned))
                    out.extend(self.expand(rep, hide | {t.val}))
                    i = j + 1
                    continue
            out.append(t)
            i += 1
        return out


# ==========================================================================
# Types
# ==========================================================================

class T:
    def __init__(self, kind, size=0, signed=True, base=None, n=None, space="data",
                 ret=None, params=None):
        self.kind = kind          # void int ptr array func
        self.size_ = size         # for int: 1 or 2
        self.signed = signed
        self.base = base
        self.n = n
        self.space = space        # arrays: data or code
        self.ret = ret
        self.params = params

    @property
    def size(self):
        if self.kind == "int":
            return self.size_
        if self.kind == "ptr":
            return 2
        if self.kind == "array":
            if self.n is None:
                return 0
            return self.n * self.base.size
        return 0

    def __repr__(self):
        if self.kind == "int":
            if self.size_ == 1:
                return "signed char" if self.signed else "char"
            return "int" if self.signed else "unsigned int"
        if self.kind == "ptr":
            return f"{self.base!r}*"
        if self.kind == "array":
            return f"{self.base!r}[{self.n if self.n is not None else ''}]"
        if self.kind == "func":
            return f"{self.ret!r}()"
        return "void"


CHAR = T("int", 1, False)
SCHAR = T("int", 1, True)
INT = T("int", 2, True)
UINT = T("int", 2, False)
VOID = T("void")


def ptr(t):
    return T("ptr", base=t)


def is_int(t):
    return t.kind == "int"


def is_ptr(t):
    return t.kind in ("ptr", "array")


def is_scalar(t):
    return t.kind in ("int", "ptr", "array")


def decay(t):
    if t.kind == "array" and t.space == "data":
        return ptr(t.base)
    return t


def promote(t):
    if t.kind == "int" and t.size_ == 1:
        return INT
    return t


def arith(t1, t2):
    t1, t2 = promote(t1), promote(t2)
    if (t1.kind == "int" and not t1.signed) or (t2.kind == "int" and not t2.signed):
        return UINT
    return INT


def same_type(a, b):
    if a.kind != b.kind:
        return False
    if a.kind == "int":
        return a.size_ == b.size_ and a.signed == b.signed
    if a.kind in ("ptr", "array"):
        return same_type(a.base, b.base)
    return True


# ==========================================================================
# AST
# ==========================================================================

class N:
    """AST node: kind plus fields."""
    def __init__(self, kind, line, **kw):
        self.kind = kind
        self.line = line
        self.__dict__.update(kw)

    def __repr__(self):
        f = {k: v for k, v in self.__dict__.items() if k not in ("kind", "line")}
        return f"{self.kind}{f}"


# ==========================================================================
# Parser
# ==========================================================================

class Parser:
    def __init__(self, toks):
        self.toks = toks
        self.i = 0
        self.typenames = set()

    # ---- token helpers ----
    def peek(self, k=0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else Tok("eof", None, self.last_line())

    def last_line(self):
        return self.toks[-1].line if self.toks else 1

    def next(self):
        t = self.peek()
        self.i += 1
        return t

    def at(self, val, k=0):
        t = self.peek(k)
        return t.kind in ("op", "kw") and t.val == val

    def accept(self, val):
        if self.at(val):
            return self.next()
        return None

    def expect(self, val):
        t = self.peek()
        if not self.at(val):
            got = "end of file" if t.kind == "eof" else f"'{t.val}'" if t.kind != "str" else "a string"
            raise CompileError(f"expected '{val}' but found {got}", t.line)
        return self.next()

    def decl_sep(self):
        """After a declarator: ';' ends the declaration, ',' continues it."""
        if self.accept(";"):
            return True
        if self.accept(","):
            return False
        t = self.peek()
        got = "end of file" if t.kind == "eof" else f"'{t.val}'"
        raise CompileError(f"expected ';' after the declaration but found {got}", t.line)

    def ident(self):
        t = self.peek()
        if t.kind == "id" or (t.kind == "kw" and t.val in SOFT_KEYWORDS):
            return self.next()
        raise CompileError(f"expected a name but found '{t.val}'", t.line)

    # ---- declarations ----
    TYPE_WORDS = {"void", "char", "int", "short", "long", "unsigned", "signed", "const",
                  "volatile", "static", "extern", "register", "auto", "sfr", "sbit", "code",
                  "__sfr", "__sbit", "__code", "__at", "__data", "__idata", "__near",
                  "typedef", "struct", "union", "enum", "float", "double", "data", "idata"}

    def starts_decl(self, k=0):
        t = self.peek(k)
        if t.kind != "kw":
            return False
        if t.val in SOFT_KEYWORDS:      # 'data x' is a declaration only if a type follows
            return self.starts_decl(k + 1)
        return t.val in self.TYPE_WORDS

    def specifiers(self):
        line = self.peek().line
        spec = {"base": None, "unsigned": None, "storage": None, "space": "data",
                "kind": None, "at": None, "line": line}
        count = {}
        seen_any = False
        while self.peek().kind == "kw" and self.peek().val in self.TYPE_WORDS:
            if self.peek().val in SOFT_KEYWORDS:
                nxt = self.peek(1)
                if not (nxt.kind == "id" or (nxt.kind == "op" and nxt.val == "*")
                        or (nxt.kind == "kw" and nxt.val in self.TYPE_WORDS)):
                    break
            t = self.next()
            v = t.val
            seen_any = True
            if v in ("const", "volatile", "register", "auto", "__data", "__idata", "__near",
                     "data", "idata"):
                continue
            if v in ("typedef", "struct", "union", "enum", "float", "double"):
                raise CompileError(f"'{v}' is not supported by this compiler", t.line)
            if v == "long":
                raise CompileError("'long' is not supported: int is 16 bits on c51", t.line)
            if v in ("static", "extern"):
                spec["storage"] = v
            elif v in ("code", "__code"):
                spec["space"] = "code"
            elif v in ("sfr", "__sfr"):
                spec["kind"] = "sfr"
            elif v in ("sbit", "__sbit"):
                spec["kind"] = "sbit"
            elif v == "__at":
                self.expect("(")
                spec["at"] = self.cond_expr()
                self.expect(")")
            elif v in ("unsigned", "signed"):
                spec["unsigned"] = (v == "unsigned")
            else:
                count[v] = count.get(v, 0) + 1
                if spec["base"] not in (None, v) and not ({spec["base"], v} <= {"short", "int"}):
                    raise CompileError(f"conflicting types '{spec['base']}' and '{v}'", t.line)
                if spec["base"] != "short":
                    spec["base"] = v
        if not seen_any:
            raise CompileError(f"expected a type but found '{self.peek().val}'", self.peek().line)
        if spec["kind"] in ("sfr", "sbit"):
            return spec, CHAR
        b = spec["base"]
        u = spec["unsigned"]
        if b == "void":
            if u is not None:
                raise CompileError("'void' cannot be signed or unsigned", line)
            return spec, VOID
        if b == "char":
            return spec, (SCHAR if u is False else CHAR)
        # int, short, or just signed/unsigned
        return spec, (UINT if u else INT)

    def declarator(self, base):
        """Parse '*'* name suffixes. Returns (name, type, line, params, irq)."""
        t = base
        while self.accept("*"):
            while self.at("const") or self.at("volatile"):
                self.next()
            t = ptr(t)
        if self.at("("):
            raise CompileError("function pointers and parenthesised declarators are not supported",
                               self.peek().line)
        tok = self.ident()
        name, line = tok.val, tok.line
        params = None
        if self.accept("("):
            params = self.param_list()
            t = T("func", ret=t, params=[p[1] for p in params])
        elif self.at("["):
            self.next()
            n = None
            if not self.at("]"):
                n = self.cond_expr()
            self.expect("]")
            if self.at("["):
                raise CompileError("multi-dimensional arrays are not supported", self.peek().line)
            t = T("array", base=t, n=n)
        return name, t, line, params

    def param_list(self):
        params = []
        if self.accept(")"):
            return params
        if self.at("void") and self.peek(1).kind == "op" and self.peek(1).val == ")":
            self.next()
            self.next()
            return params
        while True:
            if self.at("..."):
                raise CompileError("variadic functions are not supported", self.peek().line)
            spec, base = self.specifiers()
            t = base
            while self.accept("*"):
                t = ptr(t)
            name = None
            if self.peek().kind == "id":
                name = self.next().val
            if self.accept("["):
                if not self.at("]"):
                    self.cond_expr()
                self.expect("]")
                t = ptr(t)
            if t.kind == "void":
                raise CompileError("parameter cannot have type void", spec["line"])
            params.append((name, t))
            if self.accept(")"):
                return params
            self.expect(",")

    def irq_suffix(self):
        irq = None
        while True:
            if self.accept("interrupt"):
                irq = self.const_int(self.unary())
            elif self.accept("__interrupt"):
                self.expect("(")
                irq = self.const_int(self.cond_expr())
                self.expect(")")
            elif self.accept("using"):
                self.unary()
            elif self.accept("__using"):
                self.expect("(")
                self.cond_expr()
                self.expect(")")
            else:
                return irq

    def const_int(self, e):
        v = const_value(e)
        if v is None:
            raise CompileError("constant expected", e.line)
        return v

    def initializer(self):
        if self.at("{"):
            line = self.next().line
            items = []
            while not self.at("}"):
                items.append(self.assign_expr())
                if not self.accept(","):
                    break
            self.expect("}")
            return N("init_list", line, items=items)
        return self.assign_expr()

    def translation_unit(self):
        items = []
        while self.peek().kind != "eof":
            if self.accept(";"):
                continue
            items.extend(self.external_decl())
        return items

    def external_decl(self):
        spec, base = self.specifiers()
        out = []
        if self.accept(";"):
            return out
        while True:
            name, t, line, params = self.declarator(base)
            if t.kind == "func":
                irq = self.irq_suffix()
                if self.at("{"):
                    if out:
                        raise CompileError("function body not allowed here", line)
                    body = self.block()
                    return [N("func", line, name=name, type=t, pnames=[p[0] for p in params],
                              body=body, irq=irq, storage=spec["storage"])]
                out.append(N("proto", line, name=name, type=t, irq=irq))
            else:
                init = None
                if self.accept("="):
                    init = self.initializer()
                out.append(N("var", line, name=name, type=t, init=init, spec=spec))
            if self.decl_sep():
                return out

    # ---- statements ----
    def block(self):
        line = self.expect("{").line
        items = []
        while not self.at("}"):
            if self.peek().kind == "eof":
                raise CompileError("missing '}' at end of file", line)
            items.append(self.statement())
        self.expect("}")
        return N("block", line, items=items)

    def local_decl(self):
        spec, base = self.specifiers()
        decls = []
        while True:
            name, t, line, params = self.declarator(base)
            if t.kind == "func":
                decls.append(N("proto", line, name=name, type=t, irq=None))
            else:
                init = None
                if self.accept("="):
                    init = self.initializer()
                decls.append(N("var", line, name=name, type=t, init=init, spec=spec))
            if self.decl_sep():
                break
        return N("decls", spec["line"], items=decls)

    def statement(self):
        t = self.peek()
        line = t.line
        if self.starts_decl():
            return self.local_decl()
        if t.kind == "kw":
            v = t.val
            if v == "if":
                self.next()
                self.expect("(")
                c = self.expr()
                self.expect(")")
                th = self.statement()
                el = self.statement() if self.accept("else") else None
                return N("if", line, cond=c, then=th, els=el)
            if v == "while":
                self.next()
                self.expect("(")
                c = self.expr()
                self.expect(")")
                return N("while", line, cond=c, body=self.statement())
            if v == "do":
                self.next()
                body = self.statement()
                self.expect("while")
                self.expect("(")
                c = self.expr()
                self.expect(")")
                self.expect(";")
                return N("do", line, cond=c, body=body)
            if v == "for":
                self.next()
                self.expect("(")
                init = None
                if self.starts_decl():
                    init = self.local_decl()
                else:
                    if not self.at(";"):
                        init = N("expr", line, e=self.expr())
                    self.expect(";")
                c = None if self.at(";") else self.expr()
                self.expect(";")
                step = None if self.at(")") else self.expr()
                self.expect(")")
                return N("for", line, init=init, cond=c, step=step, body=self.statement())
            if v == "switch":
                self.next()
                self.expect("(")
                e = self.expr()
                self.expect(")")
                return N("switch", line, e=e, body=self.statement())
            if v == "case":
                self.next()
                e = self.cond_expr()
                self.expect(":")
                return N("case", line, e=e)
            if v == "default":
                self.next()
                self.expect(":")
                return N("default", line)
            if v == "break":
                self.next()
                self.expect(";")
                return N("break", line)
            if v == "continue":
                self.next()
                self.expect(";")
                return N("continue", line)
            if v == "return":
                self.next()
                e = None if self.at(";") else self.expr()
                self.expect(";")
                return N("return", line, e=e)
            if v == "goto":
                raise CompileError("'goto' is not supported", line)
        if self.at("{"):
            return self.block()
        if self.accept(";"):
            return N("empty", line)
        e = self.expr()
        self.expect(";")
        return N("expr", line, e=e)

    # ---- expressions ----
    def expr(self):
        e = self.assign_expr()
        while self.at(","):
            line = self.next().line
            e = N("comma", line, l=e, r=self.assign_expr())
        return e

    ASSIGN_OPS = {"=", "+=", "-=", "*=", "/=", "%=", "<<=", ">>=", "&=", "|=", "^="}

    def assign_expr(self):
        e = self.cond_expr()
        t = self.peek()
        if t.kind == "op" and t.val in self.ASSIGN_OPS:
            self.next()
            return N("assign", t.line, op=t.val, l=e, r=self.assign_expr())
        return e

    def cond_expr(self):
        c = self.binary(0)
        if self.at("?"):
            line = self.next().line
            a = self.expr()
            self.expect(":")
            b = self.cond_expr()
            return N("cond", line, c=c, a=a, b=b)
        return c

    LEVELS = [["||"], ["&&"], ["|"], ["^"], ["&"], ["==", "!="], ["<", ">", "<=", ">="],
              ["<<", ">>"], ["+", "-"], ["*", "/", "%"]]

    def binary(self, level):
        if level == len(self.LEVELS):
            return self.unary()
        e = self.binary(level + 1)
        while True:
            t = self.peek()
            if t.kind == "op" and t.val in self.LEVELS[level]:
                self.next()
                r = self.binary(level + 1)
                e = N("bin", t.line, op=t.val, l=e, r=r)
            else:
                return e

    def is_cast(self):
        if not self.at("("):
            return False
        t = self.peek(1)
        return t.kind == "kw" and t.val in ("void", "char", "int", "short", "unsigned", "signed",
                                            "const", "volatile", "long")

    def type_name(self):
        spec, t = self.specifiers()
        while self.accept("*"):
            t = ptr(t)
        return t

    def unary(self):
        t = self.peek()
        line = t.line
        if t.kind == "op":
            if t.val in ("++", "--"):
                self.next()
                return N("pre", line, op=t.val, e=self.unary())
            if t.val in ("-", "+", "!", "~", "*", "&"):
                self.next()
                return N("un", line, op=t.val, e=self.unary())
            if self.is_cast():
                self.next()
                ty = self.type_name()
                self.expect(")")
                return N("cast", line, type=ty, e=self.unary())
        if t.kind == "kw" and t.val == "sizeof":
            self.next()
            if self.is_cast():
                self.next()
                ty = self.type_name()
                if self.accept("["):
                    n = self.cond_expr()
                    self.expect("]")
                    ty = T("array", base=ty, n=self.const_int(n))
                self.expect(")")
                return N("sizeof_t", line, type=ty)
            return N("sizeof_e", line, e=self.unary())
        return self.postfix()

    def postfix(self):
        e = self.primary()
        while True:
            t = self.peek()
            if t.kind != "op":
                return e
            if t.val == "[":
                self.next()
                i = self.expr()
                self.expect("]")
                e = N("index", t.line, a=e, i=i)
            elif t.val == "(":
                self.next()
                args = []
                if not self.at(")"):
                    while True:
                        args.append(self.assign_expr())
                        if not self.accept(","):
                            break
                self.expect(")")
                if e.kind != "id":
                    raise CompileError("only named functions can be called", t.line)
                e = N("call", t.line, name=e.name, args=args)
            elif t.val in ("++", "--"):
                self.next()
                e = N("post", t.line, op=t.val, e=e)
            elif t.val in (".", "->"):
                raise CompileError("structs are not supported", t.line)
            else:
                return e

    def primary(self):
        t = self.next()
        if t.kind == "num":
            return N("num", t.line, val=t.val, type=UINT if t.unsigned else INT)
        if t.kind == "str":
            data = list(t.val)
            while self.peek().kind == "str":          # "a" "b" concatenation
                data += self.next().val
            return N("str", t.line, data=data)
        if t.kind == "id" or (t.kind == "kw" and t.val in SOFT_KEYWORDS):
            return N("id", t.line, name=t.val)
        if t.kind == "op" and t.val == "(":
            e = self.expr()
            self.expect(")")
            return e
        what = "end of file" if t.kind == "eof" else f"'{t.val}'"
        raise CompileError(f"expected an expression but found {what}", t.line)


# ==========================================================================
# Constant folding
# ==========================================================================

def wrap(v, t):
    v &= 0xFFFF if t.size == 2 else 0xFF
    if t.signed and v >= (0x8000 if t.size == 2 else 0x80):
        v -= 0x10000 if t.size == 2 else 0x100
    return v


def const_type(e):
    """Type of a constant expression (int / unsigned int), or None."""
    if e.kind == "num":
        return e.type
    if e.kind in ("sizeof_t", "sizeof_e"):
        return UINT
    if e.kind == "cast" and is_int(e.type):
        return e.type
    if e.kind == "un":
        st = const_type(e.e)
        if st is None:
            return None
        return INT if e.op == "!" else promote(st)
    if e.kind == "bin":
        if e.op in ("&&", "||"):
            return INT
        a, b = const_type(e.l), const_type(e.r)
        if a is None or b is None:
            return None
        if e.op in ("<", ">", "<=", ">=", "==", "!="):
            return INT
        if e.op in ("<<", ">>"):
            return promote(a)
        return arith(a, b)
    if e.kind == "cond":
        a, b = const_type(e.a), const_type(e.b)
        return arith(a, b) if a and b and const_value(e.c) is not None else None
    return None


SIZEOF_HOOK = [None]     # set by the code generator to size expressions


def const_value(e):
    """Value of a constant integer expression, wrapped to its type; else None."""
    k = e.kind
    if k == "num":
        return wrap(e.val, e.type)
    if k == "sizeof_t":
        if e.type.kind == "void" or e.type.size == 0:
            raise CompileError("sizeof of an incomplete type", e.line)
        return e.type.size
    if k == "sizeof_e":
        return SIZEOF_HOOK[0](e.e) if SIZEOF_HOOK[0] else None
    if k == "cast":
        if not is_int(e.type):
            return None
        v = const_value(e.e)
        return None if v is None else wrap(v, e.type)
    if k == "un":
        v = const_value(e.e)
        if v is None:
            return None
        t = const_type(e)
        if e.op == "-":
            return wrap(-v, t)
        if e.op == "+":
            return wrap(v, t)
        if e.op == "~":
            return wrap(~v, t)
        if e.op == "!":
            return int(v == 0)
        return None
    if k == "bin":
        a = const_value(e.l)
        if a is None:
            return None
        if e.op == "&&" and a == 0:
            return 0
        if e.op == "||" and a != 0:
            return 1
        b = const_value(e.r)
        if b is None:
            return None
        t = const_type(e)
        ct = arith(const_type(e.l), const_type(e.r))
        if not ct.signed:
            a &= 0xFFFF
            b &= 0xFFFF
        op = e.op
        if op in ("/", "%"):
            if b == 0:
                raise CompileError("division by zero in constant expression", e.line)
            q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
            return wrap(q if op == "/" else a - q * b, t)
        if op in ("<<", ">>"):
            lt = promote(const_type(e.l))
            if op == "<<":
                return wrap(a << (b & 31), t)
            if not lt.signed:
                a &= 0xFFFF
            return wrap(a >> (b & 31), t)
        f = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b,
             "&": lambda: a & b, "|": lambda: a | b, "^": lambda: a ^ b,
             "<": lambda: int(a < b), ">": lambda: int(a > b), "<=": lambda: int(a <= b),
             ">=": lambda: int(a >= b), "==": lambda: int(a == b), "!=": lambda: int(a != b),
             "&&": lambda: int(bool(a) and bool(b)), "||": lambda: int(bool(a) or bool(b))}[op]
        return wrap(f(), t)
    if k == "cond":
        c = const_value(e.c)
        t = const_type(e)
        if c is None or t is None:
            return None
        v = const_value(e.a if c else e.b)
        return None if v is None else wrap(v, t)
    return None


# ==========================================================================
# Code generator
# ==========================================================================

class Sym:
    def __init__(self, name, kind, type, **kw):
        self.name = name
        self.kind = kind          # global local param sfr sbit code func
        self.type = type
        self.__dict__.update(kw)


RUNTIME = {
    "__mul16": """
; R6:R7 = R4:R5 * R6:R7 (low 16 bits)
__mul16:
\tMOV A,R4
\tMOV B,R6
\tMUL AB
\tMOV R2,A
\tMOV R3,B
\tMOV A,R4
\tMOV B,R7
\tMUL AB
\tADD A,R3
\tMOV R3,A
\tMOV A,R5
\tMOV B,R6
\tMUL AB
\tADD A,R3
\tMOV R7,A
\tMOV A,R2
\tMOV R6,A
\tRET
""",
    "__divu16": """
; unsigned R4:R5 / R6:R7 -> quotient R6:R7, remainder R2:R3
__divu16:
\tMOV R2,#0
\tMOV R3,#0
\tMOV R1,#16
__divu16_loop:
\tCLR C
\tMOV A,R4
\tRLC A
\tMOV R4,A
\tMOV A,R5
\tRLC A
\tMOV R5,A
\tMOV A,R2
\tRLC A
\tMOV R2,A
\tMOV A,R3
\tRLC A
\tMOV R3,A
\tMOV F0,C
\tMOV A,R2
\tCLR C
\tSUBB A,R6
\tMOV R0,A
\tMOV A,R3
\tSUBB A,R7
\tJB F0,__divu16_take
\tJC __divu16_skip
__divu16_take:
\tMOV R3,A
\tMOV A,R0
\tMOV R2,A
\tINC R4
__divu16_skip:
\tDJNZ R1,__divu16_loop
\tMOV A,R4
\tMOV R6,A
\tMOV A,R5
\tMOV R7,A
\tRET
""",
    "__modu16": """
__modu16:
\tLCALL __divu16
\tMOV A,R2
\tMOV R6,A
\tMOV A,R3
\tMOV R7,A
\tRET
""",
    "__divs16": """
; signed R4:R5 / R6:R7 -> quotient R6:R7, remainder R2:R3 (C99: truncate toward 0)
__divs16:
\tMOV A,R5
\tXRL A,R7
\tPUSH ACC
\tMOV A,R5
\tPUSH ACC
\tJNB ACC.7,__divs16_p1
\tCLR C
\tCLR A
\tSUBB A,R4
\tMOV R4,A
\tCLR A
\tSUBB A,R5
\tMOV R5,A
__divs16_p1:
\tMOV A,R7
\tJNB ACC.7,__divs16_p2
\tCLR C
\tCLR A
\tSUBB A,R6
\tMOV R6,A
\tCLR A
\tSUBB A,R7
\tMOV R7,A
__divs16_p2:
\tLCALL __divu16
\tPOP ACC
\tJNB ACC.7,__divs16_p3
\tCLR C
\tCLR A
\tSUBB A,R2
\tMOV R2,A
\tCLR A
\tSUBB A,R3
\tMOV R3,A
__divs16_p3:
\tPOP ACC
\tJNB ACC.7,__divs16_p4
\tCLR C
\tCLR A
\tSUBB A,R6
\tMOV R6,A
\tCLR A
\tSUBB A,R7
\tMOV R7,A
__divs16_p4:
\tRET
""",
    "__mods16": """
__mods16:
\tLCALL __divs16
\tMOV A,R2
\tMOV R6,A
\tMOV A,R3
\tMOV R7,A
\tRET
""",
    "__shl16": """
; R6:R7 = R4:R5 << R6
__shl16:
\tMOV A,R6
\tMOV R1,A
\tMOV A,R4
\tMOV R6,A
\tMOV A,R5
\tMOV R7,A
\tMOV A,R1
\tJZ __shl16_done
__shl16_loop:
\tCLR C
\tMOV A,R6
\tRLC A
\tMOV R6,A
\tMOV A,R7
\tRLC A
\tMOV R7,A
\tDJNZ R1,__shl16_loop
__shl16_done:
\tRET
""",
    "__shr16": """
; R6:R7 = R4:R5 >> R6 (unsigned)
__shr16:
\tMOV A,R6
\tMOV R1,A
\tMOV A,R4
\tMOV R6,A
\tMOV A,R5
\tMOV R7,A
\tMOV A,R1
\tJZ __shr16_done
__shr16_loop:
\tCLR C
\tMOV A,R7
\tRRC A
\tMOV R7,A
\tMOV A,R6
\tRRC A
\tMOV R6,A
\tDJNZ R1,__shr16_loop
__shr16_done:
\tRET
""",
    "__sar16": """
; R6:R7 = R4:R5 >> R6 (signed)
__sar16:
\tMOV A,R6
\tMOV R1,A
\tMOV A,R4
\tMOV R6,A
\tMOV A,R5
\tMOV R7,A
\tMOV A,R1
\tJZ __sar16_done
__sar16_loop:
\tMOV A,R7
\tMOV C,ACC.7
\tRRC A
\tMOV R7,A
\tMOV A,R6
\tRRC A
\tMOV R6,A
\tDJNZ R1,__sar16_loop
__sar16_done:
\tRET
""",
}
RUNTIME_DEPS = {"__modu16": ["__divu16"], "__divs16": ["__divu16"], "__mods16": ["__divs16", "__divu16"]}


class LV:
    """An lvalue being worked on."""
    def __init__(self, kind, type, sym=None):
        self.kind = kind          # var mem sfr sbit
        self.type = type
        self.sym = sym


class CodeGen:
    BP = 0x08                     # frame pointer location
    DATA_START = 0x09

    def __init__(self, ram_size=256, source_lines=None):
        self.ram_size = ram_size
        self.out = []
        self.data = []            # DB tables in code memory
        self.labels = 0
        self.globals = {}
        self.scopes = []
        self.next_addr = self.DATA_START
        self.inits = []           # (addr, [bytes])
        self.asm_names = {}
        self.used_runtime = set()
        self.func = None
        self.isrs = {}
        self.funcs = {}
        self.src = source_lines or []
        self.loop_stack = []      # (break_label, continue_label)
        self.warnings = []
        self.str_count = 0
        self.static_count = 0
        self.data_syms = []       # every object placed in RAM (for the EQU table)
        SIZEOF_HOOK[0] = self.sizeof_expr

    # ---------------- helpers ----------------
    def emit(self, s):
        self.out.append("\t" + s)

    def label(self, l):
        self.out.append(l + ":")

    def new_label(self):
        self.labels += 1
        return f"L{self.labels}"

    def comment(self, s):
        self.out.append("; " + s)

    def asm_name(self, cname, prefix="_"):
        """C names are case sensitive, asm51 symbols are not: keep them distinct."""
        base = prefix + cname
        key = base.upper()
        if key in self.asm_names and self.asm_names[key] != cname:
            n = 2
            while f"{key}_{n}" in self.asm_names:
                n += 1
            key = f"{key}_{n}"
            base = f"{base}_{n}"
        self.asm_names[key] = cname
        return base

    def runtime(self, name):
        self.used_runtime.add(name)
        for d in RUNTIME_DEPS.get(name, []):
            self.used_runtime.add(d)
        self.emit(f"LCALL {name}")

    def lookup(self, name, line):
        for sc in reversed(self.scopes):
            if name in sc:
                return sc[name]
        if name in self.globals:
            return self.globals[name]
        raise CompileError(f"'{name}' is not declared", line)

    def alloc(self, size, line):
        a = self.next_addr
        self.next_addr += size
        if self.next_addr > self.ram_size - 8:
            raise CompileError(f"out of internal RAM: globals need {self.next_addr - self.DATA_START} "
                               f"bytes, {self.ram_size - self.DATA_START - 8} available", line)
        return a

    def load_const(self, v):
        v &= 0xFFFF
        self.emit(f"MOV R6,#{v & 0xFF:03X}H")
        self.emit(f"MOV R7,#{v >> 8:03X}H")

    def push_val(self):
        self.emit("PUSH AR6")
        self.emit("PUSH AR7")

    def pop_left(self):
        self.emit("POP AR5")
        self.emit("POP AR4")

    def move_to_left(self):
        self.emit("MOV A,R6")
        self.emit("MOV R4,A")
        self.emit("MOV A,R7")
        self.emit("MOV R5,A")

    def bool_from_carry(self):
        self.emit("CLR A")
        self.emit("RLC A")
        self.emit("MOV R6,A")
        self.emit("MOV R7,#0")

    def test_value(self):
        """A = R6 | R7 (zero flag for JZ/JNZ)."""
        self.emit("MOV A,R6")
        self.emit("ORL A,R7")

    def jump_if_zero(self, label):
        self.test_value()
        self.emit("JNZ $+5")
        self.emit(f"LJMP {label}")

    def jump_if_nonzero(self, label):
        self.test_value()
        self.emit("JZ $+5")
        self.emit(f"LJMP {label}")

    def fix_char(self, t):
        """Normalise R7 after a value is reduced to an 8-bit type."""
        if is_int(t) and t.size == 1:
            if t.signed:
                self.emit("MOV A,R6")
                self.emit("RLC A")
                self.emit("SUBB A,ACC")
                self.emit("MOV R7,A")
            else:
                self.emit("MOV R7,#0")

    # ---------------- types of expressions ----------------
    def sizeof_expr(self, e):
        t = self.type_of(e, decay_arrays=False)
        if t.kind == "array" and t.n is None:
            raise CompileError("sizeof of an array with unknown size", e.line)
        if t.size == 0:
            raise CompileError("sizeof of an incomplete type", e.line)
        return t.size

    def type_of(self, e, decay_arrays=True):
        k = e.kind
        if k == "num":
            return e.type
        if k == "str":
            return ptr(CHAR) if decay_arrays else T("array", base=CHAR, n=len(e.data) + 1)
        if k == "id":
            s = self.lookup(e.name, e.line)
            if s.kind == "func":
                raise CompileError(f"function '{e.name}' used as a value (call it with ())", e.line)
            return decay(s.type) if decay_arrays else s.type
        if k in ("sizeof_t", "sizeof_e"):
            return UINT
        if k == "cast":
            return e.type
        if k == "un":
            if e.op == "!":
                return INT
            if e.op == "&":
                t = self.type_of(e.e, decay_arrays=False)
                if t.kind == "array":
                    return ptr(t.base)
                return ptr(t)
            t = self.type_of(e.e)
            if e.op == "*":
                if not is_ptr(t):
                    raise CompileError("'*' applied to something that is not a pointer", e.line)
                if t.base.kind == "void":
                    raise CompileError("cannot dereference a void pointer", e.line)
                return decay(t.base) if decay_arrays else t.base
            if not is_int(t):
                raise CompileError(f"operator '{e.op}' needs an integer", e.line)
            return promote(t)
        if k in ("pre", "post"):
            return self.type_of(e.e)
        if k == "bin":
            op = e.op
            if op in ("<", ">", "<=", ">=", "==", "!=", "&&", "||"):
                return INT
            a, b = self.type_of(e.l), self.type_of(e.r)
            if op in ("+", "-") and (is_ptr(a) or is_ptr(b)):
                if op == "-" and is_ptr(a) and is_ptr(b):
                    return INT
                if is_ptr(a) and is_int(b):
                    return decay(a)
                if op == "+" and is_int(a) and is_ptr(b):
                    return decay(b)
                raise CompileError(f"invalid pointer arithmetic with '{op}'", e.line)
            if not (is_int(a) and is_int(b)):
                raise CompileError(f"operator '{op}' needs integer operands", e.line)
            if op in ("<<", ">>"):
                return promote(a)
            return arith(a, b)
        if k == "assign":
            return self.type_of(e.l)
        if k == "cond":
            a, b = self.type_of(e.a), self.type_of(e.b)
            if is_ptr(a):
                return decay(a)
            if is_ptr(b):
                return decay(b)
            if a.kind == "void" or b.kind == "void":
                return VOID
            return arith(a, b)
        if k == "call":
            s = self.lookup(e.name, e.line)
            if s.kind != "func":
                raise CompileError(f"'{e.name}' is not a function", e.line)
            return s.type.ret
        if k == "index":
            a = self.type_of(e.a, decay_arrays=False)
            if a.kind == "array":
                return a.base
            if a.kind == "ptr":
                return a.base
            b = self.type_of(e.i, decay_arrays=False)
            if is_ptr(b):
                return b.base
            raise CompileError("subscripted value is not an array or pointer", e.line)
        if k == "comma":
            return self.type_of(e.r)
        raise CompileError(f"internal: no type for {k}", e.line)

    # ---------------- addresses ----------------
    def addr_to(self, sym, reg="R0"):
        """Put the RAM address of a variable into R0 or R1."""
        if sym.kind == "global":
            self.emit(f"MOV {reg},#{sym.asm}")
        else:
            self.emit(f"MOV A,__bp")
            self.emit(f"ADD A,#{sym.off & 0xFF:03X}H")
            self.emit(f"MOV {reg},A")

    def addr_to_val(self, sym):
        """Put the address of a variable into R6:R7."""
        if sym.kind == "global":
            self.emit(f"MOV R6,#{sym.asm}")
        else:
            self.emit(f"MOV A,__bp")
            self.emit(f"ADD A,#{sym.off & 0xFF:03X}H")
            self.emit("MOV R6,A")
        self.emit("MOV R7,#0")

    def load_ind(self, reg, t):
        """R6:R7 = *(reg) with type t."""
        self.emit(f"MOV A,@{reg}")
        self.emit("MOV R6,A")
        if t.size == 2:
            self.emit(f"INC {reg}")
            self.emit(f"MOV A,@{reg}")
            self.emit("MOV R7,A")
        else:
            self.fix_char(t)

    def store_ind(self, reg, t):
        self.emit("MOV A,R6")
        self.emit(f"MOV @{reg},A")
        if t.size == 2:
            self.emit(f"INC {reg}")
            self.emit("MOV A,R7")
            self.emit(f"MOV @{reg},A")

    # ---------------- conversions ----------------
    def convert(self, frm, to, line, what="assignment"):
        """Check assignability and emit narrowing code (R6:R7 holds the value)."""
        if to.kind == "void":
            return
        if frm.kind == "void":
            raise CompileError(f"void value used in {what}", line)
        if is_int(to):
            if is_ptr(frm):
                raise CompileError(f"{what}: pointer converted to integer without a cast", line)
            if to.size == 1:
                self.fix_char(to)
            return
        if to.kind == "ptr":
            if is_int(frm):
                return "maybe-null"
            if is_ptr(frm) and not (same_type(to.base, frm.base) or to.base.kind == "void"
                                    or frm.base.kind == "void"):
                self.warnings.append(f"line {line}: {what} between incompatible pointer types "
                                     f"({frm!r} to {to!r})")
            return
        raise CompileError(f"cannot assign to type {to!r}", line)

    def check_null(self, frm, to, e, what):
        if to.kind == "ptr" and is_int(frm):
            v = const_value(e)
            if v != 0:
                raise CompileError(f"{what}: integer converted to pointer without a cast", e.line)

    # ---------------- expressions ----------------
    def is_simple(self, e):
        """Evaluating e touches only A, R0, R6, R7 (keeps R4:R5)."""
        if const_value(e) is not None:
            return True
        if e.kind == "id":
            s = self.lookup(e.name, e.line)
            return s.kind in ("global", "local", "param", "sfr", "sbit")
        if e.kind == "un" and e.op == "&" and e.e.kind == "id":
            return True
        return False

    def gen(self, e):
        """Evaluate e into R6 (low) : R7 (high). Returns its (decayed) type."""
        v = const_value(e)
        if v is not None:
            self.load_const(v)
            return const_type(e) or INT
        k = e.kind
        meth = getattr(self, "gen_" + k, None)
        if meth is None:
            raise CompileError(f"internal: cannot generate '{k}'", e.line)
        return meth(e)

    def gen_str(self, e):
        sym = self.string_literal(e.data, e.line)
        self.emit(f"MOV R6,#{sym.asm}")
        self.emit("MOV R7,#0")
        return ptr(CHAR)

    def string_literal(self, data, line):
        self.str_count += 1
        name = f"__str{self.str_count}"
        b = list(data) + [0]
        addr = self.alloc(len(b), line)
        sym = Sym(name, "global", T("array", base=CHAR, n=len(b)), addr=addr, asm=name)
        self.globals[name] = sym
        self.data_syms.append(sym)
        self.inits.append((addr, b))
        return sym

    def gen_id(self, e):
        s = self.lookup(e.name, e.line)
        if s.kind == "func":
            raise CompileError(f"function '{e.name}' used as a value (call it with ())", e.line)
        if s.kind == "sfr":
            self.emit(f"MOV R6,{s.addr:03X}H")
            self.emit("MOV R7,#0")
            return CHAR
        if s.kind == "sbit":
            self.emit(f"MOV C,{s.addr:03X}H")
            self.bool_from_carry()
            return CHAR
        if s.kind == "code":
            raise CompileError(f"code array '{e.name}' can only be read by indexing, e.g. {e.name}[i]",
                               e.line)
        if s.type.kind == "array":
            self.addr_to_val(s)
            return ptr(s.type.base)
        self.addr_to(s)
        self.load_ind("R0", s.type)
        return s.type

    def gen_sizeof_t(self, e):
        self.load_const(const_value(e))
        return UINT

    gen_sizeof_e = gen_sizeof_t

    def gen_cast(self, e):
        t = self.gen(e.e)
        to = e.type
        if to.kind == "void":
            return VOID
        if t.kind == "void":
            raise CompileError("cannot cast a void value", e.line)
        if is_int(to) and to.size == 1:
            self.fix_char(to)
        return to

    def gen_comma(self, e):
        self.gen(e.l)
        return self.gen(e.r)

    def gen_un(self, e):
        op = e.op
        if op == "&":
            return self.gen_addr_of(e)
        if op == "*":
            t = self.type_of(e)
            pt = self.gen(e.e)
            if pt.base.kind == "array":
                return t
            self.emit("MOV A,R6")
            self.emit("MOV R0,A")
            self.load_ind("R0", pt.base)
            return pt.base
        t = self.gen(e.e)
        if not is_int(t):
            raise CompileError(f"operator '{op}' needs an integer", e.line)
        rt = promote(t) if op != "!" else INT
        if op == "-":
            self.emit("CLR C")
            self.emit("CLR A")
            self.emit("SUBB A,R6")
            self.emit("MOV R6,A")
            self.emit("CLR A")
            self.emit("SUBB A,R7")
            self.emit("MOV R7,A")
        elif op == "~":
            self.emit("MOV A,R6")
            self.emit("CPL A")
            self.emit("MOV R6,A")
            self.emit("MOV A,R7")
            self.emit("CPL A")
            self.emit("MOV R7,A")
        elif op == "!":
            self.test_value()
            self.emit("ADD A,#0FFH")
            self.emit("CPL C")
            self.bool_from_carry()
        return rt

    def gen_addr_of(self, e):
        x = e.e
        if x.kind == "id":
            s = self.lookup(x.name, x.line)
            if s.kind in ("sfr", "sbit"):
                raise CompileError(f"cannot take the address of {s.kind} '{x.name}'", e.line)
            if s.kind == "code":
                raise CompileError(f"cannot take the address of code array '{x.name}'", e.line)
            if s.kind == "func":
                raise CompileError("function pointers are not supported", e.line)
            self.addr_to_val(s)
            return self.type_of(e)
        if x.kind == "un" and x.op == "*":
            t = self.gen(x.e)
            return t
        if x.kind == "index":
            self.gen_index_addr(x)
            return self.type_of(e)
        if x.kind == "str":
            return self.gen_str(x)
        raise CompileError("'&' needs a variable or array element", e.line)

    def gen_index_addr(self, e):
        """Address of a[i] into R6:R7; returns element type."""
        at = self.type_of(e.a, decay_arrays=False)
        a, i = e.a, e.i
        if not is_ptr(at):
            a, i = i, a          # i[a] is the same as a[i]
            at = self.type_of(a, decay_arrays=False)
        if at.kind == "array" and at.space == "code":
            raise CompileError("cannot take the address of a code array element", e.line)
        base = at.base
        self.gen_ptr_add(a, i, "+", decay(at), e.line)
        return base

    def scale_right(self, size):
        if size == 2:
            self.emit("MOV A,R6")
            self.emit("ADD A,R6")
            self.emit("MOV R6,A")
            self.emit("MOV A,R7")
            self.emit("ADDC A,R7")
            self.emit("MOV R7,A")
        elif size != 1:
            raise CompileError("internal: odd element size")

    def scale_left(self, size):
        if size == 2:
            self.emit("MOV A,R4")
            self.emit("ADD A,R4")
            self.emit("MOV R4,A")
            self.emit("MOV A,R5")
            self.emit("ADDC A,R5")
            self.emit("MOV R5,A")

    def gen_ptr_add(self, p, i, op, pt, line):
        """R6:R7 = p op i*size for pointer p and integer i."""
        size = pt.base.size if pt.base.kind != "void" else 1
        if size == 0:
            raise CompileError("pointer arithmetic on an incomplete type", line)
        iv = const_value(i)
        self.gen(p)
        if iv is not None:
            off = iv * size if op == "+" else -iv * size
            if off:
                self.emit("MOV A,R6")
                self.emit(f"ADD A,#{off & 0xFF:03X}H")
                self.emit("MOV R6,A")
                self.emit("MOV A,R7")
                self.emit(f"ADDC A,#{(off >> 8) & 0xFF:03X}H")
                self.emit("MOV R7,A")
            return pt
        if self.is_simple(i):
            self.move_to_left()
            self.gen(i)
        else:
            self.push_val()
            self.gen(i)
            self.pop_left()
        self.scale_right(size)
        self.arith_op(op)
        return pt

    def gen_index(self, e):
        at = self.type_of(e.a, decay_arrays=False)
        a, i = e.a, e.i
        if not is_ptr(at):
            a, i = i, a
            at = self.type_of(a, decay_arrays=False)
        if at.kind == "array" and at.space == "code":
            s = self.lookup(a.name, a.line)
            self.gen(i)
            self.scale_right(at.base.size)
            self.emit("MOV A,R6")
            self.emit(f"ADD A,#LOW({s.asm})")
            self.emit("MOV DPL,A")
            self.emit("MOV A,R7")
            self.emit(f"ADDC A,#HIGH({s.asm})")
            self.emit("MOV DPH,A")
            self.emit("CLR A")
            self.emit("MOVC A,@A+DPTR")
            self.emit("MOV R6,A")
            if at.base.size == 2:
                self.emit("MOV A,#1")
                self.emit("MOVC A,@A+DPTR")
                self.emit("MOV R7,A")
            else:
                self.fix_char(at.base)
            return at.base
        base = self.gen_index_addr(e)
        self.emit("MOV A,R6")
        self.emit("MOV R0,A")
        self.load_ind("R0", base)
        return base

    def arith_op(self, op):
        """R6:R7 = R4:R5 op R6:R7 for + - & | ^."""
        if op == "-":
            self.emit("MOV A,R4")
            self.emit("CLR C")
            self.emit("SUBB A,R6")
            self.emit("MOV R6,A")
            self.emit("MOV A,R5")
            self.emit("SUBB A,R7")
            self.emit("MOV R7,A")
            return
        ins = {"+": ("ADD", "ADDC"), "&": ("ANL", "ANL"), "|": ("ORL", "ORL"),
               "^": ("XRL", "XRL")}[op]
        self.emit("MOV A,R4")
        self.emit(f"{ins[0]} A,R6")
        self.emit("MOV R6,A")
        self.emit("MOV A,R5")
        self.emit(f"{ins[1]} A,R7")
        self.emit("MOV R7,A")

    def binop(self, op, lt, rt, line):
        """R6:R7 = R4:R5 op R6:R7 with C semantics. lt/rt: operand types."""
        if op in ("+", "-") and (is_ptr(lt) or is_ptr(rt)):
            if is_ptr(lt) and is_ptr(rt):
                if op != "-":
                    raise CompileError("cannot add two pointers", line)
                self.arith_op("-")
                if lt.base.size == 2:
                    self.emit("MOV A,R7")
                    self.emit("MOV C,ACC.7")
                    self.emit("RRC A")
                    self.emit("MOV R7,A")
                    self.emit("MOV A,R6")
                    self.emit("RRC A")
                    self.emit("MOV R6,A")
                return INT
            if is_ptr(lt):
                self.scale_right(lt.base.size if lt.base.kind != "void" else 1)
                self.arith_op(op)
                return decay(lt)
            if op == "-":
                raise CompileError("cannot subtract a pointer from an integer", line)
            self.scale_left(rt.base.size if rt.base.kind != "void" else 1)
            self.arith_op("+")
            return decay(rt)
        if op in ("<", ">", "<=", ">=", "==", "!="):
            if is_ptr(lt) or is_ptr(rt):
                signed = False
            else:
                signed = arith(lt, rt).signed
            self.compare(op, signed)
            return INT
        if not (is_int(lt) and is_int(rt)):
            raise CompileError(f"operator '{op}' needs integer operands", line)
        t = arith(lt, rt)
        if op in ("+", "-", "&", "|", "^"):
            self.arith_op(op)
        elif op == "*":
            self.runtime("__mul16")
        elif op == "/":
            self.runtime("__divs16" if t.signed else "__divu16")
        elif op == "%":
            self.runtime("__mods16" if t.signed else "__modu16")
        elif op == "<<":
            self.runtime("__shl16")
            return promote(lt)
        elif op == ">>":
            self.runtime("__sar16" if promote(lt).signed else "__shr16")
            return promote(lt)
        else:
            raise CompileError(f"internal: operator {op}", line)
        return t

    def cmp_flags(self, op, signed):
        """Compare R4:R5 with R6:R7. Returns ('A', true_when_zero) or ('C', True)."""
        if op in ("==", "!="):
            self.emit("MOV A,R4")
            self.emit("XRL A,R6")
            self.emit("MOV R2,A")
            self.emit("MOV A,R5")
            self.emit("XRL A,R7")
            self.emit("ORL A,R2")             # A = 0 exactly when equal
            return "A", op == "=="
        # a < b leaves carry = 1; the others swap operands and/or invert
        swap = op in (">", "<=")
        invert = op in ("<=", ">=")
        if swap:
            al, ah, bl, bh = "R6", "R7", "R4", "R5"
        else:
            al, ah, bl, bh = "R4", "R5", "R6", "R7"
        self.emit(f"MOV A,{al}")
        self.emit("CLR C")
        self.emit(f"SUBB A,{bl}")
        if signed:
            self.emit(f"MOV B,{bh}")
            self.emit("XRL B,#80H")
            self.emit(f"MOV A,{ah}")
            self.emit("XRL A,#80H")
            self.emit("SUBB A,B")
        else:
            self.emit(f"MOV A,{ah}")
            self.emit(f"SUBB A,{bh}")
        if invert:
            self.emit("CPL C")
        return "C", True

    def compare(self, op, signed):
        """R6:R7 = (R4:R5 op R6:R7) ? 1 : 0."""
        kind, sense = self.cmp_flags(op, signed)
        if kind == "A":
            self.emit("ADD A,#0FFH")          # C = (A != 0)
            if sense:
                self.emit("CPL C")
        self.bool_from_carry()

    def operands(self, e):
        """Left operand into R4:R5, right into R6:R7. Returns their types."""
        lt, rt = self.type_of(e.l), self.type_of(e.r)
        if lt.kind == "void" or rt.kind == "void":
            raise CompileError(f"void value used with operator '{e.op}'", e.line)
        if lt.kind == "array" or rt.kind == "array":
            raise CompileError("code arrays can only be read by indexing", e.line)
        self.gen(e.l)
        if self.is_simple(e.r):
            self.move_to_left()
            self.gen(e.r)
        else:
            self.push_val()
            self.gen(e.r)
            self.pop_left()
        return lt, rt

    def jump_cond(self, e, label, want):
        """Jump to label when the truth of e equals want; otherwise fall through."""
        c = const_value(e)
        if c is not None:
            if bool(c) == want:
                self.emit(f"LJMP {label}")
            return
        if e.kind == "un" and e.op == "!":
            return self.jump_cond(e.e, label, not want)
        if e.kind == "bin" and e.op in ("&&", "||"):
            if (e.op == "&&") != want:
                # && jumping on false, or || jumping on true: either side decides
                self.jump_cond(e.l, label, want)
                self.jump_cond(e.r, label, want)
            else:
                skip = self.new_label()
                self.jump_cond(e.l, skip, not want)
                self.jump_cond(e.r, label, want)
                self.label(skip)
            return
        if e.kind == "bin" and e.op in ("<", ">", "<=", ">=", "==", "!="):
            lt, rt = self.operands(e)
            signed = not (is_ptr(lt) or is_ptr(rt)) and arith(lt, rt).signed
            kind, sense = self.cmp_flags(e.op, signed)
            if kind == "A":
                jump_on_zero = (sense == want)
                self.emit("JNZ $+5" if jump_on_zero else "JZ $+5")
            else:
                self.emit("JNC $+5" if want else "JC $+5")
            self.emit(f"LJMP {label}")
            return
        t = self.gen(e)
        if t.kind == "void":
            raise CompileError("void value used as a condition", e.line)
        self.test_value()
        self.emit("JZ $+5" if want else "JNZ $+5")
        self.emit(f"LJMP {label}")

    def gen_bin(self, e):
        op = e.op
        if op in ("&&", "||"):
            false, end = self.new_label(), self.new_label()
            self.jump_cond(e, false, False)
            self.load_const(1)
            self.emit(f"LJMP {end}")
            self.label(false)
            self.load_const(0)
            self.label(end)
            return INT
        lt, rt = self.type_of(e.l), self.type_of(e.r)
        if op in ("+", "-") and is_ptr(lt) and is_int(rt) and lt.kind != "array":
            return self.gen_ptr_add(e.l, e.r, op, decay(lt), e.line)
        lt, rt = self.operands(e)
        return self.binop(op, lt, rt, e.line)

    def gen_cond(self, e):
        t = self.type_of(e)
        els, end = self.new_label(), self.new_label()
        c = const_value(e.c)
        if c is not None:
            at = self.gen(e.a if c else e.b)
            return t
        self.jump_cond(e.c, els, False)
        at = self.gen(e.a)
        self.emit(f"LJMP {end}")
        self.label(els)
        bt = self.gen(e.b)
        self.label(end)
        return t

    # ---- lvalues ----
    def lvalue(self, e, what):
        """Classify an lvalue without generating code."""
        if e.kind == "id":
            s = self.lookup(e.name, e.line)
            if s.kind == "func":
                raise CompileError(f"cannot {what} function '{e.name}'", e.line)
            if s.kind == "code":
                raise CompileError(f"cannot {what} code array '{e.name}': it is read-only", e.line)
            if s.kind in ("sfr", "sbit"):
                return LV(s.kind, CHAR, s)
            if s.type.kind == "array":
                raise CompileError(f"cannot {what} array '{e.name}' as a whole", e.line)
            return LV("var", s.type, s)
        if e.kind == "un" and e.op == "*":
            t = self.type_of(e)
            if t.kind in ("array", "void"):
                raise CompileError(f"cannot {what} this expression", e.line)
            return LV("mem", t)
        if e.kind == "index":
            at = self.type_of(e.a, decay_arrays=False)
            if at.kind == "array" and at.space == "code" or (
                    not is_ptr(at) and self.type_of(e.i, False).kind == "array"
                    and self.type_of(e.i, False).space == "code"):
                raise CompileError(f"cannot {what} an element of a code array: it is read-only", e.line)
            return LV("mem", self.type_of(e))
        raise CompileError(f"cannot {what} this expression (it is not a variable)", e.line)

    def lv_prepare(self, lv, e):
        """For mem lvalues: compute the address and push it."""
        if lv.kind == "mem":
            if e.kind == "index":
                self.gen_index_addr(e)
            else:
                self.gen(e.e)
            self.emit("PUSH AR6")

    def lv_load(self, lv):
        """Load the current value (address already pushed for mem)."""
        if lv.kind == "var":
            self.addr_to(lv.sym)
            self.load_ind("R0", lv.type)
        elif lv.kind == "mem":
            self.emit("MOV A,R6")
            self.emit("MOV R0,A")
            self.load_ind("R0", lv.type)
        elif lv.kind == "sfr":
            self.emit(f"MOV R6,{lv.sym.addr:03X}H")
            self.emit("MOV R7,#0")
        elif lv.kind == "sbit":
            self.emit(f"MOV C,{lv.sym.addr:03X}H")
            self.bool_from_carry()

    def lv_store(self, lv):
        """Store R6:R7 (address popped for mem). Leaves the stored value in R6:R7."""
        if lv.kind == "var":
            self.addr_to(lv.sym)
            self.store_ind("R0", lv.type)
        elif lv.kind == "mem":
            self.emit("POP AR1")
            self.store_ind("R1", lv.type)
        elif lv.kind == "sfr":
            self.emit(f"MOV {lv.sym.addr:03X}H,R6")
            self.emit("MOV R7,#0")
            return
        elif lv.kind == "sbit":
            self.test_value()
            self.emit("ADD A,#0FFH")
            self.emit(f"MOV {lv.sym.addr:03X}H,C")
            self.bool_from_carry()
            return
        self.fix_char(lv.type)

    def gen_assign(self, e):
        op = e.op
        lv = self.lvalue(e.l, "assign to")
        rt = self.type_of(e.r)
        if rt.kind == "array":
            raise CompileError("code arrays can only be read by indexing", e.line)
        if op == "=":
            self.check_null(rt, lv.type, e.r, "assignment")
            if lv.kind == "mem":
                self.lv_prepare(lv, e.l)
            self.gen(e.r)
            self.convert(rt, lv.type, e.line)
            self.lv_store(lv)
            return lv.type
        bop = op[:-1]
        lt = lv.type
        if bop in ("+", "-") and is_ptr(lt):
            if not is_int(rt):
                raise CompileError(f"'{op}' on a pointer needs an integer", e.line)
        elif not (is_int(lt) and is_int(rt)):
            raise CompileError(f"'{op}' needs integer operands", e.line)
        self.lv_prepare(lv, e.l)
        self.lv_load(lv)
        if self.is_simple(e.r):
            self.move_to_left()
            self.gen(e.r)
        else:
            self.push_val()
            self.gen(e.r)
            self.pop_left()
        res = self.binop(bop, lt, rt, e.line)
        self.convert(res, lt, e.line)
        self.lv_store(lv)
        return lt

    def gen_incdec(self, e, post):
        lv = self.lvalue(e.e, "increment or decrement")
        t = lv.type
        if lv.kind == "sbit":
            raise CompileError("++/-- cannot be used on an sbit", e.line)
        if not is_scalar(t):
            raise CompileError("++/-- needs a number or pointer", e.line)
        step = t.base.size if t.kind == "ptr" else 1
        if e.op == "--":
            step = -step
        self.lv_prepare(lv, e.e)
        self.lv_load(lv)
        # R4:R5 = old + step
        self.emit("MOV A,R6")
        self.emit(f"ADD A,#{step & 0xFF:03X}H")
        self.emit("MOV R4,A")
        self.emit("MOV A,R7")
        self.emit(f"ADDC A,#{(step >> 8) & 0xFF:03X}H")
        self.emit("MOV R5,A")
        # swap so R6:R7 = new, R4:R5 = old
        self.emit("MOV A,R4")
        self.emit("XCH A,R6")
        self.emit("MOV R4,A")
        self.emit("MOV A,R5")
        self.emit("XCH A,R7")
        self.emit("MOV R5,A")
        self.lv_store(lv)
        if post:
            self.emit("MOV A,R4")
            self.emit("MOV R6,A")
            self.emit("MOV A,R5")
            self.emit("MOV R7,A")
        return t

    def gen_pre(self, e):
        return self.gen_incdec(e, post=False)

    def gen_post(self, e):
        return self.gen_incdec(e, post=True)

    def gen_call(self, e):
        s = self.lookup(e.name, e.line)
        if s.kind != "func":
            raise CompileError(f"'{e.name}' is not a function", e.line)
        ft = s.type
        if s.irq is not None:
            raise CompileError(f"interrupt function '{e.name}' cannot be called directly", e.line)
        if len(e.args) != len(ft.params):
            raise CompileError(f"function '{e.name}' takes {len(ft.params)} argument(s), "
                               f"{len(e.args)} given", e.line)
        for a, pt in reversed(list(zip(e.args, ft.params))):
            at = self.type_of(a)
            if at.kind == "array":
                raise CompileError("code arrays cannot be passed to functions", a.line)
            self.check_null(at, pt, a, f"argument of '{e.name}'")
            self.gen(a)
            self.convert(at, pt, a.line, f"argument of '{e.name}'")
            self.push_val()
        self.emit(f"LCALL {s.asm}")
        n = 2 * len(e.args)
        if n:
            self.emit("MOV A,SP")
            self.emit(f"ADD A,#{(-n) & 0xFF:03X}H")
            self.emit("MOV SP,A")
        return ft.ret

    # ---------------- statements ----------------
    def src_comment(self, line):
        if line and 0 < line <= len(self.src):
            self.comment(f"{line}: {self.src[line - 1].strip()}")

    def stmt(self, s):
        k = s.kind
        if k not in ("block", "case", "default", "empty", "decls"):
            self.src_comment(s.line)
        getattr(self, "st_" + k)(s)

    def st_empty(self, s):
        pass

    def st_block(self, s):
        self.scopes.append({})
        for it in s.items:
            self.stmt(it)
        self.scopes.pop()

    def st_expr(self, s):
        self.gen(s.e)

    def st_if(self, s):
        c = const_value(s.cond)
        if c is not None:
            if c:
                self.stmt(s.then)
            elif s.els:
                self.stmt(s.els)
            return
        els, end = self.new_label(), self.new_label()
        self.jump_cond(s.cond, els, False)
        self.stmt(s.then)
        if s.els:
            self.emit(f"LJMP {end}")
            self.label(els)
            self.stmt(s.els)
            self.label(end)
        else:
            self.label(els)

    def st_while(self, s):
        top, end = self.new_label(), self.new_label()
        self.label(top)
        self.jump_cond(s.cond, end, False)
        self.loop_stack.append((end, top))
        self.stmt(s.body)
        self.loop_stack.pop()
        self.emit(f"LJMP {top}")
        self.label(end)

    def st_do(self, s):
        top, cont, end = self.new_label(), self.new_label(), self.new_label()
        self.label(top)
        self.loop_stack.append((end, cont))
        self.stmt(s.body)
        self.loop_stack.pop()
        self.label(cont)
        self.jump_cond(s.cond, top, True)
        self.label(end)

    def st_for(self, s):
        self.scopes.append({})
        if s.init:
            self.stmt(s.init)
        top, cont, end = self.new_label(), self.new_label(), self.new_label()
        self.label(top)
        if s.cond is not None:
            self.jump_cond(s.cond, end, False)
        self.loop_stack.append((end, cont))
        self.stmt(s.body)
        self.loop_stack.pop()
        self.label(cont)
        if s.step is not None:
            self.gen(s.step)
        self.emit(f"LJMP {top}")
        self.label(end)
        self.scopes.pop()

    def st_break(self, s):
        if not self.loop_stack:
            raise CompileError("'break' outside a loop or switch", s.line)
        self.emit(f"LJMP {self.loop_stack[-1][0]}")

    def st_continue(self, s):
        for brk, cont in reversed(self.loop_stack):
            if cont is not None:
                self.emit(f"LJMP {cont}")
                return
        raise CompileError("'continue' outside a loop", s.line)

    def st_return(self, s):
        rt = self.func.type.ret
        if s.e is None:
            if rt.kind != "void":
                raise CompileError(f"function '{self.func.name}' must return a value", s.line)
        else:
            if rt.kind == "void":
                et = self.type_of(s.e)
                if et.kind != "void":
                    raise CompileError(f"void function '{self.func.name}' cannot return a value",
                                       s.line)
                self.gen(s.e)
            else:
                et = self.type_of(s.e)
                self.check_null(et, rt, s.e, "return")
                self.gen(s.e)
                self.convert(et, rt, s.line, "return")
        self.emit(f"LJMP {self.func.ret_label}")

    def st_switch(self, s):
        t = self.type_of(s.e)
        if not is_int(t):
            raise CompileError("switch needs an integer expression", s.line)
        end = self.new_label()
        cases, default = [], None
        seen = set()

        def collect(n):
            nonlocal default
            if n is None:
                return
            if n.kind == "case":
                v = const_value(n.e)
                if v is None:
                    raise CompileError("case label must be a constant", n.line)
                v &= 0xFFFF
                if v in seen:
                    raise CompileError(f"duplicate case value {v}", n.line)
                seen.add(v)
                n.label = self.new_label()
                cases.append((v, n.label))
            elif n.kind == "default":
                if default:
                    raise CompileError("more than one default label", n.line)
                n.label = self.new_label()
                default = n.label
            elif n.kind == "switch":
                return
            for f in ("then", "els", "body"):
                collect(getattr(n, f, None))
            for it in getattr(n, "items", []) if n.kind == "block" else []:
                collect(it)

        collect(s.body)
        self.gen(s.e)
        for v, lab in cases:
            nxt = self.new_label()
            self.emit("MOV A,R6")
            self.emit(f"XRL A,#{v & 0xFF:03X}H")
            self.emit("JNZ " + nxt)
            self.emit("MOV A,R7")
            self.emit(f"XRL A,#{v >> 8:03X}H")
            self.emit("JNZ " + nxt)
            self.emit(f"LJMP {lab}")
            self.label(nxt)
        self.emit(f"LJMP {default or end}")
        self.loop_stack.append((end, None))
        self.stmt(s.body)
        self.loop_stack.pop()
        self.label(end)

    def st_case(self, s):
        if not hasattr(s, "label"):
            raise CompileError("'case' outside a switch", s.line)
        self.label(s.label)

    def st_default(self, s):
        if not hasattr(s, "label"):
            raise CompileError("'default' outside a switch", s.line)
        self.label(s.label)

    def st_decls(self, s):
        for d in s.items:
            if d.kind == "proto":
                self.declare_func(d)
            else:
                self.local_var(d)

    # ---------------- declarations ----------------
    def array_size(self, t, init, line):
        if t.kind != "array":
            return t
        n = t.n
        if n is not None and not isinstance(n, int):
            v = const_value(n)
            if v is None or v <= 0:
                raise CompileError("array size must be a positive constant", line)
            n = v
        if n is None:
            if init is None:
                raise CompileError("array size missing", line)
            if init.kind == "str":
                n = len(init.data) + 1
            elif init.kind == "init_list":
                n = len(init.items)
            else:
                raise CompileError("array needs a { } or string initializer", line)
        return T("array", base=t.base, n=n, space=t.space)

    def init_bytes(self, t, init, line, allow_addr=True):
        """Bytes for a constant initializer of a global/code object."""
        def scalar(e, st):
            if st.kind == "ptr":
                if e.kind == "str":
                    if not allow_addr:
                        raise CompileError("strings cannot be stored in code-array elements", line)
                    a = self.string_literal(e.data, line).addr
                    return [a & 0xFF, 0]
                if e.kind == "un" and e.op == "&" and e.e.kind == "id":
                    s = self.lookup(e.e.name, e.line)
                    if s.kind == "global":
                        return [s.addr & 0xFF, 0]
                if e.kind == "id":
                    s = self.lookup(e.name, e.line)
                    if s.kind == "global" and s.type.kind == "array":
                        return [s.addr & 0xFF, 0]
            v = const_value(e)
            if v is None:
                raise CompileError("global initializer must be a constant", e.line)
            if st.kind == "ptr" and v != 0:
                raise CompileError("integer converted to pointer without a cast", e.line)
            v &= 0xFFFF
            return [v & 0xFF] if st.size == 1 else [v & 0xFF, v >> 8]

        if t.kind == "array":
            out = []
            if init.kind == "str":
                if t.base.size != 1:
                    raise CompileError("string initializer needs a char array", line)
                data = list(init.data) + [0]
                if len(data) > t.n + 1 or (len(data) == t.n + 1 and False):
                    pass
                if len(init.data) > t.n:
                    raise CompileError("string is longer than the array", line)
                data = data[:t.n]
                out = data + [0] * (t.n - len(data))
                return out
            if init.kind != "init_list":
                raise CompileError("array needs a { } or string initializer", line)
            if len(init.items) > t.n:
                raise CompileError("too many initializers for the array", line)
            for it in init.items:
                out += scalar(it, t.base)
            out += [0] * (t.size - len(out))
            return out
        if init.kind == "init_list":
            if len(init.items) != 1:
                raise CompileError("scalar initializer needs one value", line)
            init = init.items[0]
        return scalar(init, t)

    def global_var(self, d):
        spec = d.spec
        name, line = d.name, d.line
        if spec["kind"] in ("sfr", "sbit"):
            self.sfr_decl(d)
            return
        t = d.type
        if t.kind == "void":
            raise CompileError(f"variable '{name}' cannot have type void", line)
        t = self.array_size(t, d.init, line)
        if spec["space"] == "code":
            if t.kind != "array":
                raise CompileError("'code' is supported only for arrays", line)
            if d.init is None:
                raise CompileError(f"code array '{name}' needs an initializer", line)
            t.space = "code"
            label = self.asm_name(name)
            data = self.init_bytes(t, d.init, line, allow_addr=False)
            self.define_global(name, Sym(name, "code", t, asm=label), line)
            self.data.append((label, data, name))
            return
        if spec["storage"] == "extern":
            if name in self.globals:
                return
            raise CompileError("extern declarations are not supported (single-file compiler)", line)
        if name in self.globals:
            old = self.globals[name]
            raise CompileError(f"'{name}' is already defined", line)
        addr = self.alloc(t.size, line)
        sym = Sym(name, "global", t, addr=addr, asm=self.asm_name(name))
        self.define_global(name, sym, line)
        self.data_syms.append(sym)
        if d.init is not None:
            b = self.init_bytes(t, d.init, line)
            if any(b):
                self.inits.append((addr, b))

    def define_global(self, name, sym, line):
        if name in self.globals:
            raise CompileError(f"'{name}' is already defined", line)
        self.globals[name] = sym

    def sfr_decl(self, d):
        spec, name, line = d.spec, d.name, d.line
        kind = spec["kind"]
        if spec["at"] is not None:
            v = const_value(spec["at"])
        elif d.init is not None:
            e = d.init
            if kind == "sbit" and e.kind == "bin" and e.op == "^" and e.l.kind == "id":
                s = self.lookup(e.l.name, e.line)
                if s.kind != "sfr":
                    raise CompileError(f"'{e.l.name}' is not an sfr", e.line)
                b = const_value(e.r)
                if b is None or not 0 <= b <= 7:
                    raise CompileError("bit number must be 0-7", e.line)
                if s.addr % 8:
                    raise CompileError(f"sfr '{e.l.name}' is not bit-addressable", e.line)
                v = s.addr + b
            else:
                v = const_value(e)
        else:
            raise CompileError(f"{kind} '{name}' needs an address", line)
        if v is None:
            raise CompileError(f"{kind} address must be a constant", line)
        if kind == "sfr" and not 0x80 <= v <= 0xFF:
            raise CompileError(f"sfr address 0x{v:X} must be 0x80-0xFF", line)
        if kind == "sbit" and not 0 <= v <= 0xFF:
            raise CompileError(f"sbit address 0x{v:X} out of range", line)
        if name in self.globals:
            old = self.globals[name]
            if old.kind == kind and old.addr == v:
                return
            raise CompileError(f"'{name}' is already defined", line)
        self.globals[name] = Sym(name, kind, CHAR, addr=v)

    def declare_func(self, d):
        name, t, line = d.name, d.type, d.line
        if t.ret.kind == "array":
            raise CompileError("functions cannot return arrays", line)
        if name in self.globals:
            s = self.globals[name]
            if s.kind != "func":
                raise CompileError(f"'{name}' is already defined as a variable", line)
            if len(s.type.params) != len(t.params) or not same_type(s.type.ret, t.ret):
                raise CompileError(f"conflicting declaration of function '{name}'", line)
            return s
        s = Sym(name, "func", t, asm=self.asm_name(name), irq=d.irq, defined=False, line=line)
        self.globals[name] = s
        return s

    def local_var(self, d):
        spec, name, line = d.spec, d.name, d.line
        if spec["kind"] in ("sfr", "sbit"):
            raise CompileError(f"{spec['kind']} must be declared outside functions", line)
        t = d.type
        if t.kind == "void":
            raise CompileError(f"variable '{name}' cannot have type void", line)
        t = self.array_size(t, d.init, line)
        scope = self.scopes[-1]
        if name in scope:
            raise CompileError(f"'{name}' is already declared in this block", line)
        if spec["space"] == "code" or spec["storage"] == "static":
            # static locals and local code arrays live like globals, under a unique name
            self.static_count += 1
            gname = f"_s{self.static_count}_{name}"
            d2 = N("var", line, name=gname, type=t, init=d.init, spec=spec)
            self.global_var(d2)
            sym = self.globals.pop(gname)
            scope[name] = sym
            return
        off = self.func.frame + 1
        self.func.frame += t.size
        sym = Sym(name, "local", t, off=off)
        scope[name] = sym
        if d.init is None:
            return
        self.src_comment(line)
        if t.kind == "array":
            if d.init.kind == "str":
                data = self.init_bytes(t, d.init, line)
                items = [N("num", line, val=b, type=INT) for b in data]
            elif d.init.kind == "init_list":
                if len(d.init.items) > t.n:
                    raise CompileError("too many initializers for the array", line)
                items = list(d.init.items) + [N("num", line, val=0, type=INT)] * (t.n - len(d.init.items))
            else:
                raise CompileError("array needs a { } or string initializer", line)
            for i, it in enumerate(items):
                et = self.type_of(it)
                self.check_null(et, t.base, it, "initializer")
                self.gen(it)
                self.convert(et, t.base, line, "initializer")
                self.emit(f"MOV A,__bp")
                self.emit(f"ADD A,#{(off + i * t.base.size) & 0xFF:03X}H")
                self.emit("MOV R0,A")
                self.store_ind("R0", t.base)
            return
        init = d.init
        if init.kind == "init_list":
            if len(init.items) != 1:
                raise CompileError("scalar initializer needs one value", line)
            init = init.items[0]
        it = self.type_of(init)
        self.check_null(it, t, init, "initializer")
        self.gen(init)
        self.convert(it, t, line, "initializer")
        self.addr_to(sym)
        self.store_ind("R0", t)

    def function(self, f):
        s = self.declare_func(N("proto", f.line, name=f.name, type=f.type, irq=f.irq))
        if s.defined:
            raise CompileError(f"function '{f.name}' is defined twice", f.line)
        if f.irq is not None:
            s.irq = f.irq
        s.defined = True
        if f.irq is not None:
            if not 0 <= f.irq <= 7:
                raise CompileError("interrupt number must be 0-7", f.line)
            if f.type.params or f.type.ret.kind != "void":
                raise CompileError("an interrupt function must be 'void name(void)'", f.line)
            if f.irq in self.isrs:
                raise CompileError(f"interrupt {f.irq} already has a handler", f.line)
            self.isrs[f.irq] = s.asm
        self.func = s
        s.frame = 0
        s.ret_label = s.asm + "_ret"
        scope = {}
        for i, (pn, pt) in enumerate(zip(f.pnames, f.type.params)):
            if pn is None:
                raise CompileError("parameter name missing in function definition", f.line)
            if pn in scope:
                raise CompileError(f"duplicate parameter '{pn}'", f.line)
            # param i: low byte at bp-4-2i (char params use the low byte)
            scope[pn] = Sym(pn, "param", pt, off=-4 - 2 * i)
        self.scopes = [scope]
        self.out.append("")
        self.comment(f"---- {f.type.ret!r} {f.name}() ----")
        self.label(s.asm)
        if f.irq is not None:
            for r in ("ACC", "B", "DPL", "DPH", "PSW"):
                self.emit(f"PUSH {r}")
            self.emit("MOV PSW,#0")
            for r in range(8):
                self.emit(f"PUSH {r:02X}H")
        self.emit(f"PUSH __bp")
        self.emit(f"MOV __bp,SP")
        frame_mark = len(self.out)
        self.st_block(f.body)
        self.label(s.ret_label)
        self.emit(f"MOV SP,__bp")
        self.emit(f"POP __bp")
        if f.irq is not None:
            for r in range(7, -1, -1):
                self.emit(f"POP {r:02X}H")
            for r in ("PSW", "DPH", "DPL", "B", "ACC"):
                self.emit(f"POP {r}")
            self.emit("RETI")
        else:
            self.emit("RET")
        if s.frame:
            self.out[frame_mark:frame_mark] = [
                "\tMOV A,SP", f"\tADD A,#{s.frame & 0xFF:03X}H", "\tMOV SP,A"]
        self.scopes = []
        self.func = None

    # ---------------- whole program ----------------
    def program(self, items):
        for it in items:
            if it.kind == "proto":
                self.declare_func(it)
            elif it.kind == "var":
                self.global_var(it)
            elif it.kind == "func":
                self.function(it)
        main = self.globals.get("main")
        if not main or main.kind != "func" or not main.defined:
            raise CompileError("no main() function")
        if main.type.params:
            raise CompileError("main() must not take parameters")
        for name, s in self.globals.items():
            if s.kind == "func" and not s.defined:
                raise CompileError(f"function '{name}' is declared but never defined", s.line)
        return self.assemble_output()

    def assemble_output(self):
        stack = self.next_addr
        free = self.ram_size - stack
        used = f"globals 09H-{stack - 1:02X}H" if stack > self.DATA_START else "globals: none"
        lines = ["; generated by c51.py", f"; RAM: {used}, stack from {stack:02X}H "
                 f"({free} bytes free of {self.ram_size})", "",
                 f"__bp\tEQU\t{self.BP:02X}H"]
        for s in self.data_syms:
            lines.append(f"{s.asm}\tEQU\t{s.addr:03X}H\t; {s.type!r} {s.name}")
        lines += ["", "\tORG\t0000H", "\tLJMP\t__start"]
        for irq in sorted(self.isrs):
            lines += [f"\tORG\t{irq * 8 + 3:04X}H", f"\tLJMP\t{self.isrs[irq]}"]
        lines += ["", "\tORG\t0040H" if self.isrs else "\tORG\t0030H", "__start:",
                  f"\tMOV\tR0,#{self.ram_size - 1:03X}H", "\tCLR\tA",
                  "__clear:", "\tMOV\t@R0,A", "\tDJNZ\tR0,__clear",
                  f"\tMOV\tSP,#{stack - 1:03X}H"]
        for addr, data in sorted(self.inits):
            lines.append(f"\tMOV\tR0,#{addr:03X}H")
            for j, b in enumerate(data):
                if j:
                    lines.append("\tINC\tR0")
                if b:
                    lines.append(f"\tMOV\t@R0,#{b:03X}H")
        lines += ["\tLCALL\t_main", "__halt:", "\tSJMP\t__halt"]
        lines += self.out
        for name in sorted(self.used_runtime):
            lines += RUNTIME[name].split("\n")
        for label, data, cname in self.data:
            lines.append("")
            lines.append(f"; code array {cname}")
            lines.append(f"{label}:")
            for j in range(0, len(data), 16):
                lines.append("\tDB\t" + ",".join(f"{b:03X}H" for b in data[j:j + 16]))
        lines += ["", "\tEND", ""]
        return "\n".join(lines)


# ==========================================================================
# Driver
# ==========================================================================

def compile_c(source, filename="<input>", ram_size=256, defines=None):
    """Compile C source text; returns (asm_text, warnings)."""
    pp = Preprocessor(["__C51__"] + list(defines or []))
    toks = pp.run(source, filename)
    ast = Parser(toks).translation_unit()
    cg = CodeGen(ram_size, source.split("\n"))
    asm = cg.program(ast)
    return asm, cg.warnings


def main(argv=None):
    ap = argparse.ArgumentParser(description="C compiler for the 8051 (uses asm51.py)")
    ap.add_argument("source", help="C source file")
    ap.add_argument("-o", "--output", help="output .hex file (default: <source>.hex)")
    ap.add_argument("-S", action="store_true", help="stop after writing the .asm file")
    ap.add_argument("-l", "--listing", action="store_true", help="also write an asm51 listing")
    ap.add_argument("-D", action="append", default=[], metavar="NAME[=VALUE]",
                    help="define a preprocessor macro")
    ap.add_argument("--ram", type=int, default=256, choices=(128, 256),
                    help="internal RAM size: 256 (8052, default) or 128 (8051)")
    ap.add_argument("--run", action="store_true", help="run the program in sim51 afterwards")
    ap.add_argument("--max-cycles", type=int, default=5_000_000,
                    help="cycle limit for --run (default 5,000,000)")
    ap.add_argument("--ports", action="store_true", help="with --run: show writes to P0-P3")
    args = ap.parse_args(argv)

    try:
        with open(args.source, encoding="latin-1") as f:
            src = f.read()
    except OSError as e:
        print(f"c51: cannot read {args.source}: {e}", file=sys.stderr)
        return 2
    src_lines = src.split("\n")
    try:
        asm_text, warnings = compile_c(src, args.source, args.ram, args.D)
    except CompileError as e:
        loc = f"{args.source}:{e.line}: " if e.line else f"{args.source}: "
        print(f"{loc}error: {e.msg}", file=sys.stderr)
        if e.line and 0 < e.line <= len(src_lines):
            print(f"    {src_lines[e.line - 1].strip()}", file=sys.stderr)
        return 1
    for w in warnings:
        print(f"{args.source}: warning: {w}", file=sys.stderr)

    base = os.path.splitext(args.source)[0]
    asm_name = base + ".asm"
    with open(asm_name, "w") as f:
        f.write(asm_text)
    if args.S:
        print(f"c51: {args.source} -> {asm_name}")
        return 0

    import asm51
    a = asm51.Assembler()
    if not a.assemble(asm_text.split("\n")):
        print("c51: internal error, the generated assembly did not assemble:", file=sys.stderr)
        for e in a.errors:
            print("  " + e, file=sys.stderr)
        return 3
    hex_name = args.output or base + ".hex"
    with open(hex_name, "w") as f:
        f.write(a.intel_hex())
    msg = f"c51: {args.source} -> {asm_name} -> {hex_name} ({len(a.memory)} bytes of code)"
    if args.listing:
        with open(base + ".lst", "w") as f:
            f.write(a.listing_text(asm_name))
        msg += f", listing {base}.lst"
    print(msg)

    if args.run:
        import sim51
        cpu = sim51.CPU(sim51.load_hex(hex_name)[0])
        cpu.out = lambda ch: (sys.stdout.write(chr(ch)), sys.stdout.flush())
        print("---- sim51 output ----")
        result = cpu.run(args.max_cycles)
        if args.ports:
            print()
            names = {0x80: "P0", 0x90: "P1", 0xA0: "P2", 0xB0: "P3"}
            for cyc, port, v in cpu.port_log[:200]:
                print(f"  cycle {cyc:>9} ({cyc * 12 / 11059.2:9.2f} ms): {names[port]} = {v:02X}h")
            if len(cpu.port_log) > 200:
                print(f"  ... {len(cpu.port_log) - 200} more port writes")
        print(f"\n---- {'program ended' if result == 'halt' else 'cycle limit reached'} after "
              f"{cpu.cycles} machine cycles ({cpu.cycles * 12 / 11059.2:.1f} ms at 11.0592 MHz) ----")
    return 0


if __name__ == "__main__":
    sys.exit(main())
