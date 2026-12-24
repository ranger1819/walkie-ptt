"""PC test: screen <-> background service <-> other phone, with fake audio."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pttcore import CHUNK, Core
from pttservice import Remote, ServiceLoop
import pttservice
from test_core import FakeAudio

pttservice.RING_MAX = 1.5

def main():
    pa, pb = 50821, 50822
    ctrl = ("127.0.0.1", 50823)
    events = []
    class Alert:
        def start(self): events.append(("start", len(spk.played)))
        def stop_ring(self): events.append(("stop_ring", len(spk.played)))
        def stop(self): events.append(("stop", len(spk.played)))
    spk = FakeAudio(9)
    # phone A = service + screen ; phone B = plain Core
    a_core = Core(spk, port=pa, broadcast_addrs=lambda: ["127.0.0.1"])
    orig = a_core._send
    a_core._send = lambda t, p, addr: orig(t, p, ("127.0.0.1", pb) if addr == ("127.0.0.1", pa) else addr)
    svc = ServiceLoop(a_core, alert=Alert(), ctrl_addr=ctrl)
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

    # B talks while screen is open -> plays at once, no ringing
    b.start_talking(); pump(0.8)
    assert ui.receiving()
    b.stop_talking(); pump(0.5)
    assert events == [] and len(spk.played) >= 10, (events, len(spk.played))
    print("B -> A with app open: plays live, no ring ok")

    # app closed (no polling): rings like a call and HOLDS the message
    time.sleep(2.0)
    before = len(spk.played)
    b.start_talking(); time.sleep(1.0); b.stop_talking(); time.sleep(0.4)
    assert events == [("start", before)], events
    assert len(spk.played) == before and svc.waiting      # nothing played yet
    print("app closed: ringing, message held ok")

    # nobody answers: ringing stops after RING_MAX, message still held
    time.sleep(1.2)
    assert events[-1][0] == "stop_ring" and len(spk.played) == before and svc.waiting, events
    print("unanswered: ring stopped, message kept ok")

    # user opens the app -> alert cleared, the whole message plays
    pump(1.5)
    assert events[-1][0] == "stop" and not svc.waiting, events
    got = len(spk.played) - before
    assert got >= 20, got
    print("app opened: played the held message,", got, "packets")

    # a second message while the app stays open plays live, no new ring
    n = len(events)
    b.start_talking(); pump(0.6); b.stop_talking(); pump(0.4)
    assert len(events) == n
    print("app still open: no second ring ok")
    ui.close(); svc.stop(); b.stop(); time.sleep(0.8)
    print("ALL OK")

main()
