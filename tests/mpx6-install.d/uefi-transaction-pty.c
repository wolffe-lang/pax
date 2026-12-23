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
    if (strcmp(cut,"start-written") && strcmp(cut,"start-durable") && strcmp(cut,"gpt-durable") && strcmp(cut,"root-durable")) return 2;
    printf("TX CUT ARMED %s\n",cut);
    fflush(stdout);
    for (;;) pause();
}

static int no_echo(int slave)
{
    struct termios t;
    return tcgetattr(slave,&t)==0 && !(t.c_lflag&ECHO);
}

/* The checker's row for each controller case. The v3 cases drive the same
 * normal row and differ only in what the controller types. */
static const char *checker_row(const char *mode)
{
    if (!strcmp(mode,"done-keys") || !strcmp(mode,"done-eof") || !strcmp(mode,"locked-both") || !strcmp(mode,"mismatch") ||
        !strcmp(mode,"host-secret") || !strcmp(mode,"reinstall"))
        return "normal";
    /* A reinstall cut at the GPT step: the review must still name the earlier
     * attempt, and the new attempt's records alone must reach the disk. */
    if (!strcmp(mode,"reinstall-gpt")) return "gpt-durable";
    return mode;
}

static int make_secret(char *out, size_t n)
{
    unsigned char random[20];
    const char alphabet[]="ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz34679";
    int rng = open("/dev/urandom",O_RDONLY);
    if (n != sizeof random+2 || rng < 0 || read(rng,random,sizeof random)!=(ssize_t)sizeof random || close(rng)) return -1;
    for (size_t i=0;i<sizeof random;++i) out[i]=alphabet[random[i]%(sizeof alphabet-1)];
    out[sizeof random]='\r'; out[sizeof random+1]=0;
    return 0;
}

static int leaked(const char *text, char *secret, size_t len)
{
    char sav=secret[len]; secret[len]=0;
    int hit=strstr(text,secret)!=NULL;
    secret[len]=sav;
    return hit;
}

/* host-secret: the root secret comes from the host controller over this
 * program's own console, read with echo off, never printed. Only the same
 * alphabet and length as a locally generated secret are accepted. */
static int host_secret(char *out, size_t n)
{
    const char alphabet[]="ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz34679";
    struct termios saved, quiet;
    size_t len=0;
    if (n < 3 || tcgetattr(0,&saved)) return -1;
    quiet=saved; quiet.c_lflag&=~(tcflag_t)ECHO;
    if (tcsetattr(0,TCSANOW,&quiet)) return -1;
    if (tcgetattr(0,&quiet) || (quiet.c_lflag&ECHO)) { tcsetattr(0,TCSANOW,&saved); return -1; }
    puts("TX READY FOR HOST SECRET"); fflush(stdout);
    for (;;) {
        char c;
        ssize_t r=read(0,&c,1);
        if (r<0 && errno==EINTR) continue;
        if (r!=1) { len=0; break; }
        if (c=='\r' || c=='\n') break;
        if (len+2>=n || !strchr(alphabet,c)) { len=0; break; }
        out[len++]=c;
    }
    int restored=tcsetattr(0,TCSANOW,&saved)==0;
    if (len!=n-2 || !restored) { memset(out,0,n); return -1; }
    out[len]='\r'; out[len+1]=0;
    puts("TX HOST SECRET received with console echo off"); fflush(stdout);
    return 0;
}

/* The exact line after `line`, ignoring the terminal's CR before each LF. */
static int next_line_is(const char *text, const char *line, const char *want)
{
    const char *p=strstr(text,line);
    if (!p) return 0;
    p+=strlen(line);
    while (*p=='\r') ++p;
    if (*p!='\n') return 0;
    ++p;
    return !strncmp(p,want,strlen(want));
}

int main(int argc, char **argv)
{
    const char *name = strrchr(argv[0],'/');
    if (name && !strcmp(name,"/tx-checkpoint")) return checkpoint(argc,argv);
    if (argc != 2) return fail("need one case");
    const char *mode=argv[1];
    const int done_keys=!strcmp(mode,"done-keys"), done_eof=!strcmp(mode,"done-eof"),
              locked_both=!strcmp(mode,"locked-both"), mismatch=!strcmp(mode,"mismatch"), reinstall=!strcmp(mode,"reinstall") || !strcmp(mode,"reinstall-gpt");
    enum { SECRET_LEN=20 };
    char secret[SECRET_LEN+2], other[SECRET_LEN+2];
    if (make_secret(secret,sizeof secret) || make_secret(other,sizeof other)) return fail("fixture entropy");
    if (!strcmp(mode,"host-secret") && host_secret(secret,sizeof secret)) return fail("host secret not received with echo off");
    if (!memcmp(secret,other,SECRET_LEN)) return fail("two equal synthetic secrets");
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
        execl("/bin/pax-uefi-transaction-check","pax-uefi-transaction-check",checker_row(mode),(char *)0);
        _exit(2);
    }
    static const char *const keys[]={"\r","r\r","reboot\r"};
    const unsigned nkeys=done_keys ? 3 : 1, first_key=done_keys ? 0 : 2;
    const char warning[]="Until a password is set, root can log in at the installed console without a password.";
    const char notice[]="An unfinished confirmed installation was found (last durable step: ext3 durable). It will be erased.";
    char text[16384], phrase[128];
    size_t used=0; unsigned stage=0, key=0;
    int checkpoint_seen=0, done_seen=0, verified_seen=0, stale_delta=0, stale_result=0, exited=0, status=0;
    int mismatch_sent=0;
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
            if (!strcmp(mode,"stale") && stale_delta && stale_result) return 0;
            if (locked_both || mismatch) {
                if (stage!=21) return fail("cancelled case exited before its cancel witness");
                puts("TX CALLER RETURN after cancel; no disks written");
                return 0;
            }
            if (strcmp(checker_row(mode),"normal") || stage!=7 || !done_seen || !verified_seen)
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
        if (leaked(text,secret,SECRET_LEN) || leaked(text,other,SECRET_LEN))
            return fail("credential echo detected; captured bytes suppressed");
        int reset=0;
        if (stage>=5 && strstr(text,"TX REBOOT ATTEMPT INTERDICTED")) {
            puts("FAIL I-confirm-TX-RETURN: Done routed a non-q key toward reboot");
            return 1;
        }
        if (stage==0 && strstr(text,"Set a password for root?")) {
            if (locked_both) {
                if (put(master,"2\r",2)) return fail("explicit root lock");
                stage=3;
            } else {
                if (put(master,"1\r",2)) return fail("explicit password choice");
                ++stage;
            }
            reset=1;
        } else if (stage==1 && strstr(text,"New password: ")) {
            if (!no_echo(slave)) {
                puts("FAIL I-confirm-HIDDEN: real passwd prompted with terminal echo enabled; no credential sent");
                return 1;
            }
            if (put(master,secret,SECRET_LEN+1)) return fail("synthetic password input");
            ++stage; reset=1;
        } else if (stage==2 && strstr(text,"Retype new password: ")) {
            if (!no_echo(slave)) {
                puts("FAIL I-confirm-HIDDEN: real passwd retype prompted with terminal echo enabled; no credential sent");
                return 1;
            }
            if (mismatch && !mismatch_sent) {
                if (put(master,other,SECRET_LEN+1)) return fail("different synthetic retype");
                puts("TX MISMATCH real passwd given two different secrets");
                mismatch_sent=1; stage=10; reset=1;
            } else {
                if (put(master,secret,SECRET_LEN+1)) return fail("synthetic password retype");
                puts("TX HIDDEN both real passwd prompts had echo disabled");
                ++stage; reset=1;
            }
        } else if (stage==10 && strstr(text,"Set a password for alex?")) {
            puts("FAIL I-confirm-ACCOUNT-EXPLICIT: a real failed passwd attempt silently locked root");
            return 1;
        } else if (stage==10 && strstr(text,"Password was not set. Choose again.") && strstr(text,"Set a password for root?")) {
            struct termios term;
            if (tcgetattr(slave,&term) || !(term.c_lflag&ECHO)) return fail("passwd did not restore terminal echo after the failure");
            if (put(master,"1\r",2)) return fail("explicit second password choice");
            puts("TX MISMATCH no implicit lock; root asked again");
            stage=1; reset=1;
        } else if (stage==3 && strstr(text,"Set a password for alex?")) {
            struct termios term;
            if (tcgetattr(slave,&term) || !(term.c_lflag&ECHO)) return fail("passwd did not restore terminal echo");
            if (put(master,"2\r",2)) return fail("explicit user lock");
            puts(locked_both ? "TX ACCOUNTS both explicitly locked before review"
                             : "TX ACCOUNTS password and explicit lock chosen before review");
            ++stage; reset=1;
        } else if (stage==4 && strstr(text,"Confirmation: ")) {
            if (locked_both || mismatch) {
                if (!strstr(text,"TX REVIEW held before authorization")) return fail("held review not witnessed");
                if (locked_both && !next_line_is(text,"Passwords: root locked; alex locked.",warning)) {
                    puts("FAIL I-confirm-ACCOUNT-LOCK-WARNING: both accounts locked without the installed-console warning");
                    return 1;
                }
                if (mismatch && !strstr(text,"Passwords: root set; alex locked.")) return fail("review lacks the explicit second decision");
                puts(locked_both ? "TX LOCKED-BOTH exact installed-console warning under the review"
                                 : "TX MISMATCH review shows only the explicit second decision");
                if (put(master,"q\r",2)) return fail("cancel at the phrase");
                stage=20; reset=1;
            } else {
                if (reinstall && !strstr(text,notice)) {
                    puts("FAIL I-confirm-REINSTALL-NOTICE: an unfinished install was erased without notice");
                    return 1;
                }
                if (!reinstall && strstr(text,"It will be erased.")) return fail("unexpected earlier-install notice on a fresh disk");
                if (reinstall) puts("TX REINSTALL notice of the unfinished install under the review");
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
            }
        } else if (stage==20 && strstr(text,"PAX installer / Cancelled") && strstr(text,"No disks were written.")) {
            puts("TX CANCELLED at the phrase; no disks written");
            stage=21; reset=1;
        } else if (stage==5 && strstr(text,"PAX installer / Done") && strstr(text,"Type q and Enter to return to the shell: ")) {
            if (!strstr(text,"This disk is UEFI-only. The small third partition is reserved and empty.")) return fail("UEFI-only Done text");
            if (!strstr(text,"TX VERIFIED-PREFIX before Done")) {
                puts("FAIL I-confirm-TX-DONE: Done preceded the verified durable journal prefix");
                return 1;
            }
            verified_seen=1; done_seen=1;
            if (done_eof) {
                if (put(master,"\x04",1)) return fail("end of input at Done");
                puts("TX DONE EOF sent at an empty Done prompt");
                stage=7;
            } else {
                key=first_key;
                if (put(master,keys[key],strlen(keys[key]))) return fail("try non-exit key");
                puts("TX DONE follows verified readback and names UEFI-only reserved slot");
                ++stage;
            }
            reset=1;
        } else if (stage==6 && strstr(text,"Type q to return to the shell.")) {
            if (strstr(text,"PAX installer / Done")) return fail("Done shown again after a non-exit key");
            if (key+1<first_key+nkeys) {
                ++key;
                if (put(master,keys[key],strlen(keys[key]))) return fail("next non-exit key");
            } else {
                if (done_keys) puts("TX DONE KEYS Enter, r and reboot each stayed in Done");
                if (put(master,"q\r",2)) return fail("exit with q");
                ++stage;
            }
            reset=1;
        }
        if (stage==5 && !strcmp(mode,"stale")) {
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
            int len=snprintf(cut,sizeof cut,"TX CUT ARMED %s",checker_row(mode));
            if (len>0 && len<(int)sizeof cut && strstr(text,cut)) {
                if (strcmp(checker_row(mode),"normal")==0) return fail("normal take unexpectedly stopped");
                puts(cut); fflush(stdout); checkpoint_seen=1; reset=1;
            }
        }
        if (reset) { used=0; text[0]=0; }
    }
    return fail("bounded wait expired");
}
