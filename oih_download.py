"""Temporary regional OIH package retrieval. NW URL supplied by user."""
import tempfile, time, zipfile, shutil, threading
from pathlib import Path
import requests

NW_URL='https://ws.gisetl.lrc.gov.on.ca/fmedatadownload/Packages/OIH-Data-Package-NW.zip'
FILES=('EnhancedFlowDirection.tif','StreamGrid.tif')
_ROOT=Path(tempfile.mkdtemp(prefix='waterbench-oih-'))
_LOCK=threading.Lock()

def get_rasters(url=NW_URL, progress=lambda *args: None):
    import hashlib
    folder=_ROOT/hashlib.sha256(url.encode()).hexdigest()[:16]
    with _LOCK:
        if all((folder/n).is_file() for n in FILES):
            progress('Using temporarily cached OIH rasters',None,None,'')
            return folder
        folder.mkdir(exist_ok=True)
        archive=folder/'package.zip'
        try:
            progress('Connecting to Ontario OIH download',None,None,'')
            with requests.get(url,stream=True,timeout=(20,90)) as response:
                response.raise_for_status()
                total=int(response.headers.get('Content-Length') or 0) if not response.headers.get('Content-Encoding') else 0
                done=0; last=0
                with archive.open('wb') as out:
                    for chunk in response.iter_content(1024*1024):
                        if not chunk: continue
                        done+=len(chunk)
                        if done>4*1024**3: raise ValueError('OIH package exceeds 4 GiB safety limit')
                        out.write(chunk)
                        if time.monotonic()-last>=.5:
                            progress('Downloading OIH package',done if total and done<=total else None,total if total and done<=total else None,f'{done/1e6:,.1f} MB downloaded'+(f' / {total/1e6:,.1f} MB' if total else ''))
                            last=time.monotonic()
            with zipfile.ZipFile(archive) as z:
                for i,name in enumerate(FILES):
                    matches=[m for m in z.infolist() if Path(m.filename).name.lower()==name.lower() and not m.is_dir()]
                    if len(matches)!=1: raise ValueError(f'Expected one {name}, found {len(matches)}')
                    if matches[0].file_size>2*1024**3: raise ValueError('Raster exceeds extraction limit')
                    progress('Extracting OIH rasters',i,len(FILES),name)
                    with z.open(matches[0]) as src,(folder/name).open('wb') as dst: shutil.copyfileobj(src,dst)
            import rasterio
            for name in FILES:
                with rasterio.open(folder/name) as ds:
                    if not ds.crs or ds.count<1: raise ValueError('Invalid raster metadata')
            return folder
        except BaseException:
            for name in FILES: (folder/name).unlink(missing_ok=True)
            raise
        finally: archive.unlink(missing_ok=True)
