#define N 5
#define SQR(x) ((x) * (x))
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#ifdef N
#define HAVE_N 1
#else
#define HAVE_N 0
#endif
#ifndef UNDEFINED_THING
#define OK 7
#endif
int main(void) {
    int i;
    for (i = 0; i < N; i++) out(SQR(i + 1));
    out(MAX(3, 9)); out(MAX(-2, -8)); out(HAVE_N); out(OK);
    out('A'); out('\n'); out('\x41'); out('\101'); out(0x7FFF); out(0b1011); out(017);
    outs("tab\tquote\"back\\slash"); outc('\n');
    return 0;
}
