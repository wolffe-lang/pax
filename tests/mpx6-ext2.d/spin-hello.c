/* pax#652: the program the kernel's own exec loads from the volume (tests/mpx6-ext2.d/spin.py's ELF rows). Big
   enough that its code spans more than one 4 KiB block of the file, so a block past its first one is a segment
   page the loader must copy. */
#include <stdio.h>

int main(void) {
    puts("\nSPIN hello");
    return 0;
}
