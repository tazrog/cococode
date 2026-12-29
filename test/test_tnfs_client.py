"""a small TNFS client for the tests"""
import socket, struct
class C:
    def __init__(self, port, tcp=False):
        self.tcp = tcp; self.s = socket.socket(socket.AF_INET, socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM); self.s.settimeout(2); self.s.connect(("127.0.0.1", port)); self.id = self.seq = 0; r = self.raw(0, b"\x02\x01/\0\0\0"); assert r[4] == 0; self.id = struct.unpack("<H", r[:2])[0]; self.hello = r[4:]
    def raw(self, c, d=b"", again=False):
        if not again: self.seq = self.seq + 1 & 255
        self.s.send(struct.pack("<HBB", self.id, self.seq, c) + d); r = self.s.recv(2048)
        while r[2] != self.seq or r[3] != c: r = self.s.recv(2048)              # tnfsd says some things twice
        return r
    def __call__(self, c, d=b"", again=False): return self.raw(c, d, again)[4:]
