def shoreline_candidates(ohn, lake, progress=None):
    """Projected metre CRS. Directed OHN shoreline connections; assumes digitized downstream direction."""
    from shapely.ops import unary_union
    from shapely.geometry import LineString
    from screening import polygons
    shore=unary_union([LineString(p.exterior.coords) for p in polygons(lake)])
    def parts(g):
        if g.geom_type=='LineString': yield g
        elif hasattr(g,'geoms'):
            for child in g.geoms: yield from parts(child)
    import shapely
    import numpy as np
    from collections import defaultdict
    from math import floor
    from shapely.strtree import STRtree
    # Index short shoreline segments rather than the entire lake envelope.
    chunks=[]
    for poly in polygons(lake):
        coords=list(poly.exterior.coords)
        for k in range(0,len(coords)-1,64):
            chunks.append(LineString(coords[k:k+65]))
    tree=STRtree(chunks)
    shapely.prepare(lake)
    rows=[]
    bins=defaultdict(list)
    x1,y1,x2,y2=shore.bounds
    candidates=ohn.geometry.iloc[sorted(ohn.sindex.intersection((x1-2,y1-2,x2+2,y2+2)))]
    total=len(candidates)
    if progress: progress(0,total,0)
    # Exact distance predicate; preserve original feature order.
    pairs=tree.query(np.asarray(candidates.array),predicate='dwithin',distance=2)
    eligible=set(pairs[0].tolist())
    import time
    last=0.0
    for index,geom in enumerate(candidates):
        now=time.monotonic()
        if progress and (index==0 or now-last>=0.5):
            progress(index,total,len(rows)); last=now
        if index not in eligible or geom is None or geom.is_empty: continue
        for line in parts(geom):
            if not len(tree.query(line,predicate="dwithin",distance=2)): continue
            for seg in parts(line.difference(lake)):
                if seg.length<1: continue
                for end in (0,seg.length):
                    p=seg.interpolate(end)
                    if not len(tree.query(p,predicate="dwithin",distance=2)): continue
                    # Use original line orientation, not the orientation of the clipped segment.
                    d=line.project(p)
                    if d<0.01: continue
                    offset=min(30,seg.length/2)
                    q=seg.interpolate(offset if end==0 else seg.length-offset)
                    if lake.covers(q) or line.project(q)>=d: continue
                    # Exclude tangencies and downstream departures.
                    if d<line.length-0.01 and not lake.covers(line.interpolate(min(line.length,d+0.1))): continue
                    cell=(floor(p.x),floor(p.y))
                    nearby=(r for dx in (-1,0,1) for dy in (-1,0,1) for r in bins[(cell[0]+dx,cell[1]+dy)])
                    if any(p.distance(r['shore'])<1 and q.distance(r['pour'])<1 for r in nearby): continue
                    row=dict(shore=p,pour=q,line=seg)
                    rows.append(row); bins[cell].append(row)
    if progress: progress(total,total,len(rows))
    return sorted(rows,key=lambda r:(r['shore'].x,r['shore'].y,r['pour'].x,r['pour'].y))
