import json
from shapely.geometry import shape, Point
from shapely.ops import unary_union
from pyproj import Geod
from shapely.geometry.polygon import orient

def polygons(g):
    if g.geom_type == 'Polygon': return [g]
    if hasattr(g,'geoms'): return [p for x in g.geoms for p in polygons(x)]
    return []

def area(g):
    geod=Geod(ellps='WGS84')
    return sum(abs(geod.geometry_area_perimeter(orient(p,sign=1))[0]) for p in polygons(g))/1e6

def basin(payload):
    fs=payload.get('features',[]) if payload.get('type')=='FeatureCollection' else [payload]
    ps=[]
    for f in fs:
        g=f.get('geometry') if f.get('type')=='Feature' else f
        if g: ps.extend(polygons(shape(g)))
    if not ps: raise ValueError('No watershed polygon returned')
    return unary_union(ps)

def outlets(lines,lake,offset=60):
    pts=[]
    for line in lines:
        for part in ([line] if line.geom_type=='LineString' else getattr(line,'geoms',[])):
            if part.geom_type!='LineString': continue
            for seg in ([part.difference(lake)] if part.difference(lake).geom_type=='LineString' else getattr(part.difference(lake),'geoms',[])):
                if seg.geom_type!='LineString' or seg.length<5: continue
                for end in [0,seg.length]:
                    p=seg.interpolate(end)
                    if p.distance(lake.boundary)>2: continue
                    d=min(offset,seg.length/2)
                    q=seg.interpolate(d if end==0 else seg.length-d)
                    if lake.covers(q) or any(p.distance(old[0])<30 for old in pts): continue
                    pts.append((p,q))
    return pts


def exterior_reaches(rivers,lake):
    """Keep only land-side reaches connected to the exterior shoreline, not island rings."""
    from shapely.geometry import LineString
    shore=unary_union([LineString(p.exterior.coords) for p in polygons(lake)])
    rows=[]
    for _,row in rivers.iterrows():
        g=row.geometry
        if g is None or g.is_empty or not g.intersects(shore): continue
        cut=g.difference(lake)
        for seg in ([cut] if cut.geom_type=='LineString' else getattr(cut,'geoms',[])):
            if seg.geom_type!='LineString' or seg.length<5: continue
            if not any(Point(c).distance(shore)<=2 for c in (seg.coords[0],seg.coords[-1])): continue
            r=row.copy();r['geometry']=seg;rows.append(r)
    import geopandas as gpd
    return gpd.GeoDataFrame(rows,geometry='geometry',crs=rivers.crs) if rows else rivers.iloc[:0].copy()


def qualifying_ids(records, threshold):
    return [r['id'] for r in records if r['area_km2'] >= threshold and r['lake_overlap_km2'] <= 0.05]
