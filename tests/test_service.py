"""PC test: screen <-> background service <-> other phone, with fake audio."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pttcore import CHUNK, Core
from pttservice import Remote, ServiceLoop
import pttservice
from test_core import FakeAudio

pttservice.RING_AFTER_IDLE = 2.0

def main():
    pa, pb = 50821, 50822
    ctrl = ("127.0.0.1", 50823)
    rings = []
    spk = FakeAudio(9)
    # phone A = service + screen ; phone B = plain Core
    a_core = Core(spk, port=pa, broadcast_addrs=lambda: ["127.0.0.1"])
    orig = a_core._send
    a_core._send = lambda t, p, addr: orig(t, p, ("127.0.0.1", pb) if addr == ("127.0.0.1", pa) else addr)
    def ring():
        rings.append(len(spk.played)); time.sleep(0.5)
    svc = ServiceLoop(a_core, ring=ring, ctrl_addr=ctrl)
    svc.start(); svc.run_in_thread()
    b_audio = FakeAudio(2)
    b = Core(b_audio, port=pb, broadcast_addrs=lambda: ["127.0.0.1"])
    b.start()
    mic = FakeAudio(7)
    ui = Remote(mic, ctrl_addr=ctrl)

    def pump(sec):
        end = time.time() + sec
        while time.time() < end:
            ui.poll(); time.sleep(0.1)

    pump(2.5)
    assert ui.service_alive() and ui.peer_count() == 1, ui._state
    print("screen sees 1 phone via service")

    # screen talks -> B hears the screen's microphone
    ui.start_talking(); pump(1.0); ui.stop_talking(); pump(0.3)
    assert len(b_audio.played) >= 15 and all(p == bytes([7]) * CHUNK for p in b_audio.played)
    assert mic.mic_opened == 1 and mic.mic_closed == 1
    print("screen -> B ok:", len(b_audio.played), "packets")

    # B talks while screen is open -> plays, no ring, screen shows receiving
    b.start_talking(); pump(0.8)
    assert ui.receiving()
    b.stop_talking(); pump(0.5)
    assert rings == [] and len(spk.played) >= 10, (rings, len(spk.played))
    print("B -> A with app open: no ring ok")

    # app closed (no polling) and quiet for a while -> ring first, then full message
    time.sleep(2.8)
    before = len(spk.played)
    b.start_talking(); time.sleep(1.0); b.stop_talking(); time.sleep(1.2)
    assert len(rings) == 1 and rings[0] == before, (rings, before)
    got = len(spk.played) - before
    assert got >= 20, got            # nothing lost while ringing
    print("B -> A with app closed: rang once, then played", got, "packets")

    # quick follow-up message does not ring again
    b.start_talking(); time.sleep(0.5); b.stop_talking(); time.sleep(0.5)
    assert len(rings) == 1
    print("follow-up: no second ring ok")
    ui.close(); svc.stop(); b.stop(); time.sleep(0.8)
    print("ALL OK")

main()
