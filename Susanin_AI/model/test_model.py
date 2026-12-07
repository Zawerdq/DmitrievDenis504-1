import csv
import json
import math
import sys
from pathlib import Path
import numpy as np
from camera_model import render
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"scripts"))
from path_follower import Follower,Config
from follow_tape_corner import color_mask


def run(side=0,height=.12,pitch=45,speed=.45,grip=.75,initial=(0,0,0),calibrated=True):
    points=[(0,0),(0,1.3),(side*1.2,1.3)] if side else [(0,0),(0,1.5)]
    cfg=Config(camera_height_m=height if calibrated else .12,camera_pitch_deg=pitch if calibrated else 45,max_speed_mps=speed,
               yaw_efficiency=grip)
    follower=Follower(cfg)
    pose=np.array(initial,dtype=float)
    history=[]
    result="TIME LIMIT"
    for step in range(900):
        now=step/15
        mask=render(points,pose,height,pitch,bool(side))
        frame=np.full((*mask.shape,3),140,np.uint8)
        frame[mask>0]=[20,20,210]
        state,x,y=follower.update(color_mask(frame,[167,48,55],[13,255,255]),now)
        history.append([now,*pose,state,x,y])
        if follower.stopped:
            result=state
            break
        velocity=y/255*speed
        omega=2*x/255*speed/.18*grip
        pose[0]+=velocity*math.sin(pose[2])/15
        pose[1]+=velocity*math.cos(pose[2])/15
        pose[2]+=omega/15
        if np.linalg.norm(pose[:2]-points[-1])<.15:
            result="REACHED END"
            break
    return dict(side=side,result=result,seconds=round(now,2),pose=pose.tolist(),
                height=height,pitch=pitch,speed=speed,grip=grip,
                peak_abs_heading_deg=max(abs(row[3]) for row in history)*180/math.pi),history


if __name__=="__main__":
    results=[]
    for side in [0,-1,1]:
        result,history=run(side)
        results.append(result)
        name={0:"straight",-1:"left_corner",1:"right_corner"}[side]
        with (ROOT/(name+".csv")).open("w") as out:
            writer=csv.writer(out)
            writer.writerow(["t","x_m","y_m","heading_rad","state","turn","forward"])
            writer.writerows(history)
        print(result,flush=True)
    (ROOT/"results.json").write_text(json.dumps(results,indent=2))
    for calibrated in (True,False):
        for side in (-1,1):
            for height,pitch,speed,grip in ((.08,35,.3,.6),(.16,55,.6,.6)):
                # For uncalibrated runs the physical camera changes but Config is kept at defaults.
                if calibrated:
                    result,_=run(side,height,pitch,speed,grip)
                else:
                    # Reuse run() with an explicit settings override.
                    result,_=run(side,height,pitch,speed,grip,calibrated=False)
                result["calibrated"]=calibrated
                results.append(result)
                print(result,flush=True)
    for side in (-1,1):
        for lateral,angle in ((-.03,-8),(.03,8)):
            result,_=run(side,initial=(lateral,0,math.radians(angle)))
            result["initial_offset_m"]=lateral
            result["initial_heading_deg"]=angle
            results.append(result)
            print(result,flush=True)
    (ROOT/"results.json").write_text(json.dumps(results,indent=2))
