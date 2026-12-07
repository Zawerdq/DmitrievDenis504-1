"""Проверка камеры и короткий заезд по направляющей изоленте."""
import queue
import sys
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



def main():
    from follow_tape_corner import run
    run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        sys.exit(f"Остановлено: {exc}")
