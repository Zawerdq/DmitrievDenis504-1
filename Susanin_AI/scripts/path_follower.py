"""Floor projection, scikit-image skeleton and Pure Pursuit for tracked drive."""
import math
from dataclasses import dataclass, fields

import cv2
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from skimage.morphology import skeletonize
from vendor.pursuit import curvature_for_target


@dataclass
class Config:
    camera_height_m: float = .12
    camera_forward_m: float = .08
    camera_pitch_deg: float = 45.
    camera_hfov_deg: float = 65.
    track_gauge_m: float = .18
    max_speed_mps: float = .45
    yaw_efficiency: float = .75
    cruise_pwm: int = 150
    turn_pwm: int = 125
    lookahead_m: float = .18
    memory_s: float = 2.0
    invert1: int = 1
    invert2: int = 0

    def validate(self):
        if not all(math.isfinite(getattr(self,f.name)) for f in fields(self)):
            raise ValueError("Settings must be finite")
        if not (.02 <= self.camera_height_m <= .6 and -.3 <= self.camera_forward_m <= .5):
            raise ValueError("Invalid camera position")
        if not (15 <= self.camera_pitch_deg <= 85 and 25 <= self.camera_hfov_deg <= 130):
            raise ValueError("Invalid camera angles")
        if not (.08 <= self.track_gauge_m <= .6 and .05 <= self.max_speed_mps <= 2):
            raise ValueError("Invalid chassis geometry")
        if not (.2 <= self.yaw_efficiency <= 1 and 60 <= self.cruise_pwm <= 230
                and 40 <= self.turn_pwm <= 200 and .08 <= self.lookahead_m <= .4):
            raise ValueError("Invalid control settings")
        if not (0 <= self.memory_s <= 2.0 and self.invert1 in (0,1) and self.invert2 in (0,1)):
            raise ValueError("Invalid memory or motor inversion")


class FloorPath:
    def __init__(self, cfg):
        self.cfg = cfg
        self.resolution = .0075
        self.right = np.arange(-.6,.6,self.resolution)
        self.forward = np.arange(0,1.05,self.resolution)
        self.x, self.y = np.meshgrid(self.right,self.forward)
        self.maps = None
        self.size = None

    def image_points(self, points, height, width):
        points=np.asarray(points)
        pitch=math.radians(self.cfg.camera_pitch_deg)
        focal=width/(2*math.tan(math.radians(self.cfg.camera_hfov_deg/2)))
        ahead=points[:,1]-self.cfg.camera_forward_m
        depth=math.cos(pitch)*ahead+math.sin(pitch)*self.cfg.camera_height_m
        down=-math.sin(pitch)*ahead+math.cos(pitch)*self.cfg.camera_height_m
        u=focal*points[:,0]/np.maximum(depth,.001)+width/2
        v=focal*down/np.maximum(depth,.001)+height/2
        valid=(depth>0)&(u>=0)&(u<width)&(v>=0)&(v<height)
        return np.column_stack((u[valid],v[valid])).astype(np.int32)

    def extract(self, mask):
        if np.count_nonzero(mask) > .85*mask.size:
            return None
        h,w=mask.shape
        if self.size != (h,w):
            angle=math.radians(self.cfg.camera_pitch_deg)
            focal=w/(2*math.tan(math.radians(self.cfg.camera_hfov_deg/2)))
            ahead=self.y-self.cfg.camera_forward_m
            depth=math.cos(angle)*ahead+math.sin(angle)*self.cfg.camera_height_m
            down=-math.sin(angle)*ahead+math.cos(angle)*self.cfg.camera_height_m
            safe=np.maximum(depth,.001)
            u=focal*self.x/safe+w/2
            v=focal*down/safe+h/2
            u[depth<=0]=-1
            self.maps=(u.astype(np.float32),v.astype(np.float32))
            self.size=(h,w)
        ground=cv2.remap(mask,*self.maps,cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT)
        ground=cv2.morphologyEx(ground,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
        if np.count_nonzero(ground) > .6*ground.size:
            return None
        coords=np.argwhere(skeletonize(ground>0))
        if len(coords)<8:
            return None
        positions=np.column_stack((self.right[coords[:,1]],self.forward[coords[:,0]]))
        start=int(np.argmin(np.sum(positions**2,axis=1)))
        if np.linalg.norm(positions[start])>.40:
            return None
        ids=np.full(ground.shape,-1,int)
        ids[coords[:,0],coords[:,1]]=np.arange(len(coords))
        origins=[]; destinations=[]; weights=[]
        for dy,dx in ((-1,-1),(-1,0),(-1,1),(0,-1),(0,1),(1,-1),(1,0),(1,1)):
            target=coords+np.array((dy,dx))
            valid=(target[:,0]>=0)&(target[:,0]<ids.shape[0])&(target[:,1]>=0)&(target[:,1]<ids.shape[1])
            origin=np.flatnonzero(valid)
            neighbor=ids[target[valid,0],target[valid,1]]
            connected=neighbor>=0
            origins.extend(origin[connected])
            destinations.extend(neighbor[connected])
            weights.extend([math.hypot(dx,dy)]*int(connected.sum()))
        graph=csr_matrix((weights,(origins,destinations)),shape=(len(coords),len(coords)))
        distance,previous=dijkstra(graph,directed=False,indices=start,return_predecessors=True)
        distance[~np.isfinite(distance)]=-1
        finish=int(np.argmax(distance))
        if distance[finish]*self.resolution < .08:
            return None
        route=[finish]
        while route[-1]!=start:
            route.append(int(previous[route[-1]]))
        return positions[route[::-1]]


class Follower:
    def __init__(self,cfg=None):
        self.cfg=cfg or Config()
        self.cfg.validate()
        self.geometry=FloorPath(self.cfg)
        self.path=None
        self.last_seen=None
        self.last_time=None
        self.previous=(0,0)
        self.stopped=None
        self.target=None

    def stop(self,reason):
        self.stopped=reason
        self.previous=(0,0)
        return reason,0,0

    def update(self,mask,now):
        if self.stopped:
            return self.stopped,0,0
        # Propagate the last visible path in body coordinates using nominal motion.
        if self.path is not None and self.last_time is not None:
            dt=max(0.,min(.4,now-self.last_time))
            x,y=self.previous
            velocity=y/255*self.cfg.max_speed_mps
            omega=2*x/255*self.cfg.max_speed_mps/self.cfg.track_gauge_m*self.cfg.yaw_efficiency
            angle=omega*dt
            self.path[:,1]-=velocity*dt
            rotation=np.array(((math.cos(angle),-math.sin(angle)),
                               (math.sin(angle),math.cos(angle))))
            self.path=self.path@rotation.T
        self.last_time=now
        observed=self.geometry.extract(mask)
        if observed is not None:
            self.path=observed
            self.last_seen=now
        elif self.last_seen is None:
            return "WAIT FOR TAPE",0,0
        elif now-self.last_seen>self.cfg.memory_s:
            return self.stop("LINE LOST")
        path=self.path
        nearest=int(np.argmin(np.sum(path**2,axis=1)))
        path=path[nearest:]
        distance=np.linalg.norm(path,axis=1)
        candidates=np.flatnonzero(distance>=self.cfg.lookahead_m)
        index=int(candidates[0]) if len(candidates) else len(path)-1
        right,ahead=path[index]
        self.target=(float(right),float(ahead))
        heading=math.atan2(right,ahead)
        if abs(heading)>math.radians(65):
            x=int(math.copysign(self.cfg.turn_pwm,heading))
            y=0
            state="ROTATE LEFT" if x<0 else "ROTATE RIGHT"
        else:
            curvature=-curvature_for_target(ahead,-right)
            speed=self.cfg.cruise_pwm/255*self.cfg.max_speed_mps
            speed=max(.08,speed/(1+.08*abs(curvature)))
            omega=speed*curvature
            x=omega*self.cfg.track_gauge_m/2/self.cfg.yaw_efficiency/self.cfg.max_speed_mps*255
            y=speed/self.cfg.max_speed_mps*255
            scale=max(1.,(abs(x)+abs(y))/255,abs(x)/self.cfg.turn_pwm)
            x,y=round(x/scale),round(y/scale)
            state="PURSUE" if observed is not None else "PATH MEMORY"
        self.previous=(x,y)
        return state,x,y
