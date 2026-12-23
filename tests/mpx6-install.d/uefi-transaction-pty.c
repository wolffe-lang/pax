/* Guest-only PTY controller for a disposable transaction. It never prints
 * the password, the captured PTY stream, or the typed review phrase. */
#define _XOPEN_SOURCE 700
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

static int put(int fd, const char *s, size_t n)
{
    while (n) {
        ssize_t rc = write(fd, s, n);
        if (rc < 0 && errno == EINTR) continue;
        if (rc < 1) return -1;
        s += rc; n -= (size_t)rc;
    }
    return 0;
}

static int fail(const char *text)
{
    fprintf(stderr,"FAIL TX PTY: %s\n",text);
    return 2;
}

static int checkpoint(int argc, char **argv)
{
    const char *cut = getenv("PAX_TXN_CUT");
    if (argc != 2) return 2;
    if (cut && !strcmp(cut,"stale") && !strcmp(argv[1],"before-last-check")) {
        // The marker, exact geometry, and inherited block handle are
        // mandatory. This deliberate one-byte fixture delta is NOT an
        // installer write and is measured independently by the host.
        static const char tag[]="PAX TXN FIXTURE ONLY";
        struct stat st;
        uint64_t bytes=0;
        char seen[sizeof tag-1], before=0;
        const char after='Z';
        if (fstat(9,&st) || !S_ISBLK(st.st_mode) || ioctl(9,0x80081272UL,&bytes) || bytes!=268435456 ||
            pread(9,seen,sizeof seen,196608)!=(ssize_t)sizeof seen || memcmp(seen,tag,sizeof seen) ||
            pread(9,&before,1,384)!=1 || before!=0 || pwrite(9,&after,1,384)!=1 || fsync(9)) return 2;
        puts("TX STALE fixture changed boot byte 384 after the phrase");
        return 0;
    }
    if (!cut || strcmp(cut,argv[1])) return 0;
    if (strcmp(cut,"start-durable") && strcmp(cut,"gpt-durable") && strcmp(cut,"root-durable")) return 2;
    printf("TX CUT ARMED %s\n",cut);
    fflush(stdout);
    for (;;) pause();
}

static int no_echo(int slave)
{
    struct termios t;
    return tcgetattr(slave,&t)==0 && !(t.c_lflag&ECHO);
}

int main(int argc, char **argv)
{
    const char *name = strrchr(argv[0],'/');
    if (name && !strcmp(name,"/tx-checkpoint")) return checkpoint(argc,argv);
    if (argc != 2) return fail("need one case");
    unsigned char random[20];
    int rng = open("/dev/urandom",O_RDONLY);
    if (rng < 0 || read(rng,random,sizeof random)!=(ssize_t)sizeof random || close(rng)) return fail("fixture entropy");
    const char alphabet[]="ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz34679";
    char secret[sizeof random+2];
    for (size_t i=0;i<sizeof random;++i) secret[i]=alphabet[random[i]%(sizeof alphabet-1)];
    secret[sizeof random]='\r'; secret[sizeof random+1]=0;
    int master=posix_openpt(O_RDWR|O_NOCTTY);
    if (master<0 || grantpt(master) || unlockpt(master)) return fail("allocate test PTY");
    const char *tty=ptsname(master);
    if (!tty) return fail("PTY slave name");
    int slave=open(tty,O_RDWR|O_NOCTTY);
    if (slave<0) return fail("PTY slave");
    pid_t child=fork();
    if (child<0) return fail("spawn marked fixture");
    if (!child) {
        if (setsid()<0 || ioctl(slave,TIOCSCTTY,0) || dup2(slave,0)<0 || dup2(slave,1)<0 || dup2(slave,2)<0) _exit(2);
        close(master); if (slave>2) close(slave);
        execl("/bin/pax-uefi-transaction-check","pax-uefi-transaction-check",argv[1],(char *)0);
        _exit(2);
    }
    char text[16384], phrase[128];
    size_t used=0; unsigned stage=0;
    int checkpoint_seen=0, done_seen=0, verified_seen=0, stale_delta=0, stale_result=0, exited=0, status=0;
    text[0]=0;
    for (int t=0;t<4800;++t) {
        if (!exited) {
            pid_t rc=waitpid(child,&status,WNOHANG);
            if (rc==child) exited=1;
            if (rc<0) return fail("wait for transaction");
        }
        struct pollfd p={ .fd=master,.events=POLLIN };
        int ready=poll(&p,1,exited ? 0 : 50);
        if (exited && !(p.revents&POLLIN)) {
            if (!WIFEXITED(status) || WEXITSTATUS(status)) return fail("guest transaction did not return cleanly");
            if (!strcmp(argv[1],"stale") && stale_delta && stale_result) return 0;
            if (strcmp(argv[1],"normal") || stage!=7 || !done_seen || !verified_seen)
                return fail("transaction exited before the normal Done and caller-return witness");
            puts("TX CALLER RETURN after verified Done; no guest reboot requested");
            return 0;
        }
        if (ready<0 && errno==EINTR) continue;
        if (ready<0) return fail("read test PTY");
        if (ready==0) continue;
        if (used+1>=sizeof text) return fail("bounded PTY capture exceeded");
        ssize_t n=read(master,text+used,sizeof text-used-1);
        if (n<0 && errno==EINTR) continue;
        if (n<1) return fail("test PTY ended without caller witness");
        used+=(size_t)n; text[used]=0;
        // Use no outbound tracing. Even on a regression the PTY stream
        // is not copied to returned records.
        char sav=secret[sizeof random]; secret[sizeof random]=0;
        int leaked=strstr(text,secret)!=NULL;
        secret[sizeof random]=sav;
        if (leaked) return fail("credential echo detected; captured bytes suppressed");
        int reset=0;
        if (stage==0 && strstr(text,"Set a password for root?")) {
            if (put(master,"1\r",2)) return fail("explicit password choice");
            ++stage; reset=1;
        } else if (stage==1 && strstr(text,"New password: ")) {
            if (!no_echo(slave)) {
                puts("FAIL I-confirm-HIDDEN: real passwd prompted with terminal echo enabled; no credential sent");
                return 1;
            }
            if (put(master,secret,sizeof random+1)) return fail("synthetic password input");
            ++stage; reset=1;
        } else if (stage==2 && strstr(text,"Retype new password: ")) {
            if (!no_echo(slave)) {
                puts("FAIL I-confirm-HIDDEN: real passwd retype prompted with terminal echo enabled; no credential sent");
                return 1;
            }
            if (put(master,secret,sizeof random+1)) return fail("synthetic password retype");
            puts("TX HIDDEN both real passwd prompts had echo disabled");
            ++stage; reset=1;
        } else if (stage==3 && strstr(text,"Set a password for alex?")) {
            struct termios term;
            if (tcgetattr(slave,&term) || !(term.c_lflag&ECHO)) return fail("passwd did not restore terminal echo");
            if (put(master,"2\r",2)) return fail("explicit user lock");
            puts("TX ACCOUNTS password and explicit lock chosen before review");
            ++stage; reset=1;
        } else if (stage==4 && strstr(text,"Confirmation: ")) {
            const char *first=strstr(text,"Erase /dev/vda ");
            const char *last=first?strpbrk(first,"\r\n"):NULL;
            if (!last || !strstr(text,"TX REVIEW held before authorization") || !strstr(text,"Passwords: root set; alex locked."))
                return fail("exact review and account labels not witnessed");
            size_t len=(size_t)(last-first);
            if (len<1 || len+1>=sizeof phrase) return fail("typed phrase bound");
            memcpy(phrase,first,len); phrase[len]='\r';
            if (put(master,phrase,len+1)) return fail("submit actual review line");
            memset(phrase,0,sizeof phrase);
            puts("TX PHRASE submitted the live reviewed challenge without recording it");
            ++stage; reset=1;
        } else if (stage==5 && strstr(text,"PAX installer / Done") && strstr(text,"Type q and Enter to return to the shell: ")) {
            if (!strstr(text,"This disk is UEFI-only. The small third partition is reserved and empty.")) return fail("UEFI-only Done text");
            if (!strstr(text,"TX VERIFIED-PREFIX before Done")) {
                puts("FAIL I-confirm-TX-DONE: Done preceded the verified durable journal prefix");
                return 1;
            }
            verified_seen=1; done_seen=1;
            if (put(master,"reboot\r",7)) return fail("try non-exit key");
            puts("TX DONE follows verified readback and names UEFI-only reserved slot");
            ++stage; reset=1;
        } else if (stage==6 && strstr(text,"Type q to return to the shell.")) {
            if (put(master,"q\r",2)) return fail("exit with q");
            ++stage; reset=1;
        }
        if (stage==5 && !strcmp(argv[1],"stale")) {
            if (!stale_delta && strstr(text,"TX STALE fixture changed boot byte 384 after the phrase")) {
                puts("TX STALE fixture changed boot byte 384 after the phrase"); stale_delta=1;
            }
            if (!stale_result && strstr(text,"TX STALE refused before writing")) {
                puts("TX STALE refused before writing"); stale_result=1; reset=1;
            }
            if (!stale_result && strstr(text,"FAIL I-confirm-TX-STALE: changed reviewed GPT reached first-write boundary")) {
                puts("FAIL I-confirm-TX-STALE: changed reviewed GPT reached first-write boundary"); stale_result=2; reset=1;
            }
        }
        if (stage==5 && !checkpoint_seen) {
            char cut[128];
            int len=snprintf(cut,sizeof cut,"TX CUT ARMED %s",argv[1]);
            if (len>0 && len<(int)sizeof cut && strstr(text,cut)) {
                if (strcmp(argv[1],"normal")==0) return fail("normal take unexpectedly stopped");
                puts(cut); fflush(stdout); checkpoint_seen=1; reset=1;
            }
        }
        if (reset) { used=0; text[0]=0; }
    }
    return fail("bounded wait expired");
}
