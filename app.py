import hashlib
import io
import json
import os
import re
import requests
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Inches, Pt, RGBColor
import ee
import folium
from folium.plugins import Draw
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image
from scipy.ndimage import gaussian_filter
from shapely.geometry import LineString
from shapely.ops import linemerge
import streamlit as st
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh
from streamlit_folium import st_folium

# ==============================================================================
# 1. KONFIGURASI HALAMAN & AUTO-REFRESH (SETIAP 5 MENIT)
# ==============================================================================
st.set_page_config(
    page_title="Sistem Survei Awal Hidrolika 3D & Peringatan Dini Banjir - BWS",
    page_icon="🌊",
    layout="wide"
)

st_autorefresh(interval=5 * 60 * 1000, key="refresh_banjir_3d")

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

# ==============================================================================
# 3. KONFIGURASI LOKUS, KORIDOR SKRINING 150M & FUNGSI HIDROLIKA
# ==============================================================================
LAT_LOKUS = 0.658942
LON_LOKUS = 123.017057
KODE_DESA_BMKG = "75.01.10.2010"
LABEL_WILAYAH_TAMPILAN = "DUMATI – TALUMELITO, TELAGA BIRU (GORONTALO)"
KECAMATAN_PANTAU = ["Telaga Biru", "Limboto", "Tilango"]
FILE_MANUAL_RIVER = "saved_manual_river.json"
RADIUS_SKRINING_M = 150

DEFAULT_RIVER_COORDS = [
    [123.031721, 0.675386], [123.031479, 0.675391], [123.031152, 0.675225],
    [123.031018, 0.674876], [123.030637, 0.674608], [123.030315, 0.674399],
    [123.029779, 0.674319], [123.029414, 0.674362], [123.029087, 0.674426],
    [123.028652, 0.674152], [123.028491, 0.673755], [123.028314, 0.673493],
    [123.028100, 0.673460], [123.027842, 0.673364], [123.027611, 0.673085],
    [123.027225, 0.672758], [123.026978, 0.672886], [123.026630, 0.673085],
    [123.026276, 0.673053], [123.026013, 0.672704], [123.025745, 0.672463],
    [123.025519, 0.672264], [123.025219, 0.672098], [123.024935, 0.672034],
    [123.024602, 0.671985], [123.024237, 0.672270], [123.023985, 0.672382],
    [123.023663, 0.672522], [123.023288, 0.672538], [123.022960, 0.672355],
    [123.022703, 0.671728], [123.022580, 0.671368], [123.022580, 0.671095],
    [123.022649, 0.670515], [123.022708, 0.670237], [123.022773, 0.669738],
    [123.022698, 0.669480], [123.022365, 0.669464], [123.022145, 0.669582],
    [123.022081, 0.669394], [123.022043, 0.669174], [123.022097, 0.668896],
    [123.022183, 0.668745], [123.022220, 0.668488], [123.022150, 0.668381],
    [123.021871, 0.667994], [123.021753, 0.667796], [123.021523, 0.667667],
    [123.021228, 0.667662], [123.021061, 0.667501], [123.021019, 0.667056],
    [123.021088, 0.666675], [123.020965, 0.666337], [123.020632, 0.666358],
    [123.020428, 0.666251], [123.020498, 0.666015], [123.020627, 0.665784],
    [123.020831, 0.665543], [123.020841, 0.665237], [123.020654, 0.664932],
    [123.020219, 0.665023], [123.019860, 0.664760], [123.019656, 0.664406],
    [123.019672, 0.664041], [123.019822, 0.663751], [123.019935, 0.663472],
    [123.019871, 0.663253], [123.019457, 0.663000], [123.019264, 0.662732],
    [123.019103, 0.662341], [123.018937, 0.662019], [123.018706, 0.662094],
    [123.018621, 0.662008], [123.018739, 0.661633], [123.018610, 0.661182],
    [123.018481, 0.661048], [123.018132, 0.661300], [123.017993, 0.661246],
    [123.017805, 0.660721], [123.017553, 0.660748], [123.017194, 0.660731],
    [123.017119, 0.660485], [123.017424, 0.660292], [123.017419, 0.659948],
    [123.016931, 0.660034], [123.016625, 0.659492], [123.016368, 0.659042],
    [123.016126, 0.658913], [123.015874, 0.658752], [123.015917, 0.658452],
    [123.016067, 0.658114], [123.016233, 0.657856], [123.016351, 0.657465],
    [123.016030, 0.657341], [123.015788, 0.657186], [123.015810, 0.656859],
    [123.015853, 0.656446], [123.015702, 0.656387], [123.015252, 0.656344],
    [123.014994, 0.656322], [123.014855, 0.656043], [123.014876, 0.655732],
    [123.014640, 0.655378], [123.014436, 0.655126], [123.014399, 0.654831],
    [123.014367, 0.654429], [123.014114, 0.654209], [123.013481, 0.653876],
    [123.013240, 0.653377], [123.013219, 0.652144], [123.013144, 0.651441],
    [123.013369, 0.651162], [123.013224, 0.650749], [123.012967, 0.650261],
    [123.012859, 0.649445], [123.012827, 0.648909], [123.012843, 0.648239],
    [123.012682, 0.647643], [123.012618, 0.647348], [123.012612, 0.646881],
    [123.012843, 0.646383], [123.012875, 0.646109]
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
    try:
        data = json.loads(teks_bersih)
        if isinstance(data, list) and len(data) >= 2:
            coords = []
            for item in data:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    x, y = float(item[0]), float(item[1])
                    if abs(x) <= 90 and abs(y) > 90:
                        coords.append([round(y, 6), round(x, 6)])
                    else:
                        coords.append([round(x, 6), round(y, 6)])
            if len(coords) >= 2:
                return coords
    except Exception:
        pass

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

def hitung_kapasitas_penampang(bentuk, b_w, h_b, n_man, s_slope):
    if bentuk == "Gorong-Gorong / Pipa Bulat":
        D = max(b_w, h_b)
        A_ch = 0.25 * np.pi * (D ** 2)
        P_wet = np.pi * D
    elif bentuk == "Trapesium Alami (Talud 1:1)":
        m_talud = 1.0
        A_ch = (b_w + m_talud * h_b) * h_b
        P_wet = b_w + 2.0 * h_b * np.sqrt(1.0 + m_talud ** 2)
    else:  # Persegi Beton / Pasangan Batu
        A_ch = b_w * h_b
        P_wet = b_w + (2.0 * h_b)

    R_hyd = A_ch / max(P_wet, 0.01)
    Q_kap = (1.0 / n_man) * A_ch * (R_hyd ** (2.0 / 3.0)) * (s_slope ** 0.5)
    return Q_kap, A_ch, P_wet, R_hyd

def hitung_tinggi_luapan_hidraulis(q_luap_m3s, s_slope, lebar_dataran_m=65.0, n_bantaran=0.060):
    if q_luap_m3s <= 0.0:
        return 0.0
    s_efektif = max(float(s_slope), 0.0005)
    w_efektif = max(float(lebar_dataran_m), 15.0)
    h_luap = ((float(q_luap_m3s) * float(n_bantaran)) / (w_efektif * (s_efektif ** 0.5))) ** 0.6
    return round(float(h_luap), 2)

def hitung_hand_dan_konektivitas_air(dem_img, river_geom, max_dist_m=150):
    proj_10m = ee.Projection("EPSG:3857").atScale(10)
    dem_smooth = dem_img.focalMean(radius=15, units="meters").reproject(crs=proj_10m)

    corridor = river_geom.buffer(max_dist_m)
    r_fc = ee.FeatureCollection([ee.Feature(river_geom)])
    r_mask = r_fc.reduceToImage(properties=[], reducer=ee.Reducer.countEvery()).reproject(crs=proj_10m).gt(0)
    r_elev = dem_smooth.updateMask(r_mask)

    nearest_elev = r_elev.reduceNeighborhood(
        reducer=ee.Reducer.mean(),
        kernel=ee.Kernel.circle(radius=15, units="meters"),
        skipMasked=True
    )
    for rad in [30, 50, 75, 105, 140, 175]:
        fill_rad = r_elev.reduceNeighborhood(
            reducer=ee.Reducer.mean(),
            kernel=ee.Kernel.circle(radius=rad, units="meters"),
            skipMasked=True
        )
        nearest_elev = nearest_elev.unmask(fill_rad)

    nearest_elev = nearest_elev.unmask(dem_smooth).reproject(crs=proj_10m).rename("ref_elev")
    raw_hand = dem_smooth.subtract(nearest_elev).max(0).clip(corridor).rename("hand")

    step_cost = ee.Image.constant(1).add(raw_hand.pow(2).multiply(25)).reproject(crs=proj_10m)
    hydro_cost = step_cost.cumulativeCost(
        source=r_mask,
        maxDistance=max_dist_m * 3.0
    ).clip(corridor)

    connected_mask = hydro_cost.lte(max_dist_m * 2.2).unmask(0).rename("conn")
    barrier_penalty = hydro_cost.subtract(
        ee.Image.pixelArea().sqrt().reproject(crs=proj_10m)
    ).max(0).divide(450.0)
    effective_hand = raw_hand.max(barrier_penalty).reproject(crs=proj_10m).rename("eff_hand")

    return raw_hand, effective_hand, connected_mask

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

# ==============================================================================
# SIDEBAR PARAMETER SURVEI AWAL BWS
# ==============================================================================
with st.sidebar:
    st.header("⚙️ Parameter Survei Awal BWS")

    if st.session_state.get("force_manual_mode"):
        st.session_state["sumber_alur_radio"] = "Gambar Manual di Peta / Default"
        st.session_state["force_manual_mode"] = False

    sumber_alur = st.radio(
        "Sumber Garis Alur Sungai:",
        ["Otomatis Lembah Alami (Satelit MERIT Hydro)", "Gambar Manual di Peta / Default"],
        key="sumber_alur_radio"
    )

    if sumber_alur == "Gambar Manual di Peta / Default":
        st.session_state["custom_river_coords"] = st.session_state["manual_river_coords"]

    with st.expander("✍️ Panel Titik Koordinat Sungai (Copy-Paste)", expanded=False):
        teks_koordinat_input = st.text_area(
            "Koordinat Garis Sungai:",
            value=json.dumps(st.session_state["manual_river_coords"]),
            height=120,
            key=f"input_coords_v{st.session_state['draw_version']}"
        )
        if st.button("🚀 Terapkan Koordinat ke Peta", width="stretch"):
            parsed_coords = parse_teks_koordinat(teks_koordinat_input)
            if parsed_coords and len(parsed_coords) >= 2:
                st.session_state["manual_river_coords"] = parsed_coords
                st.session_state["custom_river_coords"] = parsed_coords
                st.session_state["force_manual_mode"] = True
                simpan_sungai_manual(parsed_coords)
                st.session_state["selected_bldg"] = None
                st.session_state["ready_docx_bytes"] = None
                st.session_state["draw_version"] += 1
                st.rerun()

    uploaded_shp = st.file_uploader("📂 Unggah SHP Sungai (.zip):", type=["zip"])
    if uploaded_shp is not None and st.session_state.get("last_uploaded_shp") != uploaded_shp.name:
        try:
            shp_coords = baca_shp_sungai_zip(uploaded_shp)
            if shp_coords and len(shp_coords) >= 2:
                st.session_state["manual_river_coords"] = shp_coords
                st.session_state["custom_river_coords"] = shp_coords
                st.session_state["last_uploaded_shp"] = uploaded_shp.name
                st.session_state["force_manual_mode"] = True
                simpan_sungai_manual(shp_coords)
                st.session_state["selected_bldg"] = None
                st.session_state["ready_docx_bytes"] = None
                st.session_state["draw_version"] += 1
                st.rerun()
        except Exception as err:
            st.error(f"Gagal membaca SHP: {err}")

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
        st.session_state["ready_docx_bytes"] = None
        st.session_state["draw_version"] += 1
        st.rerun()

    st.divider()
    st.subheader("📐 Penampang Eksisting Saluran")
    bentuk_penampang = st.selectbox(
        "Bentuk Geometri Penampang:",
        [
            "Trapesium Alami (Talud 1:1)",
            "Persegi Beton / Pasangan Batu",
            "Gorong-Gorong / Pipa Bulat"
        ],
        index=0
    )
    b_width = st.number_input("Lebar Dasar / Diameter (m)", min_value=0.6, max_value=50.0, value=4.0, step=0.2)
    h_bank = st.number_input("Tinggi Tebing / Dinding (m)", min_value=0.5, max_value=10.0, value=1.2, step=0.1)
    n_manning = st.number_input("Kekasaran Manning (n)", min_value=0.012, max_value=0.150, value=0.045, step=0.005, format="%.3f")

    st.divider()
    st.subheader("⚖️ Regulasi Sempadan (Permen PUPR 28/2015)")
    opsi_sempadan = {
        "10m - Tidak Bertanggul (Perkotaan, Kedalaman ≤ 3m)": 10,
        "15m - Tidak Bertanggul (Perkotaan, Kedalaman 3–20m)": 15,
        "50m - Anak Sungai Tidak Bertanggul (Luar Perkotaan)": 50,
        "3m - Sungai Bertanggul (Kawasan Perkotaan)": 3,
        "5m - Sungai Bertanggul (Luar Kawasan Perkotaan)": 5,
    }
    label_sempadan_pilihan = st.selectbox("Kriteria Garis Sempadan:", list(opsi_sempadan.keys()), index=1)
    radius_sempadan = opsi_sempadan[label_sempadan_pilihan]

    st.divider()
    mode_simulasi = st.selectbox(
        "Mode Uji Hujan & Simulasi 3D:",
        [
            "Real-Time Otomatis (Prakiraan BMKG 72 Jam)",
            "Simulasi WASPADA (Hujan 25 mm/jam)",
            "Simulasi AWAS (Hujan Ekstrem 55 mm/jam)"
        ]
    )
    eksagerasi_z = st.slider("Eksagerasi Tinggi Medan 3D (Z-Scale):", min_value=0.8, max_value=3.0, value=1.1, step=0.1)

# ==============================================================================
# 4. FUNGSI PENARIKAN DATA REAL-TIME BMKG & DATA GRID 3D GEE + ESRI
# ==============================================================================
def pantau_bmkg_lokus(kode_desa, daftar_kecamatan):
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json, application/xml, text/xml, */*",
        "Referer": "https://www.bmkg.go.id/"
    }
    wita = timezone(timedelta(hours=8))
    now_wita = datetime.now(wita)
    hasil = {
        "waktu_cek": now_wita.strftime("%Y-%m-%d %H:%M:%S WITA"),
        "now_dt": now_wita.replace(tzinfo=None),
        "sumber_data": "BMKG Publik API (3-Jaman)",
        "wilayah_terbaca": LABEL_WILAYAH_TAMPILAN,
        "curah_hujan_mm": None,
        "kondisi_cuaca": "-",
        "suhu_c": "-",
        "kelembapan": "-",
        "nowcast_aktif": False,
        "pesan_nowcast": "Normal",
        "forecast_slots": []
    }

    url_cuaca = f"https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={kode_desa}"
    try:
        res = requests.get(url_cuaca, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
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
                    elif "sedang" in desc_cuaca.lower():
                        intensitas_jam = max(intensitas_jam, 8.0)
                    elif "ringan" in desc_cuaca.lower() or "hujan" in desc_cuaca.lower():
                        intensitas_jam = max(intensitas_jam, 2.5)

                    slots.append({
                        "waktu_dt": dt_obj,
                        "waktu_iso": dt_obj.strftime("%Y-%m-%dT%H:%M:%S"),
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
                        hasil["pesan_nowcast"] = f"[{', '.join(kec_terdampak)}] {desc.strip()}"
                        break
    except Exception:
        pass

    return hasil

@st.cache_data(ttl=3600, show_spinner=False)
def ambil_model_medan_3d(coords_tuple, grid_n=180, cache_ver="v24_bws_academic_report"):
    coords = list(coords_tuple)
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    pad_lon, pad_lat = 0.0085, 0.0085
    min_lon, max_lon = min(lons) - pad_lon, max(lons) + pad_lon
    min_lat, max_lat = min(lats) - pad_lat, max(lats) + pad_lat

    span_x_m = max((max_lon - min_lon) * 111320.0, 300.0)
    span_y_m = max((max_lat - min_lat) * 110574.0, 300.0)
    skala_aman_m = max(30.0, np.sqrt((span_x_m * span_y_m) / 25000.0))

    rect = ee.Geometry.Rectangle([min_lon, min_lat, max_lon, max_lat])
    dem_img = (
        ee.ImageCollection("COPERNICUS/DEM/GLO30")
        .select("DEM")
        .mosaic()
        .reproject(crs="EPSG:4326", scale=float(skala_aman_m))
        .clip(rect)
    )

    rect_info = dem_img.sampleRectangle(region=rect, defaultValue=0).getInfo()
    z_raw = np.array(rect_info["properties"]["DEM"], dtype=float)

    z_pil = Image.fromarray(z_raw.astype(np.float32), mode="F").resize((grid_n, grid_n), Image.Resampling.BICUBIC)
    z_grid = np.array(z_pil, dtype=float)

    z_med = float(np.nanmedian(z_grid))
    z_grid = np.nan_to_num(z_grid, nan=z_med)
    z_grid = np.flipud(z_grid)
    z_grid = gaussian_filter(z_grid, sigma=0.8)

    esri_export_url = (
        "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export"
        f"?bbox={min_lon},{min_lat},{max_lon},{max_lat}"
        "&bboxSR=4326&imageSR=4326&size=768,768&format=png&f=image"
    )
    try:
        resp_rgb = requests.get(esri_export_url, timeout=25)
        img_pil = Image.open(io.BytesIO(resp_rgb.content)).convert("RGB").resize((grid_n, grid_n), Image.Resampling.LANCZOS)
    except Exception:
        s2_rgb = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(rect)
            .filterDate("2025-01-01", "2026-12-31")
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 25))
            .median()
            .visualize(bands=["B4", "B3", "B2"], min=300, max=2600, gamma=1.2)
        )
        rgb_url = s2_rgb.getThumbURL({"region": rect, "dimensions": f"{grid_n}x{grid_n}", "format": "PNG"})
        resp_rgb = requests.get(rgb_url, timeout=25)
        img_pil = Image.open(io.BytesIO(resp_rgb.content)).convert("RGB").resize((grid_n, grid_n))

    rgb_arr = np.flipud(np.array(img_pil))

    lon_lin = np.linspace(min_lon, max_lon, grid_n)
    lat_lin = np.linspace(min_lat, max_lat, grid_n)
    lon_grid, lat_grid = np.meshgrid(lon_lin, lat_lin)

    return lon_grid, lat_grid, z_grid, rgb_arr


def ekstrak_ring_poligon_atap(geom_dict, lon_c, lat_c, luas_m2):
    if isinstance(geom_dict, dict):
        gtype = geom_dict.get("type")
        coords = geom_dict.get("coordinates")
        if gtype == "Polygon" and coords and len(coords[0]) >= 3:
            return coords[0]
        elif gtype == "MultiPolygon" and coords and coords[0] and len(coords[0][0]) >= 3:
            return coords[0][0]
    sisi_m = max(6.0, min(18.0, np.sqrt(max(luas_m2, 36.0))))
    dlon = (sisi_m * 0.5) / 111320.0
    dlat = (sisi_m * 0.5) / 110574.0
    return [
        [lon_c - dlon, lat_c - dlat],
        [lon_c + dlon, lat_c - dlat],
        [lon_c + dlon, lat_c + dlat],
        [lon_c - dlon, lat_c + dlat],
        [lon_c - dlon, lat_c - dlat]
    ]


# ==============================================================================
# 5. FUNGSI PEMBUATAN GAMBAR PETA & GRAFIK UNTUK LAPORAN WORD (.DOCX)
# ==============================================================================
def buat_peta_situasi_2d_png(lon_grid, lat_grid, rgb_arr, active_coords, df_bldg, rad_semp):
    fig, ax = plt.subplots(figsize=(8.0, 6.0), dpi=300)
    extent = [float(lon_grid[0, 0]), float(lon_grid[0, -1]), float(lat_grid[0, 0]), float(lat_grid[-1, 0])]
    ax.imshow(np.flipud(rgb_arr), extent=extent, aspect="auto")

    try:
        line_geom = LineString(active_coords)
        gdf_riv = gpd.GeoDataFrame(geometry=[line_geom], crs="EPSG:4326").to_crs(epsg=3857)
        buf_150 = gdf_riv.buffer(RADIUS_SKRINING_M).to_crs(epsg=4326)
        buf_semp = gdf_riv.buffer(rad_semp).to_crs(epsg=4326)

        buf_150.plot(ax=ax, facecolor="#38bdf8", edgecolor="#0284c7", alpha=0.14, linewidth=1.2, linestyle="--")
        buf_semp.plot(ax=ax, facecolor="#f59e0b", edgecolor="#fbbf24", alpha=0.35, linewidth=1.5)
    except Exception:
        pass

    r_lons = [c[0] for c in active_coords]
    r_lats = [c[1] for c in active_coords]
    ax.plot(r_lons, r_lats, color="#00ffff", linewidth=2.5, label="Alur Sungai Survei")
    ax.scatter([r_lons[0]], [r_lats[0]], color="#0284c7", edgecolor="white", s=70, zorder=6, label="Titik Hulu (STA 0+000)")
    ax.scatter([r_lons[-1]], [r_lats[-1]], color="#dc2626", edgecolor="white", s=70, zorder=6, label="Titik Hilir")

    if df_bldg is not None and not df_bldg.empty:
        aman_df = df_bldg[df_bldg["_warna"] == "BIRU"]
        oranye_df = df_bldg[df_bldg["_warna"] == "ORANYE"]
        merah_df = df_bldg[df_bldg["_warna"] == "MERAH"]

        if not aman_df.empty:
            ax.scatter(aman_df["Longitude"], aman_df["Latitude"], c="#38bdf8", edgecolors="#1e3a8a", s=16, alpha=0.85, zorder=4, label=f"Bangunan Aman ({len(aman_df)})")
        if not oranye_df.empty:
            ax.scatter(oranye_df["Longitude"], oranye_df["Latitude"], c="#f97316", edgecolors="#fef08a", s=28, alpha=0.95, zorder=5, label=f"Terdampak Ringan ({len(oranye_df)})")
        if not merah_df.empty:
            ax.scatter(merah_df["Longitude"], merah_df["Latitude"], c="#ef4444", edgecolors="#ffff00", s=34, alpha=0.98, zorder=6, label=f"Terdampak Tinggi ({len(merah_df)})")

    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.set_title(f"Peta Situasi Koridor 150m & Sempadan {rad_semp}m (Permen PUPR 28/2015)", fontsize=10.5, fontweight="bold", pad=10)
    ax.set_xlabel("Bujur (Longitude)", fontsize=8.5)
    ax.set_ylabel("Lintang (Latitude)", fontsize=8.5)
    ax.tick_params(labelsize=7.5)
    ax.legend(loc="lower left", fontsize=7.2, framealpha=0.92, facecolor="white")
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=300)
    plt.close(fig)
    buf.seek(0)
    return buf


def buat_peta_medan_3d_png(lon_grid, lat_grid, z_grid, rgb_arr, active_coords, df_bldg, eksagerasi=1.1, meluap=False):
    fig = plt.figure(figsize=(8.0, 5.6), dpi=300)
    ax = fig.add_subplot(111, projection="3d")

    step = 2
    lg = lon_grid[::step, ::step]
    lt = lat_grid[::step, ::step]
    zg = z_grid[::step, ::step]
    fc = rgb_arr[::step, ::step] / 255.0

    ax.plot_surface(
        lg, lt, zg,
        facecolors=fc,
        rstride=1, cstride=1,
        linewidth=0, antialiased=True, shade=False
    )

    riv_z = []
    for r_lon, r_lat in active_coords:
        ix = int(np.clip(np.argmin(np.abs(lon_grid[0] - r_lon)), 0, z_grid.shape[1] - 1))
        iy = int(np.clip(np.argmin(np.abs(lat_grid[:, 0] - r_lat)), 0, z_grid.shape[0] - 1))
        riv_z.append(float(z_grid[iy, ix]) + 0.8)

    riv_color = "#e11d48" if meluap else "#00ffff"
    ax.plot(
        [c[0] for c in active_coords],
        [c[1] for c in active_coords],
        riv_z,
        color=riv_color, linewidth=2.6, zorder=10,
        label="Alur Sungai (Meluap)" if meluap else "Alur Sungai (Normal)"
    )

    if df_bldg is not None and not df_bldg.empty:
        terdampak = df_bldg[df_bldg["_warna"].isin(["MERAH", "ORANYE"])]
        if not terdampak.empty:
            bz = []
            for _, rb in terdampak.iterrows():
                ix = int(np.clip(np.argmin(np.abs(lon_grid[0] - rb["Longitude"])), 0, z_grid.shape[1] - 1))
                iy = int(np.clip(np.argmin(np.abs(lat_grid[:, 0] - rb["Latitude"])), 0, z_grid.shape[0] - 1))
                bz.append(float(z_grid[iy, ix]) + 1.2)
            ax.scatter(
                terdampak["Longitude"], terdampak["Latitude"], bz,
                color="#ef4444", edgecolors="white", s=22, zorder=12,
                label=f"Bangunan Terdampak ({len(terdampak)} Unit)"
            )

    z_min, z_max = float(np.nanmin(z_grid)), float(np.nanmax(z_grid))
    z_span = max(z_max - z_min, 10.0)
    ax.set_zlim(z_min, z_min + z_span * (1.8 / max(eksagerasi, 0.8)))
    ax.view_init(elev=38, azim=-55)
    ax.set_title("Model Medan Digital 3D (Copernicus DEM 30m + Citra Satelit)", fontsize=10.5, fontweight="bold", pad=8)
    ax.set_xlabel("Bujur", fontsize=8)
    ax.set_ylabel("Lintang", fontsize=8)
    ax.set_zlabel("Elevasi (mdpl)", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.legend(loc="upper left", fontsize=7.5)
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=300)
    plt.close(fig)
    buf.seek(0)
    return buf


def buat_grafik_penampang_melintang(bentuk, b_w, h_b, h_air_sekarang, h_air_maks):
    fig, ax = plt.subplots(figsize=(7.5, 3.6), dpi=300)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")

    h_total_plot = max(h_b * 1.25, h_air_maks * 1.15, 1.0)
    h_air_clip = min(h_air_sekarang, h_total_plot)

    if bentuk == "Gorong-Gorong / Pipa Bulat":
        R = max(b_w, h_b) / 2.0
        theta = np.linspace(0, 2 * np.pi, 300)
        x_circ = R * np.cos(theta)
        y_circ = R + R * np.sin(theta)
        ax.plot(x_circ, y_circ, color="#1e293b", linewidth=2.2)

        y_fill = np.linspace(0, min(h_air_sekarang, 2 * R), 150)
        for yv in y_fill:
            dx = np.sqrt(max(0.0, R ** 2 - (yv - R) ** 2))
            ax.plot([-dx, dx], [yv, yv], color="#2b8cbe", linewidth=2.2, alpha=0.85)
        x_lim = R * 1.35
        y_lim = 2 * R * 1.12
    elif bentuk == "Trapesium Alami (Talud 1:1)":
        m = 1.0
        x_sal = [-(b_w / 2 + m * h_b), -b_w / 2, b_w / 2, (b_w / 2 + m * h_b)]
        y_sal = [h_b, 0, 0, h_b]
        ax.plot(x_sal, y_sal, color="#1e293b", linewidth=2.5, label="Profil Palung Eksisting")

        if h_air_clip > 0:
            x_air = [-(b_w / 2 + m * h_air_clip), -b_w / 2, b_w / 2, (b_w / 2 + m * h_air_clip)]
            y_air = [h_air_clip, 0, 0, h_air_clip]
            ax.fill(x_air, y_air, color="#2b8cbe", alpha=0.88)
        x_lim = (b_w / 2 + m * h_total_plot) * 1.15
        y_lim = h_total_plot
    else:  # Persegi Beton
        x_sal = [-b_w / 2, -b_w / 2, b_w / 2, b_w / 2]
        y_sal = [h_b, 0, 0, h_b]
        ax.plot(x_sal, y_sal, color="#1e293b", linewidth=2.5)
        if h_air_clip > 0:
            ax.fill([-b_w / 2, -b_w / 2, b_w / 2, b_w / 2], [h_air_clip, 0, 0, h_air_clip], color="#2b8cbe", alpha=0.88)
        x_lim = (b_w / 2) * 1.45
        y_lim = h_total_plot

    ax.axhline(h_b, color="#dc2626", linestyle="--", linewidth=1.3)
    ax.text(x_lim * 0.92, h_b + (y_lim * 0.02), f"Tinggi Tebing Kritis: {h_b:.2f} m", color="#dc2626", fontsize=8, ha="right", fontweight="bold")

    h_avg = round(h_air_clip * 0.85, 2)
    if h_avg > 0:
        ax.axhline(h_avg, color="#16a34a", linestyle="-.", linewidth=1.1)
        ax.text(-x_lim * 0.92, h_avg + (y_lim * 0.02), f"Rata-rata: {h_avg:.2f} m", color="#16a34a", fontsize=8, ha="left")

    ax.set_xlim(-x_lim, x_lim)
    ax.set_ylim(0, y_lim)
    ax.set_title("Penampang Melintang Saluran (Cross Section)", fontsize=11, fontweight="bold", color="#0f172a", pad=10)
    ax.set_xlabel("Lebar Saluran (m)", fontsize=8.5, color="#475569")
    ax.set_ylabel("Tinggi Muka Air (m)", fontsize=8.5, color="#475569")
    ax.grid(True, linestyle=":", alpha=0.5, color="#cbd5e1")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(labelsize=8, colors="#475569")
    plt.tight_layout()
    return fig


def buat_grafik_profil_memanjang(prof_dist, prof_elev):
    fig_p, ax_p = plt.subplots(figsize=(8.0, 3.2), dpi=300)
    ax_p.plot(prof_dist, prof_elev, marker="o", markersize=4, color="#0284c7", linewidth=2, label="Elevasi Dasar Lembah (DEM)")
    ax_p.fill_between(prof_dist, prof_elev, min(prof_elev) - 2, color="#38bdf8", alpha=0.2)
    ax_p.set_title("Profil Memanjang Sungai dari Hulu ke Hilir (Long Section)", fontsize=10.5, fontweight="bold", color="#0f172a")
    ax_p.set_xlabel("Jarak Hulu ke Hilir (m)", fontsize=8.5)
    ax_p.set_ylabel("Elevasi (mdpl)", fontsize=8.5)
    ax_p.grid(True, linestyle="--", alpha=0.4)
    ax_p.tick_params(labelsize=8)
    ax_p.legend(loc="upper right", fontsize=8)
    plt.tight_layout()
    return fig_p


# ==============================================================================
# 6. FUNGSI PEMBUATAN DOKUMEN LAPORAN WORD (.DOCX) — STRUKTUR BAB I–IV LENGKAP
# ==============================================================================
def set_cell_shading(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)


def set_table_borders(table, color="CBD5E1", sz="4"):
    tblPr = table._tbl.tblPr
    borders = parse_xml(f'''
        <w:tblBorders {nsdecls("w")}>
            <w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>
            <w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>
            <w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>
            <w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>
            <w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>
            <w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>
        </w:tblBorders>
    ''')
    tblPr.append(borders)


def tambah_paragraf_narasi(doc, teks, space_after=6, bold_prefix=None):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.size = Pt(10.5)
        rb.font.color.rgb = RGBColor(15, 23, 42)
    r = p.add_run(teks)
    r.font.size = Pt(10.5)
    r.font.color.rgb = RGBColor(30, 41, 59)
    return p


def tambah_kotak_rumus(doc, kode_rumus, judul_rumus, isi_rumus, keterangan_variabel):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl, color="0284C7", sz="6")
    cell = tbl.rows[0].cells[0]
    cell.width = Inches(7.0)
    set_cell_shading(cell, "F8FAFC")
    p = cell.paragraphs[0]
    p.paragraph_format.line_spacing = 1.2
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(5)

    r_title = p.add_run(f"{kode_rumus} — {judul_rumus}\n")
    r_title.bold = True
    r_title.font.size = Pt(9.8)
    r_title.font.color.rgb = RGBColor(3, 105, 161)

    r_eq = p.add_run(f"    {isi_rumus}\n")
    r_eq.bold = True
    r_eq.font.name = "Consolas"
    r_eq.font.size = Pt(10.2)
    r_eq.font.color.rgb = RGBColor(15, 23, 42)

    r_desc = p.add_run(keterangan_variabel)
    r_desc.font.size = Pt(9.0)
    r_desc.font.color.rgb = RGBColor(51, 65, 85)

    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_before = Pt(0)
    p_sp.paragraph_format.space_after = Pt(4)


def tambah_tabel_df(doc, df, col_widths=None, font_size=8.5):
    table = doc.add_table(rows=1, cols=len(df.columns))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(table)

    hdr_cells = table.rows[0].cells
    for idx, col_name in enumerate(df.columns):
        hdr_cells[idx].text = str(col_name)
        set_cell_shading(hdr_cells[idx], "0F172A")
        hdr_cells[idx].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        for p in hdr_cells[idx].paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for r in p.runs:
                r.bold = True
                r.font.size = Pt(font_size)
                r.font.color.rgb = RGBColor(255, 255, 255)
        if col_widths and idx < len(col_widths):
            hdr_cells[idx].width = Inches(col_widths[idx])

    for r_idx, row in df.iterrows():
        row_cells = table.add_row().cells
        bg_hex = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row):
            row_cells[c_idx].text = str(val)
            set_cell_shading(row_cells[c_idx], bg_hex)
            row_cells[c_idx].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            for p in row_cells[c_idx].paragraphs:
                p.paragraph_format.line_spacing = 1.15
                for r in p.runs:
                    r.font.size = Pt(font_size)
                    r.font.color.rgb = RGBColor(15, 23, 42)
            if col_widths and c_idx < len(col_widths):
                row_cells[c_idx].width = Inches(col_widths[c_idx])

    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_before = Pt(0)
    p_sp.paragraph_format.space_after = Pt(4)
    return table


def generate_laporan_docx_bws(
    status, bws, sumber_alur, active_coords, bentuk_penampang, b_width, h_bank, n_manning,
    radius_sempadan, label_sempadan_pilihan, mode_simulasi,
    q_puncak_simulasi, q_rata_rata_simulasi, intensitas_puncak_bmkg,
    tinggi_air_dalam_saluran, puncak_muka_air_m, jml_rumah_terdampak,
    bmkg_rows_3hari, img_peta_2d_buf, img_peta_3d_buf, img_cross_buf, img_profil_buf
):
    doc = Document()

    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)

    style_normal = doc.styles["Normal"]
    style_normal.font.name = "Calibri"
    style_normal.font.size = Pt(10.5)
    style_normal.font.color.rgb = RGBColor(30, 41, 59)

    # ==========================================================================
    # KOP / HALAMAN JUDUL RINGKAS LAPORAN TEKNIS
    # ==========================================================================
    p_kop = doc.add_paragraph()
    p_kop.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_kop.paragraph_format.space_after = Pt(4)

    r_inst = p_kop.add_run("LAPORAN KAJIAN TEKNIS SURVEI AWAL HIDROLOGI, HIDROLIKA, SEMPADAN & MITIGASI BANJIR\n")
    r_inst.bold = True
    r_inst.font.size = Pt(14.0)
    r_inst.font.color.rgb = RGBColor(2, 132, 199)

    r_sub = p_kop.add_run(f"LOKUS KAJIAN: {LABEL_WILAYAH_TAMPILAN}\n")
    r_sub.bold = True
    r_sub.font.size = Pt(11.5)
    r_sub.font.color.rgb = RGBColor(15, 23, 42)

    r_meta = p_kop.add_run(
        f"Koordinat Pusat Lokus: {LAT_LOKUS:.6f} LU, {LON_LOKUS:.6f} BT | Kode Wilayah BMKG (ADM4): {KODE_DESA_BMKG}\n"
        f"Waktu Pemrosesan & Akuisisi Data Real-Time: {status['waktu_cek']}"
    )
    r_meta.font.size = Pt(9.2)
    r_meta.font.color.rgb = RGBColor(100, 116, 139)

    doc.add_paragraph("_" * 90)

    # ==========================================================================
    # BAB I. PENDAHULUAN (TARGET: MINIMAL 5 HALAMAN)
    # ==========================================================================
    h_bab1 = doc.add_heading("BAB I. PENDAHULUAN", level=1)
    h_bab1.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    doc.add_heading("1.1 Latar Belakang", level=2)
    tambah_paragraf_narasi(
        doc,
        "Perubahan tata guna lahan, peningkatan kepadatan permukiman di sepanjang koridor sungai, serta dinamika variabilitas "
        "iklim ekstrem merupakan faktor utama yang memicu peningkatan debit limpasan permukaan dan kejadian banjir luapan di "
        "kawasan permukiman. Pada sistem Daerah Aliran Sungai (DAS) maupun sub-DAS mikro yang melintasi koridor Desa Dumati hingga "
        "Kelurahan/Desa Talumelito di Kecamatan Telaga Biru, Kabupaten Gorontalo, karakteristik aliran sungai memiliki respons "
        "hidrologis yang cepat terhadap hujan berintensitas tinggi. Ketika permukaan lahan alami yang semula berfungsi sebagai "
        "zona resapan berubah menjadi kawasan terbangun atau lahan pertanian terbuka, koefisien limpasan permukaan meningkat "
        "secara signifikan sehingga sebagian besar volume air hujan langsung mengalir menuju palung sungai dalam waktu singkat."
    )
    tambah_paragraf_narasi(
        doc,
        "Di sisi lain, kapasitas tampung penampang sungai eksisting sering kali mengalami degradasi akibat proses sedimentasi dasar "
        "saluran, pertumbuhan vegetasi liar pada tebing dan bantaran, serta penyempitan lebar efektif palung akibat aktivitas "
        "pemanfaatan ruang di zona sempadan sungai. Apabila debit puncak limpasan yang masuk ke alur sungai melampaui kapasitas "
        "aliran seragam penampang eksisting, maka tinggi muka air akan melewati elevasi tebing kritis dan meluap menggenangi "
        "dataran banjir di sekitarnya. Kondisi ini menimbulkan risiko kerugian material bagi bangunan permukiman, kerusakan "
        "infrastruktur jalan dan drainase lingkungan, serta gangguan aktivitas sosial-ekonomi masyarakat setempat."
    )
    tambah_paragraf_narasi(
        doc,
        "Dalam siklus perencanaan pengelolaan sumber daya air pada Balai Wilayah Sungai (BWS) maupun instansi teknis daerah "
        "(Dinas Pekerjaan Umum dan Penataan Ruang, Badan Penanggulangan Bencana Daerah, serta Bappeda), tahapan survei awal "
        "(reconnaissance survey / studi identifikasi pendahuluan) memegang peranan krusial sebelum pelaksanaan pengukuran "
        "terestris detail (Detailed Engineering Design / DED). Survei awal membutuhkan instrumen analisis yang mampu memetakan "
        "morfometri lembah sungai, menginventarisasi bangunan di dalam koridor rawan banjir dan garis sempadan secara cepat, "
        "serta menghubungkan kondisi kapasitas fisik saluran dengan prakiraan cuaca aktual dari Badan Meteorologi, Klimatologi, "
        "dan Geofisika (BMKG)."
    )
    tambah_paragraf_narasi(
        doc,
        "Pemanfaatan teknologi komputasi awan geospasial melalui Google Earth Engine (GEE) yang dipadukan dengan pemodelan "
        "medan digital tiga dimensi (3D WebGL) dan integrasi API cuaca real-time BMKG memberikan solusi efektif untuk menjawab "
        "kebutuhan skrining awal tersebut. Melalui pendekatan ini, seluruh parameter fisik daerah tangkapan air, profil memanjang "
        "dan melintang sungai, sebaran spasial tapak bangunan dalam radius 150 meter, hingga simulasi tinggi genangan berbasis "
        "Height Above Nearest Drainage (HAND) dapat dievaluasi secara terukur, objektif, dan terdokumentasi secara sistematis."
    )

    doc.add_heading("1.2 Identifikasi Permasalahan Teknis dan Tata Ruang", level=2)
    tambah_paragraf_narasi(
        doc,
        "Berdasarkan kondisi fisik lapangan dan parameter survei pada segmen sungai sepanjang "
        f"{bws['L_m']:.1f} meter di koridor {LABEL_WILAYAH_TAMPILAN}, terdapat empat permasalahan utama yang menjadi dasar "
        "pelaksanaan kajian teknis ini:"
    )
    masalah_list = [
        ("Ketidakseimbangan Kapasitas Saluran terhadap Debit Limpasan: ",
         f"Dengan luas Daerah Tangkapan Air (DTA) efektif sebesar {bws['area_ha']:.2f} Hektare dan nilai koefisien limpasan "
         f"gabungan C = {bws['c_runoff']:.3f}, segmen sungai hanya memiliki kapasitas tampung eksisting sebesar "
         f"{bws['Q_kap']:.2f} m³/detik pada dimensi penampang {bentuk_penampang} (lebar B = {b_width:.2f} m, tinggi tebing "
         f"H = {h_bank:.2f} m, kekasaran Manning n = {n_manning:.3f}). Kondisi ini membuat alur rentan meluap apabila "
         f"intensitas hujan melampaui ambang kritis {bws['I_meluap']:.1f} mm/jam."),
        ("Tekanan Pemanfaatan Ruang di Zona Sempadan Sungai: ",
         f"Hasil deteksi spasial dalam radius skrining {RADIUS_SKRINING_M} meter mengidentifikasi keberadaan "
         f"{bws['jml_total_skrining']} unit bangunan, di mana sebanyak {bws['jml_sempadan']} unit berada di dalam zona "
         f"sempadan sungai {radius_sempadan} meter sesuai ketentuan Peraturan Menteri PUPR Nomor 28/PRT/M/2015. Keberadaan "
         "bangunan di zona sempadan mempersempit ruang gerak air saat debit puncak dan meningkatkan kerentanan terhadap "
         "gerusan tebing maupun genangan langsung."),
        ("Keterbatasan Data Skrining Spasial Terintegrasi antara Cuaca dan Topografi: ",
         "Informasi prakiraan curah hujan dari BMKG sering kali belum diterjemahkan langsung ke dalam besaran debit aliran "
         "(m³/detik), tinggi muka air saluran (tirante), serta daftar koordinat bangunan spesifik yang berpotensi terendam "
         "pada jam-jam tertentu."),
        ("Kebutuhan Dasar Penetapan Prioritas Penanganan Lintas Instansi: ",
         "Diperlukan dokumen baseline teknis yang memuat data kuantitatif terukur untuk menentukan pembagian kewenangan dan "
         "prioritas program antara BWS (normalisasi sungai, perkuatan tebing, penetapan batas sempadan), Dinas PUPR (perbaikan "
         "drainase permukiman dan penertiban perizinan bangunan), BPBD (penetapan ambang peringatan dini dan jalur evakuasi), "
         "serta Bappeda dan Pemerintah Desa (pengendalian tata ruang)." )
    ]
    for pref, desc in masalah_list:
        p = doc.add_paragraph(style="List Bullet")
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.line_spacing = 1.25
        rb = p.add_run(pref)
        rb.bold = True
        rb.font.size = Pt(10.5)
        r = p.add_run(desc)
        r.font.size = Pt(10.5)

    doc.add_heading("1.3 Maksud dan Tujuan Kajian", level=2)
    tambah_paragraf_narasi(
        doc,
        "Maksud dari penyusunan kajian teknis ini adalah menyediakan dokumen evaluasi survei awal hidrologi, hidrolika, dan "
        "inventarisasi spasial sempadan sungai berbasis penginderaan jauh satelit serta pemodelan 3D sebagai bahan pengambilan "
        "keputusan teknis bagi instansi pengelola sumber daya air dan pemerintah daerah. Adapun tujuan spesifik yang dicapai "
        "melalui sistem analisis dan laporan ini meliputi:"
    )
    tujuan_list = [
        "Mengekstraksi parameter morfometri segmen sungai dan Daerah Tangkapan Air (panjang alur, elevasi hulu-hilir, kemiringan memanjang, komposisi tutupan lahan, koefisien limpasan gabungan, dan waktu konsentrasi aliran).",
        "Menghitung kapasitas hidrolis penampang saluran eksisting berdasarkan rumus aliran seragam Manning serta menentukan ambang batas intensitas hujan kritis yang memicu luapan awal ke bantaran.",
        "Mengintegrasikan prakiraan cuaca interval 3-jaman dan peringatan dini Nowcast BMKG selama 72 jam ke depan untuk memproyeksikan hidrograf debit limpasan, elevasi muka air dalam saluran, dan tinggi luapan pada dataran banjir.",
        "Melakukan inventarisasi seluruh tapak bangunan di dalam koridor skrining 150 meter, mengklasifikasikan bangunan yang melanggar garis sempadan sungai (Permen PUPR No. 28/PRT/M/2015), serta memetakan tingkat kerawanan genangan tiap bangunan menggunakan metode Height Above Nearest Drainage (HAND).",
        "Menyusun matriks rencana aksi dan rekomendasi teknis operasional bagi BWS, BPBD, Dinas PUPR, Bappeda, dan Pemerintah Desa dalam rangka mitigasi risiko banjir secara terpadu."
    ]
    for item_t in tujuan_list:
        p = doc.add_paragraph(item_t, style="List Number")
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.line_spacing = 1.25

    doc.add_heading("1.4 Lokasi, Ruang Lingkup Wilayah & Arsitektur Sistem Analisis Web", level=2)
    tambah_paragraf_narasi(
        doc,
        f"Lokasi kajian terletak pada koridor sungai di wilayah {LABEL_WILAYAH_TAMPILAN} dengan titik koordinat tengah pada "
        f"{LAT_LOKUS:.6f} Lintang Utara dan {LON_LOKUS:.6f} Bujur Timur (kode administrasi wilayah BMKG ADM4: {KODE_DESA_BMKG}). "
        f"Segmen sungai yang dianalisis membentang dari titik hulu pada koordinat ({active_coords[0][1]:.6f}, {active_coords[0][0]:.6f}) "
        f"hingga titik hilir pada koordinat ({active_coords[-1][1]:.6f}, {active_coords[-1][0]:.6f}) dengan total panjang "
        f"trase terukur sebesar {bws['L_m']:.1f} meter yang direpresentasikan oleh {len(active_coords)} titik simpul koordinat."
    )
    tambah_paragraf_narasi(
        doc,
        "Ruang lingkup spasial dibagi menjadi tiga zona penyangga (buffer zone) hierarkis: (1) Zona Daerah Tangkapan Air (DTA) "
        f"dengan radius penyangga 500 meter di sekeliling alur sungai seluas {bws['area_ha']:.2f} Hektare untuk perhitungan "
        f"neraca tutupan lahan dan limpasan hujan; (2) Zona Koridor Skrining Banjir dengan radius {RADIUS_SKRINING_M} meter di "
        "kiri dan kanan alur sungai untuk pemodelan elevasi genangan relatif HAND dan sensus tapak bangunan; serta (3) Zona "
        f"Garis Sempadan Sungai selebar {radius_sempadan} meter sesuai kriteria {label_sempadan_pilihan}."
    )
    tambah_paragraf_narasi(
        doc,
        "Secara arsitektural, sistem aplikasi web 'Survei Awal Hidrolika & Koridor Sungai BWS' dibangun menggunakan empat modul "
        "komputasi yang saling terhubung secara otomatis setiap 5 menit (auto-refresh):"
    )

    df_arsitektur = pd.DataFrame([
        ["Modul I", "Akuisisi & Digitasi Trase Sungai", "Input shapefile (.zip), koordinat JSON/teks, digitasi interaktif peta 2D Folium, atau ekstraksi otomatis lembah MERIT Hydro.", "Geometri LineString alur sungai terkalibrasi (WGS84 / EPSG:4326) dan panjang segmen L (m)."],
        ["Modul II", "Komputasi Spasial Google Earth Engine (GEE)", "Pemrosesan awan atas Copernicus DEM GLO-30, ESA WorldCover v200, Google Open Buildings v3, dan algoritma HAND Cumulative Cost.", "Parameter morfometri, komposisi tutupan lahan, kapasitas Manning, dan poligon atap bangunan koridor 150m."],
        ["Modul III", "Integrasi Meteorologi Real-Time BMKG", "Penarikan otomatis API Prakiraan Cuaca 3-jaman (72 jam) untuk ADM4 75.01.10.2010 dan pemantauan XML Nowcast Peringatan Dini Provinsi Gorontalo.", "Proyeksi intensitas hujan (mm/jam), debit limpasan per slot waktu, waktu tiba puncak banjir, dan status siaga."],
        ["Modul IV", "Visualisasi Medan 3D WebGL & Pelaporan", "Mesin render Three.js 60 FPS (medan DEM + citra Esri WorldImagery + massa bangunan 3D + simulasi partikel hujan/aliran) serta generator dokumen .docx.", "Model interaktif 3D lintas waktu BMKG dan laporan teknis lengkap siap ekspose instansi."]
    ], columns=["Modul Sistem", "Nama Komponen", "Mekanisme & Teknologi Pemrosesan", "Keluaran Teknis"])
    tambah_tabel_df(doc, df_arsitektur, col_widths=[0.9, 1.6, 2.5, 2.0], font_size=8.2)

    doc.add_heading("1.5 Sistematika Penyusunan Laporan", level=2)
    tambah_paragraf_narasi(
        doc,
        "Laporan kajian teknis ini disusun ke dalam empat bab utama beserta lampiran data spasial agar mudah dipahami baik "
        "oleh tenaga ahli teknik pengairan, perencana tata ruang, maupun pemangku kebijakan lintas instansi:"
    )
    sistematika_list = [
        ("BAB I. PENDAHULUAN: ", "Menguraikan latar belakang kajian, identifikasi permasalahan hidrologi dan sempadan sungai di koridor Dumati – Talumelito, maksud dan tujuan, ruang lingkup wilayah studi, serta arsitektur sistem pemodelan web."),
        ("BAB II. TINJAUAN PUSTAKA, SUMBER DATA & FORMULASI MATEMATIS: ", "Menjelaskan landasan teori hidrologi dan hidrolika saluran terbuka, spesifikasi seluruh dataset satelit dan API meteorologi yang digunakan, dasar hukum garis sempadan sungai, serta penurunan lengkap delapan persamaan matematis beserta tabel koefisien acuan."),
        ("BAB III. HASIL ANALISIS, PERHITUNGAN HIDROLIKA & DATA LAPANGAN-SATELIT: ", "Memaparkan hasil kuantitatif morfometri dan tutupan lahan, rincian langkah perhitungan matematis berdasarkan data input aktual, visualisasi Peta Situasi 2D, Model Medan Digital 3D, Grafik Penampang Melintang (Cross Section) dan Profil Memanjang (Long Section), analisis sensitivitas hujan ekstrem, jadwal prakiraan BMKG 72 jam, analisis zonasi bangunan, serta matriks solusi teknis lintas instansi."),
        ("BAB IV. KESIMPULAN & LAMPIRAN: ", "Menyajikan rangkuman menyeluruh temuan kajian dari aspek hidrologi, hidrolika, dan tata ruang sempadan, disertai Lampiran inventarisasi koordinat seluruh bangunan di dalam koridor skrining 150 meter.")
    ]
    for pref, desc in sistematika_list:
        p = doc.add_paragraph(style="List Bullet")
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.line_spacing = 1.25
        rb = p.add_run(pref)
        rb.bold = True
        rb.font.size = Pt(10.5)
        r = p.add_run(desc)
        r.font.size = Pt(10.5)

    # ==========================================================================
    # BAB II. TINJAUAN PUSTAKA, SUMBER DATA & FORMULASI MATEMATIS (6–8 HALAMAN)
    # ==========================================================================
    doc.add_page_break()
    h_bab2 = doc.add_heading("BAB II. TINJAUAN PUSTAKA, SUMBER DATA & FORMULASI MATEMATIS", level=1)
    h_bab2.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    doc.add_heading("2.1 Konsep Hidrologi Daerah Tangkapan Air dan Transformasi Hujan-Aliran", level=2)
    tambah_paragraf_narasi(
        doc,
        "Daerah Tangkapan Air (DTA) atau catchment area merupakan suatu kesatuan wilayah topografis yang dibatasi oleh "
        "punggung-punggung bukit atau kontur elevasi tertinggi, di mana seluruh air hujan yang jatuh di atasnya akan mengalir "
        "secara gravitasi menuju jaringan alur sungai yang sama. Dalam kajian hidrologi teknik, proses transformasi dari curah "
        "hujan (rainfall) menjadi debit limpasan permukaan (surface runoff) dipengaruhi oleh dua kelompok parameter utama, "
        "yaitu parameter meteorologis (intensitas hujan, durasi hujan, dan distribusi spasial hujan) serta parameter fisik "
        "karakteristik DTA (luas daerah tangkapan, kemiringan lereng, panjang alur utama, jenis tanah, dan tutupan lahan)."
    )
    tambah_paragraf_narasi(
        doc,
        "Pada kawasan yang mengalami urbanisasi atau pembukaan lahan pertanian, lapisan kedap air (atap bangunan, perkerasan "
        "jalan, dan tanah padat) menghambat proses infiltrasi air ke dalam lapisan tanah bawah permukaan. Akibatnya, proporsi "
        "air hujan yang berubah menjadi limpasan permukaan langsung (direct runoff) meningkat tajam dan mempercepat waktu "
        "konsentrasi aliran menuju titik keluar (outlet) segmen sungai. Untuk DTA berukuran kecil hingga menengah (luas di bawah "
        "5.000 Hektare atau < 50 km²), hubungan antara intensitas curah hujan rencana atau prakiraan dengan debit puncak "
        "banjir direpresentasikan secara akurat menggunakan Metode Rasional sebagaimana diatur dalam Standar Nasional Indonesia "
        "(SNI 2415:2016 tentang Tata Cara Perhitungan Debit Banjir Rencana)."
    )

    doc.add_heading("2.2 Spesifikasi Dataset Satelit, Penginderaan Jauh & API Meteorologi", level=2)
    tambah_paragraf_narasi(
        doc,
        "Seluruh parameter fisik medan, tata guna lahan, sebaran bangunan, dan kondisi meteorologi dalam sistem ini diekstraksi "
        "dari enam sumber data resmi beresolusi tinggi yang diproses melalui infrastruktur Google Earth Engine dan layanan "
        "data terbuka BMKG. Rincian spesifikasi teknis masing-masing sumber data disajikan pada Tabel 2.1 dan uraian sub-bab berikut:"
    )

    df_satelit = pd.DataFrame([
        [
            "Copernicus DEM GLO-30",
            "European Space Agency (ESA) / Airbus",
            "30 meter (1 arc-second), di-resample bicubic ke 10 m",
            "Model Elevasi Digital global berbasis radar interferometri (TanDEM-X). Digunakan untuk mengekstraksi elevasi titik hulu dan hilir, profil memanjang sungai (Long Section), kemiringan lembah (S), serta permukaan medan 3D."
        ],
        [
            "ESA WorldCover v200",
            "European Space Agency (ESA)",
            "10 meter (Multi-sensor Sentinel-1 & Sentinel-2)",
            "Peta tutupan lahan global 11 kelas (hutan/pohon kelas 10, semak kelas 20, padang rumput kelas 30, lahan pertanian kelas 40, kawasan terbangun kelas 50, badan air kelas 80). Digunakan untuk menghitung koefisien limpasan gabungan (C) dan luas genangan per jenis lahan."
        ],
        [
            "Google Open Buildings v3",
            "Google Research (AI High-Res Satellite)",
            "Poligon tapak atap bangunan (resolusi ~50 cm)",
            "Dataset vektor poligon tapak bangunan hasil deteksi kecerdasan buatan pada citra satelit resolusi sangat tinggi. Digunakan untuk menghitung luas atap (m²), jarak tegak lurus bangunan ke sungai, pelanggaran sempadan, dan ekstrusi massa bangunan 3D."
        ],
        [
            "MERIT Hydro v1.0.1",
            "University of Tokyo (Yamazaki et al.)",
            "90 meter (3 arc-second)",
            "Dataset hidrografi global yang menyediakan lapisan arah aliran (flow direction), akumulasi aliran hulu (UPA), dan indeks elevasi relatif di atas jaringan drainase (HAND) sebagai opsi pembanding lembah alami otomatis."
        ],
        [
            "Esri WorldImagery & Sentinel-2 SR",
            "Esri / Maxar / Copernicus Sentinel-2",
            "0,5 – 1,0 meter (Esri) / 10 meter (Sentinel-2)",
            "Citra satelit optik resolusi tinggi sebagai peta dasar situasi 2D dan tekstur permukaan foto-realistik pada kanvas pemodelan medan tiga dimensi (3D WebGL)."
        ],
        [
            "API Prakiraan Cuaca & Nowcast BMKG",
            "Badan Meteorologi, Klimatologi, dan Geofisika",
            "Level Desa/Kelurahan (ADM4: 75.01.10.2010), interval 3 jam",
            "Menyediakan data prakiraan curah hujan 3-jaman (tp), deskripsi cuaca, suhu udara, kelembapan relatif (RH) untuk 72 jam ke depan, serta umpan XML Nowcast peringatan dini cuaca ekstrem Provinsi Gorontalo."
        ]
    ], columns=["Nama Dataset / Sumber", "Penyedia Resmi", "Resolusi Spasial / Temporal", "Peran & Kegunaan dalam Analisis"])
    tambah_tabel_df(doc, df_satelit, col_widths=[1.45, 1.35, 1.45, 2.75], font_size=8.0)

    tambah_paragraf_narasi(
        doc,
        "Penggunaan kombinasi multi-sensor tersebut memastikan bahwa analisis tidak hanya bergantung pada satu sumber data "
        "tunggal. Ketika kepadatan tutupan awan memengaruhi citra optik Sentinel-2, lapisan radar pada Copernicus DEM GLO-30 "
        "dan ESA WorldCover v200 (yang mengintegrasikan radar Sentinel-1 C-band) tetap memberikan informasi topografi dan "
        "klasifikasi tutupan lahan secara konsisten. Selain itu, apabila pada segmen pedesaan tertentu terdapat bangunan "
        "kecil yang belum terpetakan di Google Open Buildings v3, sistem secara otomatis melengkapi inventarisasi melalui "
        "ekstraksi piksel kelas terbangun (kelas 50) dari ESA WorldCover v200.",
        bold_prefix="Keunggulan Integrasi Multi-Sensor: "
    )

    doc.add_heading("2.3 Landasan Regulasi Garis Sempadan Sungai (Permen PUPR No. 28/PRT/M/2015)", level=2)
    tambah_paragraf_narasi(
        doc,
        "Penetapan garis sempadan sungai merupakan instrumen pengendalian ruang yang wajib diterapkan untuk melindungi fungsi "
        "palung sungai dari gangguan aktivitas manusia serta melindungi masyarakat dari bahaya daya rusak air. Berdasarkan "
        "Peraturan Menteri Pekerjaan Umum dan Perumahan Rakyat Nomor 28/PRT/M/2015 tentang Penetapan Garis Sempadan Sungai "
        "dan Garis Sempadan Danau, lebar minimum garis sempadan ditentukan berdasarkan status kawasan (perkotaan atau luar "
        "perkotaan), keberadaan tanggul banjir, serta kedalaman palung sungai:"
    )

    df_regulasi = pd.DataFrame([
        ["Sungai Tidak Bertanggul di Kawasan Perkotaan", "Kedalaman palung sungai ≤ 3 meter", "Minimal 10 meter dari tepi palung sungai", "Pasal 5 ayat (1) huruf a"],
        ["Sungai Tidak Bertanggul di Kawasan Perkotaan", "Kedalaman palung sungai > 3 m s.d. 20 m", "Minimal 15 meter dari tepi palung sungai", "Pasal 5 ayat (1) huruf b"],
        ["Sungai Tidak Bertanggul di Kawasan Perkotaan", "Kedalaman palung sungai > 20 meter", "Minimal 30 meter dari tepi palung sungai", "Pasal 5 ayat (1) huruf c"],
        ["Sungai Tidak Bertanggul di Luar Perkotaan", "Sungai besar (Luas DAS > 500 km²)", "Minimal 100 meter dari tepi palung sungai", "Pasal 6 ayat (1) huruf a"],
        ["Sungai Tidak Bertanggul di Luar Perkotaan", "Anak sungai (Luas DAS ≤ 500 km²)", "Minimal 50 meter dari tepi palung sungai", "Pasal 6 ayat (1) huruf b"],
        ["Sungai Bertanggul di Kawasan Perkotaan", "Seluruh kedalaman alur bertanggul", "Minimal 3 meter dari tepi luar kaki tanggul", "Pasal 7 huruf a"],
        ["Sungai Bertanggul di Luar Kawasan Perkotaan", "Seluruh kedalaman alur bertanggul", "Minimal 5 meter dari tepi luar kaki tanggul", "Pasal 7 huruf b"],
    ], columns=["Tipologi Sungai & Kawasan", "Kriteria Fisik / Kedalaman", "Lebar Minimum Sempadan", "Dasar Hukum"])
    tambah_tabel_df(doc, df_regulasi, col_widths=[2.0, 1.7, 1.9, 1.4], font_size=8.0)

    doc.add_heading("2.4 Formulasi Matematis Hidrologi, Hidrolika & Pemodelan Genangan", level=2)
    tambah_paragraf_narasi(
        doc,
        "Seluruh proses perhitungan kuantitatif di dalam sistem ini dijalankan melalui delapan tahapan persamaan matematis "
        "berantai yang mencakup analisis hidrologi DTA, hidraulika aliran terbuka, hingga pemodelan elevasi genangan spasial."
    )

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.1)",
        "Pembobotan Koefisien Limpasan Permukaan Gabungan (Composite Runoff Coefficient)",
        "C = [ (A_hutan × C_hutan) + (A_terbuka × C_terbuka) + (A_terbangun × C_terbangun) + (A_lain × C_lain) ] / A_total",
        "Keterangan Variabel:\n"
        "• C           = Koefisien limpasan permukaan gabungan DTA (tanpa satuan, rentang 0,00 – 1,00)\n"
        "• A_hutan     = Luas tutupan vegetasi pohon/hutan kelas 10 (m² atau Ha), bobot C_hutan = 0,25\n"
        "• A_terbuka   = Luas semak, padang rumput, & lahan pertanian kelas 30–40 (m² atau Ha), bobot C_terbuka = 0,55\n"
        "• A_terbangun = Luas permukaan kedap air/permukiman kelas 50 (m² atau Ha), bobot C_terbangun = 0,85\n"
        "• A_lain      = Luas kelas tutupan lahan lainnya (m² atau Ha), bobot C_lain = 0,45\n"
        "• A_total     = Total luas Daerah Tangkapan Air efektif koridor sungai (m² atau Ha)"
    )

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.2)",
        "Kemiringan Memanjang Rata-Rata Saluran (Longitudinal Channel Slope)",
        "S = | Z_hulu - Z_hilir | / L",
        "Keterangan Variabel:\n"
        "• S      = Kemiringan memanjang rata-rata dasar lembah/saluran (m/m, batas minimum hidraulis 0,0005)\n"
        "• Z_hulu = Elevasi titik awal segmen sungai di bagian hulu berdasarkan Copernicus DEM (mdpl)\n"
        "• Z_hilir= Elevasi titik akhir segmen sungai di bagian hilir berdasarkan Copernicus DEM (mdpl)\n"
        "• L      = Panjang lintasan alur sungai terukur dari titik hulu ke hilir (meter)"
    )

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.3)",
        "Waktu Konsentrasi Aliran (Kirpich Formula) dan Waktu Puncak Hidrograf (Tp)",
        "Tc = 0,0195 × (L ^ 0,77) × (S ^ -0,385)      |      Tp = 0,60 × Tc",
        "Keterangan Variabel:\n"
        "• Tc = Waktu konsentrasi, yakni waktu tempuh air dari titik terjauh di DTA menuju outlet segmen (menit)\n"
        "• Tp = Waktu puncak hidrograf satuan sejak dimulainya hujan efektif (menit)\n"
        "• L  = Panjang lintasan aliran utama dari hulu ke hilir (meter)\n"
        "• S  = Kemiringan memanjang rata-rata saluran (m/m)"
    )

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.4)",
        "Debit Puncak Limpasan Permukaan — Metode Rasional (SNI 2415:2016)",
        "Q_limp = 0,00278 × C × I × A",
        "Keterangan Variabel:\n"
        "• Q_limp = Debit puncak limpasan permukaan yang masuk ke segmen sungai (m³/detik)\n"
        "• 0,00278= Faktor konversi satuan dari (mm/jam × Hektare) ke satuan debit (m³/detik)\n"
        "• C      = Koefisien limpasan gabungan DTA dari Persamaan (2.1)\n"
        "• I      = Intensitas curah hujan efektif hasil prakiraan BMKG atau skenario uji (mm/jam)\n"
        "• A      = Luas Daerah Tangkapan Air efektif koridor sungai (Hektare)"
    )

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.5)",
        "Geometri Basah & Kapasitas Aliran Seragam Penampang — Rumus Manning",
        "R = A_ch / P_wet      |      V = (1 / n) × (R ^ 2/3) × (S ^ 1/2)      |      Q_kap = A_ch × V",
        "Keterangan Geometri Berdasarkan Tipologi Penampang:\n"
        "1. Trapesium Alami (Talud m = 1:1) : A_ch = (B + m·H)·H  ;  P_wet = B + 2·H·√(1 + m²)\n"
        "2. Persegi Beton / Pasangan Batu   : A_ch = B × H          ;  P_wet = B + (2 × H)\n"
        "3. Gorong-Gorong / Pipa Bulat (D)  : A_ch = 0,25 × π × D²  ;  P_wet = π × D\n"
        "Dimana: B = lebar dasar (m), H = tinggi tebing kritis (m), n = koefisien kekasaran Manning (s/m^(1/3)),\n"
        "A_ch = luas penampang basah penuh (m²), P_wet = keliling basah (m), R = jari-jari hidraulis (m), V = kecepatan aliran (m/dtk)."
    )

    df_manning = pd.DataFrame([
        ["Saluran beton halus / pasangan batu plester rapi", "0,012 – 0,015", "Kapasitas hidraulis tinggi, hambatan gesek dinding minimal"],
        ["Saluran pasangan batu kali dengan adukan semen", "0,020 – 0,025", "Kondisi normal saluran drainase perkotaan terawat"],
        ["Saluran tanah lurus, bersih, baru digali", "0,025 – 0,030", "Saluran alami tanpa vegetasi lebat atau endapan batu"],
        ["Sungai alami berkelok ringan dengan sedimen & rumput", "0,040 – 0,050", "Kondisi umum sungai kecil-menengah di kawasan permukiman/pertanian"],
        ["Sungai alami dengan semak lebat, batu besar & sedimentasi", "0,055 – 0,080", "Hambatan aliran tinggi, memperbesar tinggi muka air secara signifikan"],
    ], columns=["Kondisi Fisik Permukaan Saluran", "Rentang Nilai n", "Karakteristik Hidraulis"])
    tambah_tabel_df(doc, df_manning, col_widths=[2.6, 1.3, 3.1], font_size=8.0)

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.6)",
        "Ambang Intensitas Hujan Kritis (I_kritis) dan Tinggi Muka Air dalam Palung (Tirante)",
        "I_kritis = Q_kap / (0,00278 × C × A)      |      y_air = H × (Q_limp / Q_kap) ^ 0,60   (jika Q_limp ≤ Q_kap)",
        "Keterangan Variabel:\n"
        "• I_kritis = Batas intensitas curah hujan maksimum yang masih mampu ditampung palung eksisting (mm/jam)\n"
        "• y_air    = Kedalaman aliran air di dalam palung sungai saat kondisi tidak meluap (meter)\n"
        "• H        = Tinggi tebing kritis penampang saluran eksisting (meter)"
    )

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.7)",
        "Debit Luapan (Q_luap) dan Estimasi Tinggi Genangan Bantaran (h_luap)",
        "Q_luap = max(0 ; Q_limp - Q_kap)      |      h_luap = [ (Q_luap × n_bantaran) / (W_dataran × S^0,5) ] ^ 0,60",
        "Keterangan Variabel:\n"
        "• Q_luap     = Kelebihan debit banjir yang melimpas keluar dari tebing sungai ke dataran banjir (m³/detik)\n"
        "• h_luap     = Tinggi luapan air rata-rata di atas elevasi tebing bantaran sungai (meter)\n"
        "• n_bantaran = Koefisien kekasaran Manning dataran banjir bervegetasi/permukiman (ditetapkan 0,060)\n"
        "• W_dataran  = Lebar efektif dataran banjir lembah yang terhubung hidraulis (meter)"
    )

    tambah_kotak_rumus(
        doc,
        "Persamaan (2.8)",
        "Indeks Elevasi Relatif Drainase (HAND), Konektivitas Biaya & Kedalaman Genangan Bangunan",
        "HAND = Z_piksel - Z_sungai_terdekat    |    h_eff(x) = max(0 ; h_luap - [0,45 × (d_sungai / 150)])",
        "Keterangan Variabel:\n"
        "• HAND     = Height Above Nearest Drainage, selisih vertikal antara elevasi tapak bangunan dan dasar sungai terdekat (m)\n"
        "• h_eff(x) = Tinggi muka air efektif setelah memperhitungkan redaman jarak lateral sejauh d_sungai dari alur (m)\n"
        "• Kriteria Terdampak: Bangunan dinyatakan tergenang apabila terhubung secara hidraulis (cumulative hydro-cost ≤ 330)\n"
        "  dan nilai h_eff(x) melampaui ambang kontur efektif lantai bangunan (HAND_eff)."
    )

    # ==========================================================================
    # BAB III. HASIL ANALISIS, PERHITUNGAN HIDROLIKA & DATA LAPANGAN-SATELIT
    # ==========================================================================
    doc.add_page_break()
    h_bab3 = doc.add_heading("BAB III. HASIL ANALISIS, PERHITUNGAN HIDROLIKA & DATA LAPANGAN-SATELIT", level=1)
    h_bab3.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    doc.add_heading("3.1 Hasil Ekstraksi Morfometri Segmen Sungai dan Tutupan Lahan Satelit", level=2)
    tambah_paragraf_narasi(
        doc,
        f"Berdasarkan pemrosesan geospasial pada segmen sungai sepanjang {bws['L_m']:.1f} meter di koridor "
        f"{LABEL_WILAYAH_TAMPILAN} menggunakan sumber alur '{sumber_alur}', diperoleh luas Daerah Tangkapan Air (DTA) "
        f"efektif koridor sebesar {bws['area_ha']:.2f} Hektare ({bws['area_ha']*10000:,.0f} m²). Hasil klasifikasi tutupan "
        f"lahan satelit ESA WorldCover v200 menunjukkan bahwa DTA didominasi oleh tutupan vegetasi pohon/hutan sebesar "
        f"{bws['pct_forest']:.1f}%, lahan pertanian dan area terbuka sebesar {bws['pct_open']:.1f}%, serta kawasan terbangun "
        f"(permukiman dan infrastruktur) sebesar {bws['pct_built']:.1f}%."
    )
    tambah_paragraf_narasi(
        doc,
        f"Hasil ekstraksi profil elevasi dari Copernicus DEM GLO-30 mencatat elevasi dasar lembah pada titik hulu (STA 0+000) "
        f"sebesar {bws['elev_start']:.2f} mdpl dan menurun hingga titik hilir pada elevasi {bws['elev_end']:.2f} mdpl, "
        f"sehingga terdapat beda tinggi vertikal sebesar {abs(bws['elev_start'] - bws['elev_end']):.2f} meter dengan kemiringan "
        f"memanjang rata-rata S = {bws['S_slope']:.5f} m/m. Rekapitulasi lengkap seluruh parameter hasil analisis lapangan "
        "dan satelit disajikan pada Tabel 3.1 berikut:"
    )

    df_param = pd.DataFrame([
        ["Luas Daerah Tangkapan Air (DTA)", f"{bws['area_ha']:.2f} Ha", "Penyangga hidrologis 500 m di sekeliling alur sungai"],
        ["Panjang Segmen Sungai Disurvei (L)", f"{bws['L_m']:.1f} m", f"Direpresentasikan oleh {len(active_coords)} titik simpul koordinat"],
        ["Elevasi Hulu / Elevasi Hilir", f"{bws['elev_start']:.2f} / {bws['elev_end']:.2f} mdpl", f"Beda tinggi vertikal ΔH = {abs(bws['elev_start']-bws['elev_end']):.2f} m"],
        ["Kemiringan Memanjang Rata-rata (S)", f"{bws['S_slope']:.5f} m/m", "Gradien memanjang palung sungai dari hulu ke hilir"],
        ["Komposisi Tutupan Lahan DTA", f"Hutan {bws['pct_forest']:.1f}% | Terbuka {bws['pct_open']:.1f}%", f"Kawasan terbangun / kedap air: {bws['pct_built']:.1f}%"],
        ["Koefisien Limpasan Gabungan (C)", f"{bws['c_runoff']:.3f}", f"{bws['c_runoff']*100:.1f}% air hujan berubah menjadi limpasan permukaan"],
        ["Waktu Konsentrasi Aliran (Tc)", f"{bws['tc_min']:.1f} menit", f"Waktu puncak hidrograf Tp = {0.6*bws['tc_min']:.1f} menit"],
        ["Tipologi & Dimensi Penampang Eksisting", f"{bentuk_penampang}", f"Lebar dasar B = {b_width:.2f} m, Tinggi tebing H = {h_bank:.2f} m, Manning n = {n_manning:.3f}"],
        ["Luas Basah (A_ch) & Jari-Jari Hidraulis (R)", f"{bws['A_ch']:.2f} m² / {bws['R_hyd']:.3f} m", f"Keliling basah penampang penuh P_wet = {bws['P_wet']:.2f} m"],
        ["Kapasitas Palung Eksisting (Q_kap)", f"{bws['Q_kap']:.2f} m³/detik", "Debit maksimum sebelum air meluap melewati tebing kritis"],
        ["Ambang Intensitas Hujan Kritis (I_kritis)", f"{bws['I_meluap']:.1f} mm/jam", "Batas intensitas hujan pemicu luapan awal ke bantaran"],
        ["Debit Puncak & Rata-Rata Simulasi Aktif", f"{q_puncak_simulasi:.2f} / {q_rata_rata_simulasi:.2f} m³/detik", f"Mode evaluasi: {mode_simulasi}"],
        ["Tinggi Muka Air Maksimum (Tirante)", f"{tinggi_air_dalam_saluran:.2f} m", f"Tinggi luapan di atas tebing kritis: +{puncak_muka_air_m:.2f} m"],
        ["Luas Potensi Genangan HAND ≤ 2,0 m", f"{bws['luas_gen_ha']:.2f} Ha", f"Permukiman: {bws['luas_mukim_ha']:.2f} Ha | Pertanian/Sawah: {bws['luas_sawah_ha']:.2f} Ha"],
        ["Inventarisasi Bangunan & Sempadan", f"{bws['jml_total_skrining']} Unit (Koridor 150 m)", f"Dalam sempadan {radius_sempadan} m: {bws['jml_sempadan']} unit | Terdampak luapan: {jml_rumah_terdampak} unit"],
    ], columns=["Parameter Teknis", "Nilai Hasil Analisis", "Keterangan & Interpretasi Fisik"])
    tambah_tabel_df(doc, df_param, col_widths=[2.3, 1.85, 2.85], font_size=8.3)

    doc.add_heading("3.2 Uraian Langkah Perhitungan Matematis (Substitusi Data Aktual)", level=2)
    tambah_paragraf_narasi(
        doc,
        "Untuk menjamin transparansi dan akuntabilitas teknis, berikut disajikan uraian tahap demi tahap substitusi nilai "
        "parameter lapangan dan satelit ke dalam persamaan hidrologi dan hidrolika yang telah ditetapkan pada Bab II:"
    )

    pct_lain = max(0.0, 100.0 - bws["pct_forest"] - bws["pct_open"] - bws["pct_built"])
    tambah_kotak_rumus(
        doc,
        "Langkah 1",
        "Perhitungan Koefisien Limpasan Gabungan (C)",
        f"C = [ ({bws['pct_forest']:.1f} × 0,25) + ({bws['pct_open']:.1f} × 0,55) + ({bws['pct_built']:.1f} × 0,85) + ({pct_lain:.1f} × 0,45) ] / 100 = {bws['c_runoff']:.3f}",
        f"Hasil perhitungan menunjukkan nilai C = {bws['c_runoff']:.3f}, yang berarti setiap 100 mm curah hujan yang jatuh di atas "
        f"DTA seluas {bws['area_ha']:.2f} Ha akan menghasilkan volume limpasan permukaan langsung sebesar {bws['c_runoff']*100:.1f} mm."
    )

    tambah_kotak_rumus(
        doc,
        "Langkah 2",
        "Perhitungan Kemiringan Memanjang (S) dan Waktu Konsentrasi Kirpich (Tc)",
        f"S = | {bws['elev_start']:.2f} - {bws['elev_end']:.2f} | / {bws['L_m']:.1f} = {bws['S_slope']:.5f} m/m\n"
        f"    Tc = 0,0195 × ({bws['L_m']:.1f} ^ 0,77) × ({bws['S_slope']:.5f} ^ -0,385) = {bws['tc_min']:.1f} menit",
        f"Air hujan yang jatuh di bagian hulu DTA memerlukan waktu sekitar {bws['tc_min']:.1f} menit untuk terkonsentrasi di hilir "
        f"segmen, dengan waktu puncak hidrograf banjir (Tp = 0,60 × Tc) terjadi pada menit ke-{0.6*bws['tc_min']:.1f} sejak hujan lebat dimulai."
    )

    tambah_kotak_rumus(
        doc,
        "Langkah 3",
        f"Perhitungan Kapasitas Tampung Penampang Eksisting ({bentuk_penampang})",
        f"A_ch = {bws['A_ch']:.2f} m²  |  P_wet = {bws['P_wet']:.2f} m  |  R = {bws['A_ch']:.2f} / {bws['P_wet']:.2f} = {bws['R_hyd']:.3f} m\n"
        f"    Q_kap = (1 / {n_manning:.3f}) × {bws['A_ch']:.2f} × ({bws['R_hyd']:.3f} ^ 2/3) × ({bws['S_slope']:.5f} ^ 1/2) = {bws['Q_kap']:.2f} m³/detik",
        f"Kapasitas maksimum palung sungai eksisting sebelum air meluap melewati tebing setinggi {h_bank:.2f} meter adalah "
        f"{bws['Q_kap']:.2f} m³/detik dengan kecepatan aliran penuh sebesar {bws['Q_kap']/max(bws['A_ch'], 0.01):.2f} m/detik."
    )

    tambah_kotak_rumus(
        doc,
        "Langkah 4",
        "Perhitungan Ambang Hujan Kritis (I_kritis) dan Debit Puncak Simulasi (Q_limp)",
        f"I_kritis = {bws['Q_kap']:.2f} / (0,00278 × {bws['c_runoff']:.3f} × {bws['area_ha']:.2f}) = {bws['I_meluap']:.1f} mm/jam\n"
        f"    Q_limp (pada I_puncak = {intensitas_puncak_bmkg:.1f} mm/jam) = 0,00278 × {bws['c_runoff']:.3f} × {intensitas_puncak_bmkg:.1f} × {bws['area_ha']:.2f} = {q_puncak_simulasi:.2f} m³/detik",
        f"Perbandingan Q_limp ({q_puncak_simulasi:.2f} m³/dtk) terhadap Q_kap ({bws['Q_kap']:.2f} m³/dtk) menghasilkan "
        + (f"debit luapan Q_luap = {q_puncak_simulasi - bws['Q_kap']:.2f} m³/dtk dengan tinggi luapan bantaran h_luap = +{puncak_muka_air_m:.2f} m."
           if q_puncak_simulasi > bws["Q_kap"]
           else f"kondisi AMAN TERTAMPUNG di dalam palung eksisting dengan tinggi muka air {tinggi_air_dalam_saluran:.2f} m (dari batas tebing {h_bank:.2f} m).")
    )

    doc.add_heading("3.3 Visualisasi Peta Situasi 2D, Model Medan Digital 3D & Profil Saluran", level=2)
    tambah_paragraf_narasi(
        doc,
        "Distribusi spasial koridor skrining 150 meter, batas garis sempadan sungai selebar "
        f"{radius_sempadan} meter, morfologi permukaan lembah 3D, serta profil penampang melintang dan memanjang sungai "
        "ditampilkan pada Gambar 3.1 hingga Gambar 3.4 berikut."
    )

    p_img1 = doc.add_paragraph()
    p_img1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img1.add_run().add_picture(img_peta_2d_buf, width=Inches(6.2))
    p_cap1 = doc.add_paragraph(
        f"Gambar 3.1. Peta situasi koridor skrining 150 m, zona garis sempadan {radius_sempadan} m (arsiran kuning), "
        "dan klasifikasi tingkat kerawanan luapan pada tapak bangunan."
    )
    p_cap1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap1.runs[0].italic = True
    p_cap1.runs[0].font.size = Pt(8.5)

    p_img2 = doc.add_paragraph()
    p_img2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img2.add_run().add_picture(img_peta_3d_buf, width=Inches(6.2))
    p_cap2 = doc.add_paragraph(
        "Gambar 3.2. Model Medan Digital 3D (Copernicus DEM GLO-30 + Citra Satelit) beserta trase sungai dan titik bangunan terdampak."
    )
    p_cap2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap2.runs[0].italic = True
    p_cap2.runs[0].font.size = Pt(8.5)

    doc.add_page_break()
    p_img3 = doc.add_paragraph()
    p_img3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img3.add_run().add_picture(img_cross_buf, width=Inches(6.2))
    p_cap3 = doc.add_paragraph(
        f"Gambar 3.3. Penampang melintang saluran ({bentuk_penampang}, B = {b_width:.2f} m, H = {h_bank:.2f} m) terhadap tinggi muka air simulasi."
    )
    p_cap3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap3.runs[0].italic = True
    p_cap3.runs[0].font.size = Pt(8.5)

    p_img4 = doc.add_paragraph()
    p_img4.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img4.add_run().add_picture(img_profil_buf, width=Inches(6.2))
    p_cap4 = doc.add_paragraph(
        f"Gambar 3.4. Profil memanjang alur sungai (Long Section) sepanjang {bws['L_m']:.1f} m dengan kemiringan rata-rata S = {bws['S_slope']:.5f}."
    )
    p_cap4.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap4.runs[0].italic = True
    p_cap4.runs[0].font.size = Pt(8.5)

    doc.add_heading("3.4 Analisis Sensitivitas Debit Rencana & Prakiraan BMKG 72 Jam", level=2)
    tambah_paragraf_narasi(
        doc,
        "Untuk menguji keandalan kapasitas tampung palung eksisting terhadap berbagai tingkat keparahan curah hujan, "
        "dilakukan simulasi sensitivitas pada empat skenario intensitas hujan rencana mulai dari hujan sedang (15 mm/jam) "
        "hingga hujan badai ekstrem (80 mm/jam) sebagaimana tercantum pada Tabel 3.2. Selanjutnya, Tabel 3.3 menyajikan "
        "proyeksi curah hujan, debit limpasan, dan status hidraulis alur berdasarkan data prakiraan BMKG interval 3-jaman "
        "untuk 72 jam ke depan."
    )
    tambah_tabel_df(doc, bws["df_sim"], col_widths=[1.6, 1.0, 1.1, 0.9, 1.0, 1.4], font_size=8.0)

    df_bmkg_doc = pd.DataFrame(bmkg_rows_3hari).drop(columns=["waktu_iso"], errors="ignore")
    tambah_tabel_df(doc, df_bmkg_doc, col_widths=[1.1, 1.5, 1.0, 1.0, 1.1, 1.3], font_size=7.8)

    doc.add_heading("3.5 Analisis Zonasi Jarak Bangunan & Pelanggaran Garis Sempadan", level=2)
    tambah_paragraf_narasi(
        doc,
        f"Hasil inventarisasi spasial terhadap {bws['jml_total_skrining']} unit bangunan di dalam koridor skrining radius "
        f"{RADIUS_SKRINING_M} meter dikelompokkan ke dalam empat zona jarak lateral terhadap as/tepi alur sungai untuk "
        "menentukan tingkat prioritas penanganan fisik dan pengendalian tata ruang (Tabel 3.4)."
    )

    df_b = bws["df_bldg"]
    if not df_b.empty:
        z1 = df_b[df_b["Jarak Sungai (m)"] <= radius_sempadan]
        z2 = df_b[(df_b["Jarak Sungai (m)"] > radius_sempadan) & (df_b["Jarak Sungai (m)"] <= 50)]
        z3 = df_b[(df_b["Jarak Sungai (m)"] > 50) & (df_b["Jarak Sungai (m)"] <= 100)]
        z4 = df_b[(df_b["Jarak Sungai (m)"] > 100) & (df_b["Jarak Sungai (m)"] <= 150)]

        df_zonasi = pd.DataFrame([
            [f"Zona I: Garis Sempadan (0 – {radius_sempadan} m)", f"{len(z1)} Unit", f"{z1['Luas Atap (m²)'].sum():.1f} m²", "Sangat Kritis — Melanggar batas sempadan Permen PUPR 28/2015; prioritas utama penertiban ruang dan perkuatan tebing."],
            [f"Zona II: Bantaran Dekat ({radius_sempadan} – 50 m)", f"{len(z2)} Unit", f"{z2['Luas Atap (m²)'].sum():.1f} m²", "Tinggi — Terpapar langsung limpasan overtopping apabila debit puncak melampaui kapasitas penampang."],
            ["Zona III: Koridor Menengah (50 – 100 m)", f"{len(z3)} Unit", f"{z3['Luas Atap (m²)'].sum():.1f} m²", "Sedang — Tergenang pada cekungan rendah (HAND < 1,0 m) yang terhubung secara hidraulis ke alur."],
            ["Zona IV: Koridor Luar (100 – 150 m)", f"{len(z4)} Unit", f"{z4['Luas Atap (m²)'].sum():.1f} m²", "Rendah — Relatif aman dari luapan langsung kecuali pada kejadian hujan badai ekstrem."],
            ["TOTAL KORIDOR SKRINING (0 – 150 m)", f"{len(df_b)} Unit", f"{df_b['Luas Atap (m²)'].sum():.1f} m²", f"Total bangunan terdampak pada simulasi aktif: {jml_rumah_terdampak} unit."],
        ], columns=["Klasifikasi Zona Jarak", "Jumlah Bangunan", "Total Luas Atap", "Tingkat Kerawanan & Implikasi Penanganan"])
        tambah_tabel_df(doc, df_zonasi, col_widths=[1.85, 0.95, 1.05, 3.15], font_size=8.1)
    else:
        tambah_paragraf_narasi(doc, "Tidak ditemukan tapak bangunan teridentifikasi di dalam koridor 150 meter pada segmen alur ini.")

    doc.add_heading("3.6 Rekomendasi Teknis dan Solusi Penanganan Lintas Instansi", level=2)
    tambah_paragraf_narasi(
        doc,
        "Berdasarkan temuan kuantitatif mengenai keterbatasan kapasitas penampang eksisting "
        f"(Q_kap = {bws['Q_kap']:.2f} m³/detik terhadap ambang hujan kritis {bws['I_meluap']:.1f} mm/jam), keberadaan "
        f"{bws['jml_sempadan']} unit bangunan di zona sempadan {radius_sempadan} meter, serta proyeksi kerawanan genangan "
        f"pada {jml_rumah_terdampak} unit rumah, dirumuskan matriks solusi teknis dan pembagian kewenangan operasional lintas "
        "instansi untuk jangka pendek (darurat/OP), jangka menengah (perencanaan DED & penataan ruang), dan jangka panjang "
        "(konstruksi pengendalian banjir) pada Tabel 3.5."
    )

    df_solusi_instansi = pd.DataFrame([
        [
            "Balai Wilayah Sungai (BWS) / Dinas PSDA Provinsi",
            "Perencanaan Teknis (SID–DED) & Rekayasa Struktur Pengendali Banjir",
            f"1) Melaksanakan pengukuran terestris detail (Cross Section & Long Section) setiap interval STA 25–50 m menggunakan Total Station/GPS RTK pada koridor sepanjang {bws['L_m']:.0f} m untuk memvalidasi elevasi DEM 30m sebelum tahap DED.\n"
            f"2) Melakukan pelebaran penampang dan perkuatan tebing (revetment/talud pasangan batu atau bronjong) pada titik penyempitan sehingga kapasitas tampung meningkat di atas debit rencana Q25–Q50.\n"
            f"3) Melaksanakan operasi dan pemeliharaan (OP) berkala berupa pengerukan sedimen dasar dan pembersihan vegetasi liar guna menjaga koefisien Manning n ≤ {n_manning:.3f}."
        ],
        [
            "BWS bersama Bappeda & Dinas Pertanahan/Tata Ruang",
            "Penetapan Batas Sempadan & Pengendalian Pemanfaatan Ruang",
            f"1) Melakukan verifikasi lapangan terhadap {bws['jml_sempadan']} unit bangunan yang terdeteksi berada di dalam zona sempadan {radius_sempadan} meter berdasarkan Permen PUPR No. 28/PRT/M/2015 ({label_sempadan_pilihan}).\n"
            "2) Memasang patok fisik batas garis sempadan sungai di kiri-kanan alur serta mengintegrasikan peta zona sempadan dan kawasan rawan banjir ke dalam dokumen RDTR/RTRW Kabupaten Gorontalo."
        ],
        [
            "Dinas PUPR Kabupaten Gorontalo & Satpol PP",
            "Penataan Drainase Permukiman & Pengawasan Perizinan (PBG/IMB)",
            "1) Memperketat penerbitan Persetujuan Bangunan Gedung (PBG) agar tidak ada konstruksi baru yang berdiri di dalam sempadan sungai maupun menutup alur drainase alami.\n"
            "2) Merehabilitasi saluran drainase sekunder/tersier permukiman serta memasang pintu klep otomatis (flap gate) pada muara drainase menuju sungai utama guna mencegah aliran balik (backwater) saat muka air sungai naik."
        ],
        [
            "BPBD Kabupaten Gorontalo & Pemerintah Kecamatan/Desa",
            "Sistem Peringatan Dini (EWS) & Kesiapsiagaan Evakuasi Warga",
            f"1) Menetapkan ambang batas operasional peringatan dini berbasis prakiraan BMKG: Status SIAGA apabila intensitas hujan mencapai ≥ {0.75*bws['I_meluap']:.1f} mm/jam (75% kapasitas) dan Status AWAS/EVAKUASI apabila hujan melebihi {bws['I_meluap']:.1f} mm/jam secara kontinu selama ≥ {bws['tc_min']:.0f} menit.\n"
            f"2) Memprioritaskan sosialisasi jalur evakuasi mandiri dan pemasangan papan duga muka air (peilschaal) di sekitar kelompok {jml_rumah_terdampak} unit bangunan berstatus rawan genangan."
        ],
        [
            "Pemerintah Desa Dumati – Talumelito & Kelompok Masyarakat",
            "Konservasi Lahan Hulu & Pengelolaan Sampah Koridor Sungai",
            f"1) Mempertahankan tutupan vegetasi pohon pada DTA (saat ini {bws['pct_forest']:.1f}%) dan menerapkan sumur resapan atau biopori di kawasan permukiman untuk menekan kenaikan koefisien limpasan (C = {bws['c_runoff']:.3f}).\n"
            "2) Membentuk kelompok masyarakat peduli sungai (KMPS) untuk pengawasan larangan pembuangan sampah padat maupun limbah tebangan ke dalam palung sungai."
        ]
    ], columns=["Instansi / Pemangku Kepentingan", "Fokus Bidang Penanganan", "Program Aksi & Solusi Teknis Terukur"])
    tambah_tabel_df(doc, df_solusi_instansi, col_widths=[1.55, 1.55, 3.9], font_size=8.0)

    # ==========================================================================
    # BAB IV. KESIMPULAN (MERANGKUM SELURUH HASIL KAJIAN)
    # ==========================================================================
    doc.add_page_break()
    h_bab4 = doc.add_heading("BAB IV. KESIMPULAN", level=1)
    h_bab4.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    tambah_paragraf_narasi(
        doc,
        "Berdasarkan seluruh rangkaian akuisisi data penginderaan jauh satelit, integrasi prakiraan cuaca real-time BMKG, "
        "dan pemodelan hidrologi-hidrolika tiga dimensi pada segmen sungai di koridor "
        f"{LABEL_WILAYAH_TAMPILAN}, dapat ditarik kesimpulan menyeluruh sebagai berikut:"
    )

    kesimpulan_items = [
        ("Karakteristik Morfometri dan Hidrologi DTA: ",
         f"Segmen sungai yang disurvei memiliki panjang trase terukur L = {bws['L_m']:.1f} meter dengan elevasi dasar "
         f"lembah menurun dari {bws['elev_start']:.2f} mdpl di hulu menjadi {bws['elev_end']:.2f} mdpl di hilir "
         f"(kemiringan rata-rata S = {bws['S_slope']:.5f} m/m). Daerah Tangkapan Air (DTA) efektif seluas {bws['area_ha']:.2f} Hektare "
         f"memiliki komposisi tutupan hutan {bws['pct_forest']:.1f}%, lahan terbuka/pertanian {bws['pct_open']:.1f}%, dan "
         f"kawasan terbangun {bws['pct_built']:.1f}%, yang menghasilkan koefisien limpasan gabungan C = {bws['c_runoff']:.3f} "
         f"serta waktu konsentrasi aliran Kirpich Tc = {bws['tc_min']:.1f} menit (waktu puncak hidrograf Tp = {0.6*bws['tc_min']:.1f} menit)."),
        ("Kapasitas Hidrolis Penampang Eksisting dan Ambang Kritis: ",
         f"Pada tipologi penampang {bentuk_penampang} (lebar dasar B = {b_width:.2f} m, tinggi tebing H = {h_bank:.2f} m, "
         f"koefisien Manning n = {n_manning:.3f}), luas basah penuh tercatat sebesar {bws['A_ch']:.2f} m² dengan jari-jari "
         f"hidraulis R = {bws['R_hyd']:.3f} m, sehingga kapasitas tampung maksimum palung eksisting adalah "
         f"Q_kap = {bws['Q_kap']:.2f} m³/detik. Palung sungai akan mulai meluap ke dataran banjir apabila terjadi curah hujan "
         f"dengan intensitas melebihi ambang kritis I_kritis = {bws['I_meluap']:.1f} mm/jam."),
        ("Respon Aliran terhadap Prakiraan Cuaca BMKG 72 Jam dan Simulasi Aktif: ",
         f"Evaluasi pada mode '{mode_simulasi}' menghasilkan debit puncak sebesar {q_puncak_simulasi:.2f} m³/detik "
         f"(rata-rata 72 jam: {q_rata_rata_simulasi:.2f} m³/detik) pada intensitas hujan puncak {intensitas_puncak_bmkg:.1f} mm/jam. "
         + (f"Debit puncak tersebut melampaui kapasitas penampang eksisting sehingga memicu potensi luapan setinggi +{puncak_muka_air_m:.2f} m di atas tebing kritis."
            if puncak_muka_air_m > 0
            else f"Debit puncak tersebut masih tertampung di dalam palung eksisting dengan tinggi muka air maksimum {tinggi_air_dalam_saluran:.2f} m dari batas tebing {h_bank:.2f} m.")),
        ("Inventarisasi Bangunan, Pelanggaran Sempadan, dan Kerawanan Genangan: ",
         f"Di dalam koridor skrining radius {RADIUS_SKRINING_M} meter teridentifikasi sebanyak {bws['jml_total_skrining']} unit "
         f"bangunan dengan total luas potensi zona rendah (HAND ≤ 2,0 m) sebesar {bws['luas_gen_ha']:.2f} Hektare. Sebanyak "
         f"{bws['jml_sempadan']} unit bangunan terdeteksi berada di dalam garis sempadan sungai selebar {radius_sempadan} meter "
         f"({label_sempadan_pilihan}), dan sebanyak {jml_rumah_terdampak} unit bangunan berpotensi terdampak genangan luapan "
         "pada skenario simulasi aktif."),
        ("Urgensi Tindak Lanjut Terpadu Lintas Instansi: ",
         "Hasil survei awal ini menjadi dasar prioritas bagi BWS untuk melaksanakan pengukuran terestris detail setiap STA 25–50 m, "
         "normalisasi dan perkuatan tebing pada segmen berkapasitas rendah, penetapan batas sempadan bersama Bappeda dan Dinas PUPR, "
         "serta pengoperasian ambang peringatan dini berbasis curah hujan BMKG oleh BPBD dan Pemerintah Desa.")
    ]
    for pref, desc in kesimpulan_items:
        p = doc.add_paragraph(style="List Number")
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.line_spacing = 1.25
        rb = p.add_run(pref)
        rb.bold = True
        rb.font.size = Pt(10.5)
        r = p.add_run(desc)
        r.font.size = Pt(10.5)

    # ==========================================================================
    # LAMPIRAN: DAFTAR KOORDINAT BANGUNAN KORIDOR 150M
    # ==========================================================================
    doc.add_page_break()
    h_lamp = doc.add_heading("LAMPIRAN. INVENTARISASI DATA SPASIAL & KOORDINAT BANGUNAN KORIDOR 150 METER", level=1)
    h_lamp.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    if not bws["df_bldg"].empty:
        df_lampiran = bws["df_bldg"].drop(columns=["_is_conn", "_warna", "_poly_ring"], errors="ignore")
        tambah_paragraf_narasi(
            doc,
            f"Tabel berikut memuat seluruh data hasil deteksi satelit Google Open Buildings v3 dan ESA WorldCover v200 "
            f"untuk {len(df_lampiran)} unit bangunan yang berada di dalam koridor skrining radius {RADIUS_SKRINING_M} meter "
            "dari alur sungai, diurutkan berdasarkan jarak lateral terdekat menuju palung sungai:"
        )
        tambah_tabel_df(doc, df_lampiran, font_size=7.2)
    else:
        tambah_paragraf_narasi(doc, "Tidak ditemukan bangunan terdeteksi dalam radius 150 meter pada segmen alur ini.")

    out_buf = io.BytesIO()
    doc.save(out_buf)
    out_buf.seek(0)
    return out_buf


# ==============================================================================
# 7. KANVAS 3D INTERAKTIF THREE.JS
# ==============================================================================
def render_kanvas_3d_threejs(
    lon_grid, lat_grid, z_grid, rgb_arr, df_bldg, active_coords,
    eksagerasi=1.1, bmkg_rows_3hari=None, q_kap=1.74,
    intensitas_default=0.0, debit_default=0.0, h_luap_default=0.0,
    initial_slot_idx=0
):
    ny, nx = z_grid.shape
    z_min = float(np.nanmin(z_grid))
    z_max = float(np.nanmax(z_grid))
    z_range = max(z_max - z_min, 1.0)

    min_lon_g, max_lon_g = float(lon_grid[0, 0]), float(lon_grid[0, -1])
    min_lat_g, max_lat_g = float(lat_grid[0, 0]), float(lat_grid[-1, 0])
    span_lon = max(max_lon_g - min_lon_g, 1e-6)
    span_lat = max(max_lat_g - min_lat_g, 1e-6)

    def lonlat_ke_xz(lon_v, lat_v):
        xn = -1.0 + 2.0 * ((lon_v - min_lon_g) / span_lon)
        yn = -1.0 + 2.0 * ((lat_v - min_lat_g) / span_lat)
        return round(float(xn), 5), round(float(-yn), 5)

    x_norm = np.linspace(-1.0, 1.0, nx)
    y_norm = np.linspace(-1.0, 1.0, ny)
    x_mesh, y_mesh = np.meshgrid(x_norm, y_norm)
    z_vis = ((z_grid - z_min) / z_range) * (0.32 * eksagerasi)

    verts = []
    colors = []
    for iy in range(ny):
        for ix in range(nx):
            verts.extend([round(float(x_mesh[iy, ix]), 4), round(float(z_vis[iy, ix]), 4), round(float(-y_mesh[iy, ix]), 4)])
            r, g, b = rgb_arr[iy, ix]
            colors.extend([round(r / 255.0, 3), round(g / 255.0, 3), round(b / 255.0, 3)])

    indices = []
    for iy in range(ny - 1):
        for ix in range(nx - 1):
            a = iy * nx + ix
            b = a + 1
            c = (iy + 1) * nx + ix
            d = c + 1
            indices.extend([a, b, c, b, d, c])

    riv_pts = []
    riv_ix_list, riv_iy_list = [], []
    for r_lon, r_lat in active_coords:
        ix = int(np.clip(np.argmin(np.abs(lon_grid[0] - r_lon)), 0, nx - 1))
        iy = int(np.clip(np.argmin(np.abs(lat_grid[:, 0] - r_lat)), 0, ny - 1))
        riv_ix_list.append(ix)
        riv_iy_list.append(iy)
        riv_pts.append([
            round(float(x_mesh[iy, ix]), 4),
            round(float(z_vis[iy, ix] + 0.0018), 4),
            round(float(-y_mesh[iy, ix]), 4)
        ])

    z_hydro = gaussian_filter(z_grid, sigma=1.6)
    river_mask = np.zeros((ny, nx), dtype=bool)
    for ix_r, iy_r in zip(riv_ix_list, riv_iy_list):
        river_mask[max(0, iy_r - 1):min(ny, iy_r + 2), max(0, ix_r - 1):min(nx, ix_r + 2)] = True

    dz_dy, dz_dx = np.gradient(z_hydro)
    vx = -dz_dx
    vy = -dz_dy
    norm = np.hypot(vx, vy) + 1e-8
    vx /= norm
    vy /= norm

    rng = np.random.default_rng(101)
    n_particles = 520
    n_steps = 40
    px = rng.uniform(5, nx - 6, size=n_particles)
    py = rng.uniform(5, ny - 6, size=n_particles)

    particle_paths = np.zeros((n_particles, n_steps, 3))
    for s in range(n_steps):
        ix = np.clip(np.round(px).astype(int), 0, nx - 1)
        iy = np.clip(np.round(py).astype(int), 0, ny - 1)
        particle_paths[:, s, 0] = np.round(x_mesh[iy, ix], 4)
        particle_paths[:, s, 1] = np.round(z_vis[iy, ix] + 0.004, 4)
        particle_paths[:, s, 2] = np.round(-y_mesh[iy, ix], 4)

        hit = river_mask[iy, ix]
        spd = np.where(hit, 0.35, 1.45)
        px = np.clip(px + vx[iy, ix] * spd, 2, nx - 3)
        py = np.clip(py + vy[iy, ix] * spd, 2, ny - 3)

    bldg_polys_3d = []
    if df_bldg is not None and not df_bldg.empty:
        for _, rb in df_bldg.iterrows():
            ix = int(np.clip(np.argmin(np.abs(lon_grid[0] - rb["Longitude"])), 0, nx - 1))
            iy = int(np.clip(np.argmin(np.abs(lat_grid[:, 0] - rb["Latitude"])), 0, ny - 1))
            ground_y = round(float(z_vis[iy, ix]), 5)
            w_kat = rb.get("_warna", "BIRU")
            col_hex = "#ef4444" if w_kat == "MERAH" else ("#f97316" if w_kat == "ORANYE" else "#ffffff")
            edge_hex = "#991b1b" if w_kat == "MERAH" else ("#9a3412" if w_kat == "ORANYE" else "#334155")

            luas_m2 = float(rb.get("Luas Atap (m²)") or 60.0)
            tinggi_bldg_m = min(7.0, max(3.8, 3.5 + (luas_m2 / 120.0) * 2.0))
            height_3d = round(float((tinggi_bldg_m / z_range) * (0.32 * eksagerasi)), 5)
            height_3d = max(0.011, min(0.028, height_3d))

            ring_ll = rb.get("_poly_ring") or ekstrak_ring_poligon_atap(None, rb["Longitude"], rb["Latitude"], luas_m2)
            pts_xz = [lonlat_ke_xz(pt[0], pt[1]) for pt in ring_ll]
            if len(pts_xz) >= 3:
                bldg_polys_3d.append({
                    "pts": pts_xz,
                    "base_y": ground_y,
                    "h": height_3d,
                    "color": col_hex,
                    "edge": edge_hex
                })

    bmkg_timeline = bmkg_rows_3hari if bmkg_rows_3hari else [
        {"Waktu (WITA)": "Saat Ini", "waktu_iso": "", "Cuaca BMKG": "Normal", "Hujan (mm/jam)": intensitas_default, "Debit (m³/s)": debit_default}
    ]

    scene_payload = {
        "verts": verts,
        "colors": colors,
        "indices": indices,
        "riv_pts": riv_pts,
        "paths": particle_paths.tolist(),
        "bldg_polys": bldg_polys_3d,
        "bmkg": bmkg_timeline,
        "initial_slot": int(initial_slot_idx),
        "q_kap": round(float(q_kap), 2),
        "default_rain": round(float(intensitas_default), 2),
        "default_q": round(float(debit_default), 2),
        "default_luap": round(float(h_luap_default), 2)
    }

    html_code = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        html, body {{
          margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
          background: #ffffff; font-family: 'Segoe UI', Arial, sans-serif;
        }}
        #canvas-wrap {{
          position: relative; width: 100%; height: 700px; background: #ffffff;
          border: 1px solid #e2e8f0; border-radius: 10px; overflow: hidden;
        }}
        #toolbar {{
          position: absolute; top: 12px; left: 12px; z-index: 20;
          display: flex; flex-wrap: wrap; gap: 8px;
        }}
        .btn-sim {{
          background: rgba(255, 255, 255, 0.95);
          border: 1.5px solid #0284c7;
          color: #0f172a;
          font-size: 12px;
          font-weight: 700;
          padding: 7px 12px;
          border-radius: 8px;
          cursor: pointer;
          box-shadow: 0 2px 6px rgba(0,0,0,0.08);
          transition: all 0.15s ease;
        }}
        .btn-sim:hover {{ background: #e0f2fe; }}
        .btn-sim.active {{
          background: #0284c7;
          color: #ffffff;
        }}
        .btn-pause {{ border-color: #64748b; }}
        #hud-status {{
          position: absolute; top: 12px; right: 12px; z-index: 20;
          background: rgba(255, 255, 255, 0.94);
          border: 1px solid #cbd5e1;
          border-radius: 8px;
          padding: 8px 12px;
          font-size: 12px;
          color: #0f172a;
          box-shadow: 0 2px 6px rgba(0,0,0,0.06);
          min-width: 265px;
        }}
        #legend-box {{
          position: absolute; bottom: 48px; right: 12px; z-index: 20;
          background: rgba(255, 255, 255, 0.92);
          border: 1px solid #cbd5e1;
          border-radius: 8px;
          padding: 7px 11px;
          font-size: 11px;
          color: #334155;
        }}
        .leg-item {{ display: flex; align-items: center; gap: 6px; margin: 2px 0; }}
        .dot {{ width: 10px; height: 10px; border-radius: 3px; display: inline-block; }}
        #timeline-bar {{
          position: absolute; bottom: 10px; left: 12px; right: 12px; z-index: 20;
          background: rgba(255, 255, 255, 0.95);
          border: 1px solid #cbd5e1;
          border-radius: 8px;
          padding: 5px 12px;
          display: flex; align-items: center; gap: 10px;
          font-size: 11.5px; color: #0f172a;
        }}
        #bmkg-slider {{ flex: 1; cursor: pointer; }}
      </style>
      <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
      <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
    </head>
    <body>
      <div id="canvas-wrap">
        <div id="toolbar">
          <button id="btn-bmkg" class="btn-sim active">🌦️ Simulasi Prediksi BMKG (Jam Sekarang)</button>
          <button id="btn-loop" class="btn-sim">▶ Simulasi Uji Aliran (Loop Kontinu)</button>
          <button id="btn-pause" class="btn-sim btn-pause">⏸ Jeda</button>
        </div>

        <div id="hud-status">
          <div style="font-weight:800; color:#0284c7; margin-bottom:2px;" id="hud-mode">🌦️ MODE: PREDIKSI BMKG (JAM SEKARANG)</div>
          <div id="hud-time">Jadwal: Memuat jam sekarang...</div>
          <div id="hud-rain">Hujan: 0.0 mm/jam | Debit: 0.00 m³/dtk</div>
          <div id="hud-stat" style="font-weight:700; margin-top:2px;">Status: AMAN</div>
        </div>

        <div id="legend-box">
          <div class="leg-item"><span class="dot" style="background:#0284c7;"></span> Badan Air Sungai (Normal)</div>
          <div class="leg-item"><span class="dot" style="background:#e11d48;"></span> Badan Air Meluap (&gt; Q_kap)</div>
          <div class="leg-item"><span class="dot" style="background:#39ff14;"></span> Aliran Limpasan Permukaan</div>
          <div class="leg-item"><span class="dot" style="background:#ffffff; border:1px solid #334155;"></span> Bangunan 3D Koridor 150m (Aman)</div>
          <div class="leg-item"><span class="dot" style="background:#ef4444;"></span> Bangunan 3D Terdampak Luapan</div>
        </div>

        <div id="timeline-bar">
          <span style="font-weight:700;">Jadwal BMKG:</span>
          <input type="range" id="bmkg-slider" min="0" max="23" value="0" step="1" />
          <span id="slider-label" style="font-weight:700; min-width:165px; text-align:right;">Jam Sekarang</span>
        </div>
      </div>

      <script>
        const DATA = {json.dumps(scene_payload)};
        const container = document.getElementById('canvas-wrap');

        const scene = new THREE.Scene();
        scene.background = new THREE.Color(0xffffff);

        const camera = new THREE.PerspectiveCamera(45, container.clientWidth / container.clientHeight, 0.01, 100);
        camera.position.set(0.0, 1.55, 1.45);

        const renderer = new THREE.WebGLRenderer({{ antialias: true }});
        renderer.setSize(container.clientWidth, container.clientHeight);
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        container.appendChild(renderer.domElement);

        const controls = new THREE.OrbitControls(camera, renderer.domElement);
        controls.enableDamping = true;
        controls.dampingFactor = 0.07;
        controls.enableRotate = true;
        controls.enableZoom = true;
        controls.enablePan = true;
        controls.target.set(0, 0.08, 0);
        controls.update();

        const ambLight = new THREE.AmbientLight(0xffffff, 0.80);
        scene.add(ambLight);
        const dirLight = new THREE.DirectionalLight(0xffffff, 0.55);
        dirLight.position.set(1.5, 3.0, 2.0);
        scene.add(dirLight);

        const terrainGeo = new THREE.BufferGeometry();
        terrainGeo.setAttribute('position', new THREE.Float32BufferAttribute(DATA.verts, 3));
        terrainGeo.setAttribute('color', new THREE.Float32BufferAttribute(DATA.colors, 3));
        terrainGeo.setIndex(DATA.indices);
        terrainGeo.computeVertexNormals();

        const terrainMat = new THREE.MeshLambertMaterial({{
          vertexColors: true,
          side: THREE.DoubleSide
        }});
        const terrainMesh = new THREE.Mesh(terrainGeo, terrainMat);
        scene.add(terrainMesh);

        const rawVectors = DATA.riv_pts.map(p => new THREE.Vector3(p[0], p[1], p[2]));
        const rivCurve = new THREE.CatmullRomCurve3(rawVectors);
        const nSeg = 260;
        const centerPts = rivCurve.getPoints(nSeg);
        const tangents = [];
        for (let i = 0; i <= nSeg; i++) {{
          tangents.push(rivCurve.getTangent(i / nSeg).normalize());
        }}

        const ribbonVerts = new Float32Array((nSeg + 1) * 2 * 3);
        const ribbonIndices = [];
        for (let i = 0; i < nSeg; i++) {{
          const a = i * 2;
          const b = a + 1;
          const c = (i + 1) * 2;
          const d = c + 1;
          ribbonIndices.push(a, b, c, b, d, c);
        }}

        const ribbonGeo = new THREE.BufferGeometry();
        ribbonGeo.setAttribute('position', new THREE.BufferAttribute(ribbonVerts, 3));
        ribbonGeo.setIndex(ribbonIndices);

        const ribbonMat = new THREE.MeshBasicMaterial({{
          color: 0x0284c7,
          transparent: true,
          opacity: 0.90,
          side: THREE.DoubleSide,
          depthWrite: false
        }});
        const waterRibbonMesh = new THREE.Mesh(ribbonGeo, ribbonMat);
        scene.add(waterRibbonMesh);

        let lastHalfW = -1;
        let lastDepthOff = -1;
        function updateWaterRibbonGeometry(halfWidth, depthOffset) {{
          if (Math.abs(halfWidth - lastHalfW) < 0.0001 && Math.abs(depthOffset - lastDepthOff) < 0.0001) {{
            return;
          }}
          lastHalfW = halfWidth;
          lastDepthOff = depthOffset;
          const posArr = ribbonGeo.attributes.position.array;
          for (let i = 0; i <= nSeg; i++) {{
            const pt = centerPts[i];
            const tan = tangents[i];
            let nx = -tan.z;
            let nz = tan.x;
            const len = Math.hypot(nx, nz) || 1.0;
            nx /= len;
            nz /= len;

            const base = i * 6;
            posArr[base]     = pt.x + nx * halfWidth;
            posArr[base + 1] = pt.y + depthOffset;
            posArr[base + 2] = pt.z + nz * halfWidth;
            posArr[base + 3] = pt.x - nx * halfWidth;
            posArr[base + 4] = pt.y + depthOffset;
            posArr[base + 5] = pt.z - nz * halfWidth;
          }}
          ribbonGeo.attributes.position.needsUpdate = true;
        }}
        updateWaterRibbonGeometry(0.0042, 0.0010);

        const huluMesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.011, 12, 12),
          new THREE.MeshBasicMaterial({{ color: 0x0284c7 }})
        );
        huluMesh.position.copy(rawVectors[0]);
        scene.add(huluMesh);

        const hilirMesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.011, 12, 12),
          new THREE.MeshBasicMaterial({{ color: 0xdc2626 }})
        );
        hilirMesh.position.copy(rawVectors[rawVectors.length - 1]);
        scene.add(hilirMesh);

        const paths = DATA.paths;
        const nPart = paths.length;
        const nSteps = paths[0].length;

        const traceVerts = [];
        for (let i = 0; i < nPart; i += 2) {{
          for (let s = 0; s < nSteps - 1; s++) {{
            traceVerts.push(paths[i][s][0], paths[i][s][1], paths[i][s][2]);
            traceVerts.push(paths[i][s+1][0], paths[i][s+1][1], paths[i][s+1][2]);
          }}
        }}
        const traceGeo = new THREE.BufferGeometry();
        traceGeo.setAttribute('position', new THREE.Float32BufferAttribute(traceVerts, 3));
        const traceMat = new THREE.LineBasicMaterial({{ color: 0x16a34a, transparent: true, opacity: 0.42 }});
        const traceLines = new THREE.LineSegments(traceGeo, traceMat);
        scene.add(traceLines);

        const partPositions = new Float32Array(nPart * 3);
        const partOffsets = new Float32Array(nPart);
        for (let i = 0; i < nPart; i++) {{
          partOffsets[i] = Math.random() * nSteps;
          partPositions[i * 3] = paths[i][0][0];
          partPositions[i * 3 + 1] = paths[i][0][1];
          partPositions[i * 3 + 2] = paths[i][0][2];
        }}
        const partGeo = new THREE.BufferGeometry();
        partGeo.setAttribute('position', new THREE.BufferAttribute(partPositions, 3));
        const partMat = new THREE.PointsMaterial({{ color: 0x39ff14, size: 0.014, transparent: true, opacity: 0.95 }});
        const partPoints = new THREE.Points(partGeo, partMat);
        scene.add(partPoints);

        const nRivPart = 85;
        const rivPartPos = new Float32Array(nRivPart * 3);
        const rivPartOffsets = new Float32Array(nRivPart);
        for (let k = 0; k < nRivPart; k++) {{
          rivPartOffsets[k] = k / nRivPart;
        }}
        const rivPartGeo = new THREE.BufferGeometry();
        rivPartGeo.setAttribute('position', new THREE.BufferAttribute(rivPartPos, 3));
        const rivPartPoints = new THREE.Points(
          rivPartGeo,
          new THREE.PointsMaterial({{ color: 0xe0f2fe, size: 0.008 }})
        );
        scene.add(rivPartPoints);

        const maxRain = 450;
        const rainPos = new Float32Array(maxRain * 2 * 3);
        const rainX = new Float32Array(maxRain);
        const rainZ = new Float32Array(maxRain);
        const rainY = new Float32Array(maxRain);
        for (let r = 0; r < maxRain; r++) {{
          rainX[r] = (Math.random() * 1.9) - 0.95;
          rainZ[r] = (Math.random() * 1.9) - 0.95;
          rainY[r] = Math.random() * 0.75;
        }}
        const rainGeo = new THREE.BufferGeometry();
        rainGeo.setAttribute('position', new THREE.BufferAttribute(rainPos, 3));
        const rainLines = new THREE.LineSegments(
          rainGeo,
          new THREE.LineBasicMaterial({{ color: 0x38bdf8, transparent: true, opacity: 0.85 }})
        );
        scene.add(rainLines);

        const bldgGroup = new THREE.Group();
        DATA.bldg_polys.forEach(b => {{
          if (!b.pts || b.pts.length < 3) return;
          const shape = new THREE.Shape();
          shape.moveTo(b.pts[0][0], -b.pts[0][1]);
          for (let i = 1; i < b.pts.length; i++) {{
            shape.lineTo(b.pts[i][0], -b.pts[i][1]);
          }}
          shape.closePath();

          const extrudeGeo = new THREE.ExtrudeGeometry(shape, {{
            depth: b.h,
            bevelEnabled: false
          }});
          extrudeGeo.rotateX(-Math.PI / 2);

          const matBldg = new THREE.MeshLambertMaterial({{
            color: b.color
          }});
          const meshBldg = new THREE.Mesh(extrudeGeo, matBldg);
          meshBldg.position.y = b.base_y - 0.0015;
          bldgGroup.add(meshBldg);

          const edges = new THREE.EdgesGeometry(extrudeGeo);
          const lineEdges = new THREE.LineSegments(
            edges,
            new THREE.LineBasicMaterial({{ color: b.edge }})
          );
          lineEdges.position.y = b.base_y - 0.0015;
          bldgGroup.add(lineEdges);
        }});
        scene.add(bldgGroup);

        let simMode = 'bmkg';
        let isPaused = false;
        let userManualSlider = false;
        let bmkgIdx = Math.min(Math.max(0, DATA.initial_slot), Math.max(0, DATA.bmkg.length - 1));
        let flowClock = 0;
        let baseflowClock = 0;

        const slider = document.getElementById('bmkg-slider');
        const sliderLabel = document.getElementById('slider-label');
        slider.max = Math.max(0, DATA.bmkg.length - 1);
        slider.value = bmkgIdx;

        const btnBmkg = document.getElementById('btn-bmkg');
        const btnLoop = document.getElementById('btn-loop');
        const btnPause = document.getElementById('btn-pause');

        function setActiveBtn(btn) {{
          [btnBmkg, btnLoop, btnPause].forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
        }}

        function getCurrentWitaSlotIndex() {{
          if (!DATA.bmkg || DATA.bmkg.length === 0) return 0;
          const nowUtcMs = Date.now();
          const nowWitaMs = nowUtcMs + (8 * 3600 * 1000);
          let bestIdx = 0;
          for (let i = 0; i < DATA.bmkg.length; i++) {{
            const iso = DATA.bmkg[i].waktu_iso;
            if (!iso) continue;
            const slotMs = Date.parse(iso + 'Z');
            if (!isNaN(slotMs) && slotMs <= nowWitaMs) {{
              bestIdx = i;
            }}
          }}
          return bestIdx;
        }}

        btnBmkg.onclick = () => {{
          simMode = 'bmkg';
          isPaused = false;
          userManualSlider = false;
          bmkgIdx = getCurrentWitaSlotIndex();
          slider.value = bmkgIdx;
          setActiveBtn(btnBmkg);
        }};

        btnLoop.onclick = () => {{
          simMode = 'loop';
          isPaused = false;
          setActiveBtn(btnLoop);
        }};

        btnPause.onclick = () => {{
          isPaused = true;
          setActiveBtn(btnPause);
        }};

        slider.oninput = (e) => {{
          bmkgIdx = parseInt(e.target.value, 10);
          userManualSlider = true;
          simMode = 'bmkg';
          isPaused = false;
          setActiveBtn(btnBmkg);
        }};

        function updateHUDandRiver(rainMm, debitQ, timeText, cuacaText, isNowSlot) {{
          const meluap = debitQ > DATA.q_kap;
          const rasioIsi = Math.min(1.0, debitQ / Math.max(DATA.q_kap, 0.1));

          if (meluap) {{
            ribbonMat.color.setHex(0xe11d48);
            const extraLuap = Math.min(0.0085, (debitQ - DATA.q_kap) * 0.0011);
            updateWaterRibbonGeometry(0.0072 + extraLuap, 0.0032);
          }} else if (rainMm > 0.1) {{
            ribbonMat.color.setHex(0x0ea5e9);
            updateWaterRibbonGeometry(0.0046 + rasioIsi * 0.0022, 0.0012 + rasioIsi * 0.0015);
          }} else {{
            ribbonMat.color.setHex(0x0284c7);
            updateWaterRibbonGeometry(0.0038, 0.0008);
          }}

          const tagJam = isNowSlot ? ' [JAM SEKARANG]' : ' [PRATINJAU MANUAL]';
          document.getElementById('hud-mode').innerText =
            simMode === 'bmkg'
              ? `🌦️ MODE: PREDIKSI BMKG${{tagJam}}`
              : '🔄 MODE: SIMULASI UJI ALIRAN KONTINU';
          document.getElementById('hud-time').innerText = `Jadwal: ${{timeText}} (${{cuacaText}})`;
          document.getElementById('hud-rain').innerText =
            `Hujan: ${{rainMm.toFixed(1)}} mm/jam | Debit: ${{debitQ.toFixed(2)}} m³/dtk`;

          const statEl = document.getElementById('hud-stat');
          if (meluap) {{
            statEl.innerText = `Status: 🚨 MELUAP (Kapasitas ${{DATA.q_kap}} m³/dtk)`;
            statEl.style.color = '#dc2626';
          }} else if (rainMm > 0.1) {{
            statEl.innerText = 'Status: 🌧️ HUJAN & LIMPASAN AKTIF (Tertampung)';
            statEl.style.color = '#d97706';
          }} else {{
            statEl.innerText = 'Status: ☀️ KERING / ALIRAN DASAR NORMAL';
            statEl.style.color = '#16a34a';
          }}
        }}

        let lastTime = performance.now();
        function animate(now) {{
          requestAnimationFrame(animate);
          const dt = Math.min((now - lastTime) / 1000, 0.1);
          lastTime = now;

          controls.update();

          let curRain = DATA.default_rain;
          let curDebit = DATA.default_q;
          let curTime = 'Jam Sekarang';
          let curCuaca = 'Normal';
          let isNowSlot = !userManualSlider;

          if (simMode === 'bmkg' && DATA.bmkg.length > 0) {{
            if (!userManualSlider) {{
              const liveIdx = getCurrentWitaSlotIndex();
              if (liveIdx !== bmkgIdx) {{
                bmkgIdx = liveIdx;
                slider.value = bmkgIdx;
              }}
            }}
            const slot = DATA.bmkg[bmkgIdx];
            curRain = parseFloat(slot['Hujan (mm/jam)'] || 0);
            curDebit = parseFloat(slot['Debit (m³/s)'] || 0);
            curTime = slot['Waktu (WITA)'] || `Slot #${{bmkgIdx + 1}}`;
            curCuaca = slot['Cuaca BMKG'] || '-';
            sliderLabel.innerText = `${{curTime}} • ${{curRain.toFixed(1)}} mm${{isNowSlot ? ' (Kini)' : ''}}`;
          }} else {{
            const slot0 = DATA.bmkg[bmkgIdx] || {{}};
            sliderLabel.innerText = `${{slot0['Waktu (WITA)'] || 'Mode Uji'}}`;
            curRain = Math.max(DATA.default_rain, 12.0);
            curDebit = Math.max(DATA.default_q, 0.85);
            isNowSlot = false;
          }}

          updateHUDandRiver(curRain, curDebit, curTime, curCuaca, isNowSlot);

          const adaHujan = curRain > 0.1;
          partPoints.visible = adaHujan;
          traceLines.visible = adaHujan;

          if (!isPaused) {{
            baseflowClock = (baseflowClock + dt * (0.04 + Math.min(curDebit, 10) * 0.012)) % 1.0;
            const rivArr = rivPartGeo.attributes.position.array;
            for (let k = 0; k < nRivPart; k++) {{
              const u = (baseflowClock + rivPartOffsets[k]) % 1.0;
              const segIdx = Math.min(nSeg, Math.floor(u * nSeg));
              const pt = centerPts[segIdx];
              rivArr[k * 3]     = pt.x;
              rivArr[k * 3 + 1] = pt.y + lastDepthOff + 0.0010;
              rivArr[k * 3 + 2] = pt.z;
            }}
            rivPartGeo.attributes.position.needsUpdate = true;

            if (adaHujan) {{
              flowClock += dt * (6.5 + Math.min(curRain, 50) * 0.22);
              const posArr = partGeo.attributes.position.array;
              for (let i = 0; i < nPart; i++) {{
                const age = (flowClock + partOffsets[i]) % (nSteps - 1);
                const idx0 = Math.floor(age);
                const frac = age - idx0;
                const p0 = paths[i][idx0];
                const p1 = paths[i][idx0 + 1];
                posArr[i * 3] = p0[0] + (p1[0] - p0[0]) * frac;
                posArr[i * 3 + 1] = p0[1] + (p1[1] - p0[1]) * frac;
                posArr[i * 3 + 2] = p0[2] + (p1[2] - p0[2]) * frac;
              }}
              partGeo.attributes.position.needsUpdate = true;
            }}

            const rArr = rainGeo.attributes.position.array;
            const activeDrops = !adaHujan ? 0 : Math.min(maxRain, Math.floor(80 + (curRain / 45) * (maxRain - 80)));
            const fallSpeed = 0.65 + Math.min(curRain, 60) * 0.015;
            for (let r = 0; r < maxRain; r++) {{
              const base = r * 6;
              if (r >= activeDrops) {{
                rArr[base] = rArr[base+1] = rArr[base+2] = 0;
                rArr[base+3] = rArr[base+4] = rArr[base+5] = 0;
              }} else {{
                rainY[r] -= dt * fallSpeed;
                if (rainY[r] < 0.02) rainY[r] = 0.72 + Math.random() * 0.1;
                rArr[base] = rainX[r];
                rArr[base+1] = rainY[r];
                rArr[base+2] = rainZ[r];
                rArr[base+3] = rainX[r] + 0.005;
                rArr[base+4] = Math.max(0.02, rainY[r] - 0.035);
                rArr[base+5] = rainZ[r];
              }}
            }}
            rainGeo.attributes.position.needsUpdate = true;
          }}

          renderer.render(scene, camera);
        }}

        window.addEventListener('resize', () => {{
          camera.aspect = container.clientWidth / container.clientHeight;
          camera.updateProjectionMatrix();
          renderer.setSize(container.clientWidth, container.clientHeight);
        }});

        animate(performance.now());
      </script>
    </body>
    </html>
    """
    components.html(html_code, height=710)


@st.cache_data(ttl=3600)
def analisis_survei_awal_bws(bentuk_pen, b_w, h_b, n_man, rad_semp, coords_tuple, mode_satelit=False):
    coords = list(coords_tuple)
    r_line = ee.Geometry.LineString(coords)

    if mode_satelit:
        roi_sat = r_line.buffer(1200)
        merit = ee.Image("MERIT/Hydro/v1_0_1").clip(roi_sat)
        stream_mask = merit.select("upa").gt(0.25)
        stream_vecs = stream_mask.selfMask().reduceToVectors(
            geometry=roi_sat,
            scale=30,
            geometryType="polygon",
            eightConnected=True,
            maxPixels=1e8
        )
        r_geom_aktif = stream_vecs.geometry()
    else:
        r_geom_aktif = r_line

    catchment = r_geom_aktif.buffer(500)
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

    L_m = max(r_line.length(maxError=1).getInfo(), 50.0)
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

    Q_kap, A_ch, P_wet, R_hyd = hitung_kapasitas_penampang(bentuk_pen, b_w, h_b, n_man, S_slope)
    I_meluap = Q_kap / (0.00278 * c_runoff * area_ha)

    f_corr = r_geom_aktif.buffer(RADIUS_SKRINING_M)
    f_corr_bounds = f_corr.bounds(1)
    raw_hand, eff_hand, conn_mask = hitung_hand_dan_konektivitas_air(dem_c, r_geom_aktif, max_dist_m=RADIUS_SKRINING_M)
    if mode_satelit:
        raw_hand = merit.select("hnd").clip(f_corr).rename("hand")
        eff_hand = raw_hand.rename("eff_hand")

    l_hand_conn = eff_hand.updateMask(conn_mask.gt(0.5))
    sempadan_geom = r_geom_aktif.buffer(rad_semp)
    sempadan_geojson = sempadan_geom.getInfo()

    genangan_mask = l_hand_conn.lte(2.0)
    luas_gen_m2 = area_img.updateMask(genangan_mask).reduceRegion(ee.Reducer.sum(), f_corr, 10).get("area").getInfo() or 0.0
    luas_sawah_m2 = area_img.updateMask(genangan_mask.And(lulc.eq(40))).reduceRegion(ee.Reducer.sum(), f_corr, 10).get("area").getInfo() or 0.0
    luas_mukim_m2 = area_img.updateMask(genangan_mask.And(lulc.eq(50))).reduceRegion(ee.Reducer.sum(), f_corr, 10).get("area").getInfo() or 0.0
    lebar_dataran_banjir_m = max(35.0, min(220.0, luas_gen_m2 / L_m))

    bldgs_raw = ee.FeatureCollection("GOOGLE/Research/open-buildings/v3/polygons").filterBounds(f_corr_bounds)

    def prep_bldg(feat):
        cent = feat.geometry().centroid(1)
        d_sungai = cent.distance(r_geom_aktif, 1)
        return feat.set({"jarak_sungai_m": d_sungai, "_cent": cent, "_roof_geom": feat.geometry()})

    bldgs_150 = bldgs_raw.map(prep_bldg).filter(ee.Filter.lte("jarak_sungai_m", RADIUS_SKRINING_M))
    combo_img = raw_hand.addBands(eff_hand).addBands(conn_mask).unmask(0)

    def to_cent_feat(feat):
        cent = ee.Geometry(feat.get("_cent"))
        c_xy = cent.coordinates()
        in_semp = sempadan_geom.contains(cent, 1)
        return ee.Feature(cent).set({
            "jarak_sungai_m": feat.get("jarak_sungai_m"),
            "lon": c_xy.get(0),
            "lat": c_xy.get(1),
            "luas_bangunan_m2": feat.get("area_in_meters"),
            "in_sempadan": in_semp,
            "roof_geom": feat.get("_roof_geom")
        })

    cent_fc = bldgs_150.map(to_cent_feat)
    sampled_fc = combo_img.reduceRegions(
        collection=cent_fc,
        reducer=ee.Reducer.first(),
        scale=10
    )

    all_bldg_list = sampled_fc.sort("jarak_sungai_m").limit(500).getInfo()
    feats_bldg = all_bldg_list.get("features", [])

    if len(feats_bldg) < 5:
        built_mask = lulc.eq(50).clip(f_corr).selfMask()
        built_vecs = built_mask.reduceToVectors(
            geometry=f_corr,
            scale=10,
            geometryType="centroid",
            eightConnected=True,
            maxPixels=1e7
        )
        def to_esa_feat(feat):
            cent = feat.geometry()
            c_xy = cent.coordinates()
            d_s = cent.distance(r_geom_aktif, 1)
            in_semp = sempadan_geom.contains(cent, 1)
            return ee.Feature(cent).set({
                "jarak_sungai_m": d_s,
                "lon": c_xy.get(0),
                "lat": c_xy.get(1),
                "luas_bangunan_m2": 100.0,
                "in_sempadan": in_semp,
                "roof_geom": None
            })
        esa_fc = combo_img.reduceRegions(
            collection=built_vecs.map(to_esa_feat).filter(ee.Filter.lte("jarak_sungai_m", RADIUS_SKRINING_M)),
            reducer=ee.Reducer.first(),
            scale=10
        )
        merged_fc = sampled_fc.merge(esa_fc).sort("jarak_sungai_m").limit(500)
        all_bldg_list = merged_fc.getInfo()
        feats_bldg = all_bldg_list.get("features", [])

    jml_total_skrining = len(feats_bldg)
    jml_sempadan = sum(1 for f in feats_bldg if f.get("properties", {}).get("in_sempadan"))

    bldg_rows = []
    kolom_sempadan = f"Sempadan {rad_semp}m"
    for idx, feat in enumerate(feats_bldg, start=1):
        p = feat.get("properties", {})
        h_elev = round(float(p.get("hand") or 0.0), 2)
        h_eff = round(float(p.get("eff_hand") or h_elev), 2)
        jarak_m = round(float(p.get("jarak_sungai_m") or 0.0), 1)
        is_conn = float(p.get("conn") or 0.0) > 0.5
        in_s = bool(p.get("in_sempadan"))
        lat_val = round(float(p.get("lat", 0)), 6)
        lon_val = round(float(p.get("lon", 0)), 6)
        luas_val = round(float(p.get("luas_bangunan_m2") or 0.0), 1)
        poly_ring = ekstrak_ring_poligon_atap(p.get("roof_geom"), lon_val, lat_val, luas_val)

        bldg_rows.append({
            "No": idx,
            "Latitude": lat_val,
            "Longitude": lon_val,
            "Jarak Sungai (m)": jarak_m,
            "Elevasi HAND (m)": h_elev,
            "Ambang Kontur Efektif (m)": h_eff,
            "Luas Atap (m²)": luas_val,
            kolom_sempadan: "YA (Melanggar)" if in_s else "Tidak",
            "_is_conn": is_conn,
            "_poly_ring": poly_ring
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
        tinggi_gen = hitung_tinggi_luapan_hidraulis(Q_luap_eks, S_slope, lebar_dataran_banjir_m)

        unit_kena_sken = 0
        if tinggi_gen > 0:
            for r_b in bldg_rows:
                redaman_j = (r_b["Jarak Sungai (m)"] / float(RADIUS_SKRINING_M)) * 0.45
                air_eff = max(0.0, tinggi_gen - redaman_j)
                if r_b["_is_conn"] and air_eff > r_b["Ambang Kontur Efektif (m)"]:
                    unit_kena_sken += 1

        ket_eks = "AMAN" if Q_luap_eks == 0 else ("BANJIR MERENDAM BANTARAN" if tinggi_gen >= 0.8 else "WASPADA (Meluap ke bantaran)")
        rows.append({
            "Skenario Hujan": nama,
            "Debit Banjir (m³/dtk)": round(Q_limp, 2),
            "Luapan Eksisting (m³/dtk)": round(Q_luap_eks, 2),
            "Tinggi Luapan (m)": round(tinggi_gen, 2),
            "Rumah Terdampak (Unit)": f"{unit_kena_sken} / {jml_total_skrining}",
            "Status Kondisi Eksisting": ket_eks
        })

    return {
        "area_ha": area_ha,
        "L_m": L_m,
        "elev_start": elev_start,
        "elev_end": elev_end,
        "S_slope": S_slope,
        "pct_forest": pct_forest,
        "pct_open": pct_open,
        "pct_built": pct_built,
        "c_runoff": c_runoff,
        "tc_min": tc_min,
        "A_ch": A_ch,
        "P_wet": P_wet,
        "R_hyd": R_hyd,
        "Q_kap": Q_kap,
        "I_meluap": I_meluap,
        "lebar_dataran_banjir_m": lebar_dataran_banjir_m,
        "jml_total_skrining": jml_total_skrining,
        "jml_sempadan": jml_sempadan,
        "kolom_sempadan": kolom_sempadan,
        "sempadan_geojson": sempadan_geojson,
        "luas_gen_ha": round(luas_gen_m2 / 10000.0, 2),
        "luas_sawah_ha": round(luas_sawah_m2 / 10000.0, 2),
        "luas_mukim_ha": round(luas_mukim_m2 / 10000.0, 2),
        "prof_dist": prof_dist,
        "prof_elev": prof_elev,
        "df_sim": pd.DataFrame(rows),
        "df_bldg": pd.DataFrame(bldg_rows)
    }

# ==============================================================================
# 8. EKSEKUSI DATA & KALKULASI REAL-TIME
# ==============================================================================
status = pantau_bmkg_lokus(KODE_DESA_BMKG, KECAMATAN_PANTAU)
if status["curah_hujan_mm"] is None:
    status["curah_hujan_mm"] = 0.0

forecast_list = list(status["forecast_slots"])
if not forecast_list:
    base_dt = status["now_dt"].replace(minute=0, second=0, microsecond=0)
    forecast_list = [
        {
            "waktu_dt": base_dt + timedelta(hours=3 * i),
            "waktu_iso": (base_dt + timedelta(hours=3 * i)).strftime("%Y-%m-%dT%H:%M:%S"),
            "waktu_label": (base_dt + timedelta(hours=3 * i)).strftime("%d %b %H:%M"),
            "tp_3jam_mm": 0.0,
            "intensitas_mm_jam": 0.0,
            "cuaca": "Cerah Berawan",
            "suhu": "-",
            "rh": "-"
        }
        for i in range(24)
    ]

if mode_simulasi == "Simulasi WASPADA (Hujan 25 mm/jam)":
    status["curah_hujan_mm"] = 25.0
    forecast_list[0]["intensitas_mm_jam"] = 25.0
    forecast_list[0]["cuaca"] = "Hujan Lebat (Simulasi)"
elif mode_simulasi == "Simulasi AWAS (Hujan Ekstrem 55 mm/jam)":
    status["curah_hujan_mm"] = 55.0
    status["nowcast_aktif"] = True
    forecast_list[0]["intensitas_mm_jam"] = 55.0
    forecast_list[0]["cuaca"] = "Hujan Petir Ekstrem (Simulasi)"
elif status["nowcast_aktif"]:
    forecast_list[0]["intensitas_mm_jam"] = max(forecast_list[0]["intensitas_mm_jam"], 35.0)

is_mode_satelit = (sumber_alur == "Otomatis Lembah Alami (Satelit MERIT Hydro)")
active_coords = (
    st.session_state["manual_river_coords"]
    if not is_mode_satelit
    else st.session_state["custom_river_coords"]
)
geom_signature = hashlib.md5(
    f"v24_bws_academic_report_{sumber_alur}_{bentuk_penampang}_{radius_sempadan}_{json.dumps(active_coords)}".encode("utf-8")
).hexdigest()[:12]

bws = None
if gee_aktif:
    with st.spinner("Memuat data survei awal BWS, zona sempadan, medan 3D & prakiraan BMKG..."):
        bws = analisis_survei_awal_bws(
            bentuk_penampang, b_width, h_bank, n_manning,
            radius_sempadan,
            tuple(tuple(c) for c in active_coords),
            mode_satelit=is_mode_satelit
        )

slot_meluap_pertama = None
puncak_muka_air_m = 0.0
q_puncak_simulasi = 0.0
q_rata_rata_simulasi = 0.0
intensitas_puncak_bmkg = 0.0
tinggi_air_dalam_saluran = 0.0
jml_rumah_terdampak = 0
bmkg_rows_3hari = []
slots_3hari = []
initial_slot_idx = 0

if bws is not None:
    tc_menit = max(bws["tc_min"], 10.0)
    tp_menit = 0.6 * tc_menit
    debit_list = []
    intensitas_list = []

    batas_3_hari = status["now_dt"] + timedelta(days=3)
    slots_3hari = [sl for sl in forecast_list if sl["waktu_dt"] <= batas_3_hari]
    if not slots_3hari:
        slots_3hari = forecast_list[:24]

    for idx_sl, sl in enumerate(slots_3hari):
        if sl["waktu_dt"] <= status["now_dt"]:
            initial_slot_idx = idx_sl
        i_jam = sl["intensitas_mm_jam"]
        intensitas_list.append(i_jam)
        q_limp = 0.00278 * bws["c_runoff"] * i_jam * bws["area_ha"]
        debit_list.append(q_limp)
        q_luap = max(0.0, q_limp - bws["Q_kap"])
        h_luap_m = hitung_tinggi_luapan_hidraulis(q_luap, bws["S_slope"], bws["lebar_dataran_banjir_m"])

        if q_luap > 0 and h_luap_m > 0:
            dt_mulai = sl["waktu_dt"] + timedelta(minutes=int(round(tp_menit * 0.5)))
            if slot_meluap_pertama is None:
                slot_meluap_pertama = {"dt_mulai": dt_mulai, "tp_menit": tp_menit}
            if h_luap_m > puncak_muka_air_m:
                puncak_muka_air_m = h_luap_m
            status_slot = f"🚨 MELUAP (+{h_luap_m:.2f}m)"
        elif q_limp >= bws["Q_kap"] * 0.75:
            status_slot = "⚠️ SIAGA"
        else:
            status_slot = "✅ AMAN"

        bmkg_rows_3hari.append({
            "Waktu (WITA)": sl["waktu_label"],
            "waktu_iso": sl.get("waktu_iso", ""),
            "Cuaca BMKG": sl["cuaca"],
            "Hujan (mm/jam)": round(i_jam, 1),
            "Debit (m³/s)": round(q_limp, 2),
            "Suhu / RH": f"{sl['suhu']}°C / {sl['rh']}%",
            "Status": status_slot
        })

    q_puncak_simulasi = max(debit_list) if debit_list else 0.0
    q_rata_rata_simulasi = float(np.mean(debit_list)) if debit_list else 0.0
    intensitas_puncak_bmkg = max(intensitas_list) if intensitas_list else 0.0

    if q_puncak_simulasi <= bws["Q_kap"]:
        rasio_q = q_puncak_simulasi / max(bws["Q_kap"], 0.01)
        tinggi_air_dalam_saluran = round(h_bank * (rasio_q ** 0.6), 2)
    else:
        tinggi_air_dalam_saluran = round(h_bank + puncak_muka_air_m, 2)

    if not bws["df_bldg"].empty:
        kode_warna_list = []
        status_genang_list = []
        for _, row_b in bws["df_bldg"].iterrows():
            ambang_total_b = float(row_b["Ambang Kontur Efektif (m)"])
            jarak_b = float(row_b["Jarak Sungai (m)"])
            is_conn = bool(row_b["_is_conn"])
            redaman_jarak = (jarak_b / float(RADIUS_SKRINING_M)) * 0.45
            tinggi_air_efektif = max(0.0, puncak_muka_air_m - redaman_jarak)

            if slot_meluap_pertama is not None and is_conn and tinggi_air_efektif > ambang_total_b:
                selisih_cm = int(round((tinggi_air_efektif - ambang_total_b) * 100))
                jml_rumah_terdampak += 1
                kode_warna_list.append("MERAH" if (selisih_cm >= 20 or jarak_b <= 30.0) else "ORANYE")
                status_genang_list.append(f"Terdampak (+{selisih_cm} cm)")
            else:
                kode_warna_list.append("BIRU")
                status_genang_list.append("Aman")

        bws["df_bldg"]["_warna"] = kode_warna_list
        bws["df_bldg"]["Status Genangan"] = status_genang_list

# ==============================================================================
# 9. TAMPILAN UTAMA & PANEL UNDUH LAPORAN LENGKAP (.DOCX + .CSV)
# ==============================================================================
st.markdown(f"""
<div style="text-align: center; padding: 6px 0 14px 0;">
    <h1 style="margin: 0; font-size: 30px; font-weight: 800; letter-spacing: 1px;">
        SURVEI AWAL HIDROLIKA &bull; KORIDOR SUNGAI BWS
    </h1>
    <div style="font-size: 15px; color: #94a3b8; margin-top: 4px;">
        📍 {LABEL_WILAYAH_TAMPILAN} &nbsp;|&nbsp; <code>{LAT_LOKUS:.6f}, {LON_LOKUS:.6f}</code> &nbsp;|&nbsp; Update: {status['waktu_cek']}
    </div>
</div>
""", unsafe_allow_html=True)

if gee_aktif and bws is not None:
    lon_g, lat_g, z_g, rgb_g = ambil_model_medan_3d(
        tuple(tuple(c) for c in active_coords),
        grid_n=180,
        cache_ver="v24_bws_academic_report"
    )

    with st.expander("📄 UNDUH LAPORAN KAJIAN TEKNIS LENGKAP (WORD .DOCX: BAB I–IV + RUMUS + DATA SATELIT + SOLUSI INSTANSI)", expanded=True):
        col_exp_info, col_exp_btn1, col_exp_btn2 = st.columns([2.2, 1.1, 1.0])
        with col_exp_info:
            st.markdown(
                "**Laporan Kajian Teknis Terstruktur (BAB I – BAB IV + Lampiran):** "
                "**Bab I** Pendahuluan & Arsitektur Analisis Web, **Bab II** Tinjauan Pustaka, Spesifikasi Satelit & Rumus Matematis Lengkap, "
                "**Bab III** Hasil Perhitungan, Peta 2D/3D, Cross/Long Section, Prakiraan BMKG 72 Jam & Solusi Teknis Lintas Instansi, "
                "serta **Bab IV** Kesimpulan Menyeluruh & Lampiran Koordinat."
            )
        with col_exp_btn1:
            if st.button("🛠️ Siapkan Laporan Word (.docx)", type="primary", width="stretch"):
                with st.spinner("Merender peta 2D, model 3D, grafik cross/long section (300 DPI) & menyusun dokumen Word..."):
                    img_2d_buf = buat_peta_situasi_2d_png(
                        lon_g, lat_g, rgb_g, active_coords, bws["df_bldg"], radius_sempadan
                    )
                    img_3d_buf = buat_peta_medan_3d_png(
                        lon_g, lat_g, z_g, rgb_g, active_coords, bws["df_bldg"],
                        eksagerasi=eksagerasi_z, meluap=(puncak_muka_air_m > 0)
                    )
                    fig_c_rep = buat_grafik_penampang_melintang(
                        bentuk_penampang, b_width, h_bank, tinggi_air_dalam_saluran, h_bank + puncak_muka_air_m
                    )
                    img_cross_buf = io.BytesIO()
                    fig_c_rep.savefig(img_cross_buf, format="png", dpi=300)
                    plt.close(fig_c_rep)
                    img_cross_buf.seek(0)

                    fig_p_rep = buat_grafik_profil_memanjang(bws["prof_dist"], bws["prof_elev"])
                    img_profil_buf = io.BytesIO()
                    fig_p_rep.savefig(img_profil_buf, format="png", dpi=300)
                    plt.close(fig_p_rep)
                    img_profil_buf.seek(0)

                    docx_buf = generate_laporan_docx_bws(
                        status, bws, sumber_alur, active_coords, bentuk_penampang, b_width, h_bank, n_manning,
                        radius_sempadan, label_sempadan_pilihan, mode_simulasi,
                        q_puncak_simulasi, q_rata_rata_simulasi, intensitas_puncak_bmkg,
                        tinggi_air_dalam_saluran, puncak_muka_air_m, jml_rumah_terdampak,
                        bmkg_rows_3hari, img_2d_buf, img_3d_buf, img_cross_buf, img_profil_buf
                    )
                    st.session_state["ready_docx_bytes"] = docx_buf.getvalue()
                    st.session_state["ready_docx_name"] = f"Laporan_Kajian_Hidrolika_BWS_{datetime.now().strftime('%Y%m%d_%H%M')}.docx"

            if st.session_state.get("ready_docx_bytes"):
                st.download_button(
                    label="📥 Download File Word (.docx)",
                    data=st.session_state["ready_docx_bytes"],
                    file_name=st.session_state["ready_docx_name"],
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    width="stretch"
                )

        with col_exp_btn2:
            if not bws["df_bldg"].empty:
                df_csv_exp = bws["df_bldg"].drop(columns=["_is_conn", "_warna", "_poly_ring"], errors="ignore")
                st.download_button(
                    label="📊 Unduh Data GIS/Excel (.CSV)",
                    data=df_csv_exp.to_csv(index=False).encode("utf-8"),
                    file_name=f"Koordinat_Bangunan_Sempadan_BWS_{datetime.now().strftime('%Y%m%d')}.csv",
                    mime="text/csv",
                    width="stretch"
                )

    col_map2d, col_metrics = st.columns([1.25, 1.0], gap="medium")

    with col_map2d:
        mid_idx = len(active_coords) // 2
        m = folium.Map(location=[active_coords[mid_idx][1], active_coords[mid_idx][0]], zoom_start=15, tiles=None)
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            attr="Esri WorldImagery",
            name="Esri WorldImagery (Satelit)",
            overlay=False,
            control=True
        ).add_to(m)

        if bws.get("sempadan_geojson"):
            folium.GeoJson(
                bws["sempadan_geojson"],
                name=f"Garis Sempadan ({radius_sempadan}m)",
                style_function=lambda _: {
                    "fillColor": "#f59e0b",
                    "color": "#fbbf24",
                    "weight": 1.5,
                    "fillOpacity": 0.22
                }
            ).add_to(m)

        Draw(
            export=False,
            edit_options={"edit": False, "remove": False},
            draw_options={
                "polyline": {"shapeOptions": {"color": "#00ffff", "weight": 4}},
                "polygon": False, "rectangle": False, "circle": False, "marker": False, "circlemarker": False
            }
        ).add_to(m)

        folium.PolyLine(
            locations=[[c[1], c[0]] for c in active_coords],
            color="#00ffff",
            weight=4,
            opacity=0.95
        ).add_to(m)

        if not bws["df_bldg"].empty:
            for _, row_b in bws["df_bldg"].iloc[::-1].iterrows():
                w_kat = row_b["_warna"]
                lat_v, lon_v, no_v = row_b["Latitude"], row_b["Longitude"], row_b["No"]
                if w_kat == "MERAH":
                    r_d, c_s, c_f, op_f = 7.0, "#ffff00", "#ff0000", 0.98
                elif w_kat == "ORANYE":
                    r_d, c_s, c_f, op_f = 6.0, "#fde047", "#ff7b00", 0.92
                else:
                    r_d, c_s, c_f, op_f = 4.0, "#1d4ed8", "#38bdf8", 0.65

                lbl = f"#{no_v} | Jarak: {row_b['Jarak Sungai (m)']}m | {row_b[bws['kolom_sempadan']]}"
                folium.CircleMarker(
                    location=[lat_v, lon_v],
                    radius=r_d,
                    color=c_s,
                    weight=1.5,
                    fill=True,
                    fill_color=c_f,
                    fill_opacity=op_f,
                    popup=folium.Popup(lbl, max_width=240),
                    tooltip=lbl
                ).add_to(m)

        map_output = st_folium(
            m,
            width=None,
            height=585,
            key=f"peta_2d_atas_v{st.session_state['draw_version']}_{geom_signature}",
            returned_objects=["all_drawings", "last_active_drawing"]
        )
        drawn_coords = None
        if map_output:
            last_draw = map_output.get("last_active_drawing")
            if isinstance(last_draw, dict) and last_draw.get("geometry", {}).get("type") == "LineString":
                drawn_coords = last_draw["geometry"].get("coordinates")
        if drawn_coords and len(drawn_coords) >= 2 and drawn_coords != st.session_state["manual_river_coords"]:
            st.session_state["manual_river_coords"] = drawn_coords
            st.session_state["custom_river_coords"] = drawn_coords
            st.session_state["force_manual_mode"] = True
            simpan_sungai_manual(drawn_coords)
            st.session_state["ready_docx_bytes"] = None
            st.session_state["draw_version"] += 1
            st.rerun()

    with col_metrics:
        waktu_tc_str = f"0:{int(bws['tc_min'] // 60):02d}:{int(bws['tc_min'] % 60):02d}"
        status_badge_color = "#dc2626" if puncak_muka_air_m > 0 else "#0284c7"
        status_badge_text = f"MELUAP (+{puncak_muka_air_m:.2f} m)" if puncak_muka_air_m > 0 else "AMAN TERTAMPUNG"

        st.markdown(f"""
        <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 16px; color: #0f172a; margin-bottom: 8px;">
            <div style="font-size: 11px; font-weight: 700; color: #64748b; letter-spacing: 0.6px;">
                DEBIT PUNCAK TERCATAT (SIMULASI BMKG + GEE)
            </div>
            <div style="font-size: 28px; font-weight: 800; color: #0284c7; line-height: 1.15; margin: 2px 0 6px 0;">
                {q_puncak_simulasi:.2f} m³/dtk
            </div>
            <div style="font-size: 11px; font-weight: 700; color: #64748b; letter-spacing: 0.6px;">
                PANJANG SURVEI ALUR &amp; LUAS DTA
            </div>
            <div style="font-size: 20px; font-weight: 800; color: #0d9488; line-height: 1.15;">
                {bws['L_m']:.0f} m &bull; {bws['area_ha']:.1f} Ha
            </div>
        </div>

        <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 8px 14px; color: #0f172a; font-size: 12.5px; margin-bottom: 8px;">
            <div style="display:flex; justify-content:space-between; padding: 4px 0; border-bottom: 1px solid #f1f5f9;">
                <span style="color:#64748b; font-weight:600;">WAKTU KONSENTRASI (Tc)</span>
                <span style="font-weight:700;">{waktu_tc_str} ({bws['tc_min']:.1f} mnt)</span>
            </div>
            <div style="display:flex; justify-content:space-between; padding: 4px 0; border-bottom: 1px solid #f1f5f9;">
                <span style="color:#64748b; font-weight:600;">KAPASITAS PALUNG (Q_kap)</span>
                <span style="font-weight:700;">{bws['Q_kap']:.2f} m³/dtk</span>
            </div>
            <div style="display:flex; justify-content:space-between; padding: 4px 0; border-bottom: 1px solid #f1f5f9;">
                <span style="color:#64748b; font-weight:600;">TINGGI MUKA AIR (TIRANTE)</span>
                <span style="font-weight:700; color:{status_badge_color};">{tinggi_air_dalam_saluran:.2f} m ({status_badge_text})</span>
            </div>
            <div style="display:flex; justify-content:space-between; padding: 4px 0; border-bottom: 1px solid #f1f5f9;">
                <span style="color:#64748b; font-weight:600;">BANGUNAN DI SEMPADAN ({radius_sempadan}M)</span>
                <span style="font-weight:800; color:#d97706;">{bws['jml_sempadan']} / {bws['jml_total_skrining']} Unit</span>
            </div>
            <div style="display:flex; justify-content:space-between; padding: 4px 0;">
                <span style="color:#64748b; font-weight:600;">RUMAH TERDAMPAK LUAPAN (150M)</span>
                <span style="font-weight:800; color:{status_badge_color};">{jml_rumah_terdampak} / {bws['jml_total_skrining']} Unit</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown(
            f"<div style='font-size:12px; font-weight:700; color:#94a3b8; margin: 4px 0 4px 0;'>"
            f"🌦️ PRAKIRAAN CUACA & DEBIT BMKG 3 HARI KE DEPAN (ADM4: {KODE_DESA_BMKG})</div>",
            unsafe_allow_html=True
        )
        if status["nowcast_aktif"]:
            st.error(f"🚨 **PERINGATAN DINI NOWCAST BMKG:** {status['pesan_nowcast']}")
        df_bmkg_tampil = pd.DataFrame(bmkg_rows_3hari).drop(columns=["waktu_iso"], errors="ignore")
        st.dataframe(df_bmkg_tampil, width="stretch", height=225, hide_index=True)

    # BARIS 2: KANVAS 3D THREE.JS
    try:
        render_kanvas_3d_threejs(
            lon_g, lat_g, z_g, rgb_g,
            bws["df_bldg"],
            active_coords,
            eksagerasi=eksagerasi_z,
            bmkg_rows_3hari=bmkg_rows_3hari,
            q_kap=bws["Q_kap"],
            intensitas_default=intensitas_puncak_bmkg,
            debit_default=q_puncak_simulasi,
            h_luap_default=puncak_muka_air_m,
            initial_slot_idx=initial_slot_idx
        )
        st.caption(
            "🎮 **Kontrol Peta 3D (WebGL 60 FPS):** Tahan klik kiri mouse untuk memutar 360° (*orbit*), klik kanan untuk menggeser (*pan*), "
            "dan *scroll* roda mouse untuk *zoom*. Simulasi BMKG terkunci otomatis pada jam sekarang (WITA); geser bilah jadwal di bawah untuk pratinjau jam prediksi lainnya."
        )
    except Exception as err_3d:
        st.warning(f"Render medan 3D sedang memuat ulang: {err_3d}")

    # BARIS 3: TAB CROSS SECTION + TABEL INVENTARISASI & PROFIL MEMANJANG
    st.divider()
    tab_cross, tab_tabel, tab_profil = st.tabs([
        "📐 Penampang Melintang Saluran (Cross Section)",
        "📍 Inventarisasi Bangunan Koridor 150m & Simulasi Debit",
        "📈 Profil Memanjang Sungai (Long Section)"
    ])

    with tab_cross:
        fig_cross = buat_grafik_penampang_melintang(
            bentuk_penampang,
            b_width,
            h_bank,
            tinggi_air_dalam_saluran,
            h_bank + puncak_muka_air_m
        )
        st.pyplot(fig_cross, width="stretch")
        plt.close(fig_cross)

    with tab_tabel:
        st.subheader("Simulasi Debit Skenario Hujan")
        st.dataframe(bws["df_sim"], width="stretch", hide_index=True)

        st.subheader("Daftar Koordinat Bangunan Koridor 150m & Status Sempadan")
        if not bws["df_bldg"].empty:
            df_tampil = bws["df_bldg"].drop(columns=["_is_conn", "_warna", "_poly_ring"], errors="ignore")
            st.dataframe(df_tampil, width="stretch", hide_index=True)

    with tab_profil:
        fig_p = buat_grafik_profil_memanjang(bws["prof_dist"], bws["prof_elev"])
        st.pyplot(fig_p)
        plt.close(fig_p)
