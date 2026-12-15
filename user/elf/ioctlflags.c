/* Ask about the status bits, not async ownership or signal delivery. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

static void must(int ok, const char *what)
{
    if (!ok) {
        perror(what);
        exit(1);
    }
}

static int status(int fd)
{
    int fl = fcntl(fd, F_GETFL);
    must(fl >= 0, "F_GETFL");
    /* Ignore flags unrelated to these requests, such as O_LARGEFILE. */
    return fl & (O_ACCMODE | O_APPEND | O_NONBLOCK | O_ASYNC);
}

static void row(const char *kind, const char *step, int result,
                int fd, int dupfd, int peer)
{
    int fdfl = fcntl(fd, F_GETFD), dupfl = fcntl(dupfd, F_GETFD);
    must(fdfl >= 0 && dupfl >= 0, "F_GETFD");
    printf("I-%s.%s result=%d status=%#x dup=%#x peer=%#x fdflags=%d,%d\n",
           kind, step, result, status(fd), status(dupfd),
           peer < 0 ? 0 : status(peer), fdfl, dupfl);
}

static void request(const char *kind, const char *step, int fd, int dupfd,
                    int peer, unsigned long cmd, int *arg)
{
    /* Issue the ioctl through the duplicate; both descriptors must agree. */
    int r = ioctl(dupfd, cmd, arg);
    row(kind, step, r == -1 ? -errno : r, fd, dupfd, peer);
}

static void setfl(const char *kind, const char *step, int fd, int dupfd,
                  int peer, int set, int clear)
{
    int r = fcntl(fd, F_SETFL, (status(fd) | set) & ~clear);
    row(kind, step, r == -1 ? -errno : r, fd, dupfd, peer);
}

static void probe(const char *kind, int fd, int peer, int *edge)
{
    int dupfd = fcntl(fd, F_DUPFD_CLOEXEC, 0);
    must(dupfd >= 0, "F_DUPFD_CLOEXEC");
    int off = 0;
    row(kind, "initial", 0, fd, dupfd, peer);
    *edge = -1; /* any nonzero int, with no accessible byte after it */
    request(kind, "nb-on", fd, dupfd, peer, FIONBIO, edge);
    request(kind, "nb-fault", fd, dupfd, peer, FIONBIO, NULL);
    request(kind, "nb-off", fd, dupfd, peer, FIONBIO, &off);
    request(kind, "async-off", fd, dupfd, peer, FIOASYNC, &off);
    request(kind, "async-fault", fd, dupfd, peer, FIOASYNC, NULL);
    request(kind, "async-on", fd, dupfd, peer, FIOASYNC, edge);
    request(kind, "async-again", fd, dupfd, peer, FIOASYNC, edge);
    request(kind, "nb-keep-async", fd, dupfd, peer, FIONBIO, edge);
    setfl(kind, "setfl-clear-async", fd, dupfd, peer, 0, O_ASYNC);
    setfl(kind, "setfl-set-async", fd, dupfd, peer, O_ASYNC, 0);
    request(kind, "async-clear", fd, dupfd, peer, FIOASYNC, &off);
    setfl(kind, "setfl-clear-nb", fd, dupfd, peer, 0, O_NONBLOCK);
    close(dupfd);
}

int main(void)
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    int zero = 0, r;
    r = ioctl(-1, FIONBIO, (int *)NULL);
    printf("I-badfd.nb result=%d\n", r == -1 ? -errno : r);
    r = ioctl(-1, FIOASYNC, (int *)NULL);
    printf("I-badfd.async result=%d\n", r == -1 ? -errno : r);

    long page = sysconf(_SC_PAGESIZE);
    must(page > 0, "page size");
    char *map = mmap(NULL, 2 * (size_t)page, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    must(map != MAP_FAILED, "mmap");
    must(mprotect(map + page, (size_t)page, PROT_NONE) == 0, "mprotect");
    int *edge = (int *)(map + page - sizeof(int));

    int p[2];
    must(pipe(p) == 0, "pipe");
    probe("pipe-read", p[0], p[1], edge);
    probe("pipe-write", p[1], p[0], edge);
    close(p[0]);
    close(p[1]);

    char path[] = "/tmp/ioctlflags-XXXXXX";
    int file = mkstemp(path);
    must(file >= 0, "mkstemp");
    must(unlink(path) == 0, "unlink");
    must(fcntl(file, F_SETFL, O_APPEND) == 0, "set O_APPEND");
    probe("file", file, -1, edge);
    close(file);

    int nullfd = open("/dev/null", O_RDONLY);
    must(nullfd >= 0, "open /dev/null");
    probe("null", nullfd, -1, edge);
    close(nullfd);

    int master = open("/dev/ptmx", O_RDWR | O_NOCTTY);
    must(master >= 0, "open /dev/ptmx");
    must(ioctl(master, TIOCSPTLCK, &zero) == 0, "unlock pty");
    /* TIOCGPTPEER opens the slave in the master's devpts instance. */
    int slave = ioctl(master, TIOCGPTPEER, O_RDWR | O_NOCTTY);
    must(slave >= 0, "open pty slave");
    probe("ptm", master, slave, edge);
    probe("pts", slave, master, edge);
    close(slave);
    close(master);
    munmap(map, 2 * (size_t)page);
    return 0;
}
