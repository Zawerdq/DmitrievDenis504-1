"""Regression checks for the open-source path follower integration."""
import ast
import math
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
sys.path.insert(0,str(ROOT/"model"))
import follow_tape_corner as runner
from path_follower import Follower,Config
from camera_model import render
from vendor.pursuit import curvature_for_target


class FollowerTest(unittest.TestCase):
    def test_upstream_function_is_unmodified(self):
        vendor=ROOT/"scripts/vendor"
        def function(path):
            tree=ast.parse(path.read_text())
            node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)
                      and n.name=="pure_pursuit_steer_control")
            return ast.dump(node)
        self.assertEqual(function(vendor/"pursuit.py"),
                         function(vendor/"PythonRobotics_pure_pursuit.py.txt"))

    def test_curvature_and_sign(self):
        for forward,left in ((.2,.1),(.2,-.1),(.2,0)):
            self.assertAlmostEqual(curvature_for_target(forward,left),
                                   2*left/(forward*forward+left*left))

    def test_straight_cruise_is_faster(self):
        follower=Follower()
        mask=render([(0,0),(0,1.5)],[0,0,0])
        state,x,y=follower.update(mask,0)
        self.assertEqual(state,"PURSUE")
        self.assertEqual(x,0)
        self.assertGreaterEqual(y,145)

    def test_loss_uses_path_then_stops(self):
        for side in (-1,1):
            follower=Follower()
            mask=render([(0,0),(0,1.3),(side*1.2,1.3)],[0,1.1,0],triangle=True)
            _,x,y=follower.update(mask,0)
            self.assertGreater(side*x,0)
            state,x,y=follower.update(np.zeros_like(mask),.1)
            self.assertIn(state,("PATH MEMORY","ROTATE LEFT","ROTATE RIGHT"))
            self.assertGreater(side*x,0)
            self.assertEqual(follower.update(np.zeros_like(mask),2.2),("LINE LOST",0,0))
            self.assertEqual(follower.update(mask,2.3),("LINE LOST",0,0))

    def test_empty_and_uniform_frames_do_not_start(self):
        for value in (0,255):
            follower=Follower()
            state,x,y=follower.update(np.full((120,160),value,np.uint8),0)
            self.assertEqual((state,x,y),("WAIT FOR TAPE",0,0))

    def test_configuration_rejects_bad_values(self):
        for settings in (dict(cruise_pwm=300),dict(memory_s=float("nan")),
                         dict(lookahead_m=0),dict(max_speed_mps=0)):
            with self.assertRaises(ValueError):
                Follower(Config(**settings))

    def test_standard_command_uses_new_runner(self):
        import follow_tape
        with patch.object(runner,"run") as method:
            follow_tape.main()
            method.assert_called_once()

    def test_camera_error_stops_transport(self):
        messages=[]
        class Link:
            def __init__(self,*args,**kwargs):pass
            def connect(self):pass
            def send_text(self,text):messages.append(text)
            def close(self):messages.append("CLOSED")
        def capture(camera,frames,done):
            frames.put((time.monotonic()-1,np.zeros((120,160,3),np.uint8)))
        with patch.object(sys,"argv",["follow_tape.py","--tape","red","--drive"]),              patch.object(runner,"WebSocketTransport",Link),              patch.object(runner,"capture",capture):
            with self.assertRaisesRegex(RuntimeError,"Stale"):
                runner.run()
        self.assertEqual(messages[-2],runner.STOP_MESSAGE)
        self.assertEqual(messages[-1],"CLOSED")


if __name__=="__main__":
    unittest.main()
