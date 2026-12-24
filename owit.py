"""Ontario OWIT REST adapter; TLS verification remains enabled."""
import copy, json, time, math, logging
import requests
from shapely.geometry import Point, Polygon
from shapely import make_valid
from shapely.validation import explain_validity
from shapely.ops import unary_union, transform
from pyproj import CRS, Transformer
URL = 'https://ws.services.geospatial.gov.on.ca/arcgis1/rest/services/OFAT/OFAT_GP/GPServer/PourPointToWatershed'

def call(path='', data=None):
    r = requests.get(URL+path, params={'f':'json'}, timeout=40) if data is None else requests.post(URL+path, data={'f':'json', **data}, timeout=180)
    r.raise_for_status(); j=r.json()
    if 'error' in j: raise RuntimeError(str(j['error']))
    return j

from functools import lru_cache

@lru_cache(maxsize=1)
def metadata():
    return call()

def polygon_parts(obj):
    if obj.geom_type == 'Polygon':
        return [obj] if not obj.is_empty and obj.area > 0 else []
    if obj.geom_type in ('MultiPolygon', 'GeometryCollection'):
        return [p for child in obj.geoms for p in polygon_parts(child)]
    return []

def ring_polygon(raw, index):
    coords = []
    for vertex in raw:
        if len(vertex) < 2 or not all(math.isfinite(float(v)) for v in vertex[:2]):
            raise RuntimeError(f'OWIT ring {index}: invalid coordinate')
        xy = tuple(float(v) for v in vertex[:2])
        if not coords or xy != coords[-1]:
            coords.append(xy)
    if len(set(coords)) < 3:
        raise RuntimeError(f'OWIT ring {index}: fewer than three distinct vertices')
    if coords[0] != coords[-1]:
        coords.append(coords[0])
    obj = Polygon(coords)
    if not obj.is_valid:
        logging.warning('Repairing OWIT ring %s: %s', index, explain_validity(obj))
        parts = polygon_parts(make_valid(obj))
        if not parts:
            raise RuntimeError(f'OWIT ring {index}: repair produced no polygon')
        obj = unary_union(parts)
    if obj.is_empty or not obj.is_valid or obj.area <= 0:
        raise RuntimeError(f'OWIT ring {index}: no valid polygonal area')
    return obj

def geometry(value, point=False):
    if value.get('exceededTransferLimit'): raise RuntimeError('OWIT returned incomplete features')
    features=value.get('features', [])
    if not features: raise RuntimeError('OWIT returned no features')
    if point and len(features)!=1: raise RuntimeError('Expected one returned pour point')
    shapes=[]
    for f in features:
        g=f['geometry']; sr=g.get('spatialReference') or value.get('spatialReference') or {}
        wkid=sr.get('latestWkid') or sr.get('wkid'); wkt=sr.get('wkt')
        if not wkid and not wkt: raise RuntimeError('OWIT output CRS missing')
        if point: obj=Point(g['x'],g['y'])
        else:
            # ArcGIS rings may contain holes and nested islands; parity handles both.
            obj=Polygon()
            for index, raw in enumerate(g.get('rings', []), 1):
                obj=obj.symmetric_difference(ring_polygon(raw, index))
            if obj.is_empty or not obj.is_valid:
                raise RuntimeError('OWIT rings produced empty or invalid watershed')
        try: source=CRS.from_user_input(wkt or wkid)
        except Exception: source=CRS.from_user_input(f'ESRI:{wkid}')
        obj=transform(Transformer.from_crs(source,4326,always_xy=True).transform,obj)
        shapes.append(obj)
    return shapes[0] if point else unary_union(shapes)

def delineate(q, name):
    info=metadata(); mode=info.get('executionType','')
    p=copy.deepcopy(next(p for p in info['parameters'] if p['name']=='inputPourPoint')['defaultValue'])
    p['spatialReference']={'wkid':4326}; p['features']=[{'attributes':{'OBJECTID':1,'watershedName':name},'geometry':{'x':q.x,'y':q.y}}]
    data={'inputPourPoint':json.dumps(p),'env:outSR':'4326'}
    if 'Asynchronous' in mode:
        j=call('/submitJob',data); job=j['jobId']; path='/jobs/'+job; deadline=time.monotonic()+300
        while j.get('jobStatus')!='esriJobSucceeded':
            if j.get('jobStatus') in ('esriJobFailed','esriJobCancelled','esriJobTimedOut','esriJobDeleted'): raise RuntimeError(str(j))
            if time.monotonic()>deadline: raise RuntimeError('OWIT job polling timed out: '+job)
            time.sleep(3); j=call(path)
        outputs={n:call(path+'/results/'+n)['value'] for n in ('outputWatershed','outputPourPoint')}
    elif 'Synchronous' in mode:
        j=call('/execute',data); outputs={r['paramName']:r['value'] for r in j['results']}
    else: raise RuntimeError('Unknown OWIT execution type: '+mode)
    try:
        g=geometry(outputs['outputWatershed']); snap=geometry(outputs['outputPourPoint'],True)
    except Exception as exc:
        logging.error('OWIT geometry failure for %s: %s', name, exc)
        raise
    if g.is_empty or not g.is_valid: raise RuntimeError('Empty or invalid OWIT watershed')
    return g,snap


# Cache only successful single-outlet results; SQLite survives browser sessions.
def cached_delineate(q, name):
    import sqlite3, os
    from pathlib import Path
    from shapely import wkb
    path=Path(os.environ.get('HYDROSCREEN_CACHE_DIR', str(Path(__file__).parent/'data'))) / 'owit_v54.sqlite'
    key='owit-v1:'+q.wkb_hex
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(path,timeout=15) as db:
            db.execute('CREATE TABLE IF NOT EXISTS results (key TEXT PRIMARY KEY, polygon BLOB, snap BLOB, created REAL)')
            row=db.execute('SELECT polygon,snap FROM results WHERE key=? AND created>?',(key,time.time()-30*86400)).fetchone()
        if row:
            return wkb.loads(row[0]),wkb.loads(row[1])
    except Exception as exc:
        logging.warning('Cache read unavailable: %s',exc)
    g,snap=delineate(q,name)
    try:
        with sqlite3.connect(path,timeout=15) as db:
            db.execute('INSERT OR REPLACE INTO results VALUES (?,?,?,?)',(key,g.wkb,snap.wkb,time.time()))
    except Exception as exc:
        logging.warning('Cache write unavailable: %s',exc)
    return g,snap
