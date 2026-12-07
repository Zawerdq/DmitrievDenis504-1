"""Geometry and state machine for the field/pi4-tape runner."""
from dataclasses import dataclass
import numpy as np
import math
import cv2


@dataclass
class Shape:
    side: int = 0             # -1 left, +1 right
    corner_y: float = 0.0     # fractional height from top
    near: float = 0.0         # offsets in half-frame widths
    far: float = 0.0
    distant_only: bool = False
    narrow_path: bool = False
    apex_y: float = 0.0


def measure(mask):
    """Trace a continuous run of tape upward from the robot's end of the image."""
    h, w = mask.shape
    samples = []
    prev = None
    for frac in np.linspace(.90, .32, 48):
        row = round(frac * (h - 1))
        band = mask[max(0, row-1):row+2].astype(bool)
        filled = band.sum(axis=0) >= 2
        edges = np.flatnonzero(np.diff(np.r_[False, filled, False]))
        spans = [(a/w, b/w) for a, b in zip(edges[::2], edges[1::2])
                 if b-a >= .008*w]
        if prev is None:
            spans = [(a,b) for a,b in spans if a < .83 and b > .17]
            target = .5
        else:
            spans = [(a,b) for a,b in spans if a < prev[1]+.045 and b > prev[0]-.045]
            target = sum(prev)/2
        if not spans:
            if samples or frac < .81:
                break
            continue
        prev = min(spans, key=lambda p: abs(sum(p)/2-target))
        samples.append((frac, *prev))

    shape = Shape()
    if len(samples) < 6:
        return shape
    near = np.median([(a+b)/2 for _,a,b in samples[:3]])
    shape.near = 2*near-1
    base_width = np.median([b-a for _,a,b in samples[:3]])
    hits = []
    for y,a,b in samples[3:]:
        left, right = near-a, b-near
        reach = max(left, right)
        if b-a > base_width+.12 and reach > .23 and abs(left-right) > .16:
            hits.append((-1 if left > right else 1, y))
        else:
            hits.append((0, y))
    for first, second in zip(hits, hits[1:]):
        if first[0] and first[0] == second[0]:
            shape.side, shape.corner_y = first
            break
    if shape.side:
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        # Match the component at the bottom of the traced incoming strip.
        row = round(samples[0][0]*(h-1))
        left = round(samples[0][1]*w)
        right = min(w, round(samples[0][2]*w))
        anchored = labels[max(0,row-1):row+2,left:right]
        ids, counts = np.unique(anchored[anchored>0],return_counts=True)
        if len(ids):
            label = ids[np.argmax(counts)]
            shape.apex_y = float(stats[label,cv2.CC_STAT_TOP])/h
    shape.far = np.median([a+b-1 for _,a,b in samples[-3:]])
    shape.narrow_path = (samples[-1][0] <= .51 and
                         max(b-a for _,a,b in samples) < .42 and not shape.side)
    return shape


@dataclass
class TurnConfig:
    power: int = 125
    align_power: int = 35
    entry_y: float = .47
    timeout: float = 6.0
    lost_timeout: float = 1.8
    camera_height_m: float = .12
    camera_forward_m: float = .08
    camera_pitch_deg: float = 45.
    camera_hfov_deg: float = 65.
    camera_aspect: float = 4/3
    corner_offset_m: float = -.0125
    approach_speed_mps: float = .45*60/255
    approach_seconds: float = -1.
    cruise_pwm: int = 85
    follow_turn_max: int = 95
    straight_gap_s: float = 5.0

    def validate(self):
        from dataclasses import fields
        if not all(math.isfinite(getattr(self, f.name)) for f in fields(self)):
            raise ValueError("Turn settings must be finite")
        if not (1 <= self.cruise_pwm <= 255 and 0 <= self.follow_turn_max <= 255
                and 0 <= self.straight_gap_s <= 5):
            raise ValueError("Invalid cruise, steering or straight gap setting")
        if not (1 <= self.align_power <= self.power <= 255):
            raise ValueError("Require 1 <= align_power <= power <= 255")
        if not (.32 <= self.entry_y <= .80 and .25 < self.timeout <= 8):
            raise ValueError("Invalid entry_y or timeout")
        if not (0 < self.lost_timeout <= self.timeout):
            raise ValueError("Invalid lost_timeout")
        if not (.01 <= self.camera_height_m <= 1 and -.5 <= self.camera_forward_m <= .5):
            raise ValueError("Invalid camera position")
        if not (15 <= self.camera_pitch_deg <= 85 and 20 <= self.camera_hfov_deg <= 140):
            raise ValueError("Invalid camera angles")
        if not (.5 <= self.camera_aspect <= 3 and abs(self.corner_offset_m) <= .3):
            raise ValueError("Invalid camera aspect or corner offset")
        if not (.01 <= self.approach_speed_mps <= 1):
            raise ValueError("Invalid approach speed")
        if not (self.approach_seconds == -1 or 0 <= self.approach_seconds <= 5):
            raise ValueError("approach_seconds must be -1 (geometry) or 0..5")

    def approach_duration(self, corner_y):
        if self.approach_seconds >= 0:
            return self.approach_seconds
        focal_height = self.camera_aspect/(2*math.tan(math.radians(self.camera_hfov_deg/2)))
        slope = (corner_y-.5)/focal_height
        angle = math.radians(self.camera_pitch_deg)
        denominator = math.sin(angle)+slope*math.cos(angle)
        if denominator <= .01:
            raise ValueError("Corner is above the calibrated floor horizon")
        distance = self.camera_forward_m + self.camera_height_m * (
            math.cos(angle)-slope*math.sin(angle)
        )/denominator
        return min(5., max(0., distance+self.corner_offset_m)/self.approach_speed_mps)


class Controller:
    def __init__(self, config=None):
        self.cfg = config or TurnConfig()
        self.cfg.validate()
        self.direction = 0
        self.candidate = 0
        self.count = 0
        self.outgoing_seen = False
        self.aligned = 0
        self.started = self.last_visible = 0.
        self.approach_end = None
        self.turn_side = 0
        self.stopped = None
        self.first_seen = None
        self.gap_since = None

    def stop(self, reason):
        self.stopped = reason
        return reason, 0, 0

    def update(self, now, obs, shape):
        if self.stopped:
            return self.stop(self.stopped)
        if self.direction:
            if now-self.started >= self.cfg.timeout:
                return self.stop("TURN TIMEOUT")
            if not obs.track_found:
                if now-self.last_visible >= self.cfg.lost_timeout:
                    return self.stop("TURN LOST")
                return self.turn_command(False)
        if self.approach_end is not None:
            if now < self.approach_end:
                return "APPROACH", 0, 60
            self.direction = self.turn_side
            self.approach_end = None
            self.started = self.last_visible = now
            self.outgoing_seen = False
            self.aligned = 0
            return self.turn_command(False)
        if not obs.track_found:
            if self.first_seen is None:
                return "WAIT FOR TAPE", 0, 0
            if self.gap_since is None:
                self.gap_since = now
                self.candidate = self.count = 0
            if now-self.gap_since >= self.cfg.straight_gap_s:
                return self.stop("LINE LOST")
            return "GAP FORWARD", 0, 65
        self.gap_since = None
        self.last_visible = now
        if self.first_seen is None:
            self.first_seen = now
        if not self.direction:
            side = shape.side
            if side and side*obs.far_offset >= -.10:
                self.count = self.count+1 if side == self.candidate else 1
                self.candidate = side
                if self.count >= 2 and shape.corner_y >= self.cfg.entry_y:
                    self.turn_side = side
                    self.approach_end = now+self.cfg.approach_duration(shape.apex_y)
                    return "APPROACH", 0, 60
            else:
                self.count = self.candidate = 0
            if self.candidate:
                return "CORNER CANDIDATE", 0, 60
            if shape.distant_only:
                return "DISTANT TAPE", 0, 45
            x = max(-self.cfg.follow_turn_max, min(self.cfg.follow_turn_max, round(55*obs.offset+95*obs.far_offset)))
            return "FOLLOW", x, max(0,self.cfg.cruise_pwm-abs(x))
        usable = shape.narrow_path
        if usable and self.direction*shape.far > .22:
            self.outgoing_seen = True
        centred = usable and abs(shape.near)<.30 and abs(shape.far)<.20
        aligned = centred and abs(shape.near-shape.far)<.20
        self.aligned = self.aligned+1 if self.outgoing_seen and aligned else 0
        if self.aligned >= 3 and now-self.started >= .25:
            self.direction = self.candidate = self.count = 0
            self.outgoing_seen = False
            return "EXIT", 0, 45
        if usable and self.outgoing_seen:
            target = .35*shape.near+.65*shape.far
            heading = shape.far-shape.near
            steering = round(90*target+27.5*heading)
            steering = max(-self.cfg.power, min(self.cfg.power, steering))
            return "ALIGN", steering, 35
        return self.turn_command(usable)

    def turn_command(self, usable):
        power = self.cfg.align_power if usable and self.outgoing_seen else self.cfg.power
        return ("TURN LEFT" if self.direction < 0 else "TURN RIGHT",
                self.direction*power, 0)
