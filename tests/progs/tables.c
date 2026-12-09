CODE char seg[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};
CODE int squares[] = {0, 1, 4, 9, 16, 25, 36, 49, 64, 81, 100, 121, 144, 1000, -5};
CODE char banner[] = "CODE TEXT";
int main(void) {
    int i, s = 0;
    for (i = 0; i < 10; i++) s += seg[i];
    out(s); out(seg[8]);
    for (i = 0; i < 15; i++) out(squares[i]);
    for (i = 0; banner[i]; i++) outc(banner[i]);
    outc(' '); out(sizeof squares); out(sizeof banner);
    { static int calls = 5; calls++; out(calls); }
    outc('\n');
    return 0;
}
