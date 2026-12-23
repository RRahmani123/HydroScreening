HydroScreen V4.2 — local two-tab Streamlit prototype (Ontario)
Extract, open Terminal in this folder, then:
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
Windows: activate with .venv\Scripts\activate instead.
Find lake, confirm OHN polygon, identify tributaries, change threshold, review inlet map and downloads, then select outlets in delineation tab. First use downloads regional HydroRIVERS. Internet required. Streamlines are HydroRIVERS, not detailed OHN watercourses. Screening assumes downstream-oriented reach geometry; shoreline mismatches and endpoint crossings can miss tributaries. Inlet markers are shoreline intersections; API uses offset pour points. Review results independently. Syntax checked only; live services and browser not tested.

V4.2: adds Canada Toporama WMS (default), OpenTopoMap and Esri Topographic; separate overlay controls. External map services require internet. Live rendering not tested.
