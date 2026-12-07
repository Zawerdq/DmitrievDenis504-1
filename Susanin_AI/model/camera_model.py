import math
import numpy as np
W,H=160,120
yy,xx=np.mgrid[:H,:W]
f=W/(2*math.tan(math.radians(65/2)))
def render(points, pose, height=.12, pitch=45, triangle=False, gap=None):
    slope = (yy-H/2)/f
    angle = math.radians(pitch)
    down = math.sin(angle)+slope*math.cos(angle)
    depth = height/np.maximum(down, .001)
    forward = depth*(math.cos(angle)-slope*math.sin(angle))+.08
    lateral = depth*(xx-W/2)/f
    x,y,a = pose
    gx = x+lateral*math.cos(a)+forward*math.sin(a)
    gy = y-lateral*math.sin(a)+forward*math.cos(a)
    distance = np.full((H,W), np.inf)
    for p,q in zip(points,points[1:]):
        p,q = np.array(p),np.array(q)
        d = q-p
        t = np.clip(((gx-p[0])*d[0]+(gy-p[1])*d[1])/np.dot(d,d),0,1)
        distance = np.minimum(distance,np.hypot(gx-p[0]-t*d[0],gy-p[1]-t*d[1]))
    mask = (distance < .0125) & (down>0)
    if triangle:
        # Filled inner corner, with two 14 cm legs.
        cx,cy=points[1]
        sign = np.sign(points[2][0]-cx)
        u=(gx-cx)*sign
        v=cy-gy
        mask |= (u>=0)&(v>=0)&(u+v<=.14)
    if gap:
        mask &= ~((gy>gap[0])&(gy<gap[1]))
    return (mask*255).astype(np.uint8)


