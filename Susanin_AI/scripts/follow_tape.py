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
    'red': ([167, 48, 55], [13, 255, 255]),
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


def decision(obs):
    if not obs.track_found:
        return 'LINE LOST', STOP_MESSAGE
    if abs(obs.far_offset) >= 0.48:
        pivot = 115 if obs.far_offset > 0 else -115
        return 'PIVOT', drive_message(pivot, 0)
    turn = max(-95, min(95, round(55 * obs.offset + 95 * obs.far_offset)))
    return 'FOLLOW', drive_message(turn, max(0, 85 - abs(turn)))


class TapeRun:
    def __init__(self):
        self.seen = False
        self.lost_since = None

    def update(self, obs, now):
        if self.lost_since is not None and now - self.lost_since >= 5.0:
            return 'STOP LOST 5s', STOP_MESSAGE
        if obs.track_found:
            self.seen = True
            self.lost_since = None
            return decision(obs)
        if not self.seen:
            return 'WAIT FOR TAPE', STOP_MESSAGE
        if self.lost_since is None:
            self.lost_since = now
        return 'GAP FORWARD', drive_message(0, 65)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--drive', action='store_true')
    parser.add_argument('--show', action='store_true')
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--host', default='192.168.4.1')
    parser.add_argument('--tape', choices=COLORS, required=True)
    parser.add_argument('--config', type=Path, help='JSON с параметрами зрения')
    parser.add_argument('--seconds', type=int, default=10)
    args = parser.parse_args()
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
        threading.Thread(target=capture, args=(args.camera, frames, done), daemon=True).start()
        start = time.monotonic()
        previous = None
        run = TapeRun()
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
                print(state, flush=True)
                previous = state
            if link and state == 'STOP LOST 5s':
                break
            if not link and state == 'STOP LOST 5s' and obs.track_found:
                run = TapeRun()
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
