"""Проверка камеры и короткий заезд по направляющей изоленте."""
import argparse
import json
import queue
import signal
import sys
import threading
import time
from pathlib import Path

import cv2

SRC = Path(__file__).resolve().parents[1] / 'ros2_ws' / 'src'
for package in ('susanin_autopilot', 'susanin_esp32_bridge'):
    sys.path.insert(0, str(SRC / package))

from susanin_autopilot.vision import VisionConfig, analyze, draw_debug
from susanin_esp32_bridge.protocol import STOP_MESSAGE, drive_message
from susanin_esp32_bridge.transport import WebSocketTransport

COLORS = {
    'green': ([40, 65, 50], [85, 255, 255]),
    'white': ([0, 0, 190], [179, 55, 255]),
    'yellow': ([18, 150, 80], [40, 255, 255]),
    'black': ([0, 0, 0], [179, 255, 60]),
    'blue': ([95, 90, 50], [130, 255, 255]),
    'red': ([170, 90, 60], [10, 255, 255]),
}


def capture(source, frames, done):
    camera = cv2.VideoCapture(source)
    try:
        camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        while not done.is_set():
            ok, image = camera.read()
            item = (time.monotonic(), image if ok else None)
            if frames.full():
                try:
                    frames.get_nowait()
                except queue.Empty:
                    pass
            frames.put_nowait(item)
            if not ok:
                break
    finally:
        camera.release()


class TapeRun:
    def __init__(self, base, max_turn):
        self.base = base
        self.max_turn = max_turn
        self.tracking = False
        self.lost_since = None
        self.confirmed_frames = 0
        self.previous_turn = 0
        self.stopped = False

    def update(self, obs, now):
        if self.lost_since is not None and now - self.lost_since >= 6.0:
            self.stopped = True
        if self.stopped:
            return 'STOP LOST 6s', STOP_MESSAGE

        self.confirmed_frames = min(2, self.confirmed_frames + 1) if obs.track_found else 0
        if not obs.track_found and self.tracking:
            self.tracking = False
            self.lost_since = now
            self.previous_turn = 0
        if self.confirmed_frames == 2:
            self.tracking = True
            self.lost_since = None
        if not self.tracking:
            if self.lost_since is None:
                return 'WAIT FOR TAPE', STOP_MESSAGE
            return 'GAP FORWARD', drive_message(0, self.base)

        # far_offset measures where the tape goes relative to its near section.
        strength = max(-1.0, min(1.0, 0.7 * obs.offset + 1.4 * obs.far_offset))
        requested = round(self.max_turn * strength)
        # A single extreme observation contributes at most half the steering range.
        turn = round((requested + self.previous_turn) / 2)
        self.previous_turn = requested
        return 'FOLLOW', drive_message(turn, self.base)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--drive', action='store_true')
    parser.add_argument('--show', action='store_true')
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--host', default='192.168.4.1')
    parser.add_argument('--tape', choices=COLORS, required=True)
    parser.add_argument('--config', type=Path, help='JSON с параметрами зрения')
    parser.add_argument('--seconds', type=int, default=10)
    parser.add_argument('--straight-pwm', type=int, default=100)
    parser.add_argument('--turn-pwm', type=int, default=30)
    args = parser.parse_args()
    if not (0 <= args.turn_pwm < args.straight_pwm and args.straight_pwm + args.turn_pwm <= 255):
        parser.error('Требуется 0 <= turn-pwm < straight-pwm и сумма не больше 255')
    run = TapeRun(args.straight_pwm, args.turn_pwm)
    if args.seconds <= 0:
        parser.error('--seconds должен быть положительным')
    low, high = COLORS[args.tape]
    cfg = VisionConfig(track_mode='line', line_max_width=1.0, roi_top=0.30, line_hsv_low=low, line_hsv_high=high,
                       min_band_width=0.006, min_valid_bands=3, min_track_fraction=0.002)
    if args.config:
        settings = json.loads(args.config.read_text())
        for key, value in settings.items():
            if key not in ('line_hsv_low', 'line_hsv_high', 'roi_top', 'min_band_width',
                           'min_valid_bands', 'min_track_fraction', 'line_max_width'):
                parser.error(f'Неизвестный параметр: {key}')
            setattr(cfg, key, value)
    cfg.validate()
    done = threading.Event()
    frames = queue.Queue(maxsize=1)
    link = WebSocketTransport(args.host, 80, io_timeout=0.25) if args.drive else None
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        if link:
            link.connect()
            link.send_text(STOP_MESSAGE)
            # Match the chassis wiring before sending any drive command.
            link.send_text('{"invert1":1}')
        threading.Thread(target=capture, args=(args.camera, frames, done), daemon=True).start()
        start = time.monotonic()
        previous = None
        while not link or time.monotonic() - start < args.seconds:
            try:
                stamp, frame = frames.get(timeout=3 if previous is None else 0.4)
            except queue.Empty:
                raise RuntimeError('Таймаут камеры')
            if frame is None:
                raise RuntimeError('Нет изображения с камеры')
            obs = analyze(frame, cfg)
            state, message = run.update(obs, time.monotonic())
            if time.monotonic() - stamp > 0.4:
                raise RuntimeError('Устаревший кадр')
            if link:
                if time.monotonic() - start >= args.seconds:
                    break
                link.send_text(message)
            if state != previous:
                print(state, message, flush=True)
                previous = state
            if link and state == 'STOP LOST 6s':
                break
            if args.show:
                cv2.imshow('Susanin', draw_debug(frame, obs, cfg, text=state))
                if cv2.waitKey(1) & 255 in (27, ord('q')):
                    break
    finally:
        done.set()
        if link:
            try:
                link.send_text(STOP_MESSAGE)
            finally:
                link.close()
        if args.show:
            cv2.destroyAllWindows()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        sys.exit(f'Остановлено: {exc}')
