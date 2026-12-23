/* Disposable RAM-only fixture for the passwd -R process boundary. It
 * deliberately changes scratch then fails for root, succeeds for alex,
 * and handles no real password. Never ship it in an install image. */
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    static const char fixture[] = "/tmp/gate5-accounts-";
    if (argc != 4 || strcmp(argv[1], "-R") || strncmp(argv[2], fixture, sizeof fixture - 1)) return 2;
    const char *suffix = argv[2] + sizeof fixture - 1;
    if (!*suffix || strspn(suffix, "0123456789") != strlen(suffix)) return 2;
    int is_root = !strcmp(argv[3], "root");
    if (!is_root && strcmp(argv[3], "alex")) return 2;
    char path[128];
    if (snprintf(path,sizeof path,"%s/etc/shadow",argv[2]) >= (int)sizeof path) return 2;
    int fd = open(path, O_RDWR | O_NOFOLLOW);
    if (fd < 0) return 2;
    char text[512], next[512];
    ssize_t n = read(fd,text,sizeof text - 1);
    if (n < 1 || n >= (ssize_t)(sizeof text - 1)) return 2;
    text[n] = 0;
    char *line = strstr(text, is_root ? "root:*:" : "alex:!:");
    if (!line) return 2;
    char *field = line + 5;
    int size = snprintf(next,sizeof next,"%.*s$7$fixture-state%s",(int)(field-text),text,field+1);
    if (size < 1 || size >= (int)sizeof next || lseek(fd,0,SEEK_SET) != 0 ||
            write(fd,next,(size_t)size) != (ssize_t)size || ftruncate(fd,size) || fsync(fd) || close(fd)) return 2;
    if (is_root) {
        puts("PASS I-confirm-PASSWD-WITNESS: root child changed only private scratch before deliberately returning failure");
        return 7;
    }
    puts("PASS I-confirm-PASSWD-WITNESS: alex child changed only the expected staged field before returning success");
    return 0;
}
