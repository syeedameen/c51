"""
Author: SYEED MOHD AMEEN 
email:  syeedmohdameen@gmail.com
Dated:  09.12.2026

sim51.py - instruction-level simulator for the Intel 8051/8052.

Loads an Intel HEX file and runs it until the program jumps to itself
(for example "SJMP $", which is how c51 programs end after main returns),
or until a cycle limit is reached.

Modelled: all 255 opcodes, 256 bytes internal RAM (8052), SFRs, 64 KB code,
64 KB external RAM, register banks, flags (CY AC OV P), machine-cycle count.
Serial port: a byte written to SBUF is printed to the console and TI is set
at once. Timers 0 and 1 (modes 0, 1 and 2, counting machine cycles) and the
timer and serial interrupts are simulated, with one priority level.
External interrupts, counter mode and the GATE bit are not.

Usage:
    python3 sim51.py program.hex                 run, print serial output
    python3 sim51.py program.hex --trace         also print every instruction
    python3 sim51.py program.hex --max-cycles N  stop after N machine cycles
    python3 sim51.py program.hex --dump          print RAM and registers at the end
"""

import argparse
import sys

ACC, B, PSW, SP, DPL, DPH, SBUF, SCON, P0, P1, P2, P3 = (
    0xE0, 0xF0, 0xD0, 0x81, 0x82, 0x83, 0x99, 0x98, 0x80, 0x90, 0xA0, 0xB0)

# Machine cycles per opcode (12-clock 8051)
CYCLES = [1] * 256
for _op in (list(range(0x01, 0x100, 0x20)) + list(range(0x11, 0x100, 0x20)) +   # AJMP / ACALL
            [0x02, 0x12, 0x80, 0x73, 0x22, 0x32, 0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70,
             0x83, 0x93, 0xE0, 0xE2, 0xE3, 0xF0, 0xF2, 0xF3, 0xA3, 0x90, 0xC0, 0xD0,
             0x85, 0x75, 0x86, 0x87, 0xA6, 0xA7, 0x53, 0x43, 0x63, 0x82, 0x72, 0xB0, 0xA0,
             0x92, 0xD5] + list(range(0xB4, 0xC0)) + list(range(0xD8, 0xE0)) +
            list(range(0x88, 0x90)) + list(range(0xA8, 0xB0))):
    CYCLES[_op] = 2
CYCLES[0xA4] = CYCLES[0x84] = 4


class SimError(Exception):
    pass


def load_hex(path):
    code = bytearray(65536)
    used = 0
    with open(path) as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            if not line.startswith(":"):
                raise SimError(f"{path}:{n}: not an Intel HEX record")
            rec = bytes.fromhex(line[1:])
            if sum(rec) & 0xFF:
                raise SimError(f"{path}:{n}: bad checksum")
            length, addr, rtype = rec[0], (rec[1] << 8) | rec[2], rec[3]
            if rtype == 0:
                code[addr:addr + length] = rec[4:4 + length]
                used += length
            elif rtype == 1:
                break
    return code, used


class CPU:
    def __init__(self, code):
        self.code = code
        self.iram = bytearray(256)
        self.sfr = bytearray(256)          # index = SFR address (0x80-0xFF)
        self.xram = bytearray(65536)
        self.pc = 0
        self.cycles = 0
        self.serial = []
        self.out = None                    # callable for serial chars
        self.port_log = []
        self.in_isr = False
        self.after_reti = False
        self.irq_count = 0
        self.reset()

    def reset(self):
        self.pc = 0
        self.sfr[SP] = 0x07
        for p in (P0, P1, P2, P3):
            self.sfr[p] = 0xFF

    # ---------- memory ----------
    def rd_dir(self, a):
        return self.iram[a] if a < 0x80 else self.sfr[a]

    def wr_dir(self, a, v):
        v &= 0xFF
        if a < 0x80:
            self.iram[a] = v
        else:
            self.sfr[a] = v
            if a == SBUF:
                self.serial.append(v)
                if self.out:
                    self.out(v)
                self.sfr[SCON] |= 0x02     # TI: transmission finished at once
            elif a in (P0, P1, P2, P3):
                self.port_log.append((self.cycles, a, v))

    def rd_ind(self, a):
        return self.iram[a & 0xFF]

    def wr_ind(self, a, v):
        self.iram[a & 0xFF] = v & 0xFF

    @property
    def a(self):
        return self.sfr[ACC]

    @a.setter
    def a(self, v):
        self.sfr[ACC] = v & 0xFF

    def reg_addr(self, n):
        return ((self.sfr[PSW] >> 3) & 3) * 8 + n

    def r(self, n):
        return self.iram[self.reg_addr(n)]

    def set_r(self, n, v):
        self.iram[self.reg_addr(n)] = v & 0xFF

    @property
    def cy(self):
        return self.sfr[PSW] >> 7

    @cy.setter
    def cy(self, v):
        self.sfr[PSW] = (self.sfr[PSW] & 0x7F) | (0x80 if v else 0)

    def set_flags(self, cy=None, ac=None, ov=None):
        p = self.sfr[PSW]
        if cy is not None:
            p = (p & 0x7F) | (0x80 if cy else 0)
        if ac is not None:
            p = (p & 0xBF) | (0x40 if ac else 0)
        if ov is not None:
            p = (p & 0xFB) | (0x04 if ov else 0)
        self.sfr[PSW] = p

    def bit_loc(self, bit):
        if bit < 0x80:
            return 0x20 + (bit >> 3), bit & 7, False
        return bit & 0xF8, bit & 7, True

    def rd_bit(self, bit):
        addr, n, is_sfr = self.bit_loc(bit)
        v = self.sfr[addr] if is_sfr else self.iram[addr]
        return (v >> n) & 1

    def wr_bit(self, bit, val):
        addr, n, is_sfr = self.bit_loc(bit)
        v = self.sfr[addr] if is_sfr else self.iram[addr]
        v = (v | (1 << n)) if val else (v & ~(1 << n))
        if is_sfr:
            self.wr_dir(addr, v)
        else:
            self.iram[addr] = v & 0xFF

    def push(self, v):
        self.sfr[SP] = (self.sfr[SP] + 1) & 0xFF
        self.iram[self.sfr[SP]] = v & 0xFF

    def pop(self):
        v = self.iram[self.sfr[SP]]
        self.sfr[SP] = (self.sfr[SP] - 1) & 0xFF
        return v

    def fetch(self):
        v = self.code[self.pc]
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def rel(self, off):
        return (self.pc + (off - 256 if off > 127 else off)) & 0xFFFF

    @property
    def dptr(self):
        return (self.sfr[DPH] << 8) | self.sfr[DPL]

    @dptr.setter
    def dptr(self, v):
        self.sfr[DPH] = (v >> 8) & 0xFF
        self.sfr[DPL] = v & 0xFF

    # ---------- arithmetic ----------
    def add(self, v, carry=0):
        a = self.a
        r = a + v + carry
        self.set_flags(cy=r > 0xFF, ac=(a & 0xF) + (v & 0xF) + carry > 0xF,
                       ov=((a ^ r) & (v ^ r) & 0x80) != 0)
        self.a = r

    def subb(self, v):
        a, c = self.a, self.cy
        r = a - v - c
        self.set_flags(cy=r < 0, ac=(a & 0xF) - (v & 0xF) - c < 0,
                       ov=((a ^ v) & (a ^ r) & 0x80) != 0)
        self.a = r

    def src(self, op):
        """Source operand for low nibble 4..F: #imm, direct, @Ri, Rn."""
        lo = op & 0xF
        if lo == 4:
            return self.fetch()
        if lo == 5:
            return self.rd_dir(self.fetch())
        if lo in (6, 7):
            return self.rd_ind(self.r(lo & 1))
        return self.r(lo & 7)

    # ---------- execute one instruction ----------
    def step(self):
        start = self.pc
        op = self.fetch()
        self.cycles += CYCLES[op]
        lo, hi = op & 0xF, op >> 4

        if lo == 1:                                   # AJMP / ACALL
            addr = ((op >> 5) << 8) | self.fetch()
            if op & 0x10:
                self.push(self.pc & 0xFF)
                self.push(self.pc >> 8)
            self.pc = (self.pc & 0xF800) | addr

        elif op == 0x00:
            pass
        elif op == 0x02:                              # LJMP
            self.pc = (self.fetch() << 8) | self.fetch()
        elif op == 0x12:                              # LCALL
            t = (self.fetch() << 8) | self.fetch()
            self.push(self.pc & 0xFF)
            self.push(self.pc >> 8)
            self.pc = t
        elif op in (0x22, 0x32):                      # RET / RETI
            h = self.pop()
            l = self.pop()
            self.pc = (h << 8) | l
            if op == 0x32:
                self.in_isr = False
                self.after_reti = True
        elif op == 0x03:                              # RR A
            a = self.a
            self.a = (a >> 1) | ((a & 1) << 7)
        elif op == 0x13:                              # RRC A
            a, c = self.a, self.cy
            self.cy = a & 1
            self.a = (a >> 1) | (c << 7)
        elif op == 0x23:                              # RL A
            a = self.a
            self.a = (a << 1) | (a >> 7)
        elif op == 0x33:                              # RLC A
            a, c = self.a, self.cy
            self.cy = a >> 7
            self.a = (a << 1) | c

        elif hi in (0x0, 0x1) and lo >= 4:            # INC / DEC
            d = 1 if hi == 0 else -1
            if lo == 4:
                self.a = self.a + d
            elif lo == 5:
                ad = self.fetch()
                self.wr_dir(ad, self.rd_dir(ad) + d)
            elif lo in (6, 7):
                ad = self.r(lo & 1)
                self.wr_ind(ad, self.rd_ind(ad) + d)
            else:
                self.set_r(lo & 7, self.r(lo & 7) + d)

        elif op in (0x10, 0x20, 0x30):                # JBC / JB / JNB
            bit, off = self.fetch(), self.fetch()
            v = self.rd_bit(bit)
            if op == 0x30:
                if not v:
                    self.pc = self.rel(off)
            elif v:
                if op == 0x10:
                    self.wr_bit(bit, 0)
                self.pc = self.rel(off)
        elif op in (0x40, 0x50, 0x60, 0x70, 0x80):    # JC JNC JZ JNZ SJMP
            off = self.fetch()
            take = {0x40: self.cy == 1, 0x50: self.cy == 0, 0x60: self.a == 0,
                    0x70: self.a != 0, 0x80: True}[op]
            if take:
                self.pc = self.rel(off)

        elif hi in (0x2, 0x3) and lo >= 4:            # ADD / ADDC
            v = self.src(op)
            self.add(v, self.cy if hi == 3 else 0)
        elif hi == 0x9 and lo >= 4:                   # SUBB
            self.subb(self.src(op))

        elif hi in (0x4, 0x5, 0x6) and lo >= 2:       # ORL / ANL / XRL
            f = {4: lambda x, y: x | y, 5: lambda x, y: x & y, 6: lambda x, y: x ^ y}[hi]
            if lo == 2:
                ad = self.fetch()
                self.wr_dir(ad, f(self.rd_dir(ad), self.a))
            elif lo == 3:
                ad, v = self.fetch(), self.fetch()
                self.wr_dir(ad, f(self.rd_dir(ad), v))
            else:
                self.a = f(self.a, self.src(op))

        elif op == 0x72:                              # ORL C,bit
            self.cy = self.cy | self.rd_bit(self.fetch())
        elif op == 0xA0:                              # ORL C,/bit
            self.cy = self.cy | (1 - self.rd_bit(self.fetch()))
        elif op == 0x82:                              # ANL C,bit
            self.cy = self.cy & self.rd_bit(self.fetch())
        elif op == 0xB0:                              # ANL C,/bit
            self.cy = self.cy & (1 - self.rd_bit(self.fetch()))
        elif op == 0x73:                              # JMP @A+DPTR
            self.pc = (self.a + self.dptr) & 0xFFFF
        elif op == 0x74:                              # MOV A,#imm
            self.a = self.fetch()
        elif op == 0x75:                              # MOV dir,#imm
            ad, v = self.fetch(), self.fetch()
            self.wr_dir(ad, v)
        elif op in (0x76, 0x77):                      # MOV @Ri,#imm
            self.wr_ind(self.r(op & 1), self.fetch())
        elif 0x78 <= op <= 0x7F:                      # MOV Rn,#imm
            self.set_r(op & 7, self.fetch())
        elif op == 0x83:                              # MOVC A,@A+PC
            self.a = self.code[(self.a + self.pc) & 0xFFFF]
        elif op == 0x84:                              # DIV AB
            a, b = self.a, self.sfr[B]
            if b == 0:
                self.set_flags(cy=0, ov=1)
            else:
                self.a, self.sfr[B] = a // b, a % b
                self.set_flags(cy=0, ov=0)
        elif op == 0x85:                              # MOV dir,dir (src first)
            s, d = self.fetch(), self.fetch()
            self.wr_dir(d, self.rd_dir(s))
        elif op in (0x86, 0x87):                      # MOV dir,@Ri
            self.wr_dir(self.fetch(), self.rd_ind(self.r(op & 1)))
        elif 0x88 <= op <= 0x8F:                      # MOV dir,Rn
            self.wr_dir(self.fetch(), self.r(op & 7))
        elif op == 0x90:                              # MOV DPTR,#imm16
            self.dptr = (self.fetch() << 8) | self.fetch()
        elif op == 0x92:                              # MOV bit,C
            self.wr_bit(self.fetch(), self.cy)
        elif op == 0x93:                              # MOVC A,@A+DPTR
            self.a = self.code[(self.a + self.dptr) & 0xFFFF]
        elif op == 0xA2:                              # MOV C,bit
            self.cy = self.rd_bit(self.fetch())
        elif op == 0xA3:                              # INC DPTR
            self.dptr = (self.dptr + 1) & 0xFFFF
        elif op == 0xA4:                              # MUL AB
            r = self.a * self.sfr[B]
            self.a, self.sfr[B] = r & 0xFF, r >> 8
            self.set_flags(cy=0, ov=r > 0xFF)
        elif op == 0xA5:
            raise SimError(f"reserved opcode A5 at {start:04X}")
        elif op in (0xA6, 0xA7):                      # MOV @Ri,dir
            self.wr_ind(self.r(op & 1), self.rd_dir(self.fetch()))
        elif 0xA8 <= op <= 0xAF:                      # MOV Rn,dir
            self.set_r(op & 7, self.rd_dir(self.fetch()))
        elif op == 0xB2:                              # CPL bit
            bit = self.fetch()
            self.wr_bit(bit, 1 - self.rd_bit(bit))
        elif op == 0xB3:                              # CPL C
            self.cy = 1 - self.cy
        elif 0xB4 <= op <= 0xBF:                      # CJNE
            if op == 0xB4:
                x, y = self.a, self.fetch()
            elif op == 0xB5:
                x, y = self.a, self.rd_dir(self.fetch())
            elif op in (0xB6, 0xB7):
                x, y = self.rd_ind(self.r(op & 1)), self.fetch()
            else:
                x, y = self.r(op & 7), self.fetch()
            off = self.fetch()
            self.cy = 1 if x < y else 0
            if x != y:
                self.pc = self.rel(off)
        elif op == 0xC0:                              # PUSH dir
            self.push(self.rd_dir(self.fetch()))
        elif op == 0xC2:                              # CLR bit
            self.wr_bit(self.fetch(), 0)
        elif op == 0xC3:                              # CLR C
            self.cy = 0
        elif op == 0xC4:                              # SWAP A
            a = self.a
            self.a = ((a << 4) | (a >> 4)) & 0xFF
        elif op == 0xC5:                              # XCH A,dir
            ad = self.fetch()
            t = self.rd_dir(ad)
            self.wr_dir(ad, self.a)
            self.a = t
        elif op in (0xC6, 0xC7):                      # XCH A,@Ri
            ad = self.r(op & 1)
            t = self.rd_ind(ad)
            self.wr_ind(ad, self.a)
            self.a = t
        elif 0xC8 <= op <= 0xCF:                      # XCH A,Rn
            t = self.r(op & 7)
            self.set_r(op & 7, self.a)
            self.a = t
        elif op == 0xD0:                              # POP dir
            ad = self.fetch()
            self.wr_dir(ad, self.pop())
        elif op == 0xD2:                              # SETB bit
            self.wr_bit(self.fetch(), 1)
        elif op == 0xD3:                              # SETB C
            self.cy = 1
        elif op == 0xD4:                              # DA A
            a, cy = self.a, self.cy
            if (a & 0xF) > 9 or (self.sfr[PSW] & 0x40):
                a += 6
                if a > 0xFF:
                    cy = 1
            if ((a >> 4) & 0xF) > 9 or cy or a > 0xFF:
                a += 0x60
                cy = 1
            self.a = a
            self.cy = cy
        elif op == 0xD5:                              # DJNZ dir,rel
            ad, off = self.fetch(), self.fetch()
            v = (self.rd_dir(ad) - 1) & 0xFF
            self.wr_dir(ad, v)
            if v:
                self.pc = self.rel(off)
        elif op in (0xD6, 0xD7):                      # XCHD A,@Ri
            ad = self.r(op & 1)
            m = self.rd_ind(ad)
            a = self.a
            self.wr_ind(ad, (m & 0xF0) | (a & 0x0F))
            self.a = (a & 0xF0) | (m & 0x0F)
        elif 0xD8 <= op <= 0xDF:                      # DJNZ Rn,rel
            off = self.fetch()
            v = (self.r(op & 7) - 1) & 0xFF
            self.set_r(op & 7, v)
            if v:
                self.pc = self.rel(off)
        elif op == 0xE0:                              # MOVX A,@DPTR
            self.a = self.xram[self.dptr]
        elif op in (0xE2, 0xE3):                      # MOVX A,@Ri
            self.a = self.xram[(self.sfr[P2] << 8) | self.r(op & 1)]
        elif op == 0xE4:                              # CLR A
            self.a = 0
        elif hi == 0xE and lo >= 5:                   # MOV A,src
            self.a = self.src(op)
        elif op == 0xF0:                              # MOVX @DPTR,A
            self.xram[self.dptr] = self.a
        elif op in (0xF2, 0xF3):                      # MOVX @Ri,A
            self.xram[(self.sfr[P2] << 8) | self.r(op & 1)] = self.a
        elif op == 0xF4:                              # CPL A
            self.a = ~self.a
        elif op == 0xF5:                              # MOV dir,A
            self.wr_dir(self.fetch(), self.a)
        elif op in (0xF6, 0xF7):                      # MOV @Ri,A
            self.wr_ind(self.r(op & 1), self.a)
        elif 0xF8 <= op <= 0xFF:                      # MOV Rn,A
            self.set_r(op & 7, self.a)
        else:
            raise SimError(f"unhandled opcode {op:02X} at {start:04X}")

        # parity flag follows the accumulator
        a = self.sfr[ACC]
        par = bin(a).count("1") & 1
        self.sfr[PSW] = (self.sfr[PSW] & 0xFE) | par
        self.timers(CYCLES[op])
        if self.after_reti and op != 0x32:
            self.after_reti = False           # one instruction runs after RETI
        elif not self.in_isr and not self.after_reti:
            self.interrupts()
        return start

    def timers(self, n):
        tcon, tmod = self.sfr[0x88], self.sfr[0x89]
        for t, (tr, tf, tl, th) in enumerate(((0x10, 0x20, 0x8A, 0x8C), (0x40, 0x80, 0x8B, 0x8D))):
            if not tcon & tr:
                continue
            mode = (tmod >> (4 * t)) & 3
            if (tmod >> (4 * t)) & 4:                  # counter mode: not simulated
                continue
            for _ in range(n):
                if mode == 1:
                    v = ((self.sfr[th] << 8) | self.sfr[tl]) + 1
                    self.sfr[th], self.sfr[tl] = (v >> 8) & 0xFF, v & 0xFF
                    over = v > 0xFFFF
                elif mode == 2:
                    v = self.sfr[tl] + 1
                    over = v > 0xFF
                    self.sfr[tl] = self.sfr[th] if over else v
                elif mode == 0:
                    v = (((self.sfr[th] << 5) | (self.sfr[tl] & 0x1F)) + 1) & 0x1FFF
                    self.sfr[th], self.sfr[tl] = v >> 5, (self.sfr[tl] & 0xE0) | (v & 0x1F)
                    over = v == 0
                else:
                    over = False
                if over:
                    self.sfr[0x88] |= tf
                    tcon = self.sfr[0x88]

    def interrupts(self):
        ie, tcon = self.sfr[0xA8], self.sfr[0x88]
        if not ie & 0x80:
            return
        vector = None
        if ie & 0x02 and tcon & 0x20:                  # timer 0
            self.sfr[0x88] &= ~0x20
            vector = 0x0B
        elif ie & 0x08 and tcon & 0x80:                # timer 1
            self.sfr[0x88] &= ~0x80
            vector = 0x1B
        elif ie & 0x10 and self.sfr[SCON] & 0x03:      # serial (flags cleared by software)
            vector = 0x23
        if vector is None:
            return
        self.push(self.pc & 0xFF)
        self.push(self.pc >> 8)
        self.pc = vector
        self.in_isr = True
        self.irq_count += 1
        self.cycles += 2

    def run(self, max_cycles=50_000_000, trace=None):
        """Run until the program jumps to itself. Returns 'halt' or 'limit'."""
        while self.cycles < max_cycles:
            start = self.step()
            if trace:
                trace(self, start)
            if self.pc == start:
                return "halt"
        return "limit"


def main(argv=None):
    ap = argparse.ArgumentParser(description="8051 instruction simulator")
    ap.add_argument("hexfile")
    ap.add_argument("--max-cycles", type=int, default=50_000_000)
    ap.add_argument("--trace", action="store_true", help="print each instruction address")
    ap.add_argument("--dump", action="store_true", help="dump registers and RAM at the end")
    ap.add_argument("--ports", action="store_true", help="print every write to P0-P3")
    args = ap.parse_args(argv)

    try:
        code, used = load_hex(args.hexfile)
    except (OSError, SimError) as e:
        print(f"sim51: {e}", file=sys.stderr)
        return 2
    cpu = CPU(code)
    cpu.out = lambda ch: (sys.stdout.write(chr(ch)), sys.stdout.flush())

    def tr(c, pc):
        sys.stderr.write(f"{pc:04X}  A={c.a:02X} R6={c.r(6):02X} R7={c.r(7):02X} "
                         f"SP={c.sfr[SP]:02X} PSW={c.sfr[PSW]:02X}\n")

    try:
        result = cpu.run(args.max_cycles, tr if args.trace else None)
    except SimError as e:
        print(f"\nsim51: {e}", file=sys.stderr)
        return 1
    if args.ports:
        for cyc, port, v in cpu.port_log:
            name = {P0: "P0", P1: "P1", P2: "P2", P3: "P3"}[port]
            print(f"cycle {cyc:>10}: {name} = {v:02X}h ({v:08b}b)")
    if args.dump:
        print(f"\nPC={cpu.pc:04X} A={cpu.a:02X} B={cpu.sfr[B]:02X} SP={cpu.sfr[SP]:02X} "
              f"PSW={cpu.sfr[PSW]:02X} DPTR={cpu.dptr:04X}")
        for row in range(0, 256, 16):
            print(f"{row:02X}: " + " ".join(f"{b:02X}" for b in cpu.iram[row:row + 16]))
    status = "halted" if result == "halt" else "cycle limit reached"
    print(f"\nsim51: {status} at {cpu.pc:04X} after {cpu.cycles} machine cycles "
          f"({cpu.cycles * 12 / 11.0592e6 * 1000:.3f} ms at 11.0592 MHz)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
