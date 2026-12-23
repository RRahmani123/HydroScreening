import streamlit as st
st.set_page_config(page_title='HydroScreen V4.5',layout='wide')
import streamlit as st, requests, geopandas as gpd, pandas as pd, folium
from shapely.geometry import Point, mapping, shape
from screening import outlets, basin, area, exterior_reaches, qualifying_ids
import json, time
from streamlit_folium import st_folium
URL='https://ws.lioservices.lrc.gov.on.ca/arcgis2/rest/services/LIO_OPEN_DATA/LIO_Open01/MapServer'
@st.cache_data(ttl=3600)
def get(url,params):
 r=requests.get(url,params=params,timeout=90,headers={"User-Agent":"HydroScreenLocal/3.0"});r.raise_for_status();j=r.json()
 if 'error' in j: raise RuntimeError(str(j['error']))
 return j
@st.cache_data(ttl=3600)
def query(i,bounds):
 import json
 w,s,e,n=bounds
 p={'f':'geojson','where':'1=1','geometry':json.dumps({'xmin':w,'ymin':s,'xmax':e,'ymax':n,'spatialReference':{'wkid':4326}}),'geometryType':'esriGeometryEnvelope','inSR':4326,'outSR':4326,'outFields':'*','returnGeometry':'true','spatialRel':'esriSpatialRelIntersects'}
 ids=get(f'{URL}/{i}/query',{**p,'f':'json','returnIdsOnly':'true'}).get('objectIds') or []
 if len(ids)>20000: raise RuntimeError('Too many features; select a smaller lake.')
 features=[]
 for k in range(0,len(ids),200):
  j=get(f'{URL}/{i}/query',{'f':'geojson','objectIds':','.join(map(str,ids[k:k+200])),'outFields':'*','outSR':4326,'returnGeometry':'true'})
  if j.get('properties',{}).get('exceededTransferLimit'): raise RuntimeError('Incomplete service response')
  features.extend(j['features'])
 return gpd.GeoDataFrame.from_features(features,crs=4326) if features else gpd.GeoDataFrame(geometry=[],crs=4326)
st.title('HydroScreen V4.5 — Ontario edition')
st.caption('Automatic watershed screening and delineation')
basemap=st.selectbox('Basemap',['Canada Toporama','Street map','Satellite','OpenTopoMap','Esri Topographic'])
def make_map():
 m=folium.Map(location=[lat,lon],tiles=None,control_scale=True)
 folium.TileLayer('OpenStreetMap',name='Street map',show=basemap=='Street map').add_to(m)
 folium.TileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',attr='Esri World Imagery',name='Satellite',show=basemap=='Satellite').add_to(m)
 folium.raster_layers.WmsTileLayer(url='https://maps.geogratis.gc.ca/wms/toporama_en',layers='WMS-Toporama',name='Canada Toporama',fmt='image/png',transparent=False,version='1.1.1',attr='Natural Resources Canada — Open Government Licence',overlay=False,show=basemap=='Canada Toporama').add_to(m)
 folium.TileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',attr='© OpenStreetMap contributors, SRTM | OpenTopoMap (CC-BY-SA)',name='OpenTopoMap',max_native_zoom=17,show=basemap=='OpenTopoMap').add_to(m)
 folium.TileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',attr='Esri and contributors',name='Esri Topographic',show=basemap=='Esri Topographic').add_to(m)
 return m
name=st.text_input('Lake name','Red Lake, Ontario, Canada')
mode=st.radio('Locate lake',['Name','Coordinates'])
if mode=='Name':
 if st.button('Find lake'):
  try: st.session_state.ohn_hits=get('https://nominatim.openstreetmap.org/search',{'q':name,'format':'jsonv2','limit':8})
  except Exception as e: st.error(str(e))
 hits=st.session_state.get('ohn_hits',[])
 if not hits: st.stop()
 h=st.selectbox('Location',hits,format_func=lambda h:h['display_name']);lat,lon=float(h['lat']),float(h['lon'])
else:
 lat=st.number_input('Latitude',value=48.1,format='%.6f');lon=st.number_input('Longitude',value=-79.7,format='%.6f')

try:
 lakes=query(25,(lon-.05,lat-.05,lon+.05,lat+.05))
 if lakes.empty: st.warning('No OHN waterbody found. Try Global mode.');st.stop()
 crs=lakes.estimate_utm_crs();p=gpd.GeoSeries([Point(lon,lat)],crs=4326).to_crs(crs).iloc[0];lp=lakes.to_crs(crs);order=lp.distance(p).sort_values().head(15).index
 idx=st.selectbox('Confirm lake polygon',list(order),format_func=lambda i:f'Polygon {i} | {lp.loc[i].geometry.area/1e6:.2f} km²');lake=lakes.loc[idx].geometry
 w,s,e,n=lake.bounds
 if st.button("Identify tributaries and outlets"):
  st.session_state.screen_lake=lake.wkb_hex
 if st.session_state.get("screen_lake")!=lake.wkb_hex:
  st.info("Confirm the lake and identify tributaries to begin screening.");st.stop()
 threshold=st.number_input("Minimum upstream drainage area (km²)",min_value=0.,value=20.,step=1.,format="%.2f",key="ohn_area_threshold")
 st.subheader("Tributary and watershed analysis")
 from network import river_dataset, nearby_rivers, match_ohn
 with st.spinner('Loading HydroRIVERS network (first use downloads regional data)'):
  candidates=nearby_rivers(river_dataset(),(w-.03,s-.03,e+.03,n+.03)).to_crs(crs)
 poly=lp.loc[idx].geometry
 ohn=query(26,(w-.03,s-.03,e+.03,n+.03)).to_crs(crs)
 if ohn.empty: st.warning("No OHN watercourses returned; screening stopped rather than using unverified reference lines.");st.stop()
 screened,unmatched=match_ohn(ohn,candidates,poly)
 st.caption(f"{len(unmatched)} unmatched HydroRIVERS inlet candidates excluded. Matching is preliminary; verify direction and connectivity.")
 pts=[(r['shore'],r['pour']) for r in screened]
 estimates={i:r['area'] for i,r in enumerate(screened,1)}
 reaches={i:r['reach'] for i,r in enumerate(screened,1)}
 lines={i:gpd.GeoSeries([r['line']],crs=crs).to_crs(4326).iloc[0] for i,r in enumerate(screened,1)}
 st.caption('OHN watercourses define displayed geometry and inlet locations. HydroRIVERS supplies estimated upstream area via conservative spatial matching; OHN flow direction is not independently verified.')
 key=(lake.wkb_hex,tuple((q.wkb_hex,reaches[i]) for i,(_,q) in enumerate(pts,1)))
 if st.session_state.get('basin_key')!=key:
  st.session_state.basin_key=key;st.session_state.basins={};st.session_state.errors={};st.session_state.snaps={}
 points=[gpd.GeoSeries([q],crs=crs).to_crs(4326).iloc[0] for _,q in pts]
 ids=[i for i in estimates if estimates[i]>=threshold]
 st.write(f'{len(ids)} qualifying outlets of {len(points)} network candidates.')
 screening_tab, delineation_tab=st.tabs(['Tributary screening','Watershed delineation'])
 chosen=st.session_state.get('choose_'+str(hash((key,threshold))),ids)
 with screening_tab:
  with st.expander('Candidate outlet inventory and map', expanded=True):
   inventory=[]; outlet_features=[]
   preview=make_map();preview.fit_bounds([[s,w],[n,e]])
   folium.GeoJson(mapping(lake),name='Lake',style_function=lambda f:{'color':'#3183bd','fillColor':'#91c8e7','fillOpacity':.65}).add_to(preview)
   streams=folium.FeatureGroup(name='Qualifying tributaries').add_to(preview)
   inlets=folium.FeatureGroup(name='Lake inlet points').add_to(preview)
   labels=folium.FeatureGroup(name='Area labels').add_to(preview)
   for i in ids:
    q=points[i-1]
    folium.GeoJson(mapping(lines[i]),style_function=lambda f:{'color':'#16803c','weight':3}).add_to(streams)
    shore=gpd.GeoSeries([pts[i-1][0]],crs=crs).to_crs(4326).iloc[0]
    status='Delineated' if i in st.session_state.basins else 'Failed' if i in st.session_state.errors else 'Pending'
    row=dict(outlet_id=f'WS-{i}',estimated_area_km2=estimates[i],hydrorivers_id=reaches[i],match_distance_m=screened[i-1]['match_distance_m'],latitude=shore.y,longitude=shore.x,pour_latitude=q.y,pour_longitude=q.x,offset_m=pts[i-1][0].distance(pts[i-1][1]),status=status,selected=i in chosen,crs='EPSG:4326')
    inventory.append(row);outlet_features.append(dict(type='Feature',geometry=mapping(shore),properties=row))
    folium.CircleMarker([shore.y,shore.x],radius=5,color='orange' if i in chosen else 'gray',tooltip=f'WS-{i}: {estimates[i]:.2f} km²').add_to(inlets)
    folium.Marker([shore.y,shore.x],icon=folium.DivIcon(html=f'<div style="white-space:nowrap;font-size:11px;color:#713f12">WS-{i}: {estimates[i]:.1f} km²</div>')).add_to(labels)
   if ids:
    from shapely.ops import unary_union
    x1,y1,x2,y2=unary_union([lake]+[lines[i] for i in ids]).bounds
    preview.fit_bounds([[y1,x1],[y2,x2]])
   st.caption('Only qualifying network outlets are shown. Coordinates are WGS84; drainage areas are reach-scale estimates.')
   if inventory:
    st.dataframe(pd.DataFrame(inventory),hide_index=True)
    st.download_button('Download candidate outlets CSV',pd.DataFrame(inventory).to_csv(index=False),'candidate_outlets.csv',mime='text/csv')
    st.download_button('Download candidate outlets GeoJSON',json.dumps(dict(type='FeatureCollection',features=outlet_features)),'candidate_outlets.geojson',mime='application/geo+json')
   st.download_button("Download qualifying streamlines GeoJSON",json.dumps(dict(type="FeatureCollection",features=[dict(type="Feature",geometry=mapping(lines[i]),properties=dict(id=i,estimated_area_km2=estimates[i])) for i in ids])),"streamlines.geojson")
   ref_layer=folium.FeatureGroup(name='HydroRIVERS reference',show=False).add_to(preview)
   rejected=folium.FeatureGroup(name='Unmatched reference reaches',show=False).add_to(preview)
   for i in ids:
    g=gpd.GeoSeries([screened[i-1]['reference']],crs=crs).to_crs(4326).iloc[0]
    folium.GeoJson(mapping(g),style_function=lambda f:{'color':'purple','dashArray':'6 4'}).add_to(ref_layer)
   for r in unmatched:
    g=gpd.GeoSeries([r['line']],crs=crs).to_crs(4326).iloc[0]
    folium.GeoJson(mapping(g),style_function=lambda f:{'color':'red','dashArray':'5 4'}).add_to(rejected)
   folium.LayerControl().add_to(preview)
   st_folium(preview,height=750,use_container_width=True,returned_objects=[],key='outlet_preview_'+str(hash((key,threshold,basemap,tuple(chosen)))))
 with delineation_tab:
  chosen=st.multiselect('Select tributaries to delineate',ids,default=ids,key='choose_'+str(hash((key,threshold))))
  st.subheader('3. Watershed delineation')
  engine=st.radio('Delineation engine',['OWIT (Ontario online service)','Ontario Integrated Hydrology (local GeoTIFF)','Global Watersheds'])
  raster_path=st.text_input('OIH Enhanced Flow Direction GeoTIFF path',value='data/oih/efdir.tif') if engine.startswith('Ontario') else ''
  tolerance=st.number_input('OIH snapping tolerance (m)',min_value=30,max_value=300,value=90) if engine.startswith('Ontario') else 90
  if engine.startswith('OWIT'):
   if st.button('Test OWIT connection'):
    try:
     from owit import metadata
     info=metadata();st.success('OWIT metadata accessible: '+str(info.get('executionType')))
    except Exception as ex: st.error(str(ex))
  st.caption('OWIT is experimental and needs no local raster. OIH pilot requires a regional ESRI D8 GeoTIFF on the server. Screening still uses OHN and HydroRIVERS. Global is an explicit alternative.')
  from pathlib import Path
  raster_stamp=Path(raster_path).stat().st_mtime_ns if raster_path and Path(raster_path).is_file() else None
  engine_key=(engine,raster_path,raster_stamp,tolerance)
  if st.session_state.get('engine_key')!=engine_key:
   st.session_state.engine_key=engine_key;st.session_state.basins={};st.session_state.errors={};st.session_state.snaps={}
  if raster_path and raster_stamp is None: st.warning('OIH raster not found on server. See README for preparation; or choose Global Watersheds.')
  if st.button('Delineate selected candidates',disabled=not chosen or (bool(raster_path) and raster_stamp is None)):
   bar=st.progress(0.,text="Starting delineation")
   for k,i in enumerate(chosen):
    if i not in st.session_state.basins:
     q=points[i-1]
     try:
      if engine.startswith('OWIT'):
       from owit import delineate
       g,snap=delineate(q,f'WS-{i}');st.session_state.snaps[i]=(snap.x,snap.y)
      elif engine.startswith('Ontario'):
       from oih import delineate
       g,snap=delineate(raster_path,q,lake,lines[i],tolerance);st.session_state.snaps[i]=(snap.x,snap.y)
      else:
       payload=get('https://mghydro.com/app/watershed_api',{'lat':q.y,'lng':q.x,'precision':'high'});g=basin(payload)
      st.session_state.basins[i]=(mapping(g),engine);st.session_state.errors.pop(i,None)
     except Exception as ex:
      st.session_state.errors[i]=str(ex)
      if '429' in str(ex): st.warning('Rate limited; stopped batch. Try later.');break
     if engine=='Global Watersheds': time.sleep(5)
    bar.progress((k+1)/len(chosen),text=f"Processed {k+1} of {len(chosen)} outlets")
   st.rerun()
  st.subheader('4. Watershed results')
  records=[]
  for i,(geom,source) in st.session_state.basins.items():
   if i not in ids: continue
   g=shape(geom);a=area(g);overlap=area(g.intersection(lake));q=Point(*st.session_state.snaps[i]) if i in st.session_state.snaps else points[i-1]
   records.append(dict(id=i,estimated_area_km2=estimates[i],area_km2=a,lake_overlap_km2=overlap,source=source,latitude=q.y,longitude=q.x,review='; '.join(([ 'Possible outflow or lake overlap'] if overlap>0.05 else [])+(['Final area below screening threshold'] if a<threshold else [])+['Direction and snap unverified'])))
  eligible=[r['id'] for r in records] # threshold applied to network estimates before delineation
  st.caption(f'Area threshold: ≥ {threshold:g} km² | Final area below screening threshold: {sum(r["area_km2"]<threshold for r in records)} | Delineated: {len(records)}')
  if not records:
   for i,err in st.session_state.errors.items():
    if i in ids: st.warning(f'WS-{i}: {err}')
   st.info('Watershed boundaries will appear here after successful delineation.')
  st.caption('All successfully delineated, pre-screened basins are displayed by default. Lake overlap and final areas below the screening threshold require review; exclude manually if needed.')
  exclusion_key='excluded_'+lake.wkb_hex[:32]+str(hash(key))
  previous=st.session_state.get(exclusion_key,[])
  st.session_state[exclusion_key]=[i for i in previous if i in eligible]
  excluded=st.multiselect('Manually exclude qualifying watersheds',eligible,key=exclusion_key)
  selected=[r for r in records if r['id'] in eligible and r['id'] not in excluded]
  st.metric('Qualifying candidate watersheds',len(selected));st.caption(f'{len(records)} of {len(points)} candidates delineated. No total area reported because polygons may overlap.')
  for i,err in st.session_state.errors.items():
   if i in ids: st.warning(f'Candidate {i}: {err}')
  if selected: st.dataframe(pd.DataFrame(selected))
  elif records: st.info("No watersheds meet the current selection criteria.")
  features=[{'type':'Feature','geometry':st.session_state.basins[r['id']][0],'properties':r} for r in selected]
  if selected:
   st.download_button('Export selected watersheds CSV',pd.DataFrame(selected).to_csv(index=False),'watersheds.csv')
   st.download_button('Export selected watershed polygons GeoJSON',json.dumps({'type':'FeatureCollection','features':features}),'watersheds.geojson')
  st.warning('Preliminary only: shoreline candidates may include outflows, duplicates or missed tributaries. OWIT and OIH are experimental; Global uses global terrain. Check snapped outlets, lake overlap and nested basins before engineering use.')
  m=make_map();m.fit_bounds([[s,w],[n,e]]);folium.GeoJson(mapping(lake),name='Lake',style_function=lambda f:{'color':'#3183bd','fillColor':'#91c8e7','fillOpacity':.65}).add_to(m)
  streams=folium.FeatureGroup(name='Tributaries').add_to(m)
  inlets=folium.FeatureGroup(name='Pour points').add_to(m)
  polygons=folium.FeatureGroup(name='Watershed boundaries').add_to(m)
  labels=folium.FeatureGroup(name='Area labels').add_to(m)
  for r in selected:
   i=r['id']; q=Point(*st.session_state.snaps[i]) if i in st.session_state.snaps else points[i-1]; local=pts[i-1][1]
   folium.GeoJson(mapping(lines[i]),style_function=lambda f:{'color':'#16803c','weight':3}).add_to(streams)
   folium.CircleMarker([q.y,q.x],radius=4,color='green',tooltip=f"WS-{i}: {r['area_km2']:.2f} km²").add_to(inlets)
   geom=st.session_state.basins[i][0]
   folium.GeoJson(geom,tooltip=f"WS-{i}: {r['area_km2']:.2f} km²",style_function=lambda f:{'color':'green','fillOpacity':.18}).add_to(polygons)
   label=shape(geom).representative_point()
   folium.Marker([label.y,label.x],icon=folium.DivIcon(html=f'<div style="white-space:nowrap;font-size:12px;font-weight:bold;color:#14532d">WS-{i}: {r["area_km2"]:.2f} km²</div>')).add_to(labels)
  if selected:
   from shapely.ops import unary_union
   x1,y1,x2,y2=unary_union([lake]+[shape(st.session_state.basins[r['id']][0]) for r in selected]).bounds
   m.fit_bounds([[y1,x1],[y2,x2]])
  folium.LayerControl().add_to(m)
  st_folium(m,height=800,use_container_width=True,returned_objects=[],key='filtered_watersheds_'+str(hash((key,threshold,basemap,tuple(r['id'] for r in selected)))))

except Exception as e: st.error(f'HydroScreen processing issue: {e}');st.info('Check the network connection and source data, then retry.')
