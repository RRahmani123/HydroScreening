import streamlit as st, requests, geopandas as gpd, zipfile
from pathlib import Path
from shapely.geometry import Point
BASE=Path(__file__).parent/'data'
@st.cache_data(show_spinner=False)
def dataset(kind):
 urls={'lakes':'https://data.hydrosheds.org/file/hydrolakes/HydroLAKES_polys_v10_shp.zip','rivers':'https://data.hydrosheds.org/file/HydroRIVERS/HydroRIVERS_v10_na_shp.zip'}
 folder=BASE/kind; folder.mkdir(parents=True,exist_ok=True)
 existing=list(folder.rglob('*.shp'))
 if existing and (folder/'complete').exists(): return str(existing[0])
 archive=folder/'download.zip'; progress=st.progress(0,text=f'Downloading {kind} (first use only)')
 with requests.get(urls[kind],stream=True,timeout=(30,180)) as r:
  r.raise_for_status(); total=int(r.headers.get('Content-Length',0)); n=0
  with archive.open('wb') as f:
   for chunk in r.iter_content(1024*1024):
    f.write(chunk); n+=len(chunk)
    if total: progress.progress(min(n/total,1.),text=f'Downloading {kind}: {n/1e6:.0f} MB')
 with zipfile.ZipFile(archive) as z: z.extractall(folder)
 shp=next(folder.rglob('*.shp')); (folder/'complete').touch(); archive.unlink(); progress.empty(); return str(shp)

def river_dataset(): return dataset('rivers')
@st.cache_data
def nearby_rivers(path,bounds): return gpd.read_file(path,bbox=bounds).to_crs(4326)

def inflows(rivers,lake):
    from math import isfinite
    from shapely.ops import substring
    rows=[]
    for _,r in rivers.iterrows():
        line=r.geometry
        if line is None or line.geom_type!='LineString' or line.length<5: continue
        a=float(r.UPLAND_SKM)
        if not isfinite(a) or a<0: continue
        cross=line.intersection(lake.boundary)
        points=[cross] if cross.geom_type=='Point' else list(getattr(cross,'geoms',[]))
        for p in sorted((p for p in points if p.geom_type=='Point'),key=line.project):
            d=line.project(p); eps=min(25,line.length/10)
            if d<1 or d>=line.length: continue
            before=line.interpolate(max(0,d-eps)); after=line.interpolate(min(line.length,d+eps))
            if lake.covers(before) or not lake.contains(after): continue
            pour=line.interpolate(max(0,d-min(100,d/2)))
            if lake.covers(pour): continue
            if any(p.distance(x['shore'])<30 for x in rows): continue
            rows.append(dict(shore=p,pour=pour,area=a,reach=int(r.HYRIV_ID),line=substring(line,0,d).difference(lake)))
            break
    return sorted(rows,key=lambda r:(r['shore'].x,r['shore'].y,r['reach']))


def match_ohn(ohn, rivers, lake, max_distance=500):
    """Conservative geometric matching; direction inferred from HydroRIVERS, not verified OHN topology."""
    from shapely.ops import substring
    from shapely.geometry import Point
    from screening import polygons
    from shapely.ops import unary_union
    from shapely.geometry import LineString
    shore=unary_union([LineString(p.exterior.coords) for p in polygons(lake)])
    refs=inflows(rivers,lake)
    options=[]
    for geom in ohn.geometry:
        if geom is None or geom.is_empty: continue
        for line in ([geom] if geom.geom_type=='LineString' else getattr(geom,'geoms',[])):
            if line.geom_type!='LineString': continue
            cut=line.difference(lake)
            for seg in ([cut] if cut.geom_type=='LineString' else getattr(cut,'geoms',[])):
                if seg.geom_type!='LineString' or seg.length<10: continue
                for end in (0,seg.length):
                    p=seg.interpolate(end)
                    if p.distance(shore)>2: continue
                    q=seg.interpolate(min(100,seg.length/2) if end==0 else seg.length-min(100,seg.length/2))
                    if lake.covers(q): continue
                    for r in refs:
                        d=p.distance(r['shore'])
                        if d>max_distance: continue
                        # Require proximity along the land-side channel, not just at its mouth.
                        sample=seg.interpolate(min(250,seg.length*.8) if end==0 else seg.length-min(250,seg.length*.8))
                        if sample.distance(r['line'])>max_distance or q.distance(r['line'])>max_distance: continue
                        options.append((d+sample.distance(r['line']),p,q,seg,r))
    matched=[]; used=set()
    for score,p,q,seg,r in sorted(options,key=lambda x:x[0]):
        if r['reach'] in used or any(p.distance(x['shore'])<30 for x in matched): continue
        # Reject competing OHN mouths for the same reference when scores are close.
        if any(o[4]['reach']==r['reach'] and o[1].distance(p)>30 and o[0]<=score+100 for o in options): continue
        matched.append(dict(shore=p,pour=q,line=seg,area=r['area'],reach=r['reach'],reference=r['line'],match_distance_m=p.distance(r['shore'])))
        used.add(r['reach'])
    return sorted(matched,key=lambda r:(r['shore'].x,r['shore'].y)),[r for r in refs if r['reach'] not in used]
