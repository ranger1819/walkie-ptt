"""PC test of the network engine with fake audio (run: python3 tests/test_core.py)."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pttcore import CHUNK, Core, NullAudio  # noqa: E402


class FakeAudio(NullAudio):
    def __init__(self, tone):
        self.tone = tone
        self.played = []
        self.mic_opened = 0
        self.mic_closed = 0

    def mic_open(self):
        self.mic_opened += 1
        return True

    def mic_read(self, nbytes):
        time.sleep(0.04)
        return bytes([self.tone]) * nbytes

    def mic_close(self):
        self.mic_closed += 1

    def play(self, data):
        self.played.append(data)


def main():
    # two "phones" on one machine: different ports, each announcing to the other
    pa, pb = 50811, 50812
    a_audio, b_audio = FakeAudio(1), FakeAudio(2)
    a = Core(a_audio, port=pa, broadcast_addrs=lambda: ["127.0.0.1"])
    b = Core(b_audio, port=pb, broadcast_addrs=lambda: ["127.0.0.1"])
    # a announces to itself only (hears nothing); b announces to a's port.
    # a must learn b from b's hello and answer directly -> one-way discovery.
    orig_send = b._send

    def b_send(ptype, payload, addr):
        if addr == ("127.0.0.1", pb):
            addr = ("127.0.0.1", pa)
        orig_send(ptype, payload, addr)
    b._send = b_send
    a.start()
    b.start()
    time.sleep(2.5)
    assert a.peer_count() == 1, a.peers
    assert b.peer_count() == 1, b.peers
    print("discovery ok:", a.peer_list(), b.peer_list())

    a.start_talking()
    time.sleep(1.0)
    assert b.receiving()
    a.stop_talking()
    time.sleep(0.6)
    assert not b.receiving()
    assert len(b_audio.played) >= 15, len(b_audio.played)
    assert all(p == bytes([1]) * CHUNK for p in b_audio.played)
    assert a_audio.played == []
    assert a_audio.mic_opened == 1 and a_audio.mic_closed == 1
    print("a -> b audio ok:", len(b_audio.played), "packets")

    # half duplex: while b talks it must not play incoming audio
    n_before = len(b_audio.played)
    b.start_talking()
    a.start_talking()
    time.sleep(0.6)
    a.stop_talking()
    time.sleep(0.3)   # let packets already in flight be discarded
    b.stop_talking()
    time.sleep(0.3)
    assert len(b_audio.played) == n_before
    print("half duplex ok")

    # junk and foreign packets are ignored
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(b"hello world", ("127.0.0.1", pa))
    s.sendto(b"", ("127.0.0.1", pa))
    s.close()
    time.sleep(0.3)
    assert a.peer_count() == 1

    # a leaving is noticed right away; a silent phone times out
    a.stop()
    time.sleep(0.5)
    assert b.peer_count() == 0, b.peers
    print("leave ok")
    b.stop()
    print("ALL OK")


if __name__ == "__main__":
    main()
