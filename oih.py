"""Live D8 upstream tracing, experimental Ontario regional packages. No accumulation raster."""
import numpy as np
import rasterio
from rasterio.windows import Window
from numba import njit
from pathlib import Path
from shapely.geometry import Point
from pyproj import Transformer

@njit
def count_upstream(a,r,c):
    h,w=a.shape
    seen=np.zeros((h,w),np.uint8)
    stack=[(r,c)]
    seen[r,c]=1
    count=0; edge=False
    dr=(-1,-1,-1,0,0,1,1,1); dc=(-1,0,1,-1,1,-1,0,1)
    codes=(2,4,8,1,16,128,64,32)
    while stack:
        y,x=stack.pop(); count+=1
        if y==0 or x==0 or y==h-1 or x==w-1: edge=True
        for k in range(8):
            yy=y+dr[k]; xx=x+dc[k]
            if 0<=yy<h and 0<=xx<w and a[yy,xx]==codes[k] and not seen[yy,xx]:
                seen[yy,xx]=1; stack.append((yy,xx))
    return count,edge

class LiveOIH:
    def __init__(self,folder):
        self.f=rasterio.open(Path(folder)/'EnhancedFlowDirection.tif')
        self.s=rasterio.open(Path(folder)/'StreamGrid.tif')
    def close(self):
        self.f.close(); self.s.close()
    def estimate(self,row,crs,lake):
        t=Transformer.from_crs(crs,self.f.crs,always_xy=True)
        back=Transformer.from_crs(self.f.crs,crs,always_xy=True)
        q=row['pour']; x,y=t.transform(q.x,q.y); r,c=self.s.index(x,y)
        if not (3<=r<self.s.height-3 and 3<=c<self.s.width-3): raise ValueError('Outside selected regional raster')
        a=self.s.read(1,window=Window(c-3,r-3,7,7)); candidates=[]
        for yy,xx in zip(*np.where(a==1)):
            sx,sy=self.s.xy(r-3+int(yy),c-3+int(xx)); p=Point(*back.transform(sx,sy))
            if p.distance(q)<=60 and p.distance(row['line'])<=30 and not lake.covers(p):
                candidates.append((p.distance(q),sx,sy))
        if not candidates: raise ValueError('No suitable stream cell')
        candidates.sort(); _,x,y=candidates[0]; r,c=self.f.index(x,y)
        # Expand until all upstream paths terminate inside the window. Cap memory.
        for radius in (256,512,1024,2048,4096):
            y0=max(0,r-radius); x0=max(0,c-radius); y1=min(self.f.height,r+radius+1); x1=min(self.f.width,c+radius+1)
            a=self.f.read(1,window=Window(x0,y0,x1-x0,y1-y0))
            if a[r-y0,c-x0] not in (1,2,4,8,16,32,64,128): raise ValueError('Invalid direction at snap')
            n,edge=count_upstream(a,r-y0,c-x0)
            if not edge: return n*.0009
        raise ValueError('Upstream trace exceeds safe window or raster boundary')
