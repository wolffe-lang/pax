# paxnet.py — what the network tools share (px21, px22, px23): the Internet checksum,
# frame builders, and a model of what PAX must do with a frame, written
# from the RFCs and not from the kernel, for tools/net-peer (the other
# end of a socket netdev), tools/pcap-net (the capture's checker) and
# tools/gateway-probe.
#
# The model (`judge_ip`, `judge_arp`) names, for a frame that reaches
# PAX, the one thing PAX must do with it, in the words of the kernel's
# counters: a drop cause (`ip.checksum`, `icmp.type`, …), or `echo` (an
# echo request to answer), `reply` (an echo reply), `unreachable` (a
# datagram of an unknown protocol whose sender may be told) or `silent`
# (one whose sender may not). The order of the checks is RFC 791's
# header order as kernel/ip's header states it.
#
# px22 adds UDP: `judge_ip` names a UDP datagram's drop cause
# (`udp.short`, `udp.length`, `udp.checksum`, `udp.port-zero`) or calls
# it `udp` — a datagram a socket may take; whether one does is the
# sockets' state, which the model does not hold and the tools give or
# infer. And what the UDP witnesses (user/net/) and the scripts that
# play their other end agree on: the ports, the echo battery, the
# client's datagrams, the soak's, the DNS answer.
#
# px23 adds TCP: the segment's builder and parser, and — when the
# kernel under test speaks it (`TCP_SPOKEN`, which the TCP tools set;
# kernel/kmain_net does not start kernel/tcp, and a datagram of
# protocol 6 is to it one of an unknown protocol) — `judge_ip` names a
# segment's drop cause (`tcp.short`, `tcp.header`, `tcp.checksum`,
# `tcp.broadcast`, `tcp.port-zero`, `tcp.option`) or calls it `tcp`: a
# segment for a connection, a listener or nobody, which is the
# connections' state and tools/paxtcp.py's and tools/pcap-net's to say.
# And the stream the TCP witnesses carry (user/net/say.h's pattern).
#
# Written from RFC 768, RFC 791, RFC 792, RFC 826, RFC 862, RFC 894,
# RFC 1035, RFC 1071, RFC 1122 §3.2, §4.1 and §4.2 and RFC 9293 §3.1.
# No network stack's source.
import struct

PAX_MAC = bytes.fromhex("525400123456")
GW_MAC = bytes.fromhex("52550a000202")
PEER_MAC = bytes.fromhex("5254000000aa")
BCAST = b"\xff" * 6
ZERO6 = b"\x00" * 6
PAX_IP = bytes([10, 0, 2, 15])
GW_IP = bytes([10, 0, 2, 2])
PEER_IP = bytes([10, 0, 2, 100])
NOBODY_IP = bytes([10, 0, 2, 99])
FAR_IP = bytes([192, 0, 2, 1])
NETMASK = bytes([255, 255, 255, 0])
SUBNET_BCAST = bytes([10, 0, 2, 255])
LIMITED_BCAST = b"\xff" * 4
DNS_IP = bytes([10, 0, 2, 3])
DNS_MAC = bytes.fromhex("52550a000203")
LOOPBACK = bytes([127, 0, 0, 1])
ECHO_IDENT = 0x5058
EXPERIMENTAL = b"\x88\xb5"
MARKER = (BCAST + PAX_MAC + EXPERIMENTAL + b"PAX").ljust(60, b"\x00")


def mac(text):
    b = bytes(int(x, 16) for x in text.split(":"))
    if len(b) != 6:
        raise ValueError(text)
    return b


def ip(text):
    b = bytes(int(x) for x in text.split("."))
    if len(b) != 4:
        raise ValueError(text)
    return b


def dotted(b):
    return ".".join(str(x) for x in b)


def csum(b):
    """RFC 1071: the one's complement of the one's-complement sum of
    16-bit big-endian words, an odd last byte a word's high byte. 0 over
    data that already holds its checksum."""
    if len(b) % 2:
        b = b + b"\x00"
    s = sum(struct.unpack(">%dH" % (len(b) // 2), b))
    while s >> 16:
        s = (s & 0xffff) + (s >> 16)
    return (~s) & 0xffff


def pattern(n):
    return bytes((k * 7) & 0xff for k in range(n))


def arp(dst, src, op, sha, spa, tha, tpa, hrd=1, pro=0x0800, hln=6, pln=4):
    return dst + src + b"\x08\x06" + struct.pack(">HHBBH", hrd, pro, hln, pln, op) + sha + spa + tha + tpa


def ipv4(src, dst, proto, payload, ttl=64, ident=0, flags=0x4000, tos=0, options=b"", total=None, version=4, ihl=None, check=None):
    """An IPv4 datagram. `total`, `ihl` and `check` override what would
    be right, for the malformed ones."""
    n = 20 + len(options)
    words = n // 4 if ihl is None else ihl
    length = n + len(payload) if total is None else total
    h = struct.pack(">BBHHHBBH4s4s", version << 4 | words, tos, length, ident, flags, ttl, proto, 0, src, dst) + options
    c = csum(h) if check is None else check
    return h[:10] + struct.pack(">H", c) + h[12:] + payload


def icmp(kind, code, rest, data, check=None):
    m = struct.pack(">BBH", kind, code, 0) + rest + data
    c = csum(m) if check is None else check
    return m[:2] + struct.pack(">H", c) + m[4:]


def echo(kind, ident, seq, data, code=0, check=None):
    return icmp(kind, code, struct.pack(">HH", ident, seq), data, check)


def frame(dst, src, datagram):
    return dst + src + b"\x08\x00" + datagram


def pad60(f):
    return f.ljust(60, b"\x00")


def be16(b, o):
    return b[o] << 8 | b[o + 1]


def is_broadcast(a):
    return a in (LIMITED_BCAST, SUBNET_BCAST)


def on_link(a):
    return bytes(x & m for x, m in zip(a, NETMASK)) == bytes(x & m for x, m in zip(PAX_IP, NETMASK))


def next_hop(dst):
    return dst if on_link(dst) else GW_IP


def source_ok(src):
    return (src != b"\x00" * 4 and src[0] != 127 and src[0] < 224 and not is_broadcast(src) and src != PAX_IP)


def options_verdict(o):
    i = 0
    while i < len(o):
        t = o[i]
        if t == 0:
            return None
        if t == 1:
            i += 1
            continue
        if i + 1 >= len(o):
            return "ip.option"
        n = o[i + 1]
        if n < 2 or i + n > len(o):
            return "ip.option"
        if t in (131, 137):
            return "ip.source-route"
        i += n
    return None


def judge_ip(f):
    """What PAX must do with the IPv4 frame `f` (which reached its
    station): (verdict, ihl, total)."""
    if len(f) < 34:
        return "ip.short", 0, 0
    h = f[14:]
    if h[0] >> 4 != 4:
        return "ip.version", 0, 0
    ihl = (h[0] & 15) * 4
    total = be16(h, 2)
    if ihl < 20:
        return "ip.ihl", ihl, total
    if len(f) < 14 + ihl:
        return "ip.short", ihl, total
    if csum(h[:ihl]) != 0:
        return "ip.checksum", ihl, total
    if total < ihl or 14 + total > len(f):
        return "ip.length", ihl, total
    if h[8] == 0:
        return "ip.ttl", ihl, total
    if be16(h, 6) & 0x3fff:
        return "ip.fragment", ihl, total
    if not source_ok(h[12:16]):
        return "ip.source", ihl, total
    v = options_verdict(h[20:ihl])
    if v:
        return v, ihl, total
    dst = h[16:20]
    if dst != PAX_IP and not is_broadcast(dst):
        return "ip.other", ihl, total
    if h[9] == 17:
        return judge_udp(h, ihl, total), ihl, total
    if h[9] == 6 and TCP_SPOKEN:
        return judge_tcp(f, h, ihl, total), ihl, total
    if h[9] != 1:
        if f[0] & 1 or is_broadcast(dst):
            return "silent", ihl, total
        return "unreachable", ihl, total
    m = h[ihl:total]
    if len(m) < 8:
        return "icmp.short", ihl, total
    if csum(m) != 0:
        return "icmp.checksum", ihl, total
    if m[0] == 8 and m[1] == 0:
        return ("icmp.broadcast" if is_broadcast(dst) else "echo"), ihl, total
    if m[0] == 0 and m[1] == 0:
        return "reply", ihl, total
    if m[0] == 3 and len(m) >= 36 and m[8] == 0x45:
        # px23: a destination unreachable that quotes a whole header and
        # 8 bytes: counted `errors received`, and its protocol's to use.
        return "icmp.error", ihl, total
    return "icmp.type", ihl, total


def judge_arp(f):
    """What PAX must do with the ARP frame `f`: `bad`, `conflict`,
    `request` (for PAX: answer it), `reply` (to PAX), or `other` (for
    another address); and whether the sender may teach the cache."""
    if len(f) < 42 or f[14:20] != b"\x00\x01\x08\x00\x06\x04":
        return "bad", False
    op = be16(f, 20)
    sha, spa, tpa = f[22:28], f[28:32], f[38:42]
    if op not in (1, 2) or sha == ZERO6 or sha[0] & 1:
        return "bad", False
    if spa == PAX_IP:
        return "conflict", False
    teaches = spa != b"\x00" * 4 and spa != LIMITED_BCAST
    if tpa != PAX_IP:
        return "other", teaches
    return ("request" if op == 1 else "reply"), teaches


def echo_reply_to(f, ihl, total, ident, to_mac):
    """PAX's whole reply frame to the echo request in frame `f`."""
    h = f[14:]
    m = h[ihl:total]
    answer = icmp(0, 0, m[4:8], m[8:])
    return pad60(frame(to_mac, PAX_MAC, ipv4(PAX_IP, h[12:16], 1, answer, ident=ident)))


def unreachable_for(f, ihl, total, ident, to_mac):
    """PAX's whole protocol-unreachable frame for the datagram in `f`."""
    h = f[14:]
    quote = h[:ihl + min(8, total - ihl)]
    m = icmp(3, 2, b"\x00" * 4, quote)
    return pad60(frame(to_mac, PAX_MAC, ipv4(PAX_IP, h[12:16], 1, m, ident=ident)))


def echo_request_from_pax(dst_ip, seq, n, ident, to_mac):
    """The whole frame of PAX's echo request number `seq`, `n` data bytes."""
    return pad60(frame(to_mac, PAX_MAC, ipv4(PAX_IP, dst_ip, 1, echo(8, ECHO_IDENT, seq, pattern(n)), ident=ident)))


def pax_arp_request(target_ip):
    return pad60(arp(BCAST, PAX_MAC, 1, PAX_MAC, PAX_IP, ZERO6, target_ip))


def pax_arp_reply(to_mac, to_ip):
    return pad60(arp(to_mac, PAX_MAC, 2, PAX_MAC, PAX_IP, to_mac, to_ip))


# --- UDP (px22) ----------------------------------------------------------------

ECHO_PORT = 7          # RFC 862: user/net/udpecho's
SERVICE_PORT = 9099    # where udpecho says "ready", and the reversing server
EXTRA_PORT = 9098      # where a second udpecho says "ready" for the wider battery
HOLD_PORT = 4030       # user/net/udphold's
HOLD_READY = 9097      # where udphold says "ready"
HOLD_BURST = 60        # datagrams of DATA_MAX bytes it is then sent
ASKER_PORT = 40000     # the port the echo battery comes from
DISCARD_PORT = 9       # a port no witness binds
DNS_PORT = 53
EPHEMERAL = range(32768, 61000)  # ip(7)'s default local range, PAX's too
DATA_MAX = 1472
DNS_NAME = "pax.test"
DNS_ANSWER = bytes([192, 0, 2, 53])
DNS_TTL = 60


def udp_sum(src, dst, segment):
    """The UDP checksum of `segment` (its checksum field zero, or its
    own for a check: the result is then 0) from `src` to `dst`."""
    return csum(src + dst + struct.pack(">BBH", 0, 17, len(segment)) + segment)


def udp(sport, dport, data, src, dst, check=None, length=None):
    """A UDP datagram (an IPv4 payload). `check` and `length` override
    what would be right, for the malformed ones; `check=0` is "the
    sender made none"."""
    n = 8 + len(data) if length is None else length
    seg = struct.pack(">HHHH", sport, dport, n, 0) + data
    if check is None:
        check = udp_sum(src, dst, seg[:n] if n <= len(seg) else seg) or 0xffff
    return seg[:6] + struct.pack(">H", check) + seg[8:]


def judge_udp(h, ihl, total):
    """What PAX must do with the UDP datagram of the IPv4 datagram `h`
    (header `ihl` bytes, total length `total`), which passed the IP
    rules: a drop cause, or `udp` (for a socket, if one takes it)."""
    u = h[ihl:total]
    if len(u) < 8:
        return "udp.short"
    n = be16(u, 4)
    if n < 8 or n > len(u):
        return "udp.length"
    if be16(u, 6) != 0 and udp_sum(h[12:16], h[16:20], u[:n]) != 0:
        return "udp.checksum"
    if be16(u, 2) == 0:
        return "udp.port-zero"
    return "udp"


def udp_fields(f):
    """(source port, destination port, data, whether a checksum was made)
    of the valid UDP frame `f`."""
    ihl = (f[14] & 15) * 4
    u = f[14 + ihl:14 + be16(f, 16)]
    return be16(u, 0), be16(u, 2), u[8:be16(u, 4)], be16(u, 6) != 0


def udp_from_pax(dst_ip, sport, dport, data, ident, to_mac):
    """The whole frame of a UDP datagram PAX sends: 20-byte header, DF,
    time to live 64, a checksum made."""
    return pad60(frame(to_mac, PAX_MAC, ipv4(PAX_IP, dst_ip, 17, udp(sport, dport, data, PAX_IP, dst_ip), ident=ident)))


def port_unreachable_for(f, ihl, total, ident, to_mac):
    """PAX's whole port-unreachable frame (type 3, code 3) for the
    datagram in `f`."""
    h = f[14:]
    quote = h[:ihl + min(8, total - ihl)]
    m = icmp(3, 3, b"\x00" * 4, quote)
    return pad60(frame(to_mac, PAX_MAC, ipv4(PAX_IP, h[12:16], 1, m, ident=ident)))


def sum_zero(sport, dport, text, src, dst):
    """`text` (an even number of bytes) and two more bytes that make the
    UDP checksum of the datagram come out zero, which RFC 768 has sent
    as 0xffff."""
    assert len(text) % 2 == 0
    seg = struct.pack(">HHHH", sport, dport, 8 + len(text) + 2, 0) + text + b"\x00\x00"
    data = text + struct.pack(">H", udp_sum(src, dst, seg))
    assert udp(sport, dport, data, src, dst)[6:8] == b"\xff\xff"
    return data


def hold_datagram(i):
    """Datagram `i` of the burst udphold sleeps through."""
    return bytes([i]) + bytes((i * 3 + k) & 0xff for k in range(1, DATA_MAX))


def echo_battery():
    """What every script sends udpecho first: 1, 2, 64, 512 and 1472
    bytes."""
    return [b"a", b"bc"] + [bytes((k * 11 + n) & 0xff for k in range(n)) for n in (64, 512, DATA_MAX)]


def soak_datagram(i):
    """Datagram `i` of the soak into PAX: 56 bytes, the first four `i`."""
    return struct.pack(">I", i) + bytes((i * 7 + k * 13) & 0xff for k in range(52))


def soak_request(i):
    """Datagram `i` of user/net/udpsoak: 64 bytes, the first four `i`."""
    return struct.pack(">I", i) + bytes((i * 7 + k * 13) & 0xff for k in range(4, 64))


def client_script():
    """user/net/udpclient's datagrams, in order: four on its connected
    socket, one on a socket with no peer."""
    return [b"hello from PAX", b"x", b"the third datagram, on a connected socket",
            bytes(ord("a") + i % 23 for i in range(DATA_MAX)), b"sendto, no connect"]


def dns_question(q):
    """The (name, type, class) of the one question of the DNS query `q`
    (RFC 1035 §4.1), or None when it is not a query with one question."""
    if len(q) < 17 or q[2] & 0x80 or be16(q, 4) != 1 or be16(q, 6) or be16(q, 8) or be16(q, 10):
        return None
    o, labels = 12, []
    while o < len(q) and q[o]:
        n = q[o]
        if n > 63 or o + 1 + n > len(q):
            return None
        labels.append(q[o + 1:o + 1 + n].decode("ascii", "replace"))
        o += 1 + n
    if o + 5 != len(q):
        return None
    return ".".join(labels), be16(q, o + 1), be16(q, o + 3)


def dns_answer(q):
    """The DNS server's answer to query `q`: one A record for DNS_NAME
    (the name a pointer to the question's), NXDOMAIN for any other."""
    name, qtype, qclass = dns_question(q)
    if name == DNS_NAME and qtype == 1 and qclass == 1:
        rr = b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, DNS_TTL, 4) + DNS_ANSWER
        return q[:2] + struct.pack(">HHHHH", 0x8180, 1, 1, 0, 0) + q[12:] + rr
    return q[:2] + struct.pack(">HHHHH", 0x8183, 1, 0, 0, 0) + q[12:]


# --- TCP (px23) ----------------------------------------------------------------

TCP_SPOKEN = False     # set by the tools whose kernel starts kernel/tcp

# px24 (tests/mpx4-ready): the echo server on epoll and the wolf witness.
READY_ECHO = 7             # user/net/epollecho's port
READY_UDP = 9711           # where epollecho says "ready" (a UDP datagram)
READY_WOLF = 7101          # user/net/waitwolf's `serve`
READY_WOLF_SAYS = 9712     # where it says "ready" (a connection, one line)
READY_WOLF_CALL = 9713     # where `waitwolf call` connects
READY_N = 64               # connections the echo server holds at once
READY_WOLF_N = 12          # connections the wolf witness holds at once (wolf-lang#713)
READY_WOLF_REQS = 3        # requests on each of `waitwolf call`'s


def storm_message(rnd, i):
    """The 48 bytes user/net/epollecho's driver sends on connection `i`
    in round `rnd`: its text, dots, a newline."""
    b = b"storm %d connection %d " % (rnd, i)
    return b + b"." * (47 - len(b)) + b"\n"
FIN, SYN, RST, PSH, ACK, URG = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
MSS = 1460             # what PAX announces: the MTU less the two headers
PAX_WSCALE = 8         # RFC 7323 window scale shift PAX announces (up to 16 MiB)
DEFAULT_TCP_PROFILE = "legacy"  # stays legacy until window scaling, timestamps and SACK land
M32 = 0xffffffff


def flag_names(flags):
    return "".join(n for b, n in ((SYN, "S"), (FIN, "F"), (RST, "R"), (PSH, "P"), (ACK, "."), (URG, "U")) if flags & b) or "-"


def tcp_sum(src, dst, segment):
    """The TCP checksum of `segment` (its checksum field zero, or its
    own for a check: the result is then 0) from `src` to `dst`."""
    return csum(src + dst + struct.pack(">BBH", 0, 6, len(segment)) + segment)


def mss_option(mss=MSS):
    return struct.pack(">BBH", 2, 4, mss)


def wscale_option(shift=PAX_WSCALE):
    return struct.pack(">BBB", 3, 3, shift & 0xff)


def sack_ok_option():
    return b"\x04\x02"


def ts_option(tsval, tsecr=0):
    return struct.pack(">BBII", 8, 10, tsval & M32, tsecr & M32)


def sack_option(blocks):
    return struct.pack(">BB", 5, 2 + 8 * len(blocks)) + b"".join(struct.pack(">II", l & M32, r & M32) for l, r in blocks)


def pax_options(flags, wscale=None, sack_ok=False, ts=None, sack_blocks=None):
    """Canonical TCP option bytes PAX emits, exact order and NOP padding
    (always a multiple of 4 bytes; never padded with trailing zeros).

    - RST: none.
    - SYN (active or passive): MSS(4), then optional SACK-OK(2) and/or
      TS(10) padded with NOPs to 4-byte alignment, then optional NOP +
      WScale(3).
    - Non-SYN: optional NOP+NOP+TS(10), then optional NOP+NOP+SACK(...).
    """
    if flags & RST:
        return b""
    if flags & SYN:
        out = mss_option()
        if sack_ok and ts is not None:
            out += sack_ok_option() + ts_option(ts[0], ts[1])
        elif ts is not None:
            out += b"\x01\x01" + ts_option(ts[0], ts[1])
        elif sack_ok:
            out += b"\x01\x01" + sack_ok_option()
        if wscale is not None:
            out += b"\x01" + wscale_option(wscale)
        return out
    out = b""
    if ts is not None:
        out += b"\x01\x01" + ts_option(ts[0], ts[1])
    if sack_blocks:
        out += b"\x01\x01" + sack_option(sack_blocks)
    return out


def tcp(sport, dport, seq, ack, flags, window, data, src, dst, options=b"", check=None, doff=None, urgent=0):
    """A TCP segment (an IPv4 payload). `options` is padded to a
    multiple of four with zeros; `check` and `doff` override what would
    be right, for the malformed ones."""
    options = options + b"\x00" * (-len(options) % 4)
    words = (20 + len(options)) // 4 if doff is None else doff
    seg = struct.pack(">HHIIBBHHH", sport, dport, seq & M32, ack & M32, words << 4, flags, window, 0, urgent) + options + data
    c = tcp_sum(src, dst, seg) if check is None else check
    return seg[:16] + struct.pack(">H", c) + seg[18:]


def tcp_options(o):
    """The options in the bytes `o`: a list of (kind, value bytes), or
    None when they do not parse (a length under 2, or past the end; an
    MSS option that is not 4 bytes)."""
    out, i = [], 0
    while i < len(o):
        k = o[i]
        if k == 0:
            break
        if k == 1:
            i += 1
            continue
        if i + 1 >= len(o):
            return None
        n = o[i + 1]
        if n < 2 or i + n > len(o) or (k == 2 and n != 4):
            return None
        out.append((k, o[i + 2:i + n]))
        i += n
    return out


def judge_tcp(f, h, ihl, total):
    """What PAX must do with the TCP segment of the IPv4 datagram `h`
    in frame `f`, which passed the IP rules: a drop cause, or `tcp`."""
    t = h[ihl:total]
    if len(t) < 20:
        return "tcp.short"
    doff = (t[12] >> 4) * 4
    if doff < 20 or doff > len(t):
        return "tcp.header"
    if tcp_sum(h[12:16], h[16:20], t) != 0:
        return "tcp.checksum"
    if is_broadcast(h[16:20]) or f[0] & 1:
        return "tcp.broadcast"
    if be16(t, 0) == 0 or be16(t, 2) == 0:
        return "tcp.port-zero"
    if tcp_options(t[20:doff]) is None:
        return "tcp.option"
    return "tcp"


class Segment:
    """The fields of the valid TCP frame `f`."""

    def __init__(self, f):
        ihl = (f[14] & 15) * 4
        total = be16(f, 16)
        t = f[14 + ihl:14 + total]
        self.src, self.dst = f[26:30], f[30:34]
        self.sport, self.dport = be16(t, 0), be16(t, 2)
        self.seq, self.ack = struct.unpack(">II", t[4:12])
        self.doff = (t[12] >> 4) * 4
        self.flags = t[13]
        self.window = be16(t, 14)
        self.urgent = be16(t, 18)
        self.raw_options = t[20:self.doff]
        self.options = tcp_options(self.raw_options) or []
        self.data = t[self.doff:]
        self.ident = be16(f, 18)
        # What it takes of the sequence space.
        self.space = len(self.data) + (1 if self.flags & SYN else 0) + (1 if self.flags & FIN else 0)

    def mss(self):
        for k, v in self.options:
            if k == 2 and len(v) == 2:
                return be16(v, 0)
        return None

    def wscale(self):
        for k, v in self.options:
            if k == 3 and len(v) == 1:
                return v[0]
        return None

    def sack_ok(self):
        for k, v in self.options:
            if k == 4 and len(v) == 0:
                return True
        return False

    def timestamps(self):
        for k, v in self.options:
            if k == 8 and len(v) == 8:
                return struct.unpack(">II", v)
        return None

    def sacks(self):
        out = []
        for k, v in self.options:
            if k == 5 and len(v) >= 8 and len(v) % 8 == 0:
                for off in range(0, len(v), 8):
                    out.append(struct.unpack(">II", v[off:off + 8]))
        return out

    def __str__(self):
        return "%s:%d > %s:%d [%s] seq %d ack %d win %d len %d" % (
            dotted(self.src), self.sport, dotted(self.dst), self.dport, flag_names(self.flags), self.seq, self.ack, self.window, len(self.data))


def tcp_from_pax(dst_ip, sport, dport, seq, ack, flags, window, data, ident, to_mac, options=None):
    """The whole frame of a TCP segment PAX sends: 20-byte IP header,
    DF, time to live 64; exact TCP option bytes (default: MSS on SYN,
    none elsewhere)."""
    opts = (mss_option() if flags & SYN else b"") if options is None else options
    return pad60(frame(to_mac, PAX_MAC, ipv4(PAX_IP, dst_ip, 6, tcp(sport, dport, seq, ack, flags, window, data, PAX_IP, dst_ip, options=opts), ident=ident)))


def seq_lt(a, b):
    """Whether sequence number `a` comes before `b` (modulo 2^32)."""
    return a != b and ((b - a) & M32) < 0x80000000


def seq_leq(a, b):
    return ((b - a) & M32) < 0x80000000


class TcpTrack:
    """Per-connection wire state for strict byte-for-byte checking of PAX's
    TCP segments (RFC 9293, RFC 7323, RFC 2018)."""

    def __init__(self):
        self.gaps_seen = 0     # identification gaps when PAX last sent on this connection
        self.unknown = []      # ranges of `buf` never seen on the wire (pushed out of kernel/arp's queue)
        self.pax_iss = None    # PAX's SYN's sequence number
        self.pax_max = None    # the end of the highest sequence number PAX has sent
        self.pax_ack = None    # the last acknowledgement PAX sent
        self.pax_edge = None   # the right edge of the window PAX last advertised
        self.pax_fin = None    # the sequence number of PAX's FIN
        self.pax_syn_ws = False
        self.pax_syn_sack = False
        self.pax_syn_ts = False
        self.pax_wscale = None     # negotiated shift PAX uses for its advertised window
        self.peer_wscale = None    # negotiated shift peer uses for its advertised window
        self.sack_ok = False       # both sides offered SACK-Permitted
        self.ts_ok = False         # both sides offered Timestamps
        self.pax_last_tsval = None
        self.pax_last_tsecr = None
        self.peer_ts_recent = None
        self.peer_tsvals = set()   # valid peer TSvals received on this connection
        self.ts_last_ack = None    # initial Last.ACK.sent from SYN/SYN-ACK per RFC 7323 §4.3
        self.ts_history = []       # [(tsval, end_seq_or_None)] of valid RFC 7323 §4.3 TS.Recent updates
        self.ts_pending = []       # [(seq, tsval, end_seq_or_None)] arrived ahead of host-seen pax_ack
        self.peer_ranges = []      # merged (start, end) sequence ranges actually received from peer
        self.peer_iss = None
        self.peer_max = None   # the end of the highest sequence number sent to PAX
        self.peer_edge = None  # the furthest right edge the other end has opened
        self.peer_mss = 536
        self.peer_fin = None   # the sequence number of the FIN sent to PAX
        self.base = None       # the sequence number of buf[0]
        self.buf = bytearray()  # what PAX sent from `base` on (pruned as it is acknowledged)


def add_seq_range(ranges, s, e):
    """Merge [s, e) into a list of non-overlapping mod-2^32 intervals."""
    if not seq_lt(s, e):
        return
    out = []
    for a, b in ranges:
        if seq_lt(e, a) or seq_lt(b, s):
            out.append((a, b))
        else:
            if seq_lt(a, s):
                s = a
            if seq_lt(e, b):
                e = b
    out.append((s, e))
    ranges[:] = out


def range_covered(ranges, s, e):
    """Whether every byte in [s, e) lies inside one merged interval in `ranges`."""
    if not seq_lt(s, e):
        return False
    for a, b in ranges:
        if seq_leq(a, s) and seq_leq(e, b):
            return True
    return False


def prune_seq_ranges(ranges, ack):
    """Drop portions of `ranges` at or below `ack`."""
    out = []
    for a, b in ranges:
        if seq_leq(b, ack):
            continue
        if seq_lt(a, ack):
            a = ack
        out.append((a, b))
    ranges[:] = out


def reset_form(seg, trigger):
    """Whether `seg`, a reset from PAX, is RFC 9293 §3.10.7.1's answer
    to `trigger`, a segment that reached PAX and named no connection."""
    if trigger is None:
        return False
    if trigger.flags & ACK:
        return seg.flags == RST and seg.seq == trigger.ack
    return seg.flags == RST | ACK and seg.seq == 0 and seg.ack == (trigger.seq + trigger.space) & M32


def syn_profile(seg):
    """Classify PAX's active SYN option set, or None if not a valid canonical
    profile: 'legacy' (MSS), 'wscale' (MSS + WScale), or 'full' (MSS +
    SACK-OK + TS + WScale)."""
    ws = seg.wscale()
    sk = seg.sack_ok()
    ts = seg.timestamps()
    if ws is None and not sk and ts is None:
        return "legacy"
    if ws == PAX_WSCALE and not sk and ts is None:
        return "wscale"
    if ws == PAX_WSCALE and sk and ts is not None and ts[1] == 0:
        return "full"
    return None


def tcp_track_in(conns, last_in, key, seg):
    """Record a valid segment that reached PAX into connection tracker state."""
    last_in[key] = seg
    k = conns.get(key)
    fl = seg.flags
    if fl & SYN and not fl & (ACK | RST):
        last_in[("syn",) + key] = seg
        if k is None or k.peer_iss is not None:
            return
        return
    if k is None:
        return
    if fl & SYN and fl & ACK and not fl & RST and k.pax_iss is not None and k.peer_iss is None and seg.ack == (k.pax_iss + 1) & M32:
        k.peer_iss = seg.seq
        if seg.mss() is not None:
            k.peer_mss = min(seg.mss(), MSS)
        if k.pax_syn_ws and seg.wscale() is not None:
            k.pax_wscale = PAX_WSCALE
            k.peer_wscale = min(seg.wscale(), 14)
        if k.pax_syn_sack and seg.sack_ok():
            k.sack_ok = True
        ts = seg.timestamps()
        if k.pax_syn_ts and ts is not None:
            k.ts_ok = True
            k.peer_ts_recent = ts[0]
            k.ts_last_ack = (seg.seq + 1) & M32
            k.ts_history = [(ts[0], k.ts_last_ack)]
            k.peer_tsvals.add(ts[0])
    if k.peer_iss is None:
        return
    ts = seg.timestamps()
    if k.ts_ok and not (fl & RST):
        if ts is None:
            return
        if k.peer_ts_recent is not None and seq_lt(ts[0], k.peer_ts_recent):
            return
        k.peer_tsvals.add(ts[0])
        if (fl & ACK) and not (fl & SYN):
            ack_ok = k.pax_max is None or seq_leq(seg.ack, (k.pax_max + 1) & M32)
            fits = True
            if k.pax_ack is not None and k.pax_edge is not None:
                rwnd = (k.pax_edge - k.pax_ack) & M32
                if seg.space == 0:
                    fits = (seg.seq == k.pax_ack) if rwnd == 0 else (seq_leq(k.pax_ack, seg.seq) and seq_lt(seg.seq, k.pax_edge))
                elif rwnd == 0:
                    fits = False
                else:
                    last = (seg.seq + seg.space - 1) & M32
                    fits = ((seq_leq(k.pax_ack, seg.seq) and seq_lt(seg.seq, k.pax_edge))
                            or (seq_leq(k.pax_ack, last) and seq_lt(last, k.pax_edge)))
            last_ack = k.pax_ack if k.pax_ack is not None else k.ts_last_ack
            if ack_ok and fits:
                end_seq = (seg.seq + seg.space) & M32 if seg.space > 0 else None
                if last_ack is None or seq_leq(seg.seq, last_ack):
                    if k.peer_ts_recent is None or seq_leq(k.peer_ts_recent, ts[0]):
                        k.peer_ts_recent = ts[0]
                        k.ts_history.append((ts[0], end_seq))
                else:
                    k.ts_pending.append((seg.seq, ts[0], end_seq))
    end = (seg.seq + seg.space) & M32
    if k.peer_max is None or seq_lt(k.peer_max, end):
        k.peer_max = end
    if seg.data and not (fl & (SYN | RST)):
        add_seq_range(k.peer_ranges, seg.seq, (seg.seq + len(seg.data)) & M32)
    if fl & FIN and not fl & RST and k.peer_fin is None:
        k.peer_fin = (seg.seq + len(seg.data)) & M32
    if fl & ACK and not fl & RST:
        wshift = 0 if (fl & SYN) else (k.peer_wscale or 0)
        edge = (seg.ack + (seg.window << wshift)) & M32
        if k.peer_edge is None or seq_lt(k.peer_edge, edge):
            k.peer_edge = edge
        if k.base is not None and seq_lt(k.base, seg.ack):
            gone = min((seg.ack - k.base) & M32, len(k.buf))
            del k.buf[:gone]
            k.unknown = [(max(lo - gone, 0), hi - gone) for lo, hi in k.unknown if hi > gone]
            k.base = (k.base + gone) & M32


def tcp_track_out(conns, last_in, key, seg, c, mode=None):
    """Validate a segment PAX sent against tracked state: returns
    `(why, want_options_bytes)` where `why` is None on success."""
    k = conns.get(key)
    fl = seg.flags
    expected = (mode.get("profile") if isinstance(mode, dict) else None) or DEFAULT_TCP_PROFILE
    if expected not in ("legacy", "wscale", "full"):
        return "unexpected TCP profile %r" % (expected,), None
    if fl & RST:
        c["tcp.resets-out"] = c.get("tcp.resets-out", 0) + 1
        if seg.raw_options:
            return "is a reset carrying TCP options", None
        if reset_form(seg, last_in.get(key)):
            return None, b""
        if k is not None and k.pax_max is not None and seg.seq == k.pax_max:
            return None, b""
        return "is a reset neither at PAX's own next sequence number nor in RFC 9293's form for the last segment sent to it", None
    want_opts = b""
    if fl & SYN:
        if seg.data:
            return "is a SYN with data", None
        p = last_in.get(("syn",) + key)
        if not fl & ACK:
            prof = syn_profile(seg)
            if prof is None:
                return "is a SYN with non-canonical options (%s)" % seg.raw_options.hex(), None
            if prof != expected:
                return "is a SYN of profile %s, expected %s" % (prof, expected), None
            if k is None or k.pax_iss != seg.seq:
                k = conns[key] = TcpTrack()
                c["tcp.connections"] = c.get("tcp.connections", 0) + 1
                k.pax_iss = seg.seq
                k.base = (seg.seq + 1) & M32
            k.pax_syn_ws = prof in ("wscale", "full")
            k.pax_syn_sack = prof == "full"
            k.pax_syn_ts = prof == "full"
            ts = seg.timestamps()
            if k.pax_syn_ts:
                if k.pax_last_tsval is not None and seq_lt(ts[0], k.pax_last_tsval):
                    return "moves TSval backward on SYN (%d -> %d)" % (k.pax_last_tsval, ts[0]), None
                k.pax_last_tsval = ts[0]
            want_opts = pax_options(
                fl,
                wscale=PAX_WSCALE if k.pax_syn_ws else None,
                sack_ok=k.pax_syn_sack,
                ts=(ts[0], 0) if k.pax_syn_ts else None,
            )
            if seg.sport not in EPHEMERAL:
                return "is a SYN from port %d, which is not an ephemeral port" % seg.sport, None
        else:
            if p is None or seg.ack != (p.seq + 1) & M32:
                return "is a SYN-ACK that acknowledges no SYN sent to PAX from there", None
            if k is None or k.pax_iss != seg.seq:
                k = conns[key] = TcpTrack()
                c["tcp.connections"] = c.get("tcp.connections", 0) + 1
                k.pax_iss = seg.seq
                k.base = (seg.seq + 1) & M32
            if k.peer_iss is None:
                k.peer_iss = p.seq
                k.peer_max = (p.seq + p.space) & M32
                if p.mss() is not None:
                    k.peer_mss = min(p.mss(), MSS)
            elif k.peer_iss != p.seq:
                return "is a SYN-ACK with the sequence number of another connection's", None
            p_ws = p.wscale()
            p_sack = p.sack_ok()
            p_ts = p.timestamps()
            s_ws = seg.wscale()
            s_sack = seg.sack_ok()
            s_ts = seg.timestamps()
            if s_ws is not None:
                if expected == "legacy":
                    return "sends Window Scale on SYN-ACK under legacy profile", None
                if p_ws is None:
                    return "sends Window Scale on SYN-ACK though peer SYN offered none", None
                if s_ws != PAX_WSCALE:
                    return "sends Window Scale %d on SYN-ACK, expected %d" % (s_ws, PAX_WSCALE), None
                k.pax_wscale = PAX_WSCALE
                k.peer_wscale = min(p_ws, 14)
            elif expected in ("wscale", "full") and p_ws is not None:
                return "omits Window Scale on SYN-ACK though peer SYN offered it", None
            if s_sack:
                if expected != "full":
                    return "sends SACK-Permitted on SYN-ACK under %s profile" % expected, None
                if not p_sack:
                    return "sends SACK-Permitted on SYN-ACK though peer SYN offered none", None
                k.sack_ok = True
            elif expected == "full" and p_sack:
                return "omits SACK-Permitted on SYN-ACK though peer SYN offered it", None
            if s_ts is not None:
                if expected != "full":
                    return "sends Timestamps on SYN-ACK under %s profile" % expected, None
                if p_ts is None:
                    return "sends Timestamps on SYN-ACK though peer SYN offered none", None
                if s_ts[1] != p_ts[0]:
                    return "echoes wrong timestamp %d on SYN-ACK (peer sent %d)" % (s_ts[1], p_ts[0]), None
                if k.pax_last_tsval is not None and seq_lt(s_ts[0], k.pax_last_tsval):
                    return "moves TSval backward on SYN-ACK (%d -> %d)" % (k.pax_last_tsval, s_ts[0]), None
                k.pax_last_tsval = s_ts[0]
                k.pax_last_tsecr = s_ts[1]
                k.ts_ok = True
                k.peer_ts_recent = p_ts[0]
                k.ts_last_ack = (p.seq + 1) & M32
                k.ts_history = [(p_ts[0], k.ts_last_ack)]
                k.peer_tsvals.add(p_ts[0])
            elif expected == "full" and p_ts is not None:
                return "omits Timestamps on SYN-ACK though peer SYN offered them", None
            want_opts = pax_options(
                fl,
                wscale=k.pax_wscale,
                sack_ok=k.sack_ok,
                ts=(s_ts[0], p_ts[0]) if k.ts_ok else None,
            )
    elif k is None or k.pax_iss is None or k.peer_iss is None:
        return "belongs to no connection whose SYNs the capture holds", None
    elif not fl & ACK:
        return "has neither SYN, RST nor ACK", None
    else:
        if seg.wscale() is not None or seg.sack_ok() or seg.mss() is not None:
            return "carries SYN-only option on a non-SYN segment", None
        ts_arg = None
        if k.ts_ok:
            s_ts = seg.timestamps()
            if s_ts is None:
                return "omits Timestamps on a connection that negotiated them", None
            tsval, tsecr = s_ts
            if k.pax_last_tsval is not None and seq_lt(tsval, k.pax_last_tsval):
                return "moves TSval backward (%d -> %d)" % (k.pax_last_tsval, tsval), None
            if tsecr not in k.peer_tsvals:
                return "echoes timestamp %d that the peer never sent" % tsecr, None
            if k.ts_history:
                proven = 0
                for idx, (tv, end_seq) in enumerate(k.ts_history):
                    if (end_seq is not None and seq_leq(end_seq, seg.ack)) or (
                        k.pax_last_tsecr is not None and seq_leq(tv, k.pax_last_tsecr)
                    ):
                        proven = idx
                if proven:
                    k.ts_history = k.ts_history[proven:]
                allowed = [tv for tv, _ in k.ts_history]
                if tsecr not in allowed:
                    return "echoes outdated timestamp %d (RFC 7323 TS.Recent is %d)" % (tsecr, k.ts_history[0][0]), None
                # Once PAX echoes a newer TS.Recent, earlier entries are causally retired.
                hit = 0
                for idx, (tv, _) in enumerate(k.ts_history):
                    if tv == tsecr:
                        hit = idx
                if hit:
                    k.ts_history = k.ts_history[hit:]
            elif k.peer_ts_recent is not None and tsecr != k.peer_ts_recent:
                return "echoes outdated timestamp %d (RFC 7323 TS.Recent is %d)" % (tsecr, k.peer_ts_recent), None
            if k.pax_last_tsecr is not None and seq_lt(tsecr, k.pax_last_tsecr):
                return "moves TSecr backward (%d -> %d)" % (k.pax_last_tsecr, tsecr), None
            k.pax_last_tsval = tsval
            k.pax_last_tsecr = tsecr
            ts_arg = (tsval, tsecr)
        elif seg.timestamps() is not None:
            return "sends Timestamps on a connection that did not negotiate them", None
        sacks = seg.sacks()
        if sacks:
            if not k.sack_ok:
                return "sends SACK blocks on a connection that did not negotiate SACK", None
            max_blks = 3 if k.ts_ok else 4
            if len(sacks) > max_blks:
                return "sends %d SACK blocks (at most %d fit)" % (len(sacks), max_blks), None
            for i, (bl, br) in enumerate(sacks):
                if not seq_lt(bl, br):
                    return "sends inverted SACK block [%d, %d)" % (bl, br), None
                if not seq_lt(seg.ack, bl):
                    return "sends SACK block [%d, %d) not above ACK %d" % (bl, br, seg.ack), None
                if not range_covered(k.peer_ranges, bl, br):
                    return "sends SACK block [%d, %d) covering bytes never received" % (bl, br), None
                for bl2, br2 in sacks[i + 1:]:
                    if not (seq_lt(br, bl2) or seq_lt(br2, bl)):
                        return "sends overlapping SACK blocks [%d,%d) and [%d,%d)" % (bl, br, bl2, br2), None
        want_opts = pax_options(fl, ts=ts_arg, sack_blocks=sacks or None)
    if fl & ACK:
        if k.peer_max is None or seq_lt(k.peer_max, seg.ack):
            return "acknowledges %d, a byte never sent to PAX (the last was before %s)" % (seg.ack, k.peer_max), None
        if k.pax_ack is not None and seq_lt(seg.ack, k.pax_ack):
            return "takes an acknowledgement back (from %d to %d)" % (k.pax_ack, seg.ack), None
        k.pax_ack = seg.ack
        prune_seq_ranges(k.peer_ranges, seg.ack)
        if k.ts_ok and k.ts_pending:
            still = []
            for pseq, ptv, pend in k.ts_pending:
                if pend is not None and seq_leq(pend, seg.ack):
                    # Already ACKed without Last.ACK.sent ever stopping at pseq: never updates TS.Recent.
                    continue
                if seq_leq(pseq, seg.ack):
                    # Still in flight when PAX emitted seg.ack == Last.ACK.sent >= pseq: qualifies once processed.
                    if k.peer_ts_recent is None or seq_leq(k.peer_ts_recent, ptv):
                        k.peer_ts_recent = ptv
                        k.ts_history.append((ptv, pend))
                else:
                    still.append((pseq, ptv, pend))
            k.ts_pending = still
        wshift = 0 if (fl & SYN) else (k.pax_wscale or 0)
        edge = (seg.ack + (seg.window << wshift)) & M32
        over = k.peer_fin is not None and seg.ack == (k.peer_fin + 1) & M32
        if not over:
            # RFC 7323 §2.4: right-shifting (RCV.ADV - RCV.NXT) by wshift
            # truncates at most (1 << wshift) - 1 low bits when RCV.NXT
            # advances by a non-multiple of 2**wshift; any larger drop is
            # a forbidden window shrink.
            slack = (1 << wshift) - 1
            if k.pax_edge is not None and seq_lt((edge + slack) & M32, k.pax_edge):
                return "moves the window's right edge back (from %d to %d)" % (k.pax_edge, edge), None
            if k.pax_edge is None or seq_lt(k.pax_edge, edge):
                k.pax_edge = edge
    if seg.space:
        if k.pax_max is not None and seq_lt(seg.seq, k.pax_max):
            c["tcp.retransmitted"] = c.get("tcp.retransmitted", 0) + 1
        if not fl & SYN and seq_lt(seg.seq, (k.pax_iss + 1) & M32):
            return "starts before the connection's first byte", None
    if seg.data:
        eff_mss = max(k.peer_mss, 64) - len(seg.raw_options)
        if len(seg.data) > eff_mss:
            return "carries %d bytes, more than the %d the other end's MSS allows" % (len(seg.data), eff_mss), None
        end = (seg.seq + len(seg.data)) & M32
        if k.peer_edge is not None and seq_lt(k.peer_edge, end):
            if len(seg.data) == 1 and seg.seq == k.peer_edge:
                c["tcp.probes"] = c.get("tcp.probes", 0) + 1
            else:
                return "ends at %d, past the window's edge %d" % (end, k.peer_edge), None
        if k.pax_fin is not None and seq_lt(k.pax_fin, end):
            return "carries data past its own FIN", None
        if seq_lt(seg.seq, k.base):
            skip = (k.base - seg.seq) & M32
            data, at = seg.data[skip:], 0
        else:
            data, at = seg.data, (seg.seq - k.base) & M32
        if at > len(k.buf):
            if c.get("ident-gaps", 0) == k.gaps_seen:
                return "leaves a gap in what PAX has sent (from %d)" % ((k.base + len(k.buf)) & M32), None
            k.unknown.append((len(k.buf), at))
            k.buf += bytes(at - len(k.buf))
        k.gaps_seen = c.get("ident-gaps", 0)
        old = bytes(k.buf[at:at + len(data)])
        same = True
        for i in range(len(old)):
            if old[i] != data[i] and not any(lo <= at + i < hi for lo, hi in k.unknown):
                same = False
                break
        if not same:
            return "carries other bytes than the first time for the same sequence numbers", None
        fresh = len(data) - len(old) + sum(max(0, min(hi, at + len(old)) - max(lo, at)) for lo, hi in k.unknown)
        if k.unknown:
            k.unknown = [(lo, hi) for lo, hi in k.unknown if not (at <= lo and hi <= at + len(data))]
        k.buf[at:at + len(data)] = data
        c["tcp.bytes-out"] = c.get("tcp.bytes-out", 0) + fresh
    if fl & FIN:
        at = (seg.seq + len(seg.data)) & M32
        if k.pax_fin is not None and k.pax_fin != at:
            return "is a FIN at another sequence number than the first", None
        k.pax_fin = at
    end = (seg.seq + seg.space) & M32
    if seg.space and (k.pax_max is None or seq_lt(k.pax_max, end)):
        k.pax_max = end
    if k.pax_max is None:
        k.pax_max = seg.seq
    return None, want_opts


def check_pax_tcp_frame(conns, last_in, key, f, to_mac, c, mode=None):
    """Full strict byte-for-byte check of a TCP frame sent by PAX.
    Returns `(why, want_frame)` where `why` is None if valid."""
    seg = Segment(f)
    why, want_opts = tcp_track_out(conns, last_in, key, seg, c, mode)
    if why:
        return why, None
    want = tcp_from_pax(seg.dst, seg.sport, seg.dport, seg.seq, seg.ack, seg.flags, seg.window, seg.data, seg.ident, to_mac, options=want_opts)
    if f != want:
        return "does not match canonical PAX wire bytes (options %s vs %s)" % (seg.raw_options.hex(), want_opts.hex()), want
    return None, want


def stream_pattern(off, n):
    """`n` bytes of the stream the bulk transfers carry, from offset
    `off` (user/net/say.h's pattern_fill): 1024-byte records, record r
    its number in 8 bytes, least significant first, then byte j = r * 31
    + j * 7 (mod 256)."""
    out = bytearray()
    while n > 0:
        r, j = off >> 10, off & 1023
        rec = bytearray((r * 31 + k * 7) & 0xff for k in range(1024))
        rec[0:8] = struct.pack("<Q", r)
        take = min(n, 1024 - j)
        out += rec[j:j + take]
        off += take
        n -= take
    return bytes(out)


# The ports the TCP witnesses and the scripts that play their other end
# agree on (user/mpx4-tcp.run).
TCP_ECHO = 7             # user/net/tcpecho's
TCP_SERVICE = 9099       # the peer's echo server; where tcpecho says "ready" (UDP)
TCP_READY_FORK = 9098    # where the forking tcpecho says "ready"
TCP_READY_FAULTS = 9096  # where the tcpecho of the fault battery says "ready"
TCP_BULK = 9100          # the peer's bulk receiver
TCP_BULK_IN = 7100       # user/net/tcpbulk recv's
TCP_BULK_NAP = 7140      # a tcpbulk recv that reads nothing at first
TCP_LEAVE = 9110         # the peer's receiver for tcpbulk leave
TCP_LEAVE_BYTES = 60000  # what tcpbulk leave writes before it closes
TCP_NAP_BYTES = 300000   # what the napping receiver is sent
TCP_READY_BULK = 9097    # where it says "ready"
TCP_CLOSED = 9           # a port nobody listens on
TCP_SILENT = 9001        # a port whose SYNs go unanswered
TCP_RESET = 9301         # a server that resets after the first bytes
TCP_MUTE = 9302          # a server that says nothing after the handshake
TCP_UNREACHABLE = 9003   # a port whose SYN draws an ICMP port unreachable (code 3)
TCP_NO_HOST = 9004       # one whose SYN draws an ICMP host unreachable (code 1)
TCP_WOLF = 7070          # user/net/tcpwolfd's
TCP_WOLF_READY = 9070    # where it says "ready" (a connection, one line)
TCP_WOLF_GATE = 9071     # answered only once its request waits in its queue
