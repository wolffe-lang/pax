/* socket.c — the address-capacity witness (pax#437): a datagram socket on the loopback receives a 4-byte datagram
 * into the very word that holds the address capacity, through recvfrom(2) and through recvmsg(2), at capacities 0
 * (the address buffer a read-only page), 1, 8 and 16. recvfrom(2): the address is cut to the capacity given and the
 * full length (16) is reported. Each line says the call's result, the length after it, and whether every byte past
 * the capacity given is as it was (`bounded 1`):
 *   security: W1 CALL cap CAP result R length LEN bounded B
 * The page is the witness's own anonymous mapping.
 *
 * Written from recvfrom(2), recvmsg(2), ip(7), udp(7) and mmap(2); no kernel's or C library's source. */
#include "common.h"

struct iovec { void *base; u64 len; };
struct msghdr { void *name; unsigned namelen, pad; struct iovec *iov; u64 iovlen; void *control; u64 controllen; unsigned flags, pad2; };

static void one(int message, unsigned cap)
{
    int rx = (int)sys(SYS_SOCKET, 2, 2, 0), tx = (int)sys(SYS_SOCKET, 2, 2, 0);
    require(rx >= 0 && tx >= 0);
    unsigned char sin[16] = { 2, 0, 0x9c, 0x40, 127, 0, 0, 1 };
    require(sys(SYS_BIND, rx, (i64)sin, 16) == 0);
    unsigned sixteen = 16;
    require(sys6(SYS_SENDTO, tx, (i64)&sixteen, 4, 0, (i64)sin, 16) == 4);
    unsigned char *page = (unsigned char *)sys6(SYS_MMAP, 0, 4096, 3, 0x22, -1, 0);
    require((i64)page > 0);
    for (int i = 0; i < 32; i++) page[i] = 0xaa;
    if (!cap) require(sys(SYS_MPROTECT, (i64)page, 4096, 1) == 0);
    unsigned len = cap;
    i64 r;
    if (message) {
        struct msghdr msg = { 0 };
        struct iovec iov = { &msg.namelen, 4 };
        msg.name = page;
        msg.namelen = cap;
        msg.iov = &iov;
        msg.iovlen = 1;
        r = sys(SYS_RECVMSG, rx, (i64)&msg, 0);
        len = msg.namelen;
    } else {
        r = sys6(SYS_RECVFROM, rx, (i64)&len, 4, 0, (i64)page, (i64)&len);
    }
    int bounded = 1;
    for (unsigned i = cap; i < 32; i++) bounded &= page[i] == 0xaa;
    if (cap) bounded &= page[0] == 2;
    if (cap >= 2) bounded &= page[1] == 0;
    out("security: W1 ");
    out(message ? "recvmsg" : "recvfrom");
    out(" cap ");
    dec(cap);
    out(" result ");
    dec(r);
    out(" length ");
    dec(len);
    out(" bounded ");
    dec(bounded);
    out("\n");
    require(sys(SYS_MUNMAP, (i64)page, 4096, 0) == 0);
    require(sys(SYS_CLOSE, rx, 0, 0) == 0 && sys(SYS_CLOSE, tx, 0, 0) == 0);
}

void wit_main(i64 *sp)
{
    (void)sp;
    for (int message = 0; message < 2; message++) {
        one(message, 0);
        one(message, 1);
        one(message, 8);
        one(message, 16);
    }
    finish(0);
}
