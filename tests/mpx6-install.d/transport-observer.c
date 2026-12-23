/* Disposable guest only: observe producer argv and fd 9, never open a target. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>

static int has_journal(int argc, char **argv)
{
    for (int i = 1; i + 1 < argc; ++i)
        if (!strcmp(argv[i], "--journal") && !strcmp(argv[i+1], "4096")) return 1;
    return 0;
}

int main(int argc, char **argv)
{
    const char *name = strrchr(argv[0], '/');
    name = name ? name + 1 : argv[0];
    const char *kind = NULL, *detail = "none";
    int disk = 0;
    if (!strcmp(name,"paxgpt") && argc == 7 && !strcmp(argv[1],"--seed")) {
        disk = 3; kind = "gpt";
    } else if (!strcmp(name,"paxfat") && argc >= 6 && !strcmp(argv[1],"--offset") && !strcmp(argv[2],"2097152")) {
        if (argc == 8 && !strcmp(argv[3],"--seed") && !strcmp(argv[5],"mkfs")) {
            disk = 6; kind = "mkfs";
        } else if (argc == 6 && !strcmp(argv[3],"mkdir")) {
            disk = 4; kind = "mkdir"; detail = argv[5];
        } else if (argc == 7 && !strcmp(argv[3],"copy")) {
            disk = 4; kind = "copy"; detail = argv[6];
        }
    } else if (!strcmp(name,"paxext2") && argc >= 12 && !strcmp(argv[1],"--from") && has_journal(argc,argv)) {
        disk = argc - 1; kind = "ext3"; detail = "journal-4096";
    } else if (!strcmp(name,"limine") && argc == 4 && !strcmp(argv[1],"bios-install") && !strcmp(argv[3],"3")) {
        disk = 2; kind = "bios-install"; detail = "partition-3";
    }
    if (!kind || strcmp(argv[disk],"/dev/vda")) return 2;
    for (int i = 1; i < argc; ++i)
        if (i != disk && !strncmp(argv[i],"/dev/",5)) return 2;
    if (fcntl(9,F_GETFD) != -1 || errno != EBADF) return 2;
    printf("TRANSPORT writer=%s op=%s target=%s fd9=absent detail=%s\n",name,kind,argv[disk],detail);
    return 0;
}
