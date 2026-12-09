int calls;
int side(int v) { calls++; return v; }
char *name(int d) {
    switch (d) {
    case 0: return "zero";
    case 1: return "one";
    case 2: case 3: return "few";
    default: return "many";
    }
}
int main(void) {
    int i, j, n = 0;
    for (i = 0; i < 10; i++) {
        if (i == 2) continue;
        if (i == 7) break;
        n += i;
    }
    out(n);
    n = 0;
    for (i = 0; i < 5; i++) for (j = 0; j < 5; j++) { if (j > i) break; n++; }
    out(n);
    i = 0; do { i += 3; } while (i < 20); out(i);
    i = 100; while (i > 1) i = i / 2; out(i);
    for (i = 0; i < 5; i++) { outs(name(i)); outc(' '); }
    n = 0;
    for (i = 0; i < 6; i++) {
        switch (i % 3) {
        case 0: n += 1;
        case 1: n += 10; break;
        case 2: n += 100;
        }
    }
    out(n);
    calls = 0; n = side(0) && side(1); out(n); out(calls);
    calls = 0; n = side(1) || side(1); out(n); out(calls);
    calls = 0; n = side(1) && side(2); out(n); out(calls);
    calls = 0; n = side(0) || side(0); out(n); out(calls);
    out(5 > 3 ? 10 : 20); out(n ? 1 : 2);
    i = (j = 4, j * 2); out(i);
    n = 0; for (i = 0, j = 10; i < j; i++, j--) n++; out(n);
    i = 3;
    while (1) { if (--i == 0) break; }
    out(i);
    { int i = 42; out(i); } out(i);
    outc('\n');
    return 0;
}
