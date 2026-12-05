"""Pi 4 tape follower with a latched corner manoeuvre."""
import argparse
import json
from pathlib import Path
import queue
import signal
import threading
import time

import cv2
import numpy as np
from follow_tape import (COLORS, STOP_MESSAGE, VisionConfig, WebSocketTransport,
                         analyze, capture, draw_debug, drive_message)
from tape_corner import Controller, TurnConfig, measure


def color_mask(frame, low, high):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    if low[0] <= high[0]:
        return cv2.inRange(hsv, tuple(low), tuple(high))
    below = cv2.inRange(hsv, (0, *low[1:]), tuple(high))
    above = cv2.inRange(hsv, tuple(low), (179, *high[1:]))
    return np.bitwise_or(below, above)



def make_vision_config(tape, settings=None):
    low, high = ([167, 48, 55], [13, 255, 255]) if tape == "red" else COLORS[tape]
    cfg = VisionConfig(track_mode="line", line_max_width=1.0, roi_top=.30,
                       line_hsv_low=low, line_hsv_high=high, min_band_width=.006,
                       min_valid_bands=3, min_track_fraction=.002)
    allowed = ("line_hsv_low", "line_hsv_high", "roi_top", "min_band_width",
               "min_valid_bands", "min_track_fraction", "line_max_width")
    for key, value in (settings or {}).items():
        if key not in allowed:
            raise ValueError(f"Unknown vision setting: {key}")
        setattr(cfg, key, value)
    cfg.validate()
    return cfg


def process_frame(frame, cfg, controller, now):
    obs = analyze(frame, cfg)
    mask = color_mask(frame, cfg.line_hsv_low, cfg.line_hsv_high)
    # A distant strip can be entirely above the foreground anchor used by analyze().
    shape = measure(mask)
    if not obs.track_found:
        top = int(frame.shape[0] * cfg.roi_top)
        region = mask[top:]
        contours, _ = cv2.findContours(region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True):
            area = cv2.contourArea(contour)
            if area < region.size * .002:
                break
            (cx, _), sides, _ = cv2.minAreaRect(contour)
            length, width = max(sides), min(sides)
            if (width >= 2 and length >= .14 * frame.shape[1]
                    and length >= 3 * width and area >= .35 * length * width):
                shape.distant_only = True
                obs.track_found = True
                obs.offset = float(np.clip(2 * cx / frame.shape[1] - 1, -1, 1))
                obs.far_offset = 0.0
                break
    return obs, controller.update(now, obs, shape)

def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tape", choices=COLORS, required=True)
    parser.add_argument("--visual-corner", action="store_true", help="Подъезд и выход по геометрии ленты в кадре")
    parser.add_argument("--drive", action="store_true")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--host", default="192.168.4.1")
    parser.add_argument("--turn-config", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--approach-seconds", type=float)
    parser.add_argument("--turn-power", type=int)
    parser.add_argument("--entry-y", type=float, default=None)
    parser.add_argument("--turn-timeout", type=float, default=None)
    args = parser.parse_args()
    if not np.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be positive and finite")
    try:
        settings = json.loads(args.turn_config.read_text()) if args.turn_config else {}
        for arg, key in ((args.turn_power, "power"), (args.entry_y, "entry_y"),
                         (args.turn_timeout, "timeout"), (args.approach_seconds, "approach_seconds")):
            if arg is not None:
                settings[key] = arg
        turn_cfg = TurnConfig(**settings)
        turn_cfg.validate()
        vision_settings = json.loads(args.config.read_text()) if args.config else {}
        cfg = make_vision_config(args.tape, vision_settings)
    except (ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
    make_controller = lambda: Controller(turn_cfg)
    if args.visual_corner:
        from visual_corner import VisualTurn, tape_geometry
        make_controller = lambda: VisualTurn(turn_cfg.power)
    ctl = make_controller()
    print("Turn settings:", turn_cfg, flush=True)
    frames = queue.Queue(maxsize=1)
    done = threading.Event()
    link = WebSocketTransport(args.host, 80, io_timeout=.25) if args.drive else None

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        if link:
            link.connect()
            link.send_text(STOP_MESSAGE)
            link.send_text('{"invert1":1}')
        threading.Thread(target=capture, args=(args.camera, frames, done), daemon=True).start()
        start = time.monotonic()
        previous = None
        while not link or time.monotonic()-start < args.seconds:
            try:
                stamp, frame = frames.get(timeout=3 if previous is None else .4)
            except queue.Empty:
                raise RuntimeError("Camera timeout")
            if frame is None:
                raise RuntimeError("Camera returned no image")
            now = time.monotonic()
            if now-stamp > .4:
                raise RuntimeError("Stale camera frame")
            if args.visual_corner:
                obs = analyze(frame, cfg)
                mask = color_mask(frame, cfg.line_hsv_low, cfg.line_hsv_high)
                state, x, y = ctl.update(tape_geometry(mask), now)
            else:
                obs, (state, x, y) = process_frame(frame, cfg, ctl, now)
            now = time.monotonic()
            if now-stamp > .4:
                raise RuntimeError("Processing exceeded frame age limit")
            if link:
                if now-start >= args.seconds:
                    break
                link.send_text(drive_message(x, y))
            label = f"{state}  x={x} y={y}"
            if state != previous:
                print(f"{now-start:.2f}s {label}", flush=True)
            previous = state
            if args.show:
                image = draw_debug(frame, obs, cfg, text=state)
                cv2.putText(image, label, (12, image.shape[0]-15),
                            cv2.FONT_HERSHEY_SIMPLEX, .65, (255,255,255), 2)
                cv2.imshow("Susanin", image)
                if cv2.waitKey(1) & 255 in (27, ord("q")):
                    break
            if ctl.stopped:
                if link:
                    break
                ctl = make_controller()
    finally:
        done.set()
        try:
            if link:
                try:
                    link.send_text(STOP_MESSAGE)
                finally:
                    link.close()
        finally:
            if args.show:
                cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
