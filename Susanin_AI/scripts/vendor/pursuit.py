"""PythonRobotics Pure Pursuit controller, MIT license.

pure_pursuit_steer_control below is copied unchanged from the included upstream
source by Atsushi Sakai, Guillaume Jacquenot and contributors.
WB is a virtual wheelbase. The adapter converts steering back to curvature
for the differential drive. Physical wheel limits are applied by the caller.
"""
import math
from types import SimpleNamespace
import numpy as np

WB = .05
MAX_STEER = math.radians(89)

def pure_pursuit_steer_control(state, trajectory, pind):
    ind, Lf = trajectory.search_target_index(state)

    if pind >= ind:
        ind = pind

    if ind < len(trajectory.cx):
        tx = trajectory.cx[ind]
        ty = trajectory.cy[ind]
    else:
        tx = trajectory.cx[-1]
        ty = trajectory.cy[-1]
        ind = len(trajectory.cx) - 1

    alpha = math.atan2(ty - state.rear_y, tx - state.rear_x) - state.yaw

    # Reverse steering angle when reversing
    delta = state.direction * math.atan2(2.0 * WB * math.sin(alpha) / Lf, 1.0)

    # Limit steering angle to max value
    delta = np.clip(delta, -MAX_STEER, MAX_STEER)

    return delta, ind


class SingleTarget:
    def __init__(self,forward,left):
        self.cx=[forward]
        self.cy=[left]
        self.distance=math.hypot(forward,left)

    def search_target_index(self,state):
        return 0,self.distance


def curvature_for_target(forward,left):
    if math.hypot(forward,left)<1e-6:
        return 0.
    state=SimpleNamespace(rear_x=0.,rear_y=0.,yaw=0.,direction=1)
    delta,_=pure_pursuit_steer_control(state,SingleTarget(forward,left),0)
    return math.tan(delta)/WB
