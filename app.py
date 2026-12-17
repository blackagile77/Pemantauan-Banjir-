import json
import os
import re
import requests
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import ee
import folium
from folium.plugins import Draw
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from shapely.ops import linemerge
import streamlit as st
from streamlit_autorefresh import st_autorefresh
from streamlit_folium import st_folium

# ==============================================================================
# 1. KONFIGURASI HALAMAN & AUTO-REFRESH (SETIAP 5 MENIT)
# ==============================================================================
st.set_page_config(
    page_title="Sistem Pendukung Keputusan Banjir & Sungai - BWS",
    page_icon="🌊",
    layout="wide"
)

st_autorefresh(interval=5 * 60 * 1000, key="refresh_banjir_kps")

# ==============================================================================
# 2. AUTENTIKASI GOOGLE EARTH ENGINE (STREAMLIT SECRETS / DEFAULT)
# ==============================================================================
@st.cache_resource
def init_gee():
    if "gee_service_account" in st.secrets:
        sa_info = json.loads(st.secrets["gee_service_account"])
        credentials = ee.ServiceAccountCredentials(
            sa_info["client_email"],
            key_data=st.secrets["gee_service_account"]
        )
        ee.Initialize(credentials, project="intense-reactor-292305")
    else:
        ee.Initialize(project="intense-reactor-292305")

try:
    init_gee()
    gee_aktif = True
except Exception as e:
    gee_aktif = False
    st.warning(f"⚠️ Koneksi GEE belum aktif di Streamlit Secrets ({e}). Hanya panel cuaca BMKG yang aktif.")

@st.cache_data(ttl=3600, show_spinner=False)
def get_ee_tile_url(_ee_object, vis_params_json):
    vis_params = json.loads(vis_params_json)
    ee_obj = _ee_object
    if isinstance(ee_obj, ee.FeatureCollection):
        ee_obj = ee_obj.style(**vis_params)
        vis_params = {}
    map_id_dict = ee.Image(ee_obj).getMapId(vis_params)
    return map_id_dict["tile_fetcher"].url_format

def add_ee_layer(folium_map, ee_object, vis_params, name, show=True, opacity=1.0):
    try:
        tile_url = get_ee_tile_url(ee_object, json.dumps(vis_params, sort_keys=True))
        folium.raster_layers.TileLayer(
            tiles=tile_url,
            attr="Google Earth Engine",
            name=name,
            overlay=True,
            control=True,
            show=show,
            opacity=opacity
        ).add_to(folium_map)
    except Exception as err:
        st.caption(f"Info layer '{name}': {err}")

# ==============================================================================
# 3. KONFIGURASI LOKUS, PENYIMPANAN PERMANEN GAMBAR MANUAL & PARSER KOORDINAT
# ==============================================================================
LAT_LOKUS = 0.658942
LON_LOKUS = 123.017057
KODE_DESA_BMKG = "75.01.10.2010"  # Kode resmi BMKG Desa Dumati, Kec. Telaga Biru
LABEL_WILAYAH_TAMPILAN = "Koridor Sungai Desa Dumati – Talumelito, Kec. Telaga Biru"
KECAMATAN_PANTAU = ["Telaga Biru", "Limboto", "Tilango"]
FILE_MANUAL_RIVER = "saved_manual_river.json"

DEFAULT_RIVER_COORDS = [
    [123.0226, 0.6712],
    [123.0218, 0.6695],
    [123.0210, 0.6678],
    [123.0201, 0.6660],
    [123.0193, 0.6642],
    [123.0185, 0.6624],
    [123.0178, 0.6606],
    [123.0171, 0.6589],
    [123.0165, 0.6572],
    [123.0159, 0.6554],
    [123.0155, 0.6536],
    [123.0152, 0.6518],
    [123.0150, 0.6500]
]

def muat_sungai_manual():
    if os.path.exists(FILE_MANUAL_RIVER):
        try:
            with open(FILE_MANUAL_RIVER, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) >= 2:
                    return data
        except Exception:
            pass
    return DEFAULT_RIVER_COORDS

def simpan_sungai_manual(coords):
    try:
        with open(FILE_MANUAL_RIVER, "w", encoding="utf-8") as f:
            json.dump(coords, f)
    except Exception:
        pass

def parse_teks_koordinat(teks):
    teks_bersih = teks.strip()
    if not teks_bersih:
        return None
    # Coba parsing langsung sebagai JSON array [[lon, lat], ...]
    try:
        data = json.loads(teks_bersih)
        if isinstance(data, list) and len(data) >= 2:
            coords = []
            for item in data:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    x, y = float(item[0]), float(item[1])
                    # Otomatis tukar jika pengguna menempelkan urutan [lat, lon]
                    if abs(x) <= 90 and abs(y) > 90:
                        coords.append([round(y, 6), round(x, 6)])
                    else:
                        coords.append([round(x, 6), round(y, 6)])
            if len(coords) >= 2:
                return coords
    except Exception:
        pass

    # Fallback: parsing baris per baris (contoh: 123.0226, 0.6712 atau 0.6712, 123.0226)
    coords = []
    for baris in teks_bersih.splitlines():
        angka = re.findall(r"[-+]?\d*\.\d+|[-+]?\d+", baris)
        if len(angka) >= 2:
            x, y = float(angka[0]), float(angka[1])
            if abs(x) <= 90 and abs(y) > 90:
                coords.append([round(y, 6), round(x, 6)])
            else:
                coords.append([round(x, 6), round(y, 6)])
    return coords if len(coords) >= 2 else None

if "manual_river_coords" not in st.session_state:
    st.session_state["manual_river_coords"] = muat_sungai_manual()

if "custom_river_coords" not in st.session_state:
    st.session_state["custom_river_coords"] = st.session_state["manual_river_coords"]

if "draw_version" not in st.session_state:
    st.session_state["draw_version"] = 0

if "sumber_alur_radio" not in st.session_state:
    st.session_state["sumber_alur_radio"] = "Gambar Manual di Peta / Default"

if "force_manual_mode" not in st.session_state:
    st.session_state["force_manual_mode"] = False

if "selected_bldg" not in st.session_state:
    st.session_state["selected_bldg"] = None

def baca_shp_sungai_zip(uploaded_zip):
    with tempfile.TemporaryDirectory() as tmpdir:
        with zipfile.ZipFile(uploaded_zip, "r") as z:
            z.extractall(tmpdir)
        gdf = gpd.read_file(tmpdir)
        if gdf.empty:
            return None
        if gdf.crs is not None and gdf.crs.to_epsg() != 4326:
            gdf = gdf.to_crs(epsg=4326)
        geom_union = gdf.geometry.unary_union
        if geom_union.geom_type == "MultiLineString":
            merged = linemerge(geom_union)
            if merged.geom_type == "LineString":
                geom_union = merged
            else:
                geom_union = max(merged.geoms, key=lambda g: g.length)
        if geom_union.geom_type == "LineString":
            coords = [[round(c[0], 6), round(c[1], 6)] for c in geom_union.coords]
            return coords
    return None

with st.sidebar:
    st.header("⚙️ Parameter Sungai & Kajian")

    if st.session_state.get("force_manual_mode"):
        st.session_state["sumber_alur_radio"] = "Gambar Manual di Peta / Default"
        st.session_state["force_manual_mode"] = False

    sumber_alur = st.radio(
        "Sumber Garis Alur Sungai:",
        ["Otomatis Lembah Alami (MERIT Hydro)", "Gambar Manual di Peta / Default"],
        key="sumber_alur_radio"
    )

    if sumber_alur == "Gambar Manual di Peta / Default":
        st.session_state["custom_river_coords"] = st.session_state["manual_river_coords"]

    with st.expander("✍️ Panel Titik Koordinat Sungai (Copy-Paste)", expanded=False):
        st.caption("Tempel koordinat JSON `[[lon, lat], ...]` atau daftar baris `lon, lat` / `lat, lon` agar garis sungai langsung tergambar:")
        teks_koordinat_input = st.text_area(
            "Koordinat Garis Sungai:",
            value=json.dumps(st.session_state["manual_river_coords"]),
            height=130,
            key=f"input_coords_v{st.session_state['draw_version']}"
        )
        if st.button("🚀 Terapkan Koordinat ke Peta", use_container_width=True):
            parsed_coords = parse_teks_koordinat(teks_koordinat_input)
            if parsed_coords and len(parsed_coords) >= 2:
                st.session_state["manual_river_coords"] = parsed_coords
                st.session_state["custom_river_coords"] = parsed_coords
                st.session_state["force_manual_mode"] = True
                simpan_sungai_manual(parsed_coords)
                st.session_state["selected_bldg"] = None
                st.session_state["draw_version"] += 1
                st.rerun()
            else:
                st.error("Format koordinat tidak valid. Minimal masukkan 2 titik pasangan koordinat.")

    uploaded_shp = st.file_uploader(
        "📂 Unggah SHP Sungai (.zip berisi .shp, .shx, .dbf, .prj):",
        type=["zip"],
        help="Kompres file .shp, .shx, .dbf, dan .prj sungai Anda menjadi satu file .zip lalu unggah di sini."
    )
    if uploaded_shp is not None:
        if st.session_state.get("last_uploaded_shp") != uploaded_shp.name:
            try:
                shp_coords = baca_shp_sungai_zip(uploaded_shp)
                if shp_coords and len(shp_coords) >= 2:
                    st.session_state["manual_river_coords"] = shp_coords
                    st.session_state["custom_river_coords"] = shp_coords
                    st.session_state["last_uploaded_shp"] = uploaded_shp.name
                    st.session_state["force_manual_mode"] = True
                    simpan_sungai_manual(shp_coords)
                    st.session_state["selected_bldg"] = None
                    st.session_state["draw_version"] += 1
                    st.rerun()
                else:
                    st.error("File SHP tidak mengandung geometri garis (LineString) yang valid.")
            except Exception as err:
                st.error(f"Gagal membaca file SHP: {err}")

    if st.button("Reset ke Garis Default"):
        if os.path.exists(FILE_MANUAL_RIVER):
            try:
                os.remove(FILE_MANUAL_RIVER)
            except Exception:
                pass
        st.session_state["manual_river_coords"] = DEFAULT_RIVER_COORDS
        st.session_state["custom_river_coords"] = DEFAULT_RIVER_COORDS
        st.session_state["last_uploaded_shp"] = None
        st.session_state["force_manual_mode"] = True
        st.session_state["selected_bldg"] = None
        st.session_state["draw_version"] += 1
        st.rerun()

    st.divider()
    st.subheader("📐 Dimensi Palung Eksisting")
    b_width = st.number_input("Lebar Dasar Eksisting (m)", min_value=1.0, max_value=50.0, value=4.0, step=0.5)
    h_bank = st.number_input("Tinggi Tebing Eksisting (m)", min_value=0.5, max_value=10.0, value=1.2, step=0.1)
    n_manning = st.number_input("Kekasaran Manning Eksisting (n)", min_value=0.015, max_value=0.150, value=0.045, step=0.005, format="%.3f")

    st.divider()
    st.subheader("🏗️ Simulasi Desain Konstruksi BWS")
    st.caption("Uji kelayakan normalisasi palung & tanggul:")
    b_desain = st.number_input("Lebar Rencana Normalisasi (m)", min_value=1.0, max_value=60.0, value=6.0, step=0.5)
    h_tanggul = st.number_input("Penambahan Tinggi Tanggul (m)", min_value=0.0, max_value=5.0, value=1.0, step=0.2)
    n_desain = st.number_input("Kekasaran Beton / Pasangan Batu (n)", min_value=0.012, max_value=0.050, value=0.025, step=0.002, format="%.3f")

    st.divider()
    st.subheader("⚖️ Regulasi Sempadan (Permen PUPR 28/2015)")
    opsi_sempadan = {
        "10m - Tidak Bertanggul (Perkotaan, Kedalaman ≤ 3m)": 10,
        "15m - Tidak Bertanggul (Perkotaan, Kedalaman 3–20m)": 15,
        "50m - Anak Sungai Tidak Bertanggul (Luar Perkotaan)": 50,
        "3m - Sungai Bertanggul (Kawasan Perkotaan)": 3,
        "5m - Sungai Bertanggul (Luar Kawasan Perkotaan)": 5,
    }
    label_sempadan_pilihan = st.selectbox(
        "Kriteria Garis Sempadan:",
        list(opsi_sempadan.keys()),
        index=1
    )
    radius_sempadan = opsi_sempadan[label_sempadan_pilihan]

    st.divider()
    mode_simulasi = st.selectbox(
        "Mode Uji Peringatan & Prediksi Waktu:",
        [
            "Real-Time Otomatis (Prakiraan BMKG 72 Jam)",
            "Simulasi WASPADA (Prediksi Hujan 25 mm/jam)",
            "Simulasi AWAS (Prediksi Hujan Ekstrem 55 mm/jam)"
        ]
    )
    tampilkan_kontur = st.checkbox("Tampilkan Kontur Lembah 2m (Opsional/Berat)", value=False)
    tampilkan_hidrologi = st.checkbox("Tampilkan Analisis Teknis & Triase Aset", value=True)

# ==============================================================================
# 4. FUNGSI PENARIKAN DATA REAL-TIME & PRAKIRAAN 72 JAM BMKG
# ==============================================================================
def pantau_bmkg_lokus(kode_desa, daftar_kecamatan):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, application/xml, text/xml, */*",
        "Referer": "https://www.bmkg.go.id/"
    }
    wita = timezone(timedelta(hours=8))
    now_wita = datetime.now(wita)
    hasil = {
        "waktu_cek": now_wita.strftime("%Y-%m-%d %H:%M:%S WITA"),
        "now_dt": now_wita.replace(tzinfo=None),
        "sumber_data": "BMKG Publik API (Prakiraan 3-Jaman)",
        "wilayah_terbaca": LABEL_WILAYAH_TAMPILAN,
        "curah_hujan_mm": None,
        "kondisi_cuaca": "-",
        "suhu_c": "-",
        "kelembapan": "-",
        "nowcast_aktif": False,
        "pesan_nowcast": "Tidak ada peringatan dini ekstrem di DAS ini.",
        "forecast_slots": []
    }

    url_cuaca = f"https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={kode_desa}"
    try:
        res = requests.get(url_cuaca, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            hasil["wilayah_terbaca"] = LABEL_WILAYAH_TAMPILAN
            hari_list = data.get("data", [{}])[0].get("cuaca", [])
            slots = []
            for hari in hari_list:
                for s in hari:
                    dt_str = s.get("local_datetime") or s.get("datetime")
                    try:
                        dt_obj = datetime.strptime(dt_str[:19], "%Y-%m-%d %H:%M:%S")
                    except Exception:
                        continue
                    tp_3h = float(s.get("tp", 0.0))
                    desc_cuaca = s.get("weather_desc", "-")
                    intensitas_jam = round(tp_3h * 0.65, 2)
                    if "lebat" in desc_cuaca.lower() or "petir" in desc_cuaca.lower():
                        intensitas_jam = max(intensitas_jam, 22.0)
                    slots.append({
                        "waktu_dt": dt_obj,
                        "waktu_label": dt_obj.strftime("%d %b %H:%M"),
                        "tp_3jam_mm": tp_3h,
                        "intensitas_mm_jam": intensitas_jam,
                        "cuaca": desc_cuaca,
                        "suhu": s.get("t", "-"),
                        "rh": s.get("hu", "-")
                    })
            if slots:
                hasil["forecast_slots"] = slots
                hasil["curah_hujan_mm"] = slots[0]["tp_3jam_mm"]
                hasil["kondisi_cuaca"] = slots[0]["cuaca"]
                hasil["suhu_c"] = f"{slots[0]['suhu']}°C"
                hasil["kelembapan"] = f"{slots[0]['rh']}%"
    except Exception:
        pass

    url_nowcast = "https://www.bmkg.go.id/alerts/nowcast/id"
    try:
        res_xml = requests.get(url_nowcast, headers=headers, timeout=10)
        if res_xml.status_code == 200 and res_xml.text.strip().startswith("<?xml"):
            root = ET.fromstring(res_xml.content)
            for item in root.findall("./channel/item"):
                title = item.find("title").text or ""
                desc = item.find("description").text or ""
                if "Gorontalo" in title:
                    kec_terdampak = [k for k in daftar_kecamatan if k.lower() in desc.lower()]
                    if kec_terdampak:
                        hasil["nowcast_aktif"] = True
                        hasil["pesan_nowcast"] = f"[Terdampak: {', '.join(kec_terdampak)}] {desc.strip()}"
                        break
    except Exception:
        pass

    return hasil

def cek_hujan_roi_gee():
    if not gee_aktif:
        return 0.0
    try:
        roi_geom = ee.Geometry.Point([LON_LOKUS, LAT_LOKUS]).buffer(1500)
        now_utc = datetime.now(timezone.utc)
        start_utc = now_utc - timedelta(hours=24)
        gsmap = (ee.ImageCollection("JAXA/GPM_L3/GSMaP/v6/operational")
                 .filterDate(start_utc.strftime("%Y-%m-%dT%H:%M:%S"), now_utc.strftime("%Y-%m-%dT%H:%M:%S"))
                 .select("hourlyPrecipRate"))
        if gsmap.size().getInfo() > 0:
            val = gsmap.sum().reduceRegion(
                reducer=ee.Reducer.mean(),
                geometry=roi_geom,
                scale=1000
            ).get("hourlyPrecipRate").getInfo()
            return round(float(val or 0.0), 2)
    except Exception:
        pass
    return 0.0

@st.cache_data(ttl=3600)
def analisis_lengkap_bws(b_w, h_b, n_man, b_des, h_tanggul_add, n_des, rad_semp, coords_tuple):
    coords = list(coords_tuple)
    r_line = ee.Geometry.LineString(coords)
    catchment = r_line.buffer(500)
    dem_c = ee.ImageCollection("COPERNICUS/DEM/GLO30").select("DEM").mosaic().resample("bicubic").clip(catchment)
    lulc = ee.ImageCollection("ESA/WorldCover/v200").first().clip(catchment)

    area_img = ee.Image.pixelArea()
    total_m2 = area_img.reduceRegion(ee.Reducer.sum(), catchment, 10).get("area").getInfo() or 1.0
    area_ha = total_m2 / 10000.0

    forest_m2 = area_img.updateMask(lulc.eq(10)).reduceRegion(ee.Reducer.sum(), catchment, 10).get("area").getInfo() or 0.0
    open_m2 = area_img.updateMask(lulc.eq(30).Or(lulc.eq(40))).reduceRegion(ee.Reducer.sum(), catchment, 10).get("area").getInfo() or 0.0
    built_m2 = area_img.updateMask(lulc.eq(50)).reduceRegion(ee.Reducer.sum(), catchment, 10).get("area").getInfo() or 0.0

    pct_forest = (forest_m2 / total_m2) * 100
    pct_open = (open_m2 / total_m2) * 100
    pct_built = (built_m2 / total_m2) * 100
    c_runoff = ((pct_forest * 0.25) + (pct_open * 0.55) + (pct_built * 0.85) + ((100 - pct_forest - pct_open - pct_built) * 0.45)) / 100

    L_m = r_line.length(maxError=1).getInfo()
    n_samples = 25
    distances = np.linspace(0, L_m, n_samples)
    pts_list = []
    for d in distances:
        pt = r_line.cutLines([float(d)]).geometries().get(0)
        end_pt = ee.Geometry(pt).coordinates().get(-1)
        pts_list.append(ee.Feature(ee.Geometry.Point(end_pt), {"dist_m": float(d)}))

    pts_fc = ee.FeatureCollection(pts_list)
    sampled_elevs = dem_c.reduceRegions(collection=pts_fc, reducer=ee.Reducer.first(), scale=10).getInfo()

    prof_dist, prof_elev = [], []
    for f in sampled_elevs.get("features", []):
        props = f.get("properties", {})
        if props.get("first") is not None:
            prof_dist.append(round(props["dist_m"], 1))
            prof_elev.append(round(props["first"], 2))

    if len(prof_elev) >= 2:
        elev_start, elev_end = prof_elev[0], prof_elev[-1]
    else:
        elev_start = dem_c.reduceRegion(ee.Reducer.first(), ee.Geometry.Point(coords[0]), 10).get("DEM").getInfo() or 100
        elev_end = dem_c.reduceRegion(ee.Reducer.first(), ee.Geometry.Point(coords[-1]), 10).get("DEM").getInfo() or 90
        prof_dist, prof_elev = [0.0, round(L_m, 1)], [round(elev_start, 2), round(elev_end, 2)]

    H_m = max(abs(elev_start - elev_end), 1.0)
    S_slope = H_m / L_m
    tc_min = 0.0195 * (L_m ** 0.77) * (S_slope ** -0.385)

    A_ch = b_w * h_b
    P_wet = b_w + (2 * h_b)
    R_hyd = A_ch / P_wet
    Q_kap = (1.0 / n_man) * A_ch * (R_hyd ** (2 / 3)) * (S_slope ** 0.5)
    I_meluap = Q_kap / (0.00278 * c_runoff * area_ha)

    h_total_des = h_b + h_tanggul_add
    A_des = b_des * h_total_des
    P_des = b_des + (2 * h_total_des)
    R_des = A_des / P_des
    Q_desain = (1.0 / n_des) * A_des * (R_des ** (2 / 3)) * (S_slope ** 0.5)
    I_meluap_des = Q_desain / (0.00278 * c_runoff * area_ha)

    f_corr = r_line.buffer(300)
    r_fc = ee.FeatureCollection([ee.Feature(r_line)])
    r_rast = r_fc.reduceToImage(properties=[], reducer=ee.Reducer.countEvery()).unmask(0)
    r_elev = dem_c.updateMask(r_rast.gt(0))
    near_elev = r_elev.focalMean(radius=150, units="meters").unmask(dem_c)
    l_hand = dem_c.subtract(near_elev).max(0).clip(f_corr)
    sempadan_geom = r_line.buffer(rad_semp)

    genangan_mask = l_hand.lte(2.5)
    luas_gen_m2 = area_img.updateMask(genangan_mask).reduceRegion(ee.Reducer.sum(), f_corr, 10).get("area").getInfo() or 0.0
    luas_sawah_m2 = area_img.updateMask(genangan_mask.And(lulc.eq(40))).reduceRegion(ee.Reducer.sum(), f_corr, 10).get("area").getInfo() or 0.0
    luas_mukim_m2 = area_img.updateMask(genangan_mask.And(lulc.eq(50))).reduceRegion(ee.Reducer.sum(), f_corr, 10).get("area").getInfo() or 0.0

    bldgs = ee.FeatureCollection("GOOGLE/Research/open-buildings/v3/polygons").filterBounds(f_corr)
    def eval_bldg(feat):
        cent = feat.geometry().centroid(1)
        c_xy = cent.coordinates()
        h_val = l_hand.reduceRegion(ee.Reducer.first(), cent, 10).get(l_hand.bandNames().get(0))
        in_semp = sempadan_geom.contains(cent, 1)
        return ee.Feature(cent).set({
            "hand_m": h_val,
            "lon": c_xy.get(0),
            "lat": c_xy.get(1),
            "luas_bangunan_m2": feat.get("area_in_meters"),
            "in_sempadan": in_semp
        })

    b_eval = bldgs.map(eval_bldg).filter(ee.Filter.notNull(["hand_m"]))
    b_rawan = b_eval.filter(ee.Filter.lte("hand_m", 2.5))
    b_sempadan = b_eval.filter(ee.Filter.eq("in_sempadan", True))

    jml_rawan = b_rawan.size().getInfo()
    jml_sempadan = b_sempadan.size().getInfo()

    rawan_list = b_rawan.sort("hand_m").limit(200).getInfo()
    bldg_rows = []
    kolom_sempadan = f"Sempadan {rad_semp}m"
    for idx, feat in enumerate(rawan_list.get("features", []), start=1):
        p = feat.get("properties", {})
        h_elev = round(float(p.get("hand_m", 0)), 2)
        in_s = bool(p.get("in_sempadan"))

        if h_elev <= 1.5 and in_s:
            prioritas_lbl = "Prioritas 1 (Kritis Sempadan & Elevasi Rendah)"
            tindakan_lbl = "Wajib Cek Peil Lantai & Evakuasi Dini"
        elif h_elev <= 1.5:
            prioritas_lbl = "Prioritas 1 (Kerentanan Tinggi <1.5m)"
            tindakan_lbl = "Verifikasi Peil Lantai / Rumah Panggung"
        else:
            prioritas_lbl = "Prioritas 2 (Kerentanan Sedang 1.5-2.5m)"
            tindakan_lbl = "Pantau Drainase & Tanggul Lokal"

        bldg_rows.append({
            "No": idx,
            "Latitude": round(float(p.get("lat", 0)), 6),
            "Longitude": round(float(p.get("lon", 0)), 6),
            "Elevasi Relatif HAND (m)": h_elev,
            "Luas Atap (m²)": round(float(p.get("luas_bangunan_m2", 0)), 1),
            kolom_sempadan: "YA (Melanggar)" if in_s else "Tidak",
            "Kelas Triase Kerentanan": prioritas_lbl,
            "Rekomendasi Verifikasi": tindakan_lbl
        })

    skenario = [
        ("Hujan Sedang (15 mm/jam)", 15.0),
        ("Hujan Lebat (30 mm/jam)", 30.0),
        ("Hujan Sangat Lebat (50 mm/jam)", 50.0),
        ("Hujan Badai Ekstrem (80 mm/jam)", 80.0)
    ]
    rows = []
    for nama, intensitas in skenario:
        Q_limp = 0.00278 * c_runoff * intensitas * area_ha
        Q_luap_eks = max(0.0, Q_limp - Q_kap)
        Q_luap_des = max(0.0, Q_limp - Q_desain)
        tinggi_gen = 0.0 if Q_luap_eks == 0 else (Q_luap_eks / (40.0 * 1.2)) ** 0.6
        ket_eks = "AMAN" if Q_luap_eks == 0 else ("BANJIR MERENDAM BANTARAN" if tinggi_gen >= 0.8 else "WASPADA (Meluap ke bantaran)")
        ket_des = "AMAN (Tertampung Desain)" if Q_luap_des == 0 else f"Masih Luap {Q_luap_des:.2f} m³/dtk"
        rows.append({
            "Skenario Hujan": nama,
            "Debit Banjir (m³/dtk)": round(Q_limp, 2),
            "Luapan Eksisting (m³/dtk)": round(Q_luap_eks, 2),
            "Tinggi Luapan (m)": round(tinggi_gen, 2),
            "Status Eksisting": ket_eks,
            "Status Pasca Tanggul/Normalisasi": ket_des
        })

    return {
        "area_ha": area_ha,
        "L_m": L_m,
        "S_slope": S_slope,
        "c_runoff": c_runoff,
        "tc_min": tc_min,
        "Q_kap": Q_kap,
        "I_meluap": I_meluap,
        "Q_desain": Q_desain,
        "I_meluap_des": I_meluap_des,
        "jml_rawan": jml_rawan,
        "jml_sempadan": jml_sempadan,
        "kolom_sempadan": kolom_sempadan,
        "luas_gen_ha": round(luas_gen_m2 / 10000.0, 2),
        "luas_sawah_ha": round(luas_sawah_m2 / 10000.0, 2),
        "luas_mukim_ha": round(luas_mukim_m2 / 10000.0, 2),
        "prof_dist": prof_dist,
        "prof_elev": prof_elev,
        "df_sim": pd.DataFrame(rows),
        "df_bldg": pd.DataFrame(bldg_rows),
        "geojson_bldg": json.dumps(rawan_list)
    }

# ==============================================================================
# 5. EKSEKUSI PEMANTAUAN REAL-TIME & PREDIKSI WAKTU KRITIS GENANGAN
# ==============================================================================
status = pantau_bmkg_lokus(KODE_DESA_BMKG, KECAMATAN_PANTAU)

if status["curah_hujan_mm"] is None:
    status["curah_hujan_mm"] = cek_hujan_roi_gee()
    status["sumber_data"] = "Satelit JAXA GSMaP (Akumulasi 24 Jam di ROI)"
    status["kondisi_cuaca"] = "Pemantauan Radar/Satelit"

forecast_list = list(status["forecast_slots"])
if not forecast_list:
    base_dt = status["now_dt"].replace(minute=0, second=0, microsecond=0)
    forecast_list = [
        {
            "waktu_dt": base_dt + timedelta(hours=3 * i),
            "waktu_label": (base_dt + timedelta(hours=3 * i)).strftime("%d %b %H:%M"),
            "tp_3jam_mm": 0.0,
            "intensitas_mm_jam": 0.0,
            "cuaca": "Cerah Berawan",
            "suhu": "-",
            "rh": "-"
        }
        for i in range(8)
    ]

if mode_simulasi == "Simulasi WASPADA (Prediksi Hujan 25 mm/jam)":
    status["curah_hujan_mm"] = 25.0
    status["sumber_data"] = "SIMULASI PREDIKSI BMKG (WASPADA)"
    forecast_list[0]["intensitas_mm_jam"] = 25.0
    forecast_list[0]["tp_3jam_mm"] = 38.0
    forecast_list[0]["cuaca"] = "Hujan Lebat (Simulasi)"
elif mode_simulasi == "Simulasi AWAS (Prediksi Hujan Ekstrem 55 mm/jam)":
    status["curah_hujan_mm"] = 55.0
    status["nowcast_aktif"] = True
    status["pesan_nowcast"] = "Peringatan Dini Hujan Sangat Lebat Disertai Petir"
    status["sumber_data"] = "SIMULASI PREDIKSI BMKG (AWAS)"
    forecast_list[0]["intensitas_mm_jam"] = 55.0
    forecast_list[0]["tp_3jam_mm"] = 85.0
    forecast_list[0]["cuaca"] = "Hujan Petir Ekstrem (Simulasi)"
elif status["nowcast_aktif"]:
    forecast_list[0]["intensitas_mm_jam"] = max(forecast_list[0]["intensitas_mm_jam"], 35.0)
    forecast_list[0]["cuaca"] = "Nowcast Hujan Lebat BMKG"

active_coords = (
    st.session_state["manual_river_coords"]
    if sumber_alur == "Gambar Manual di Peta / Default"
    else st.session_state["custom_river_coords"]
)
bws = None
if gee_aktif:
    with st.spinner("Menghitung hidrologi DAS & menyusun triase kerentanan bangunan..."):
        bws = analisis_lengkap_bws(
            b_width, h_bank, n_manning,
            b_desain, h_tanggul, n_desain,
            radius_sempadan,
            tuple(tuple(c) for c in active_coords)
        )

prediksi_slot_rows = []
slot_meluap_pertama = None
puncak_muka_air_m = 0.0
waktu_puncak_banjir = "-"

if bws is not None:
    tc_menit = max(bws["tc_min"], 10.0)
    tp_menit = 0.6 * tc_menit

    for sl in forecast_list:
        i_jam = sl["intensitas_mm_jam"]
        q_limp = 0.00278 * bws["c_runoff"] * i_jam * bws["area_ha"]
        q_luap = max(0.0, q_limp - bws["Q_kap"])
        h_luap_m = 0.0 if q_luap == 0 else round((q_luap / (40.0 * 1.2)) ** 0.6, 2)

        if q_luap > 0:
            rasio_ambang = min(0.95, bws["Q_kap"] / max(q_limp, 0.01))
            menit_mulai_luap = int(round(tp_menit * rasio_ambang))
            menit_puncak = int(round(tp_menit))
            dt_mulai = sl["waktu_dt"] + timedelta(minutes=menit_mulai_luap)
            dt_puncak = sl["waktu_dt"] + timedelta(minutes=menit_puncak)
            info_waktu_luap = f"Mulai meluap ~{dt_mulai.strftime('%H:%M')} WITA (Puncak ~{dt_puncak.strftime('%H:%M')})"
            status_slot = "AWAS MELUAP" if h_luap_m >= 0.5 else "WASPADA BANTARAN"

            if slot_meluap_pertama is None:
                slot_meluap_pertama = {
                    "tanggal_jam_hujan": sl["waktu_dt"].strftime("%d %b %Y, %H:%M WITA"),
                    "jam_mulai_luap": dt_mulai.strftime("%d %b %Y pukul %H:%M WITA"),
                    "jam_puncak": dt_puncak.strftime("%H:%M WITA"),
                    "intensitas": i_jam,
                    "h_luap_m": h_luap_m,
                    "dt_mulai": dt_mulai,
                    "tp_menit": tp_menit
                }
            if h_luap_m > puncak_muka_air_m:
                puncak_muka_air_m = h_luap_m
                waktu_puncak_banjir = dt_puncak.strftime("%d %b %Y pukul %H:%M WITA")
        else:
            info_waktu_luap = "Tertampung di palung"
            status_slot = "AMAN"

        prediksi_slot_rows.append({
            "Waktu Prakiraan (WITA)": sl["waktu_label"],
            "Prakiraan Cuaca BMKG": sl["cuaca"],
            "Hujan 3-Jam (mm)": sl["tp_3jam_mm"],
            "Intensitas Efektif (mm/jam)": i_jam,
            "Debit Sungai (m³/dtk)": round(q_limp, 2),
            "Tinggi Luapan (m)": h_luap_m,
            "Jendela Waktu Kritis Luapan": info_waktu_luap,
            "Status": status_slot
        })

    if not bws["df_bldg"].empty:
        est_waktu_list = []
        est_indikasi_list = []
        for _, row_b in bws["df_bldg"].iterrows():
            elev_b = row_b["Elevasi Relatif HAND (m)"]
            if slot_meluap_pertama is not None and puncak_muka_air_m >= elev_b:
                proporsi_tinggi = min(1.0, elev_b / max(puncak_muka_air_m, 0.01))
                tambahan_menit = int(round((slot_meluap_pertama["tp_menit"] * 0.5) * proporsi_tinggi))
                waktu_kena = slot_meluap_pertama["dt_mulai"] + timedelta(minutes=tambahan_menit)
                selisih_cm = int(round((puncak_muka_air_m - elev_b) * 100))
                est_waktu_list.append(f"⚠️ ~{waktu_kena.strftime('%d %b, %H:%M WITA')}")
                est_indikasi_list.append(f"Potensi +{max(selisih_cm, 1)} cm (Cek Peil Lantai)")
            elif slot_meluap_pertama is not None:
                est_waktu_list.append("Relatif Aman (Di atas estimasi muka air)")
                est_indikasi_list.append("0 cm (Pantau Drainase Lokal)")
            else:
                est_waktu_list.append("Aman (Tidak ada prediksi luapan)")
                est_indikasi_list.append("0 cm")

        bws["df_bldg"]["Jendela Waktu Kritis"] = est_waktu_list
        bws["df_bldg"]["Indikasi Genangan (Skrining)"] = est_indikasi_list

hujan = status["curah_hujan_mm"]
nowcast = status["nowcast_aktif"]

if nowcast or slot_meluap_pertama is not None or hujan >= 20.0:
    level = "AWAS / SIAGA - POTENSI LUAPAN TERDETEKSI" if slot_meluap_pertama else "WASPADA - HUJAN LEBAT BMKG"
    bg_color, border_color, warna_pin = "#4a0e0e", "#ff4d4d", "red"
elif hujan >= 5.0:
    level = "WASPADA - HUJAN SEDANG"
    bg_color, border_color, warna_pin = "#4a2c0e", "#ffa64d", "orange"
else:
    level = "AMAN - KONDISI NORMAL"
    bg_color, border_color, warna_pin = "#0e3b1e", "#2ecc71", "#00FF00"

banner_prediksi_waktu = ""
if slot_meluap_pertama is not None:
    banner_prediksi_waktu = (
        f"<div style='margin-top:8px; padding:8px 12px; background:rgba(0,0,0,0.35); border-radius:6px; border:1px solid #ff8888;'>"
        f"⏱️ <b>ESTIMASI JENDELA WAKTU KRITIS (BMKG + HIDROLIKA):</b> Hujan lebat diprediksi mulai <b>{slot_meluap_pertama['tanggal_jam_hujan']}</b> "
        f"({slot_meluap_pertama['intensitas']} mm/jam). Air diperkirakan mulai meluap ke bantaran sekitar <b>{slot_meluap_pertama['jam_mulai_luap']}</b> "
        f"dan mencapai puncak genangan <b>+{puncak_muka_air_m:.2f} m</b> sekitar <b>{waktu_puncak_banjir}</b>."
        f"</div>"
    )
else:
    banner_prediksi_waktu = (
        f"<div style='margin-top:8px; padding:6px 12px; background:rgba(0,0,0,0.25); border-radius:6px;'>"
        f"⏱️ <b>PREDIKSI 72 JAM BMKG:</b> Seluruh prakiraan hujan 3 hari ke depan masih di bawah ambang luapan palung ({bws['I_meluap']:.1f} mm/jam)."
        f"</div>"
    ) if bws else ""

st.markdown(f"""
<div style="background-color:{bg_color}; border-left: 6px solid {border_color}; padding: 16px 20px; border-radius: 8px; color: #ffffff; margin-bottom: 14px;">
    <div style="display: flex; justify-content: space-between; align-items: center;">
        <span style="font-size: 12px; letter-spacing: 1px; color: #cccccc;">● SISTEM MONITORING HIDROLOGI & EARLY WARNING SUNGAI (AUTO-REFRESH 5 MENIT)</span>
        <span style="font-size: 12px; background: rgba(255,255,255,0.15); padding: 3px 10px; border-radius: 4px;">Update: {status['waktu_cek']}</span>
    </div>
    <h2 style="margin: 8px 0 4px 0; color: {border_color};">{level}</h2>
    <div style="font-size: 14px; line-height: 1.6;">
        <b>Lokus:</b> {status['wilayah_terbaca']} (<code>{LAT_LOKUS:.6f}, {LON_LOKUS:.6f}</code>) &nbsp;|&nbsp;
        <b>Curah Hujan Saat Ini:</b> {hujan} mm ({status['sumber_data']})<br>
        <b>Cuaca:</b> {status['kondisi_cuaca']} (Suhu: {status['suhu_c']} | RH: {status['kelembapan']}) &nbsp;|&nbsp;
        <b>Nowcast BMKG:</b> {'⚠️ AKTIF - ' + status['pesan_nowcast'] if nowcast else 'Tidak ada peringatan cuaca ekstrem'}
    </div>
    {banner_prediksi_waktu}
</div>
""", unsafe_allow_html=True)

# ==============================================================================
# 6. PEMODELAN SPASIAL MORFOLOGI LEMBAH, ZONA BANJIR & BANGUNAN (FOLIUM + GEE)
# ==============================================================================
sel_bldg = st.session_state.get("selected_bldg")
if sel_bldg:
    map_center = [sel_bldg["Latitude"], sel_bldg["Longitude"]]
    map_zoom = 19
else:
    mid_idx = len(active_coords) // 2
    map_center = [active_coords[mid_idx][1], active_coords[mid_idx][0]]
    map_zoom = 15

m = folium.Map(location=map_center, zoom_start=map_zoom, tiles=None)

folium.TileLayer(
    tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    attr="Esri WorldImagery",
    name="Esri WorldImagery (Satelit)",
    overlay=False,
    control=True
).add_to(m)

Draw(
    export=False,
    edit_options={"edit": False, "remove": False},
    draw_options={
        "polyline": {"shapeOptions": {"color": "#00ffff", "weight": 4}},
        "polygon": False,
        "rectangle": False,
        "circle": False,
        "marker": False,
        "circlemarker": False
    }
).add_to(m)

if gee_aktif:
    titik_lokus = ee.Geometry.Point([LON_LOKUS, LAT_LOKUS])
    river_line = ee.Geometry.LineString(active_coords)
    roi_kajian = river_line.buffer(800).union(titik_lokus.buffer(1200))

    dem = (ee.ImageCollection("COPERNICUS/DEM/GLO30")
           .select("DEM")
           .mosaic()
           .resample("bicubic")
           .clip(roi_kajian))

    if tampilkan_kontur:
        lines = ee.List.sequence(0, 500, 2)
        def create_contour(elev):
            elev = ee.Number(elev)
            return dem.subtract(elev).zeroCrossing().multiply(elev).selfMask()
        contours = ee.ImageCollection(lines.map(create_contour)).mosaic()
        add_ee_layer(m, contours, {"palette": ["#ffff00"]}, "Kontur Lembah Detail (Interval 2m)", show=True, opacity=0.5)

    if sumber_alur == "Otomatis Lembah Alami (MERIT Hydro)":
        merit = ee.Image("MERIT/Hydro/v1_0_1").clip(roi_kajian)
        upa = merit.select("upa")
        hand_merit = merit.select("hnd")
        natural_stream_mask = upa.gt(0.25)

        stream_vectors = natural_stream_mask.selfMask().reduceToVectors(
            geometry=roi_kajian,
            scale=30,
            geometryType="polygon",
            eightConnected=True,
            maxPixels=1e8
        )
        flood_corridor = stream_vectors.geometry().buffer(250)
        local_hand = hand_merit.clip(flood_corridor)
        riparian_geom = stream_vectors.geometry().buffer(radius_sempadan)
        add_ee_layer(m, natural_stream_mask.selfMask(), {"palette": ["#00ffff"]}, "Alur Sungai Alami (MERIT Hydro)", show=True, opacity=0.9)
    else:
        flood_corridor = river_line.buffer(300)
        river_fc = ee.FeatureCollection([ee.Feature(river_line)])
        river_raster = river_fc.reduceToImage(properties=[], reducer=ee.Reducer.countEvery()).unmask(0)
        river_elev = dem.updateMask(river_raster.gt(0))
        nearest_river_elev = river_elev.focalMean(radius=150, units="meters").unmask(dem)
        local_hand = dem.subtract(nearest_river_elev).max(0).clip(flood_corridor)
        riparian_geom = river_line.buffer(radius_sempadan)

    zone_high = local_hand.lte(1.5).selfMask()
    zone_med = local_hand.gt(1.5).And(local_hand.lte(3.0)).selfMask()
    zone_low = local_hand.gt(3.0).And(local_hand.lte(5.0)).selfMask()
    riparian_buffer = ee.FeatureCollection([ee.Feature(riparian_geom)])

    add_ee_layer(m, riparian_buffer, {"color": "#ffff00", "fillColor": "#ffff0044"}, f"Sempadan Sungai {radius_sempadan}m (Permen PUPR 28/2015)", show=True, opacity=0.35)
    add_ee_layer(m, zone_low, {"palette": ["#ffff00"]}, "Zona Banjir Ekstrem (3 - 5m)", show=level.startswith("AWAS"), opacity=0.40)
    add_ee_layer(m, zone_med, {"palette": ["#ff8800"]}, "Zona Banjir Sedang (1.5 - 3m)", show=(not level.startswith("AMAN")), opacity=0.45)
    add_ee_layer(m, zone_high, {"palette": ["#ff0000"]}, "Zona Bahaya Tinggi (0 - 1.5m)", show=True, opacity=0.50)

    # Render garis alur sungai aktif di lapisan paling atas menggunakan Folium PolyLine (instan, tanpa cache GEE, tidak tertutup zona merah)
    if sumber_alur != "Otomatis Lembah Alami (MERIT Hydro)":
        fg_river = folium.FeatureGroup(name="Alur Sungai Kajian (Aktif)", show=True)
        folium.PolyLine(
            locations=[[c[1], c[0]] for c in active_coords],
            color="#00ffff",
            weight=4,
            opacity=0.95,
            tooltip="Alur Sungai Kajian (Aktif)"
        ).add_to(fg_river)
        fg_river.add_to(m)

    # Render titik bangunan dinamis: netral saat aman, menyala saat diklik atau terendam luapan air
    if bws is not None and not bws["df_bldg"].empty:
        kolom_semp_aktif = bws["kolom_sempadan"]
        fg_bldg = folium.FeatureGroup(name="Titik Bangunan Zona Rawan (<2.5m)", show=True)
        for _, row_b in bws["df_bldg"].iterrows():
            elev_b = float(row_b["Elevasi Relatif HAND (m)"])
            is_selected = (sel_bldg is not None and sel_bldg["No"] == row_b["No"])
            is_terendam = (slot_meluap_pertama is not None and puncak_muka_air_m >= elev_b)

            if is_selected:
                r_dot = 9
                c_stroke = "#ffffff"
                c_fill = "#00ffff"
                op_fill = 1.0
                status_dot = "DIPILIH"
            elif is_terendam:
                selisih_air = puncak_muka_air_m - elev_b
                r_dot = 6 if selisih_air >= 0.5 else 5
                c_stroke = "#ffff00"
                c_fill = "#ff0000" if selisih_air >= 0.5 else "#ff8800"
                op_fill = 0.95
                status_dot = f"TERENDAM (+{selisih_air:.2f} m)"
            else:
                r_dot = 3.5
                c_stroke = "#94a3b8"
                c_fill = "#38bdf8"
                op_fill = 0.45
                status_dot = "Aman / Belum Tergenang"

            popup_html = (
                f"<b>Rumah #{row_b['No']}</b> (HAND {elev_b} m)<br>"
                f"Status: <b>{status_dot}</b><br>"
                f"{row_b.get('Jendela Waktu Kritis', '-')} | {kolom_semp_aktif}: {row_b.get(kolom_semp_aktif, '-')}"
            )

            folium.CircleMarker(
                location=[row_b["Latitude"], row_b["Longitude"]],
                radius=r_dot,
                color=c_stroke,
                weight=2 if (is_selected or is_terendam) else 1,
                fill=True,
                fill_color=c_fill,
                fill_opacity=op_fill,
                popup=folium.Popup(popup_html, max_width=240),
                tooltip=f"Rumah #{row_b['No']} | HAND: {elev_b} m | {status_dot}"
            ).add_to(fg_bldg)
        fg_bldg.add_to(m)

    fc_monitor = ee.FeatureCollection([ee.Feature(titik_lokus)])
    add_ee_layer(
        m,
        fc_monitor,
        {"color": "white", "fillColor": warna_pin, "pointSize": 10, "width": 2},
        f"Monitor Real-Time ({level.split()[0]} - {hujan} mm)",
        show=True
    )

folium.CircleMarker(
    location=[LAT_LOKUS, LON_LOKUS],
    radius=7,
    color="white",
    weight=2,
    fill=True,
    fill_color=border_color,
    fill_opacity=0.9,
    tooltip=f"Lokus Pantau ({level})"
).add_to(m)

folium.LayerControl(collapsed=False).add_to(m)

map_output = st_folium(
    m,
    width=None,
    height=600,
    center=map_center,
    zoom=map_zoom,
    key=f"peta_banjir_v{st.session_state['draw_version']}_s{radius_sempadan}",
    returned_objects=["all_drawings", "last_active_drawing"]
)

drawn_coords = None
if map_output:
    last_draw = map_output.get("last_active_drawing")
    if isinstance(last_draw, dict) and last_draw.get("geometry", {}).get("type") == "LineString":
        drawn_coords = last_draw["geometry"].get("coordinates")
    elif map_output.get("all_drawings"):
        for item in reversed(map_output["all_drawings"]):
            if isinstance(item, dict) and item.get("geometry", {}).get("type") == "LineString":
                drawn_coords = item["geometry"].get("coordinates")
                break

if drawn_coords and len(drawn_coords) >= 2 and drawn_coords != st.session_state["manual_river_coords"]:
    st.session_state["manual_river_coords"] = drawn_coords
    st.session_state["custom_river_coords"] = drawn_coords
    st.session_state["force_manual_mode"] = True
    simpan_sungai_manual(drawn_coords)
    st.session_state["selected_bldg"] = None
    st.session_state["draw_version"] += 1
    st.rerun()

with st.sidebar:
    with st.expander("📋 Koordinat Sungai Aktif (Salin / Copy)"):
        st.code(json.dumps(active_coords), language="json")

# ==============================================================================
# 7. PANEL ANALISIS TEKNIS BWS: DAMPAK ASET, PROFIL SUNGAI & DESAIN KONSTRUKSI
# ==============================================================================
if gee_aktif and tampilkan_hidrologi and bws is not None:
    st.divider()
    st.subheader("📊 Evaluasi Kapasitas Palung, Prediksi Waktu Kritis & Triase Aset (BWS)")

    st.markdown("##### 1. Perbandingan Kapasitas Palung Eksisting vs. Rencana Desain Konstruksi")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Kapasitas Eksisting (Q_eks)", f"{bws['Q_kap']:.2f} m³/dtk", f"Ambang: {bws['I_meluap']:.1f} mm/jam", delta_color="off")
    c2.metric(
        "Kapasitas Desain BWS (Q_des)",
        f"{bws['Q_desain']:.2f} m³/dtk",
        f"+{(bws['Q_desain'] - bws['Q_kap']):.2f} m³/dtk (Ambang: {bws['I_meluap_des']:.1f} mm/jam)"
    )
    c3.metric("Panjang & Kemiringan Sungai", f"{bws['L_m']:.0f} m", f"Slope: {bws['S_slope']:.4f} | Tc: {bws['tc_min']:.1f} mnt", delta_color="off")
    c4.metric("Koefisien Limpasan DAS (C)", f"{bws['c_runoff']:.2f}", "Berbasis Tutupan Lahan ESA 10m", delta_color="off")

    st.markdown(f"##### 2. Inventarisasi Bangunan Prioritas, Sempadan {radius_sempadan}m & Lahan Pertanian")
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("Bangunan Zona Rawan (<2.5m)", f"{bws['jml_rawan']} Unit", "Google Open Buildings v3", delta_color="off")
    a2.metric(f"Bangunan di Sempadan {radius_sempadan}m", f"{bws['jml_sempadan']} Unit", "Permen PUPR No. 28/2015", delta_color="inverse")
    a3.metric("Total Zona Genangan (<2.5m)", f"{bws['luas_gen_ha']} Ha", f"Permukiman: {bws['luas_mukim_ha']} Ha", delta_color="off")
    a4.metric("Lahan Sawah / Pertanian Terancam", f"{bws['luas_sawah_ha']} Ha", "Sektor Irigasi & Pangan", delta_color="off")

    tab_pred, tab1, tab2, tab3 = st.tabs([
        "⏱️ Estimasi Jendela Waktu Kritis Luapan (Prakiraan BMKG 72 Jam)",
        "📋 Tabel Simulasi Debit & Efektivitas Tanggul",
        "📈 Profil Memanjang Sungai (Long Section) & Hidrograf Banjir",
        "📍 Triase Prioritas Bangunan & Verifikasi Lapangan (Klik untuk Fokus Peta)"
    ])

    with tab_pred:
        st.caption(f"Sinkronisasi otomatis data prakiraan cuaca 3-jaman BMKG {LABEL_WILAYAH_TAMPILAN} dengan kapasitas palung sungai ($Q_{{max}}$) dan waktu konsentrasi ($T_c$).")
        df_pred = pd.DataFrame(prediksi_slot_rows)
        st.dataframe(df_pred, width="stretch", hide_index=True)

    with tab1:
        st.dataframe(bws["df_sim"], width="stretch", hide_index=True)

    with tab2:
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            st.markdown("**Profil Memanjang Dasar Sungai (Longitudinal Profile)**")
            fig1, ax1 = plt.subplots(figsize=(6, 3.5))
            ax1.plot(bws["prof_dist"], bws["prof_elev"], marker="o", color="#00d4ff", linewidth=2, label="Elevasi Dasar Sungai (DEM)")
            ax1.fill_between(bws["prof_dist"], bws["prof_elev"], min(bws["prof_elev"]) - 2, color="#00d4ff", alpha=0.15)
            ax1.set_xlabel("Jarak dari Hulu ke Hilir (m)")
            ax1.set_ylabel("Elevasi (mdpl)")
            ax1.grid(True, linestyle="--", alpha=0.3)
            ax1.legend()
            st.pyplot(fig1)
            st.caption("Segmen curam berpotensi mengalami gerusan tebing (scouring), sedangkan segmen landai rawan pendangkalan sedimen.")

        with col_g2:
            st.markdown("**Kurva Hidrograf Banjir Sintetik (Skenario Hujan 50 mm/jam)**")
            tc = max(bws["tc_min"], 10.0)
            tp = 0.6 * tc
            tb = 2.67 * tp
            t_arr = np.linspace(0, tb * 1.4, 100)
            q_peak = float(bws["df_sim"].loc[2, "Debit Banjir (m³/dtk)"])
            q_arr = np.where(
                t_arr <= tp,
                q_peak * (t_arr / tp),
                np.maximum(0, q_peak * (1 - (t_arr - tp) / (tb - tp)))
            )
            fig2, ax2 = plt.subplots(figsize=(6, 3.5))
            ax2.plot(t_arr, q_arr, color="#ff6b6b", linewidth=2.5, label="Debit Banjir (50 mm/jam)")
            ax2.axhline(bws["Q_kap"], color="#feca57", linestyle="--", linewidth=1.8, label=f"Kapasitas Eksisting ({bws['Q_kap']:.2f} m³/dtk)")
            ax2.axhline(bws["Q_desain"], color="#1dd1a1", linestyle="-.", linewidth=1.8, label=f"Kapasitas Desain BWS ({bws['Q_desain']:.2f} m³/dtk)")
            ax2.set_xlabel("Waktu Sejak Awal Hujan (Menit)")
            ax2.set_ylabel("Debit Aliran (m³/dtk)")
            ax2.grid(True, linestyle="--", alpha=0.3)
            ax2.legend(fontsize=8)
            st.pyplot(fig2)
            st.caption(f"Puncak banjir tiba dalam ±{tp:.0f} menit setelah hujan lebat dimulai di hulu DAS.")

    with tab3:
        if not bws["df_bldg"].empty:
            st.info(
                "ℹ️ **Catatan Akurasi Titik Bangunan:** Nilai HAND diturunkan dari **Copernicus DEM GLO-30 (resolusi 30m)** dan tapak atap 2D **Google Open Buildings v3**. "
                "Daftar ini berfungsi sebagai **triase prioritas survei & evakuasi**, karena belum memperhitungkan elevasi peil lantai bangunan (rumah panggung vs. lantai tanah) maupun drainase mikro setempat."
            )
            st.caption("💡 **Tip Interaktif:** Klik kotak centang di sebelah kiri salah satu baris bangunan di bawah untuk melihat posisinya menyala di peta atas.")
            col_dl1, col_dl2 = st.columns(2)
            csv_data = bws["df_bldg"].to_csv(index=False).encode("utf-8")
            col_dl1.download_button(
                label="📥 Unduh Tabel Triase Bangunan & Jendela Waktu (CSV)",
                data=csv_data,
                file_name="triase_bangunan_rawan_banjir_dumati_talumelito.csv",
                mime="text/csv"
            )
            col_dl2.download_button(
                label="🗺️ Unduh Peta Titik Bangunan (GeoJSON untuk ArcGIS/QGIS)",
                data=bws["geojson_bldg"],
                file_name="bangunan_rawan_banjir_dumati_talumelito.geojson",
                mime="application/geo+json"
            )

            event = st.dataframe(
                bws["df_bldg"],
                width="stretch",
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                key="tabel_bangunan_interaktif"
            )

            selected_rows = event.selection.rows if event and hasattr(event, "selection") else []
            if selected_rows:
                chosen = bws["df_bldg"].iloc[selected_rows[0]].to_dict()
                if st.session_state.get("selected_bldg") != chosen:
                    st.session_state["selected_bldg"] = chosen
                    st.rerun()
            elif st.session_state.get("selected_bldg") is not None:
                st.session_state["selected_bldg"] = None
                st.rerun()
        else:
            st.info("Tidak ditemukan bangunan di dalam koridor bahaya < 2.5m pada garis sungai yang dipilih.")

# ==============================================================================
# 8. DOKUMENTASI METODOLOGI & CATATAN KALIBRASI TEKNIS (TRANSPARANSI BWS)
# ==============================================================================
st.divider()
with st.expander("📘 Metodologi Hidrologi, Persamaan Hidrolika & Batasan Teknis (Untuk Tinjauan BWS)"):
    st.markdown(f"""
    **1. Parameter & Persamaan Hidrologi-Hidrolika:**
- **Debit Puncak Limpasan (Metode Rasional Modifikasi):** $Q = 0,00278 \\cdot C \\cdot I \\cdot A$, dengan koefisien limpasan komposit ($C$) diturunkan secara spasial dari tutupan lahan **ESA WorldCover 10m** (Hutan: $0,25$; Lahan Terbuka/Pertanian: $0,55$; Permukiman/Terbangun: $0,85$).
- **Kapasitas Tampung Palung (Persamaan Manning):** $Q_{{\\text{{kap}}}} = \\frac{{1}}{{n}} \\cdot A \\cdot R^{{2/3}} \\cdot S^{{1/2}}$, membandingkan kondisi palung eksisting ($n = {n_manning:.3f}$) terhadap rencana normalisasi/pasangan batu ($n = {n_desain:.3f}$).
- **Waktu Konsentrasi & Hidrograf:** Menggunakan **Rumus Kirpich** ($T_c = 0,0195 \\cdot L^{{0,77}} \\cdot S^{{-0,385}}$) yang dipadukan dengan **Hidrograf Satuan Sintetik (HSS) Segitiga SCS** ($T_p = 0,6 T_c$; $T_b = 2,67 T_p$).
- **Estimasi Tinggi Luapan Bantaran:** Menggunakan pendekatan *rating curve* penampang meluap berbasis hukum Manning ($h \\propto Q_{{\\text{{luap}}}}^{{0,6}}$) pada lebar efektif dataran banjir.
- **Triase Kerentanan Bangunan & Sempadan:** Menggunakan model **HAND (*Height Above Nearest Drainage*)** dari **Copernicus DEM GLO-30** yang ditumpangsusunkan dengan tapak bangunan **Google Open Buildings v3** serta zona penyangga **{radius_sempadan} meter** sesuai **Permen PUPR No. 28/PRT/M/2015** (*{label_sempadan_pilihan}*).

    **2. Ruang Lingkup, Akurasi Titik Rumah & Rekomendasi Tindak Lanjut:**
- Sistem ini dirancang sebagai **Instrumen Skrining Cepat (*Rapid Assessment*), Triase Prioritas Aset & Peringatan Dini (*Early Warning*)** berbasis integrasi data satelit dan prakiraan cuaca real-time BMKG (3-jaman & Nowcast).
- Karena resolusi spasial DEM global adalah 30 meter dan data tapak bangunan bersifat 2D (belum memuat elevasi peil lantai rumah panggung maupun jaringan drainase mikro), status pada level titik bangunan merepresentasikan **prioritas survei & evakuasi**, bukan kepastian tinggi genangan absolut per rumah.
- Untuk tahap **Detail Engineering Design (DED)** dan penetapan elevasi mercu tanggul final, hasil skrining ini direkomendasikan untuk dikalibrasi menggunakan **pengukuran batimetri/potongan melintang terestrial (Total Station/Waterpass)**, data **Pos Duga Air (PDA) & Pos Curah Hujan (PCH) telemetri BWS**, serta pemodelan hidrodinamika 1D/2D (**HEC-RAS**) guna memperhitungkan efek pembendungan hilir (*backwater*).
    """)
