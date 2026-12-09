int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }
int gcd(int a, int b) { while (b) { int t = a % b; a = b; b = t; } return a; }
int power(int b, char e) { int r = 1; while (e--) r *= b; return r; }
int many(int a, int b, int c, int d, char e) { return a - b + c * d - e; }
int counter(void) { static int n; n++; return n; }
unsigned isqrt(unsigned x) { unsigned r = 0, b = 1 << 14; while (b > x) b >>= 2;
    while (b) { if (x >= r + b) { x -= r + b; r = (r >> 1) + b; } else r >>= 1; b >>= 2; } return r; }
char upper(char c) { return c >= 'a' && c <= 'z' ? c - 32 : c; }
int ack(int m, int n) { if (m == 0) return n + 1; if (n == 0) return ack(m - 1, 1); return ack(m - 1, ack(m, n - 1)); }
void nothing(void) { return; }
int g;
void setg(int v) { g = v; }
int main(void) {
    int i;
    for (i = 0; i < 15; i++) out(fib(i));
    out(gcd(1071, 462)); out(gcd(17, 5)); out(power(3, 7)); out(power(2, 14));
    out(many(100, 20, 3, 4, 5));
    counter(); counter(); out(counter());
    out(isqrt(30000)); out(isqrt(144)); out(isqrt(2));
    outc(upper('q')); outc(upper('Q')); outc(upper('5')); outc(' ');
    out(ack(2, 3));
    nothing(); setg(321); out(g);
    outc('\n');
    return 0;
}
