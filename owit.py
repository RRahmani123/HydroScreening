"""Ontario OWIT REST adapter; TLS verification remains enabled."""
import copy, json, time
import requests
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union, transform
from pyproj import CRS, Transformer
URL = 'https://ws.services.geospatial.gov.on.ca/arcgis1/rest/services/OFAT/OFAT_GP/GPServer/PourPointToWatershed'

def call(path='', data=None):
    r = requests.get(URL+path, params={'f':'json'}, timeout=40) if data is None else requests.post(URL+path, data={'f':'json', **data}, timeout=180)
    r.raise_for_status(); j=r.json()
    if 'error' in j: raise RuntimeError(str(j['error']))
    return j

def metadata():
    return call()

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
            rings=[Polygon(r) for r in g['rings']]; obj=Polygon()
            for ring in rings:
                if not ring.is_valid: raise RuntimeError('Invalid OWIT polygon ring')
                obj=obj.symmetric_difference(ring)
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
    g=geometry(outputs['outputWatershed']); snap=geometry(outputs['outputPourPoint'],True)
    if g.is_empty or not g.is_valid: raise RuntimeError('Empty or invalid OWIT watershed')
    return g,snap
