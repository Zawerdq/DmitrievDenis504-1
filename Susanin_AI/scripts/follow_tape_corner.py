"""Camera-driven path following with PythonRobotics Pure Pursuit."""
import argparse
import json
import queue
import signal
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from follow_tape import COLORS, STOP_MESSAGE, WebSocketTransport, capture, drive_message
from path_follower import Config, Follower


def color_mask(frame, low, high):
    hsv=cv2.cvtColor(frame,cv2.COLOR_BGR2HSV)
    if low[0]<=high[0]:
        return cv2.inRange(hsv,tuple(low),tuple(high))
    return cv2.bitwise_or(cv2.inRange(hsv,(0,*low[1:]),tuple(high)),
                         cv2.inRange(hsv,tuple(low),(179,*high[1:])))


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tape",choices=COLORS,required=True)
    parser.add_argument("--drive",action="store_true")
    parser.add_argument("--show",action="store_true")
    parser.add_argument("--seconds",type=float,default=15)
    parser.add_argument("--camera",type=int,default=0)
    parser.add_argument("--host",default="192.168.4.1")
    parser.add_argument("--settings","--turn-config",type=Path)
    parser.add_argument("--config",type=Path,help="JSON with line_hsv_low and line_hsv_high")
    parser.add_argument("--straight-pwm",type=int)
    parser.add_argument("--turn-power","--turn-pwm",type=int)
    parser.add_argument("--visual-corner",action="store_true",help="Compatibility flag")
    args=parser.parse_args()
    if not np.isfinite(args.seconds) or args.seconds<=0:
        parser.error("--seconds must be positive and finite")
    try:
        values=json.loads(args.settings.read_text()) if args.settings else {}
        if args.straight_pwm is not None:
            values["cruise_pwm"]=args.straight_pwm
        if args.turn_power is not None:
            values["turn_pwm"]=args.turn_power
        cfg=Config(**values)
        cfg.validate()
        low,high=([167,48,55],[13,255,255]) if args.tape=="red" else COLORS[args.tape]
        if args.config:
            colors=json.loads(args.config.read_text())
            low,high=colors.get("line_hsv_low",low),colors.get("line_hsv_high",high)
        if not (len(low)==len(high)==3 and all(isinstance(v,int) for v in low+high)
                and all(0<=v<=255 for v in low+high) and low[0]<=179 and high[0]<=179):
            raise ValueError("Invalid HSV range")
    except (ValueError,TypeError,OSError) as exc:
        parser.error(str(exc))
    print("Path follower settings:",cfg,flush=True)
    follower=Follower(cfg)
    frames=queue.Queue(maxsize=1)
    done=threading.Event()
    link=WebSocketTransport(args.host,80,io_timeout=.25) if args.drive else None

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM,interrupt)
    try:
        if link:
            link.connect()
            link.send_text(STOP_MESSAGE)
            link.send_text(json.dumps({"invert1":cfg.invert1}))
            link.send_text(json.dumps({"invert2":cfg.invert2}))
        threading.Thread(target=capture,args=(args.camera,frames,done),daemon=True).start()
        start=time.monotonic()
        previous=None
        last_report=-1.
        while not link or time.monotonic()-start<args.seconds:
            try:
                stamp,frame=frames.get(timeout=3 if previous is None else .4)
            except queue.Empty:
                raise RuntimeError("Camera timeout")
            if frame is None:
                raise RuntimeError("No camera image")
            now=time.monotonic()
            if now-stamp>.4:
                raise RuntimeError("Stale camera frame")
            state,x,y=follower.update(color_mask(frame,low,high),now)
            if time.monotonic()-stamp>.4:
                raise RuntimeError("Processing exceeded frame age limit")
            if link:
                if time.monotonic()-start>=args.seconds:
                    break
                link.send_text(drive_message(x,y))
            label=f"{state} x={x} y={y}"
            if state!=previous or now-last_report>=.25:
                print(f"{now-start:.2f}s {label} target={follower.target}",flush=True)
                last_report=now
            previous=state
            if args.show:
                h,w=frame.shape[:2]
                if follower.path is not None:
                    points=follower.geometry.image_points(follower.path,h,w)
                    if len(points)>1:
                        cv2.polylines(frame,[points],False,(0,255,0),2)
                if follower.target is not None:
                    target=follower.geometry.image_points([follower.target],h,w)
                    if len(target):
                        cv2.circle(frame,tuple(target[0]),7,(0,255,255),2)
                cv2.putText(frame,label,(12,30),cv2.FONT_HERSHEY_SIMPLEX,.6,(0,255,255),2)
                cv2.imshow("Susanin",frame)
                if cv2.waitKey(1)&255 in (27,ord("q")):
                    break
            if follower.stopped:
                if link:
                    break
                follower=Follower(cfg)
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


if __name__=="__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
