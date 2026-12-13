/* Only in the SMP guest. The two ledger reads bracket the operation, not setup. */
static U dbuf[8194] __attribute__((aligned(4096)));
static U dsrc[8192] __attribute__((aligned(4096)));
static L dfd, dout;
static L dpread(L fd, void *buf, U len, U off) { return sc6(17,fd,(L)buf,len,off,0,0); }
static L dpwrite(L fd, void *buf, U len, U off) { return sc6(18,fd,(L)buf,len,off,0,0); }
static void dsnap(const char *name, int side) {
    struct ln a = {0}, b = {0};
    ls(&a,"D "); ls(&a,name); lc(&a,' '); ld(&a,side); b=a;
    ls(&a," begin"); lc(&a,0); ls(&b," end"); lc(&b,0);
    klock_dump(a.b,b.b);
}
static void dresult(const char *name, int ok, U x, U y) {
    dsnap(name,1);
    struct ln l={0};ls(&l,"DOOR ");ls(&l,name);lc(&l,' ');ld(&l,ok!=0);lc(&l,' ');ld(&l,x);lc(&l,' ');ld(&l,y);le(&l);
}
static int dreap(L pid) {
    int st=0;
    return pid>0 && wait4(pid,&st,0,0)==pid && !st;
}
/* Retain one snapshot across a second open and reads crossing the frame
   links. Seek to the beginning and require every byte to be unchanged. */
static int dsnapshot(void) {
    U before=memfree_kb();
    L fd=sc(NR_OPEN,"/proc/pax-klock",0,0);
    L other=sc(NR_OPEN,"/proc/pax-klock",0,0);
    if(fd<0 || other<0 || sc(NR_READ,other,dbuf,32)!=32)return 0;
    U n=0;
    while(n<sizeof klock_buf) {
        L r=sc(NR_READ,fd,klock_buf+n,sizeof klock_buf-n<113?sizeof klock_buf-n:113);
        if(r<0)return 0;
        if(!r)break;
        n+=r;
    }
    if (!n || n>=sizeof klock_buf || sc(8,fd,1,0)!=1)return 0;
    for(U i=0;i<n;){
        L r=sc(NR_READ,fd,dbuf,n-i);
        if(r<=0)return 0;
        for(L k=0;k<r;k++)if(((char *)dbuf)[k]!=klock_buf[i+k])return 0;
        i+=r;
    }
    sc(NR_CLOSE,other,0,0);sc(NR_CLOSE,fd,0,0);
    return before && memfree_kb()==before;
}
static void dcalls(void) {
    L dir=sc(NR_OPEN,"/bin",0x10000,0);
    L syn=sc(NR_OPEN,"/proc",0x10000,0);
    U st[18], other[18];
    dsnap("calls",0);
    int good=dir>=0 && syn>=0 && sc(5,dir,st,0)==0 && (st[3]&0170000)==0040000 &&
        sc(5,dfd,other,0)==0 && (other[3]&0170000)==0100000 && other[6]==65536 && other[8]==128 &&
        sc(8,dfd,0,0)==0 && sc(NR_READ,dfd,dbuf,8)==8 && dbuf[0]==1 &&
        dpread(dfd,(char *)dbuf+1,65536,0)==65536 && sc(8,dfd,0,1)==8 &&
        sc(8,dfd,-8,2)==65528 && sc(NR_READ,dfd,dbuf,32)==8 && dbuf[0]==8192 &&
        sc(NR_READ,dfd,dbuf,32)==0 && sc(8,dfd,-1,0)==-22 && dpread(dfd,dbuf,1,(U)-1)==-22 &&
        dpread(dfd,(void *)1,64,0)==-14 && sc(NR_READ,dir,dbuf,8)==-21 &&
        sc(5,syn,st,0)==0 && sc(5,-1,st,0)==-9 && dpread(dfd,dbuf,65537,0)==65536;
    dresult("calls",good,dir>=0,dfd>=0);
    sc(NR_CLOSE,dir,0,0);sc(NR_CLOSE,syn,0,0);
}
static void dposition(void) {
    /* The child writes to a borrowed user leaf, hence always takes the locked path. */
    U *shared=shared_page(); *shared=0;
    unsigned char *seen=shared_page(); memset(seen,0,4096);
    G->ready=G->count=G->go=0;
    sc(8,dfd,0,0);
    dsnap("position",0);
    L p=fork();
    U n=0,*v=p?dbuf:shared;
    if (!p) {G->ready=1; if(!await(&G->go,3000))exit_group(2);}
    else {if(p>0)await(&G->ready,3000);G->go=1;}
    int good=p>=0;
    for (;;) {
        L z=sc(NR_READ,dfd,v,8);
        if (z!=8 || !*v || *v>4097) {good=0;break;}
        if (*v==4097) break;
        if (__atomic_exchange_n(&seen[*v-1],1,__ATOMIC_RELAXED))good=0;
        n++;
        if ((n&31)==1)yield();
        if (!p)G->count=n;
        if (sc(8,dfd,0,1)>=32768)break;
    }
    if(!p)exit_group(!good);
    good &= dreap(p);
    for (U i=0;i<4096;i++) if(!seen[i])good=0;
    dresult("position",good,n,G->count);
    sc(NR_MUNMAP,shared,4096,0);sc(NR_MUNMAP,seen,4096,0);
}
static void drace(void) {
    G->ready=G->done=G->go=0;
    memset(dsrc,0,65536);
    dsnap("race",0);
    L p=fork();
    if(!p) {
        G->ready=1;
        for(U i=1;i<=256;i++) {
            if((i&7)==0 && sc(77,dfd,0,0))exit_group(5);
            for(U j=0;j<8192;j++)dsrc[j]=i;
            if(dpwrite(dfd,dsrc,65536,0)!=65536)exit_group(6);
            if ((i&15)==0) {
                volatile U *m=(void *)sc6(NR_MMAP,0,4096,PROT_R,1,dfd,0);
                if((L)m<0 || *m!=i || sc(NR_MUNMAP,m,4096,0))exit_group(7);
            }
            if(i==1 && sc(82,"/dr","/dr2",0))exit_group(8);
            if(i==2 && sc(87,"/dr2",0,0))exit_group(9);
            if(i==1){G->done=1;if(!await(&G->go,3000))exit_group(10);}
        }
        exit_group(0);
    }
    int good=p>0 && await(&G->done,5000);
    U bad=0,reads=0,st[18];
    G->go=1;
    for(U i=0;i<512 && good;i++) {
        L k=dpread(dfd,dbuf,65536,0);
        if (k==65536) {
            reads++;
            if (!dbuf[0] || dbuf[0]>256)bad++;
            for (U j=1;j<8192;j++) if(dbuf[j]!=dbuf[0]){bad++;break;}
        } else if(k)bad++;
        if(sc(5,dfd,st,0) || !((st[6]==0 && st[8]==0)||(st[6]==65536 && st[8]==128)))bad++;
    }
    good &= dreap(p);
    /* Reclaim and rewrite the same unlinked file, so directory and
       gone-name allocations are identical at both frame snapshots. */
    U before=memfree_kb();
    for(int i=0;i<16;i++)if(sc(77,dfd,0,0) || dpwrite(dfd,dsrc,65536,0)!=65536)good=0;
    if(!before || memfree_kb()!=before)good=0;
    dresult("race",good,reads,bad);
}
static L dreader(int other) {
    G->ready=G->done=G->count=0;
    L p=fork();
    if(!p) {
        for (;;) {
            if(dpread(dfd,dbuf,8192,0)!=8192)exit_group(11);
            if(other && dpread(dout,dbuf,8,0)!=8)exit_group(12);
            G->count++; G->ready=1;
            if(G->done)exit_group(0);
        }
    }
    if(p>0 && !await(&G->ready,3000)) {end_group(p);return -1;}
    return p;
}
static void dclaim(void) {
    L sink=sc(NR_OPEN,"/dev/null",1,0);
    int good=dpwrite(dout,dsrc,8,0)==8;
    dsnap("claim",0);
    L p=dreader(1);
    U sent=0;
    for(int i=0;i<512 && p>0;i++) {
        if(sc(8,dfd,0,0) || sc6(40,sink,dfd,0,65536,0,0)!=65536 || sc(8,dfd,0,1)!=65536)good=0;
        else sent++;
    }
    G->done=1;good &= dreap(p);
    dresult("claim",good,sent,G->count);
    sc(NR_CLOSE,sink,0,0);
    dsnap("clear",0);
    U errors=0,success=0;
    errors+=sc6(40,-1,dfd,0,4,0,0)==-9;
    errors+=sc6(326,dfd,0,dout,0,16,1)==-22;
    errors+=sc6(275,dfd,0,dout,0,16,0)==-22;
    errors+=sc(8,dfd,-1,0)==-22;
    success+=sc(8,dfd,0,0)==0;
    success+=sc6(326,dfd,0,dout,0,16,0)==16;
    success+=sc6(40,dout,dfd,0,4,0,0)==4;
    dresult("clear",errors==4 && success==3,errors,success);
}
static void dsig(int sig) { (void)sig;G->hit++; }
static void dsignal(void) {
    G->hit=0;on(SIGUSR1,dsig);
    dsnap("signal",0);
    L p=dreader(0); int good=p>0,st=0;
    U limit=rdtsc()+cycles_of_ms(60000);
    for(U k=1;k<=10000 && good;k++) {
        if(sc(NR_KILL,p,SIGUSR1,0))good=0;
        while (G->hit<k && rdtsc()<limit)__asm__ volatile("pause");
        if(G->hit!=k)good=0;
    }
    U t=rdtsc();
    if(p>0) {
        if(sc(NR_KILL,p,SIGSTOP,0) || wait4(p,&st,WUNTRACED,0)!=p || (st&255)!=127)good=0;
        sc(NR_KILL,p,SIGCONT,0);
    }
    U stop=us_of(rdtsc()-t);t=rdtsc();
    if(p>0 && (sc(NR_KILL,p,SIGKILL,0) || wait4(p,&st,0,0)!=p || st!=9))good=0;
    U kill=us_of(rdtsc()-t);
    dresult("signal",good,G->hit,stop>kill?stop:kill);
}
static void dtrace(void) {
    dsnap("trace",0);
    L p=dreader(0);int st=0;U regs[27]={0};
    int good=p>0 && !ptrace(PTRACE_SEIZE,p,0,1) && !ptrace(PTRACE_INTERRUPT,p,0,0) && wait_for(p,&st,3000)==p &&
        (st&255)==127 && !ptrace(24,p,0,0) && wait_for(p,&st,3000)==p && (st&0xffff)==0x857f &&
        !ptrace(12,p,0,(L)regs) && (L)regs[10]==-38;
    if(p>0)end_group(p);
    dresult("trace",good,good,regs[15]);
}
static void dmm(void) {
    dsnap("mm",0);
    L p=dreader(0);
    struct ln path={0};ls(&path,"/proc/");lsd(&path,p);ls(&path,"/mem");lc(&path,0);
    L fd=sc(NR_OPEN,path.b,0,0);U done=0,max=0;
    for (int i=0;i<512 && fd>=0;i++) {
        U t=rdtsc();if(dpread(fd,dsrc,65536,(U)dbuf)==65536)done++;
        t=us_of(rdtsc()-t); if(t>max)max=t;
    }
    G->done=1;int good=dreap(p);
    sc(NR_CLOSE,fd,0,0);
    dresult("mm",good && fd>=0,done,max);
}
static void dthread(void *unused) { (void)unused; G->ready=1;while(!G->done)yield(); }
static void deligible(void) {
    G->ready=G->done=0;
    struct thr th;
    int good=spawn(&th,dthread,0)>0 && await(&G->ready,2000);
    dsnap("eligible",0);
    for(int i=0;i<64;i++)if(dpread(dfd,dbuf,8,0)!=8)good=0;
    dresult("eligible",good,G->ready,0);G->done=1;if(good)join(&th);
}
/* The disk boot gets a private writable image. Copy in both directions,
   through both transfer APIs, and check offsets and the bytes on return. */
static void dvolume(void) {
    L disk=sc(NR_OPEN,"/mnt/copied",0102,0600);
    U st[18]={0};
    dsnap("volume",0);
    int good=disk>=0 && sc(5,disk,st,0)==0 && st[0]!=1 && sc(8,dfd,0,0)==0 &&
        sc6(40,disk,dfd,0,8192,0,0)==8192 && sc(8,disk,0,1)==8192 && sc(8,dfd,0,1)==8192 &&
        sc(8,disk,0,0)==0 && sc(8,dout,0,0)==0 && sc6(326,disk,0,dout,0,8192,0)==8192 &&
        sc(8,disk,0,1)==8192 && sc(8,dout,0,1)==8192 && dpread(disk,dbuf,8192,0)==8192 &&
        dpread(dout,dbuf+1024,8192,0)==8192;
    for(U i=0;i<1024;i++)if(dbuf[i]!=i+1 || dbuf[1024+i]!=i+1)good=0;
    dresult("volume",good,st[0],8192);
    sc(NR_CLOSE,disk,0,0);
}
static void row_door(int volume) {
    dfd=sc(NR_OPEN,"/dr",0102,0600);dout=sc(NR_OPEN,"/do",0102,0600);
    for(U i=0;i<8192;i++){dsrc[i]=i+1;dbuf[i]=0;}
    if(dfd<0 || dout<0 || dpwrite(dfd,dsrc,65536,0)!=65536){say("DOOR setup failed");return;}
    if (volume) dvolume();
    dcalls();dposition();drace();dclaim();dmm();dtrace();dsignal();deligible();
    say(dsnapshot()?"DOOR snapshot ok":"DOOR snapshot failed");
    sc(NR_CLOSE,dfd,0,0);sc(NR_CLOSE,dout,0,0);sc(87,"/do",0,0);
}
