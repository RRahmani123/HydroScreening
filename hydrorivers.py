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


def match_candidates(rows, rivers, lake, progress=None):
    """Conservative provisional matches in a common metre CRS."""
    import math
    from shapely.geometry import Point
    from shapely.ops import substring
    results={}
    for i,row in enumerate(rows,1):
        if progress: progress(i-1,len(rows))
        shore,pour,line=row['shore'],row['pour'],row['line']
        opts=[]
        for j in rivers.sindex.query(shore.buffer(150)):
            r=rivers.iloc[j]; g=r.geometry
            if g is None or g.geom_type!='LineString' or g.length<10: continue
            try: a=float(r.UPLAND_SKM); rid=int(r.HYRIV_ID)
            except (ValueError,TypeError,AttributeError): continue
            if not math.isfinite(a) or a<=0: continue
            # Require an actual directed entry into the same lake near the OHN mouth.
            cross=g.intersection(lake.boundary)
            pts=[cross] if cross.geom_type=='Point' else getattr(cross,'geoms',[])
            for q in pts:
                if q.geom_type!='Point' or q.distance(shore)>150: continue
                t=g.project(q); step=min(20,t/2,(g.length-t)/2)
                if step<1 or lake.covers(g.interpolate(t-step)) or not lake.contains(g.interpolate(t+step)): continue
                length=min(300,line.length,t)
                if length<60: continue
                end=line.project(shore); sign=1 if end<line.length/2 else -1
                samples=[line.interpolate(end+sign*length*f) for f in (.25,.5,.75,1)]
                upstream=substring(g,max(0,t-450),t)
                distances=[s.distance(upstream) for s in samples]
                if max(distances)>100 or pour.distance(upstream)>100: continue
                # Both networks must progress in the same upstream direction.
                along=[g.project(s) for s in samples]
                if along[0]-along[-1]<length*.35: continue
                score=q.distance(shore)+sum(distances)/4
                opts.append((score,rid,a,q.distance(shore),max(distances)))
        opts.sort()
        if not opts: continue
        best=opts[0]
        if any(o[1]!=best[1] and o[0]<best[0]+75 for o in opts[1:]): continue
        results[i]=dict(id=i,area_km2=best[2],source='HydroRIVERS',hydrorivers_id=best[1],match_distance_m=best[3],review='Provisional geometric match',flagged=False)
    if progress: progress(len(rows),len(rows))
    # A reference assigned to multiple OHN mouths is ambiguous for every one.
    from collections import Counter
    counts=Counter(r['hydrorivers_id'] for r in results.values())
    return {i:r for i,r in results.items() if counts[r['hydrorivers_id']]==1}
