"""Entry-point and regression checks without connected motors."""
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import follow_tape_corner as runner
from tape_corner import Controller, Shape, TurnConfig


class Link:
    def __init__(self, *args, **kwargs):
        self.messages = []
        self.closed = False
        links.append(self)

    def connect(self):
        pass

    def send_text(self, message):
        self.messages.append(json.loads(message))

    def close(self):
        self.closed = True


links = []


class RunnerTest(unittest.TestCase):
    def invoke(self, stamp_offset=0):
        def capture(camera, frames, done):
            frame = np.full((240,320,3),140,np.uint8)
            frames.put((time.monotonic()+stamp_offset,frame))

        with patch.object(sys, "argv", ["follow_tape_corner.py","--tape","red","--drive"]),              patch.object(runner,"WebSocketTransport",Link),              patch.object(runner,"capture",capture):
            runner.run()

    def test_loss_sends_stop_and_closes_link(self):
        with self.assertRaisesRegex(RuntimeError, "Camera timeout"):
            self.invoke()
        self.assertEqual(links[-1].messages[0], {"x":0,"y":0})
        self.assertEqual(links[-1].messages[1], {"invert1":1})
        self.assertEqual(links[-1].messages[-1], {"x":0,"y":0})
        self.assertTrue(links[-1].closed)
        self.assertFalse(any(m.get("y",0) or m.get("x",0) for m in links[-1].messages))

    def test_stale_frame_stops_before_drive(self):
        with self.assertRaisesRegex(RuntimeError, "Stale"):
            self.invoke(-1)
        self.assertEqual(links[-1].messages[-1], {"x":0,"y":0})
        self.assertTrue(links[-1].closed)

    def test_turn_does_not_exit_on_incoming_straight(self):
        from types import SimpleNamespace
        cfg = TurnConfig(approach_seconds=0)
        ctl = Controller(cfg)
        bent = Shape(side=-1,corner_y=.6)
        obs = SimpleNamespace(track_found=True,offset=0,far_offset=-.88)
        ctl.update(0,obs,bent)
        ctl.update(.05,obs,bent)
        obs.far_offset=0
        straight = Shape(narrow_path=True)
        for t in (.1,.2,.3,.4):
            self.assertEqual(ctl.update(t,obs,straight),("TURN LEFT",-125,0))
        self.assertEqual(ctl.update(3,obs,straight),("TURN TIMEOUT",0,0))
        self.assertEqual(ctl.update(4,obs,bent),("TURN TIMEOUT",0,0))

    def test_approach_override_and_invalid_config(self):
        self.assertEqual(TurnConfig(approach_seconds=.4).approach_duration(.5),.4)
        for settings in (dict(power=300),dict(approach_seconds=float("nan")),
                         dict(timeout=.1),dict(camera_pitch_deg=0)):
            with self.assertRaises(ValueError):
                Controller(TurnConfig(**settings))


if __name__ == "__main__":
    unittest.main()
