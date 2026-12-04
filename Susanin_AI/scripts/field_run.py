"""Проверка камеры и короткий заезд по фанере с остановкой у границы."""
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
    'yellow-black': ([18, 100, 80], [40, 255, 255]),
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


def decision(obs):
    if obs.boundary_ahead:
        return 'BOUNDARY', STOP_MESSAGE
    if not obs.track_found:
        return 'NO TRACK', STOP_MESSAGE
    turn = max(-40, min(40, round(48 * obs.offset + 18 * obs.far_offset)))
    return 'TRACK', drive_message(turn, 85 - abs(turn) // 2)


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
    cfg = VisionConfig(track_mode='color', boundary_enabled=True,
                       boundary_hsv_low=low, boundary_hsv_high=high,
                       boundary_require_dark_neighbor=args.tape == 'yellow-black')
    if args.config:
        settings = json.loads(args.config.read_text())
        for key, value in settings.items():
            if key not in ('boundary_hsv_low', 'boundary_hsv_high', 'boundary_top',
                           'boundary_far_width', 'boundary_near_width',
                           'track_hsv_low', 'track_hsv_high'):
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
        while not link or time.monotonic() - start < args.seconds:
            try:
                stamp, frame = frames.get(timeout=3 if previous is None else 0.4)
            except queue.Empty:
                raise RuntimeError('Таймаут камеры')
            if frame is None:
                raise RuntimeError('Нет изображения с камеры')
            obs = analyze(frame, cfg)
            state, message = decision(obs)
            if time.monotonic() - stamp > 0.4:
                raise RuntimeError('Устаревший кадр')
            if link:
                if time.monotonic() - start >= args.seconds:
                    break
                link.send_text(message)
            if state != previous:
                print(state, flush=True)
                previous = state
            if link and state != 'TRACK':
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
