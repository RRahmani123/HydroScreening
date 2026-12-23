# HydroScreen V4.2

Ontario lake tributary screening and watershed delineation, with two Streamlit tabs and selectable basemaps including Canada Toporama.

## Run locally
Use Python 3.12, create a virtual environment, then run:

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Deploy on Streamlit Community Cloud
Create a GitHub repository, upload the contents of this directory (app.py at repository root), then visit https://share.streamlit.io/ and create an app using the repository, main branch and app.py entry point. Select Python 3.12 if available. Configure access appropriately before sharing.

## Limitations
The first run downloads regional HydroRIVERS data; cloud disk, memory and network limits may prevent completion. Local cached data may be lost on restart. External geocoding, Ontario hydrography, map tile and delineation services must be reachable. Do not submit confidential project locations without organizational approval. Review data and service licensing before distribution. Screening areas are estimates; validate outlet direction, snapping and delineated areas independently before engineering use. Live deployment has not been tested.

## V4.3 screening changes
OHN layer 26 supplies detailed watercourses. HydroRIVERS supplies area estimates. Spatial matching uses a provisional 500 m maximum separation and rejects competing mouths within 100 m of the best match score. These are heuristic tolerances, not validated hydrological criteria. Unmatched reference reaches are excluded and can be viewed in a separate map layer. OHN direction and network topology are not independently verified; valid tributaries may be missed. Live Red Lake and Dean Creek testing is required. The delineation API remains unchanged.

## V4.4 experimental OIH pilot
Download the regional Enhanced Flow Direction data from https://data.ontario.ca/en/dataset/ontario-integrated-hydrology-data . Export the original ESRI D8 raster to a projected metre-based GeoTIFF in GIS, without interpolation or changing grid alignment. Prepare a subset covering the entire upstream drainage area (not just the lake), at most 20 million cells. Save as data/oih/efdir.tif or specify a server-local path. On Streamlit Cloud the raster must be provisioned on the server; a path on your Mac is not accessible there. Run locally for initial testing. No automatic OIH download is implemented. Screening remains OHN/HydroRIVERS. OIH delineation checks land-side snapping and downstream lake connectivity and rejects edge-truncated catchments; it does not establish correct tributary assignment independently. Global remains selectable. No live OIH validation performed.

## V4.5 OWIT pilot
Default delineation engine is Ontario OWIT online. No local raster needed for this engine. Use Test OWIT connection, then select one tributary and delineate. The adapter discovers execution type and input schema, supports execute and submitJob, and retains TLS verification. Live cloud execution has not been verified. Local OIH and Global remain selectable. Screening still uses OHN/HydroRIVERS. Review returned geometry, snapped points and lake overlap. Upload all package files at repository root, including network.py and owit.py.
