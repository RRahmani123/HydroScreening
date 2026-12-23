"""Experimental OIH D8 delineation, using an externally prepared regional GeoTIFF."""
import numpy as np
import rasterio
from rasterio.features import shapes
from shapely.geometry import Point, shape
from shapely.ops import transform, unary_union
from pyproj import Transformer
from collections import deque
D8={1:(0,1),2:(1,1),4:(1,0),8:(1,-1),16:(0,-1),32:(-1,-1),64:(-1,0),128:(-1,1)}

def upstream(a,r,c):
    h,w=a.shape; mask=np.zeros(a.shape,dtype=np.uint8); mask[r,c]=1; q=deque([(r,c)])
    while q:
        y,x=q.popleft()
        for code,(dy,dx) in D8.items():
            yy,xx=y-dy,x-dx
            if 0<=yy<h and 0<=xx<w and not mask[yy,xx] and a[yy,xx]==code:
                mask[yy,xx]=1;q.append((yy,xx))
    return mask

def delineate(path, point, lake, line, tolerance=90):
    with rasterio.open(path) as ds:
        if not ds.crs or not ds.crs.is_projected or ds.crs.linear_units!='metre': raise ValueError('Use a projected metre-based OIH raster.')
        if ds.width*ds.height>20_000_000: raise ValueError('Raster too large for pilot; prepare a regional subset covering the entire upstream basin.')
        if abs(ds.transform.b)>1e-8 or abs(ds.transform.d)>1e-8: raise ValueError('Use north-up raster.')
        a=ds.read(1,masked=True).filled(0); valid=np.isin(a,list(D8))
        if not valid.any(): raise ValueError('No ESRI D8 codes found.')
        f=Transformer.from_crs(4326,ds.crs,always_xy=True).transform; inv=Transformer.from_crs(ds.crs,4326,always_xy=True).transform
        p=transform(f,point); l=transform(f,lake); stream=transform(f,line)
        r,c=ds.index(p.x,p.y); radius=int(np.ceil(tolerance/min(abs(ds.res))))+1
        candidates=[]
        for y in range(max(0,r-radius),min(ds.height,r+radius+1)):
            for x in range(max(0,c-radius),min(ds.width,c+radius+1)):
                if not valid[y,x]: continue
                pt=Point(*ds.xy(y,x)); d=pt.distance(p)
                if d>tolerance or l.covers(pt) or pt.distance(stream)>max(abs(ds.res)): continue
                # Require downstream path to reach the receiving lake, without looping.
                yy,xx=y,x; seen=set(); enters=False
                for _ in range(2000):
                    if not (0<=yy<ds.height and 0<=xx<ds.width) or (yy,xx) in seen: break
                    seen.add((yy,xx))
                    if l.covers(Point(*ds.xy(yy,xx))): enters=True;break
                    if a[yy,xx] not in D8: break
                    dy,dx=D8[a[yy,xx]];yy+=dy;xx+=dx
                if enters: candidates.append((d,y,x))
        if not candidates: raise ValueError('No nearby land-side D8 cell draining to the lake; verify raster coverage and inlet.')
        _,r,c=min(candidates); mask=upstream(a,r,c)
        if mask[0,:].any() or mask[-1,:].any() or mask[:,0].any() or mask[:,-1].any(): raise ValueError('Catchment reaches raster edge; provide a larger raster.')
        # Reject catchments adjacent to missing data (potential truncation).
        missing=~valid
        for dy,dx in D8.values():
            if np.any(mask.astype(bool)&np.roll(missing,(dy,dx),axis=(0,1))): raise ValueError('Catchment touches invalid D8 cells; verify raster completeness.')
        geom=unary_union([shape(g) for g,v in shapes(mask,mask=mask.astype(bool),transform=ds.transform) if v==1]); snap=Point(*ds.xy(r,c))
        return transform(inv,geom),transform(inv,snap)
