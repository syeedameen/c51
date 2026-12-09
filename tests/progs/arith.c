int a = 1234, b = -567;
unsigned int u = 40000;
int main(void) {
    int i, s = 0, x;
    char c = 200;
    signed char sc = -100;
    out(a + b); out(a - b); out(a * 3); out(b * 7); out(a / 7); out(b / 7);
    out(a % 7); out(b % 7); out(-a / 10); out(a / -10); out(b % -10);
    out(a << 3); out(b >> 2); out(a >> 4); out(a & 0xFF); out(a | 0x0F0F); out(a ^ b);
    out(~a); out(!a); out(!0); out(-b);
    out(a < b); out(a > b); out(a <= 1234); out(a >= 1235); out(a == 1234); out(a != b);
    out(b < 0); out(b < -567); out(b <= -567);
    outu(u / 3); outu(u % 1000); outu(u >> 3); out(u > 30000); out(u < 50000u);
    outu(u + 20000);
    out(c); out(c + 100); out(sc); out(sc - 50); out(c > sc);
    c = 300; out(c); sc = 200; out(sc);
    for (i = 1; i <= 100; i++) s += i;
    out(s);
    x = 7; x += 5; out(x); x -= 20; out(x); x *= -3; out(x); x /= 4; out(x);
    x %= 4; out(x); x = 1; x <<= 10; out(x); x >>= 3; out(x); x |= 3; out(x); x &= 6; out(x); x ^= 15; out(x);
    out(17 / 5 * 5 + 17 % 5); out((3 + 4) * (5 - 9)); out(100 / -7); out(-100 % 7);
    out(sizeof(char));
    outc('\n');
    return 0;
}
