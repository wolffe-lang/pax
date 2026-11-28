/* Test-only repository byte witness. Never installed in distribution roots. */
#define _DEFAULT_SOURCE
#include <sys/stat.h>
#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>

static int measure(char **argv) {
    struct timespec start,end; struct rusage usage; int status;
    if(clock_gettime(CLOCK_MONOTONIC,&start))return 75;
    pid_t child=fork();if(child<0)return 75;
    if(child==0) {execvp(argv[0],argv);perror(argv[0]);_exit(127);}
    if(wait4(child,&status,0,&usage)!=child)return 75;
    if(clock_gettime(CLOCK_MONOTONIC,&end))return 75;
    int rc=WIFEXITED(status)?WEXITSTATUS(status):128+(WIFSIGNALED(status)?WTERMSIG(status):0);
    double wall=(double)(end.tv_sec-start.tv_sec)+(double)(end.tv_nsec-start.tv_nsec)/1000000000.0;
    double user=(double)usage.ru_utime.tv_sec+(double)usage.ru_utime.tv_usec/1000000.0;
    double system=(double)usage.ru_stime.tv_sec+(double)usage.ru_stime.tv_usec/1000000.0;
    fprintf(stderr,"DEN_MEASURE {\"status\":%d,\"wall_seconds\":%.9f,\"user_seconds\":%.9f,\"system_seconds\":%.9f,\"maxrss_bytes\":%ld}\n",rc,wall,user,system,usage.ru_maxrss*1024L);
    return rc;
}

static void fail(const char *p) { perror(p); exit(75); }
static void hex(const unsigned char *p, size_t n) { for (size_t i=0;i<n;i++) printf("%02x",p[i]); }
static void string_hex(const char *s) { hex((const unsigned char *)s,strlen(s)); }
static size_t body(const char *path) {
    FILE *f=fopen(path,"rb"); if (!f) fail(path);
    unsigned char b[4096]; size_t n,total=0;
    while ((n=fread(b,1,sizeof b,f))!=0) { total+=n; if(total>2097152) { errno=EFBIG;fail(path); } hex(b,n); }
    if(ferror(f))fail(path);
    if(fclose(f))fail(path);
    return total;
}
static void walk(const char *root, const char *relative, unsigned depth) {
    if(depth>64) { errno=ELOOP;fail(root); }
    char path[8192]; int n=snprintf(path,sizeof path,"%s/%s",root,relative);
    if(n<0 || (size_t)n>=sizeof path) {errno=ENAMETOOLONG;fail(root);}
    struct stat st; if(lstat(path,&st))fail(path);
    char kind=S_ISDIR(st.st_mode)?'D':S_ISREG(st.st_mode)?'F':S_ISLNK(st.st_mode)?'L':'?';
    if(kind=='?') {errno=EINVAL;fail(path);}
    printf("%c %o ",kind,(unsigned)(st.st_mode&07777)); string_hex(relative); putchar(' ');
    if(kind=='F') {if(body(path)==0)putchar('-');}
    else if(kind=='L') {unsigned char b[4096];ssize_t z=readlink(path,(char *)b,sizeof b);if(z<0 || (size_t)z==sizeof b)fail(path);hex(b,(size_t)z);}
    else putchar('-');
    putchar('\n');
    if(kind!='D')return;
    struct dirent **names=NULL; int count=scandir(path,&names,NULL,alphasort);if(count<0)fail(path);
    for(int i=0;i<count;i++) {
        const char *name=names[i]->d_name;
        if(strcmp(name,".") && strcmp(name,"..")) {
            char next[8192];n=strcmp(relative,".")?snprintf(next,sizeof next,"%s/%s",relative,name):snprintf(next,sizeof next,"%s",name);
            if(n<0 || (size_t)n>=sizeof next) {errno=ENAMETOOLONG;fail(path);}
            walk(root,next,depth+1);
        }
        free(names[i]);
    }
    free(names);
}
int main(int argc,char **argv) {
    if(argc>=3 && !strcmp(argv[1],"--measure"))return measure(argv+2);
    if(argc!=3)return 2;
    if(!strcmp(argv[1],"--hex")) {body(argv[2]);putchar('\n');}
    else if(!strcmp(argv[1],"--snap")) {
        struct stat st;
        if(lstat(argv[2],&st)) {if(errno==ENOENT)return 0;fail(argv[2]);}
        walk(argv[2],".",0);
    } else return 2;
    if(fflush(stdout))fail("stdout");
    return 0;
}
