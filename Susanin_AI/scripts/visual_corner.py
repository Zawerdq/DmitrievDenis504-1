"""Image-guided approach, turn and exit for a single tape with solid 90° elbows."""
import cv2
import numpy as np


def tape_geometry(mask):
    h, w = mask.shape
    # Ignore the background above the floor; keep distant horizontal branches.
    top = int(.12*h)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask[top:])
    candidates = [(s[4], i) for i, s in enumerate(stats[1:], 1)
                  if s[4] > .002*w*h and s[1]+s[3]+top > .50*h
                  and s[3] > .12*h and s[4] < .85*w*(h-top)]
    if not candidates:
        return None
    _, label = max(candidates)
    left, first, width, height, _ = stats[label]
    component = labels[first:first+height, left:left+width] == label
    def span(frac):
        ys = int(frac*(height-1))
        xs = np.flatnonzero(component[ys])
        return (left+xs[0])/w, (left+xs[-1])/w
    near = np.median([span(v) for v in (.77,.83,.88)], axis=0)
    # A branch projects beyond one side of the incoming strip.
    reach_left = near[0]-left/w
    reach_right = (left+width)/w-near[1]
    extension = reach_right-reach_left
    far = np.median([span(v) for v in (.10,.18,.25)], axis=0)
    horiz = (width/w) / (height/h)
    bent = abs(extension) > .27 and width/w > .48 and horiz > .85
    return (np.sign(extension) if bent else 0, (top+first)/h,
            float(np.mean(near)), float(np.mean(far)), width/w, height/h)


class VisualTurn:
    def __init__(self, power=125):
        self.power = power
        self.side = self.candidate = self.count = self.aligned = 0
        self.seen = self.outgoing = False
        self.progress = None
        self.first_seen = None
        self.started = self.lost = self.stopped = None

    def stop(self, reason):
        self.stopped = reason
        return reason, 0, 0

    def update(self, observation, now):
        if self.stopped:
            return self.stopped, 0, 0
        if self.side and now-self.started >= 9:
            return self.stop("TURN TIMEOUT")
        if self.side and self.lost is not None and now-self.lost >= 1.8:
            return self.stop("TURN LOST")
        if self.lost is not None and now-self.lost >= 5:
            return self.stop("STOP LOST 5s")
        if observation is None:
            self.count = self.aligned = 0
            if not self.seen:
                return "WAIT FOR TAPE", 0, 0
            if self.lost is None:
                self.lost = now
            if self.side:
                return ("TURN LEFT" if self.side < 0 else "TURN RIGHT",
                        self.side*self.power, 0)
            return "GAP FORWARD", 0, 65
        if not self.side and self.lost is not None and now-self.lost > .6:
            self.side = self.candidate = self.count = self.aligned = 0
            self.outgoing = False
        self.seen = True
        self.lost = None
        side, apex_y, near, far, width, height = observation
        if self.first_seen is None:
            self.first_seen = now
        if not self.side:
            # At the apex the fill can span the whole frame and hide its handedness.
            if not side and self.count >= 2 and width > .75:
                side = self.candidate
            if side:
                self.count = self.count+1 if self.candidate == side else 1
                self.candidate = side
                if self.count >= 2 and apex_y >= .54:
                    self.side, self.started = int(side), now
                    self.outgoing = False
                    self.progress = None
                else:
                    return "APPROACH", 0, 65
            else:
                self.count = self.candidate = 0
                if now-self.first_seen < .3:
                    return "START STRAIGHT", 0, 65
                error = .5*(near+far)-.5
                return "FOLLOW", 0 if abs(error)<.09 else round(55*error), 100
        if now-self.started >= 9:
            return self.stop("TURN TIMEOUT")
        profile = np.array([near, far, width, apex_y])
        if self.progress is None or np.max(np.abs(profile-self.progress)) > .08:
            self.progress = profile
            self.progress_time = now
        elif now-self.progress_time >= 3.2:
            return self.stop("TURN NO PROGRESS")
        if not side and width < .48 and height > .25 and self.side*(far-.5) > .11:
            self.outgoing = True
        if self.outgoing and not side and height > .25:
            # Positive image error means tape on the right, matching FOLLOW.
            # Aim down the outgoing strip and translate slowly to remove lateral offset.
            target_error = .35*(near-.5) + .65*(far-.5)
            heading_error = far-near
            steering = round(180*target_error + 55*heading_error)
            steering = int(np.clip(steering, -self.power, self.power))
            centred = abs(near-.5)<.10 and abs(far-.5)<.10 and abs(heading_error)<.12
            self.aligned = self.aligned+1 if centred else 0
            if self.aligned >= 3:
                self.side = self.candidate = self.count = self.aligned = 0
                self.outgoing = False
                return "EXIT", 0, 65
            return "ALIGN", steering, 50
        self.aligned = 0
        return ("TURN LEFT" if self.side<0 else "TURN RIGHT", self.side*self.power, 0)
