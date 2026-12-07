import sys,csv,math
from pathlib import Path
import cv2,numpy as np
ROOT = Path(__file__).resolve().parent
from camera_model import render
import subprocess
import tempfile
temporary = tempfile.TemporaryDirectory()
raw = str(Path(temporary.name) / 'raw.mp4')
writer=cv2.VideoWriter(raw,cv2.VideoWriter_fourcc(*'mp4v'),15,(1000,600))
cases=[
 ('left_corner',[(0,0),(0,1.3),(-1.2,1.3)],True,None),
 ('right_corner',[(0,0),(0,1.3),(1.2,1.3)],True,None)]
def text(im,s,xy,scale=.65,color=(235,235,235)):
 cv2.putText(im,s,xy,cv2.FONT_HERSHEY_SIMPLEX,scale,color,1,cv2.LINE_AA)
for name,points,tri,gap in cases:
 rows=list(csv.DictReader(open(ROOT / (name+'.csv'))))
 trail=[]
 def project(x,y):return (int(750+x*140),int(480-y*175))
 for row in rows:
  pose=np.array([float(row[k]) for k in ['x_m','y_m','heading_rad']])
  mask=render(points,pose,triangle=tri,gap=gap)
  frame=np.full((*mask.shape,3),140,np.uint8);frame[mask>0]=[25,25,220]
  canvas=np.full((600,1000,3),25,np.uint8)
  canvas[110:470,20:500]=cv2.resize(frame,(480,360),interpolation=cv2.INTER_NEAREST)
  pts=np.array([project(*p) for p in points],np.int32)
  cv2.polylines(canvas,[pts],False,(50,50,180),8)
  cx,cy=points[1];sign=np.sign(points[2][0]-cx)
  wedge=np.array([project(cx,cy),project(cx+sign*.14,cy),project(cx,cy-.14)])
  cv2.fillPoly(canvas,[wedge],(50,50,180))
  if gap:
   cv2.line(canvas,project(0,gap[0]),project(0,gap[1]),(25,25,25),12)
  trail.append(project(*pose[:2]))
  if len(trail)>1:cv2.polylines(canvas,[np.array(trail)],False,(230,170,50),2)
  centre=trail[-1];a=pose[2]
  tip=(int(centre[0]+22*math.sin(a)),int(centre[1]-22*math.cos(a)))
  body=np.array([[-.065,-.10],[.065,-.10],[.065,.10],[-.065,.10]])
  co,si=math.cos(a),math.sin(a)
  corners=np.array([project(pose[0]+u*co+v*si,pose[1]-u*si+v*co) for u,v in body])
  cv2.fillPoly(canvas,[corners],(180,160,50))
  cv2.arrowedLine(canvas,centre,tip,(80,230,240),2)
  text(canvas,'PythonRobotics Pure Pursuit + scikit-image',(20,32))
  text(canvas,name+'   t='+row['t'][:5]+' s',(20,68))
  text(canvas,'Camera view',(20,99))
  text(canvas,'Top view / metres',(570,99))
  text(canvas,'State: '+row['state'],(20,510),.8)
  text(canvas,'turn x='+row['turn']+'    forward y='+row['forward'],(20,546))
  text(canvas,'Ideal tape mask; no obstacle contact or motor dynamics',(20,580),.52)
  writer.write(canvas)
 for _ in range(30):writer.write(canvas)
writer.release()

subprocess.run(["ffmpeg","-v","error","-y","-i",raw,"-c:v","libx264",
                "-pix_fmt","yuv420p","-crf","22","-movflags","+faststart",
                str(ROOT / "turns.mp4")],check=True)
temporary.cleanup()
