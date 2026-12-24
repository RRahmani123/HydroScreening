import streamlit as st
st.set_page_config(page_title='WaterBench | Water Resources Intelligence',page_icon='🌊',layout='wide',initial_sidebar_state='expanded')
import streamlit as st, requests, geopandas as gpd, pandas as pd, folium
from shapely.geometry import Point, mapping, shape
from screening import outlets, basin, area, exterior_reaches, qualifying_ids
import json, time, hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from streamlit_folium import st_folium
from branca.element import MacroElement, Template
URL='https://ws.lioservices.lrc.gov.on.ca/arcgis2/rest/services/LIO_OPEN_DATA/LIO_Open01/MapServer'
def request_json(url, params, *, post=False, attempts=2):
 last=None
 for attempt in range(attempts):
  try:
   method=requests.post if post else requests.get
   r=method(url, **({'data':params} if post else {'params':params}), timeout=(10,35), headers={'User-Agent':'WaterBench/5.8'})
   r.raise_for_status(); j=r.json()
   if isinstance(j,dict) and 'error' in j:
    err=j['error']; last=RuntimeError(f"{url}: ArcGIS {err}")
    if err.get('code') not in (429,500,502,503,504): raise ValueError(str(last))
   else: return j
  except requests.HTTPError as exc:
   if exc.response is not None and exc.response.status_code not in (429,500,502,503,504): raise
   last=exc
  except (requests.Timeout, requests.ConnectionError) as exc: last=exc
  if attempt+1<attempts: time.sleep(2**attempt)
 raise RuntimeError(f'{url}: request failed after {attempts} attempts: {last}')

@st.cache_data(ttl=3600)
def get(url,params):
 return request_json(url,params)

@st.cache_data(ttl=3600)
def query(i,bounds,_progress=None):
 w,s,e,n=bounds
 endpoint=f'{URL}/{i}/query'
 label={25:'OHN lake boundaries',26:'OHN watercourses'}.get(i,f'OHN layer {i}')
 p={'f':'json','where':'1=1','geometry':json.dumps({'xmin':w,'ymin':s,'xmax':e,'ymax':n,'spatialReference':{'wkid':4326}}),'geometryType':'esriGeometryEnvelope','inSR':4326,'spatialRel':'esriSpatialRelIntersects','returnIdsOnly':'true','returnGeometry':'false'}
 try:
  result=request_json(endpoint,p,post=True)
  if 'objectIds' not in result: raise RuntimeError('Missing objectIds in service response')
  ids=sorted(set(result['objectIds'] or []))
  if len(ids)>20000: raise RuntimeError('Too many features; select a smaller lake.')
  def fetch(batch):
   try:
    j=request_json(endpoint,{'f':'geojson','objectIds':','.join(map(str,batch)),'outFields':'*','outSR':4326,'returnGeometry':'true'},post=True)
    if j.get('exceededTransferLimit') or (j.get('properties') or {}).get('exceededTransferLimit') or len(j.get('features',[]))!=len(batch): raise RuntimeError('Incomplete service response')
    return j['features']
   except RuntimeError:
    if len(batch)<=10: raise
    mid=len(batch)//2
    return fetch(batch[:mid])+fetch(batch[mid:])
  batches=[ids[k:k+100] for k in range(0,len(ids),100)]
  if _progress: _progress(0,len(ids))
  with ThreadPoolExecutor(max_workers=2) as pool:
   futures={pool.submit(fetch,b):k for k,b in enumerate(batches)}
   results={}; done=0
   for future in as_completed(futures):
    results[futures[future]]=future.result(); done+=len(results[futures[future]])
    if _progress: _progress(done,len(ids))
   features=[f for k in range(len(batches)) for f in results[k]]
  return gpd.GeoDataFrame.from_features(features,crs=4326) if features else gpd.GeoDataFrame(geometry=[],crs=4326)
 except Exception as exc:
  raise RuntimeError(f'{label}: {exc}') from exc
st.markdown("""
<style>
[data-testid="stMainBlockContainer"], .main .block-container {
    padding-top: 4.5rem !important;
    padding-left: 1.25rem !important;
    padding-right: 1.25rem !important;
    padding-bottom: 1rem !important;
    max-width: 100% !important;
}
[data-testid="stMainBlockContainer"] h1, .main .block-container h1 {
    font-size: 2rem !important;
    line-height: 1.15 !important;
    padding-top: 0 !important;
    padding-bottom: 0 !important;
    margin: 0 !important;
}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
    gap: 1rem !important;
}
[data-testid="stSidebarUserContent"] {
    padding-top: 0.75rem !important;
    padding-left: 0.75rem !important;
    padding-right: 0.75rem !important;
}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    gap: 0.65rem !important;
}
[data-testid="stSidebar"] {background: #F0F5F7;}
[data-testid="stSidebar"] h2 {font-size: 1.15rem; color:#123B50;}
[data-testid="stBaseButton-primary"], button[kind="primary"] {background:#087E91 !important; border-color:#087E91 !important; color:white !important;}
[data-testid="stBaseButton-primary"]:disabled, button[kind="primary"]:disabled {opacity:.45;}
.hs-header {display:flex;align-items:center;gap:12px;background:#123B50;color:white;padding:8px 14px;border-radius:8px;position:relative;margin-bottom:8px;}
.hs-header svg {flex-shrink:0;}
.hs-title {font-size:22px;font-weight:700;line-height:1.1;}
.hs-sub {font-size:12px;color:#C2DCE5;margin-top:4px;}
.hs-version {margin-left:auto;font-size:12px;color:#C2DCE5;}
</style>
""", unsafe_allow_html=True)
st.markdown("""<div class="hs-header"><svg width="30" height="30" viewBox="0 0 40 40" fill="none" aria-hidden="true"><path d="M3 13 Q10 5 20 13 T37 13 M3 21 Q10 13 20 21 T37 21 M3 29 Q10 21 20 29 T37 29" stroke="#80D5E3" stroke-width="3" stroke-linecap="round"/></svg><div><div class="hs-title">WaterBench</div><div class="hs-sub">Water Resources Intelligence</div></div><div class="hs-version">V5.9.9 experimental</div></div>""", unsafe_allow_html=True)
with st.sidebar:
 st.header('Analysis settings')
 with st.expander('About WaterBench', expanded=False):
  st.write('1. Find and confirm a lake. 2. Identify and screen all inflows automatically. 3. Review drainage areas. 4. Select watersheds to display. 5. Export results.')
  st.caption('Sources: Ontario OHN, OIH and Ontario OWIT. Preliminary screening only; independently verify flow direction, pour points and watershed boundaries before engineering use.')
 st.markdown('**01 · Locate lake**')
basemap='Canada Toporama'  # Switch basemaps using the existing Leaflet layer control.
def make_map():
 m=folium.Map(location=[lat,lon],tiles=None,control_scale=True,scroll_wheel_zoom=False,zoom_control=True,double_click_zoom=True,touch_zoom=True,dragging=True)
 folium.TileLayer('OpenStreetMap',name='Street map',show=basemap=='Street map').add_to(m)
 folium.TileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',attr='Esri World Imagery',name='Satellite',show=basemap=='Satellite').add_to(m)
 folium.raster_layers.WmsTileLayer(url='https://maps.geogratis.gc.ca/wms/toporama_en',layers='WMS-Toporama',name='Canada Toporama',fmt='image/png',transparent=False,version='1.1.1',attr='Natural Resources Canada — Open Government Licence',overlay=False,show=basemap=='Canada Toporama').add_to(m)
 folium.TileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',attr='© OpenStreetMap contributors, SRTM | OpenTopoMap (CC-BY-SA)',name='OpenTopoMap',max_native_zoom=17,show=basemap=='OpenTopoMap').add_to(m)
 folium.TileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',attr='Esri and contributors',name='Esri Topographic',show=basemap=='Esri Topographic').add_to(m)
 activation=MacroElement()
 activation._template=Template("""{% macro script(this, kwargs) %}
 (function(map) {
   const container = map.getContainer();
   map.scrollWheelZoom.disable();
   container.addEventListener('click', function() { map.scrollWheelZoom.enable(); });
   container.addEventListener('mouseleave', function() { map.scrollWheelZoom.disable(); });
   document.addEventListener('pointerdown', function(event) {
     if (!container.contains(event.target)) map.scrollWheelZoom.disable();
   });
   window.addEventListener('blur', function() { map.scrollWheelZoom.disable(); });
 })( {{this._parent.get_name()}} );
 {% endmacro %}""")
 activation.add_to(m)
 return m
name=st.sidebar.text_input('Lake name','Red Lake, Ontario, Canada')
mode=st.sidebar.radio('Locate lake',['Name','Coordinates'])
if mode=='Name':
 if st.sidebar.button('Find lake',type='primary',use_container_width=True):
  try: st.session_state.ohn_hits=get('https://nominatim.openstreetmap.org/search',{'q':name,'format':'jsonv2','limit':8})
  except Exception as e: st.error(str(e))
 hits=st.session_state.get('ohn_hits',[])
 if not hits:
  st.info('Start by searching for a lake in the analysis settings on the left.')
  st.stop()
 h=st.sidebar.selectbox('Location',hits,format_func=lambda h:h['display_name']);lat,lon=float(h['lat']),float(h['lon'])
else:
 lat=st.sidebar.number_input('Latitude',value=48.1,format='%.6f');lon=st.sidebar.number_input('Longitude',value=-79.7,format='%.6f')

progress_slot=st.empty()
run_started=time.monotonic()
# Browser animation and clock remain active during blocking network calls.
def live_status(activity, done=None, total=None, detail=''):
 import html
 import streamlit.components.v1 as components
 elapsed=max(0,time.monotonic()-run_started)
 with progress_slot.container():
  components.html(f'''<div style="font:14px Arial;color:#123B50;background:#F0F5F7;padding:12px;border-radius:8px"><style>@keyframes spin{{to{{transform:rotate(360deg)}}}} .wheel{{display:inline-block;width:14px;height:14px;border:3px solid #c2dce5;border-top-color:#087e91;border-radius:50%;animation:spin .8s linear infinite;vertical-align:middle}}</style><span class="wheel"></span> <b>Running — {html.escape(activity)}</b><span style="float:right" id="clock"></span><div style="margin-top:8px">{html.escape(detail)}</div><script>const start=performance.now()-{elapsed*1000:.0f};function tick(){{const n=Math.floor((performance.now()-start)/1000);document.getElementById('clock').textContent='Elapsed '+Math.floor(n/60)+':'+String(n%60).padStart(2,'0');}}tick();setInterval(tick,1000);</script></div>''',height=58 if not detail else 78)
  if total is not None and total>0:
   st.markdown(f'**{done/total:.1%}**')
   st.progress(done/total)
  else:
   st.markdown('Processing — waiting for measurable work units.')
   st.markdown('<div style="height:8px;background:#DFE8EB;border-radius:8px;overflow:hidden"><style>@keyframes wbmove{from{transform:translateX(-100%)}to{transform:translateX(400%)}}</style><div style="height:100%;width:25%;background:#087E91;animation:wbmove 1.5s linear infinite;border-radius:8px"></div></div>',unsafe_allow_html=True)

map_slot=st.empty()

@st.cache_data(max_entries=64, show_spinner=False)
def watershed_shapefile(geom, attributes, epsg):
 import tempfile, zipfile, io
 from pathlib import Path
 frame=gpd.GeoDataFrame([attributes],geometry=[shape(geom)],crs=4326).to_crs(epsg)
 with tempfile.TemporaryDirectory() as tmp:
  path=Path(tmp)/attributes['ws_id']
  frame.to_file(path.with_suffix('.shp'),driver='ESRI Shapefile',engine='pyogrio',encoding='UTF-8')
  out=io.BytesIO()
  with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as archive:
   for f in sorted(Path(tmp).iterdir()): archive.write(f,f.name)
  return out.getvalue()

def draw_map(lake, ids=(), lines=None, points=None, shores=None, estimates=None, references=None, rejected_lines=(), selected=(), map_suffix="", focus_id=None, unresolved=(), records=None, actions=False, lake_name="Unnamed waterbody"):
 m=make_map()
 lake_key=lake.wkb_hex
 # Browser-side map navigation must not trigger a Streamlit rerun.
 w,s,e,n=lake.bounds
 m.fit_bounds([[s,w],[n,e]])
 view=st.session_state.get("popup_map_view") if actions else None
 if view:
  m.location=view["center"]; m.options["zoom"]=view["zoom"]
  # Remove initial fitBounds so the action retains the current viewport.
  for child_key,child in list(m._children.items()):
   if isinstance(child,folium.map.FitBounds): del m._children[child_key]
 folium.GeoJson(mapping(lake),name='Lake boundary',style_function=lambda f:{'color':'#3183bd','fillColor':'#91c8e7','fillOpacity':.28,'weight':2}).add_to(m)
 streams=folium.FeatureGroup(name='Screened shoreline candidates').add_to(m)
 inlets=folium.FeatureGroup(name='Lake inlet points').add_to(m)
 labels=folium.FeatureGroup(name='Screening drainage area labels').add_to(m)
 polygons=folium.FeatureGroup(name='Watershed boundaries').add_to(m)
 snaps=folium.FeatureGroup(name='OWIT pour points').add_to(m)
 wslabels=folium.FeatureGroup(name='Watershed labels').add_to(m)
 uncertain=folium.FeatureGroup(name='Unverified tributaries',show=True).add_to(m)
 below=folium.FeatureGroup(name='Below-threshold tributaries',show=True).add_to(m)
 links=[]
 links_polygon=[]
 records=records or {}
 ids=set(ids)
 unresolved=set(unresolved)
 for i in sorted(lines or {}):
  shore=shores[i-1]; r=records.get(i,{})
  unknown=i in unresolved or i not in (estimates or {})
  qualifies=i in ids and not unknown
  color='#e58a16' if unknown else '#16803c' if qualifies else '#888888'
  value=f'{estimates[i]:.2f} km²' if i in estimates else 'Not available'
  status='Unverified / review required' if unknown else 'Above minimum threshold' if qualifies else 'Below minimum threshold'
  source=r.get('source','Not available')
  info=f'<b>WS-{i}</b><br>Drainage area: {value}<br>Source: {source}<br>{status}'
  style={'color':color,'weight':3,'dashArray':'7 5' if unknown else None}
  line=folium.GeoJson(mapping(lines[i]),style_function=lambda f,style=style:style).add_to(uncertain if unknown else streams if qualifies else below)
  marker=folium.CircleMarker([shore.y,shore.x],radius=5,color='orange' if qualifies else color,fill=True,fill_opacity=.8,tooltip=f'WS-{i}: {value}').add_to(uncertain if unknown else inlets if qualifies else below)
  links.append(dict(line=line.get_name(),marker=marker.get_name(),info=info,style=style,id=i,shown=i in st.session_state.get('basins',{})))
  if qualifies:
   folium.Marker([shore.y,shore.x],icon=folium.DivIcon(html=f'<div style="white-space:nowrap;font-size:11px;color:#713f12;pointer-events:none">WS-{i}: {estimates[i]:.1f} km²</div>'),interactive=False).add_to(labels)
 for r in selected:
  i=r['id']; geom=st.session_state.basins[i][0]; q=Point(*st.session_state.snaps[i]) if i in st.session_state.snaps else points[i-1]
  polygon=folium.GeoJson(geom,tooltip=f"WS-{i}: {r['area_km2']:.2f} km²",style_function=lambda f,flag=r.get('flagged',False):{'color':'#e58a16' if flag else 'green','fillOpacity':.18,'dashArray':'7 5' if flag else None}).add_to(polygons)
  if actions:
   import base64, html, re
   inlet=shores[i-1]
   zone=max(1,min(60,int((inlet.x+180)//6)+1))
   epsg=26900+zone
   filename=re.sub(r'[^A-Za-z0-9_-]+','_',lake_name).strip('_') or 'Lake'
   filename+=f'_WS-{i}.zip'
   attrs=dict(ws_id=f'WS-{i}',lake_name=lake_name,area_km2=float(r['area_km2']),inlet_lat=float(inlet.y),inlet_lon=float(inlet.x),source=str(r.get('source','OWIT')),status='Review required' if r.get('flagged') else 'No geometric flags',review=str(r.get('review','')))
   info=f'<b>WS-{i} — Watershed</b><br>Drainage area: {r["area_km2"]:.2f} km²<br>Source: {html.escape(attrs["source"])}<br>Status: {attrs["status"]}<br>CRS: NAD83 / UTM zone {zone}N'
   try:
    encoded=base64.b64encode(watershed_shapefile(geom,attrs,epsg)).decode('ascii')
    info+=f'<br><a download="{filename}" href="data:application/zip;base64,{encoded}" style="display:block;margin-top:8px;padding:6px 10px;background:#087e91;color:white;border-radius:4px;text-align:center">Download shapefile</a>'
   except Exception as exc:
    info+='<br>Shapefile export unavailable: '+html.escape(str(exc))
   links_polygon.append(dict(layer=polygon.get_name(),info=info,id=i))
  snap_marker=folium.CircleMarker([q.y,q.x],radius=4,color='green',tooltip=f'OWIT WS-{i}').add_to(snaps)
  label=shape(geom).representative_point()
  ws_label=folium.Marker([label.y,label.x],icon=folium.DivIcon(html=f'<div style="white-space:nowrap;font-size:12px;font-weight:bold;color:#14532d">WS-{i}: {r["area_km2"]:.2f} km²</div>')).add_to(wslabels)
  if actions: links_polygon[-1].update(snap=snap_marker.get_name(),label=ws_label.get_name())
 if focus_id in ids and not view:
  p=shores[focus_id-1]
  m.fit_bounds([[p.y,p.x],[p.y,p.x]],max_zoom=14)
 # Register linked line/marker selection after all Leaflet layers are created.
 interaction=MacroElement()
 interaction._template=Template("""{% macro script(this, kwargs) %}
 (function(map, items, focus, actions, basins, polygonGroup, snapGroup, labelGroup) {
   let active=null;
   const byId=new Map(basins.map(b=>[b.id,b]));
   function visibility(basin, visible) {
     for(const [group,layer] of [[polygonGroup,basin.layer],[snapGroup,basin.snap],[labelGroup,basin.label]]) {
       if(visible) group.addLayer(layer); else group.removeLayer(layer);
     }
     basin.visible=visible;
     map.closePopup();
   }
   basins.forEach(b=>b.visible=true);
   function select(item, point) {
     if(active) { active.line.setStyle(active.style); active.marker.setRadius(5); }
     active=item;
     item.line.setStyle({weight:7}); item.marker.setRadius(9);
     const content=document.createElement('div');
     content.innerHTML=item.info;
     if(actions) {
       const button=document.createElement('button');
       const basin=byId.get(item.id);
       button.type='button'; button.textContent=basin?(basin.visible?'Hide watershed':'Show watershed'):'Delineate watershed';
       button.style.cssText='display:block;margin-top:8px;padding:6px 10px;background:#087e91;color:white;border:0;border-radius:4px;cursor:pointer';
       button.onclick=function(e){
         e.stopPropagation();
         if(basin) {visibility(basin,!basin.visible); return;}
         button.disabled=true; button.textContent='Delineating…';
         const c=map.getCenter();
         window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:setComponentValue',dataType:'json',value:{wb_action:'delineate',wb_id:item.id,wb_nonce:Date.now().toString()+Math.random().toString(),wb_view:{center:[c.lat,c.lng],zoom:map.getZoom()}}},'*');
       };
       content.appendChild(button);
     }
     L.popup({autoPan:false}).setLatLng(point || item.marker.getLatLng()).setContent(content).openOn(map);
   }
   basins.forEach(function(basin) {
     basin.layer.on('click',function(e){
       const content=document.createElement('div'); content.innerHTML=basin.info;
       const download=content.querySelector('a[download]');
       if(download) download.addEventListener('click',function(ev){ev.preventDefault();ev.stopPropagation();const a=document.createElement('a');a.href=download.href;a.download=download.download;document.body.appendChild(a);a.click();a.remove();});
       const button=document.createElement('button'); button.type='button'; button.textContent='Hide watershed';
       button.style.cssText='display:block;margin-top:8px;padding:6px 10px;cursor:pointer';
       button.onclick=function(ev){ev.stopPropagation();visibility(basin,false);};
       content.appendChild(button);
       L.popup({autoPan:false}).setLatLng(e.latlng).setContent(content).openOn(map);
     });
   });
   items.forEach(function(item) {
     item.line.on('click',function(e){select(item,e.latlng);});
     item.marker.on('click',function(e){select(item,e.latlng);});
     if(item.id===focus) select(item);
   });
 })( {{this._parent.get_name()}}, [{{this.items}}], {{this.focus}}, {{this.actions}}, [{{this.basins}}], {{this.polygon_group}}, {{this.snap_group}}, {{this.label_group}} );
 {% endmacro %}""")
 interaction.items=','.join('{line:'+x['line']+',marker:'+x['marker']+',info:'+json.dumps(x['info'])+',style:'+json.dumps(x['style'])+',id:'+str(x['id'])+',shown:'+json.dumps(x['shown'])+'}' for x in links)
 interaction.basins=','.join('{layer:'+x['layer']+',snap:'+x['snap']+',label:'+x['label']+',info:'+json.dumps(x['info']).replace("<", "\\u003c")+',id:'+str(x['id'])+'}' for x in links_polygon)
 interaction.polygon_group=polygons.get_name()
 interaction.snap_group=snaps.get_name()
 interaction.label_group=wslabels.get_name()
 interaction.focus=json.dumps(st.session_state.get("popup_focus",focus_id) if actions else focus_id)
 interaction.actions=json.dumps(actions)
 interaction.add_to(m)
 folium.LayerControl(collapsed=True).add_to(m)
 with map_slot.container():
  event=st_folium(m,height=550,use_container_width=True,returned_objects=[],key='hydroscreen_map_'+hashlib.sha256(lake_key.encode()).hexdigest()+map_suffix)
  st.markdown("""<div style="display:flex;flex-wrap:wrap;gap:8px 20px;align-items:center;font-size:13px;padding:8px 4px"><strong>Map legend</strong><span><span style="color:#3183bd">■</span> Lake boundary</span><span><span style="color:#16803c">━</span> Screened tributary</span><span><span style="color:orange">●</span> Inlet</span><span><span style="color:#e58a16">┄</span> Unverified tributary</span><span><span style="color:#888888">━ ●</span> Below-threshold tributary / inlet</span><span><span style="color:green">■</span> Watershed / OWIT point</span></div>""",unsafe_allow_html=True)
  st.caption('Click the map to activate mouse-wheel zoom. Move the pointer outside the map to resume normal page scrolling. + / − buttons are always available.')
 return event

try:
 location_key=(lat,lon)
 if st.session_state.get('lake_location_key')!=location_key:
  lakes=query(25,(lon-.05,lat-.05,lon+.05,lat+.05))
  if lakes.empty: st.warning('No OHN waterbody found. Try another lake location.');st.stop()
  crs=lakes.estimate_utm_crs();p=gpd.GeoSeries([Point(lon,lat)],crs=4326).to_crs(crs).iloc[0];lp=lakes.to_crs(crs);order=sorted(lp.index,key=lambda i:(not lp.loc[i].geometry.covers(p),lp.loc[i].geometry.distance(p),-lp.loc[i].geometry.area))[:15]
  st.session_state.lake_location_data=(lakes,crs,lp,order)
  st.session_state.lake_location_key=location_key
 lakes,crs,lp,order=st.session_state.lake_location_data
 def lake_label(i):
  row=lakes.loc[i]
  fields={str(k).upper():k for k in row.index}
  name_value=None
  for field in ('OFFICIAL_NAME','WATERBODY_NAME','WATER_BODY_NAME','GEOGRAPHIC_NAME','GEOG_NAME','GN_NAME','NAME_EN','NAME'):
   if field in fields:
    value=row[fields[field]]
    if isinstance(value,str) and value.strip() and value.strip().lower() not in ('unknown','unnamed','null','none','n/a'):
     name_value=value.strip();break
  return f'{name_value or "Unnamed waterbody"} — {lp.loc[i].geometry.area/1e6:,.2f} km²'
 idx=st.sidebar.selectbox('Select lake boundary',list(order),format_func=lake_label,key='lake_boundary_'+str(location_key));lake=lakes.loc[idx].geometry
 w,s,e,n=lake.bounds
 st.sidebar.markdown('**02 · Screen tributaries**')
 threshold=st.sidebar.number_input('Minimum upstream drainage area (km²)',min_value=0.,value=20.,step=1.,format='%.2f',key='ohn_area_threshold')
 key=('ontario-v59',lake.wkb_hex,str(crs))
 if st.session_state.get('ontario_key')!=key:
  st.session_state.ontario_key=key
  st.session_state.pop("popup_map_view",None)
  st.session_state.pop("popup_nonce",None)
  st.session_state.pop('popup_focus',None)
  st.session_state.candidates=None
  st.session_state.screened_owit={}
  st.session_state.errors={}
  st.session_state.basins={}
  st.session_state.snaps={}
  st.session_state.timings={}
  st.session_state.hybrid_loaded=False
 from oih_download import REGIONS, suggest_region, region_url
 suggested=suggest_region(lat,lon)
 region=st.sidebar.selectbox('OIH region', ['Auto']+list(REGIONS),format_func=lambda v: f'Auto (suggested: {REGIONS[suggested]})' if v=='Auto' else REGIONS[v],key='oih_region_'+str(location_key))
 region_code=suggested if region=='Auto' else region
 st.sidebar.caption('Automatic region is approximate; select another package near watershed boundaries.')
 if st.session_state.get('oih_region_code')!=region_code:
  st.session_state.oih_region_code=region_code
  st.session_state.hybrid_loaded=False
  st.session_state.screened_owit={i:r for i,r in st.session_state.screened_owit.items() if r.get('source')=='OWIT'}
  st.session_state.errors={}
 run_all=st.sidebar.button('Identify and Screen Tributaries',type='primary',use_container_width=True)
 if run_all:
  run_started=time.monotonic()
  live_status('Retrieving Ontario watercourses')
  draw_map(lake)
 if run_all and st.session_state.candidates is None:
  try:
   from network import shoreline_candidates
   start=time.perf_counter()
   with st.spinner('Retrieving Ontario watercourses'):
    ohn=query(26,(w-.03,s-.03,e+.03,n+.03),_progress=lambda done,total: live_status("Downloading OHN watercourses",done,total)).to_crs(crs)
   st.session_state.timings['OHN retrieval']=time.perf_counter()-start
   start=time.perf_counter()
   live_status('Identifying OHN shoreline tributaries')
   def shoreline_progress(done,total,found):
    live_status('Identifying OHN shoreline tributaries',done,total)
   rows=shoreline_candidates(ohn,lp.loc[idx].geometry,progress=shoreline_progress)
   st.session_state.candidates=rows
   st.session_state.screened_owit={};st.session_state.errors={};st.session_state.basins={};st.session_state.snaps={}
   st.session_state.timings['Shoreline connections']=time.perf_counter()-start
  except Exception as exc: st.error(f'Candidate retrieval failed: {exc}')
 rows=st.session_state.candidates
 if rows is None:
  progress_slot.empty();draw_map(lake);st.stop()
 points=list(gpd.GeoSeries([r['pour'] for r in rows],crs=crs).to_crs(4326))
 shores=list(gpd.GeoSeries([r['shore'] for r in rows],crs=crs).to_crs(4326))
 lines=dict(enumerate(gpd.GeoSeries([r['line'] for r in rows],crs=crs).to_crs(4326),1))
 cache=st.session_state.screened_owit
 errors=st.session_state.errors
 if run_all and not st.session_state.hybrid_loaded:
  try:
   from oih import LiveOIH
   from pathlib import Path
   start=time.perf_counter()
   live_status('Loading OIH rasters')
   from oih_download import get_rasters
   engine=LiveOIH(get_rasters(region_url(region_code),lambda activity,done,total,detail: live_status(f"{activity} ({region_code})",done,total,detail)))
   try:
    for i,row in enumerate(rows,1):
     live_status('Live OIH upstream tracing',i-1,len(rows),f'Processing WS-{i}')
     if i in cache: continue
     try:
      value=engine.estimate(row,crs,lp.loc[idx].geometry)
      cache[i]=dict(id=i,source='OIH',oih_region=region_code,area_km2=value,flagged=False,review='Experimental raster snap; verify with OWIT')
     except ValueError: pass
   finally: engine.close()
   st.session_state.hybrid_loaded=True
   st.session_state.timings['OIH tracing']=time.perf_counter()-start
  except Exception as exc: st.warning(f'OIH unavailable; using OWIT fallback: {exc}')
 # Verify near-threshold estimates, including on threshold changes when screening is requested.
 pending=[i for i in lines if i not in cache or (cache[i].get('source')=='OIH' and threshold>0 and .75*threshold<=cache[i]['area_km2']<=1.25*threshold)]
 
 if run_all and pending:
  from owit import delineate, metadata
  try:
   from owit import cached_delineate
  except ImportError:
   cached_delineate = delineate
   st.warning("Older OWIT adapter loaded; disk caching disabled. Replace owit.py and reboot the app to restore caching.")
  # Metadata is loaded by the adapter on demand.
  batch=pending
  # Render the lake and candidate points before blocking on remote jobs.
  preview_estimates={i:r['area_km2'] for i,r in cache.items()}
  preview_ids=[i for i,r in cache.items() if r['area_km2']>=threshold and not r['flagged']]
  draw_map(lake,preview_ids,lines,points,shores,preview_estimates,map_suffix="_preview",unresolved=set(batch),records=cache)
  verified=set(lines)-set(batch)
  active=[]
  def update_progress(processed):
   live_status('OWIT verification',len(verified),len(rows),f'{len(batch)-processed} attempts remaining · {len(errors)} failed · Active batch: '+', '.join(f'WS-{i}' for i in active))
  update_progress(0)
  def work(i):
   start=time.perf_counter()
   try: return i,cached_delineate(points[i-1],f'WS-{i}'),None,time.perf_counter()-start
   except Exception as exc: return i,None,str(exc),time.perf_counter()-start
  processed=0
  workers=st.session_state.get('owit_workers',4)
  j=0
  with ThreadPoolExecutor(max_workers=4) as pool:
   while j<len(batch):
    active=batch[j:j+workers]
    futures=[pool.submit(work,i) for i in active]
    update_progress(processed)
    j+=len(futures)
    overloaded=False
    for future in as_completed(futures):
     i,result,err,elapsed=future.result()
     if err and any(code in err for code in ('429','503','502','504')): overloaded=True
     try:
      if err: raise RuntimeError(err)
      g,snap=result
      snap_m=gpd.GeoSeries([snap],crs=4326).to_crs(crs).iloc[0]
      shift=snap_m.distance(rows[i-1]['pour']); overlap=area(g.intersection(lake)); a=area(g)
      flags=[]
      if overlap>0.05: flags.append('Lake overlap / possible outflow')
      if shift>60: flags.append('Snap displacement >60 m')
      if snap_m.distance(rows[i-1]['line'])>30: flags.append('Snap >30 m from OHN reach')
      cache[i]=dict(id=i,source="OWIT",area_km2=a,lake_overlap_km2=overlap,snap_distance_m=shift,review='; '.join(flags) or 'Direction unverified',flagged=bool(flags),geometry=mapping(g),snap=(snap.x,snap.y))
     except Exception as exc:
      errors[i]=str(exc)
     finally: st.session_state.timings[f'OWIT WS-{i}']=elapsed
     if i in cache and not err and cache[i].get('source')=='OWIT': errors.pop(i,None)
     if i in cache and cache[i].get("source")=="OWIT" and i not in errors: verified.add(i)
     if i in active: active.remove(i)
     processed+=1
     update_progress(processed)
    if overloaded:
     st.session_state.timings['OWIT overload']='Remaining candidates unverified'
     st.session_state['owit_workers']=2
     break
  st.session_state.timings['OWIT concurrency']=workers
 def unresolved_ids():
  return {i for i in lines if i not in cache or i in errors or cache[i].get('flagged') or (cache[i].get('source')=='OIH' and threshold>0 and .75*threshold<=cache[i]['area_km2']<=1.25*threshold)}
 unresolved=unresolved_ids()
 if run_all:
  progress_slot.success('Screening finished — Results available.')
 estimates={i:r['area_km2'] for i,r in cache.items()}
 ids=sorted(i for i,r in cache.items() if r['area_km2']>=threshold and i not in unresolved)
 st.sidebar.markdown('**03 · Display watersheds**')
 chosen=st.sidebar.multiselect('Select screened watersheds',ids,format_func=lambda i:f'WS-{i}',key='v5choose_'+str(hash((key,tuple(ids)))))
 def display_watershed(i):
  global run_started
  run_started=time.monotonic()
  try:
   if 'geometry' not in cache.get(i,{}):
    from owit import cached_delineate
    live_status(f"Delineating WS-{i}",0,3,"Stage 1 of 3 — requesting OWIT boundary (stage progress, not OWIT progress)")
    g,snap=cached_delineate(points[i-1],f'WS-{i}')
    live_status(f"Delineating WS-{i}",1,3,"Stage 2 of 3 — checking geometry")
    snap_m=gpd.GeoSeries([snap],crs=4326).to_crs(crs).iloc[0]
    shift=snap_m.distance(rows[i-1]['pour']); overlap=area(g.intersection(lake)); actual=area(g)
    flags=[]
    if overlap>0.05: flags.append('Lake overlap / possible outflow')
    if shift>60: flags.append('Snap displacement >60 m')
    if snap_m.distance(rows[i-1]['line'])>30: flags.append('Snap >30 m from OHN reach')
    record=cache.setdefault(i,dict(id=i))
    if record.get('source')=='OIH': record['oih_area_km2']=record['area_km2']
    record.update(source='OWIT',area_km2=actual,lake_overlap_km2=overlap,snap_distance_m=shift,review='; '.join(flags) or 'Direction unverified',flagged=bool(flags),geometry=mapping(g),snap=(snap.x,snap.y))
   live_status(f'Delineating WS-{i}',2,3,'Stage 3 of 3 — preparing map boundary')
   errors.pop(i,None)
   st.session_state.basins[i]=(cache[i]['geometry'],'OWIT');st.session_state.snaps[i]=cache[i]['snap']
   if cache[i]['flagged']: st.session_state['popup_notice']=f'WS-{i}: delineated boundary requires review — {cache[i]["review"]}'
   progress_slot.success(f'WS-{i} — 100% complete')
  except Exception as exc:
   progress_slot.empty()
   st.session_state['popup_notice']=f'WS-{i}: delineation failed — {exc}'
 if st.sidebar.button('Display selected watersheds',disabled=not chosen,type='primary',use_container_width=True):
  for i in chosen: display_watershed(i)
  estimates={i:r['area_km2'] for i,r in cache.items()}
  unresolved=unresolved_ids()
  ids=sorted(i for i,r in cache.items() if r['area_km2']>=threshold and i not in unresolved)
 if st.session_state.get('map_completion'): progress_slot.success(st.session_state.pop('map_completion'))
 if st.session_state.get('popup_notice'): st.warning(st.session_state.pop('popup_notice'))
 completed=sorted(st.session_state.basins)
 if completed:
  remove_id=st.sidebar.selectbox('Remove watershed',completed,index=None,format_func=lambda i:f'WS-{i}')
  if st.sidebar.button('Remove watershed',disabled=remove_id is None):
   st.session_state.basins.pop(remove_id,None);st.session_state.snaps.pop(remove_id,None);st.rerun()
 def public(r): return {k:v for k,v in r.items() if k not in ('geometry','snap')}
 selected=[public(cache[i]) for i in sorted(st.session_state.basins) if i in cache]
 with st.expander('Tributary results and downloads'):
  c1,c2,c3=st.columns(3);c1.metric('Lake area',f'{lp.loc[idx].geometry.area/1e6:,.2f} km²');c2.metric('Screened candidates above threshold',len(ids));c3.metric('Minimum drainage area',f'{threshold:g} km²')
  inventory=[dict(**public(cache[i]),latitude=shores[i-1].y,longitude=shores[i-1].x) for i in ids]
  table_key='tributary_selection_'+hashlib.sha256(repr((key,tuple(ids))).encode()).hexdigest()
  event=st.dataframe(pd.DataFrame(inventory),hide_index=True,key=table_key,on_select='rerun',selection_mode='single-row')
  positions=event.selection.rows
  focus_id=ids[positions[0]] if positions and 0<=positions[0]<len(ids) else None
  st.download_button('Download candidate outlets CSV',pd.DataFrame(inventory).to_csv(index=False),'candidate_outlets.csv')
  for label,geoms,filename in [('Outlet points',dict(enumerate(shores,1)),'candidate_outlets.geojson'),('Streamlines',lines,'streamlines.geojson')]:
   st.download_button('Download '+label+' GeoJSON',json.dumps(dict(type='FeatureCollection',features=[dict(type='Feature',geometry=mapping(geoms[i]),properties=public(cache[i])) for i in ids])),filename)
 event=draw_map(lake,ids,lines,points,shores,estimates,selected=selected,focus_id=focus_id,map_suffix=f'_focus_{focus_id}',unresolved=unresolved,records=cache,actions=True,lake_name=lake_label(idx).rsplit(" — ",1)[0])
 if isinstance(event,dict) and event.get('wb_nonce') and event['wb_nonce']!=st.session_state.get('popup_nonce'):
  st.session_state.popup_nonce=event['wb_nonce']
  i=event.get('wb_id'); action=event.get('wb_action')
  if type(i) is int and i in lines and action in ('hide','delineate'):
   st.session_state.popup_map_view=event.get('wb_view')
   st.session_state.popup_focus=i
   if action=='hide':
    st.session_state.basins.pop(i,None);st.session_state.snaps.pop(i,None)
    st.session_state['map_completion']=f'WS-{i} hidden'
   else:
    display_watershed(i)
    if i in st.session_state.basins: st.session_state['map_completion']=f'WS-{i} — 100% complete'
   st.rerun()
 with st.expander('Watershed results and downloads'):
  st.metric('Displayed watersheds',len(selected));st.dataframe(pd.DataFrame(selected))
  if selected:
   st.download_button('Export watersheds CSV',pd.DataFrame(selected).to_csv(index=False),'watersheds.csv')
   st.download_button('Export watershed polygons GeoJSON',json.dumps(dict(type='FeatureCollection',features=[dict(type='Feature',geometry=cache[r['id']]['geometry'],properties=r) for r in selected])),'watersheds.geojson')
 with st.expander('Technical notes and limitations'):
  st.write('Experimental Ontario-only screening. OHN candidates are filtered by original line orientation, assuming downstream digitization. Direction remains subject to review. OIH provides experimental upstream cell counts at nearby stream cells. Unmatched, ambiguous and near-threshold estimates are checked with OWIT. The 25% buffer and geometric tolerances are experimental; false exclusions remain possible. Review all candidates below. Review snapping, lake overlap, nested basins and missed connections. No total area is reported.')
  st.caption('Successful OWIT results are cached on the server for 30 days; cloud restarts may erase the cache. Screening pauses on server overload and resumes with two workers.')
  st.caption('Provisional review thresholds: 60 m snap displacement, 30 m distance from OHN reach, 0.05 km² lake overlap. Flagged candidates excluded from qualifying results; review below.')
  st.dataframe(pd.DataFrame([public(r) for r in cache.values()]),hide_index=True)
  st.write(f"Unverified tributaries: {len(unresolved)}")
  if unresolved: st.write(sorted(unresolved))
  if errors: st.write(errors)
  with st.expander('Performance diagnostics'): st.write(st.session_state.timings)
except Exception as e: st.error(f'WaterBench processing issue: {e}')
