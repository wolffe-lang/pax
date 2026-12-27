/* big.c — a program whose zeroed data is MIB MiB (-DMIB=N): gives.c starts it while the disk's cache is full. It
   touches every page and exits 0 when each was zero and holds what was written. */
static volatile char data[(unsigned long)MIB << 20];

int main(void)
{
    int bad = 0;
    for (unsigned long i = 0; i < sizeof data; i += 4096) {
        bad |= data[i];
        data[i] = 1 + i / 4096 % 100;
    }
    for (unsigned long i = 0; i < sizeof data; i += 4096)
        bad |= data[i] != 1 + (int)(i / 4096 % 100);
    return bad != 0;
}
