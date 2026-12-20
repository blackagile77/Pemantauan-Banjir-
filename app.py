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
def ambil_model_medan_3d(coords_tuple, grid_n=180, cache_ver="v23_bws_complete_report"):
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
    fig, ax = plt.subplots(figsize=(8.0, 6.2), dpi=300)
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
    fig = plt.figure(figsize=(8.0, 5.8), dpi=300)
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
    fig, ax = plt.subplots(figsize=(7.5, 3.8), dpi=300)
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
    fig_p, ax_p = plt.subplots(figsize=(8.0, 3.3), dpi=300)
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
# 6. FUNGSI PEMBUATAN DOKUMEN LAPORAN WORD (.DOCX) SUPER LENGKAP & DETAIL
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


def tambah_kotak_rumus(doc, judul_rumus, isi_rumus, penjelasan_variabel):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl, color="0284C7", sz="6")
    cell = tbl.rows[0].cells[0]
    cell.width = Inches(7.0)
    set_cell_shading(cell, "F0F9FF")
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)

    r_title = p.add_run(f"{judul_rumus}\n")
    r_title.bold = True
    r_title.font.size = Pt(9.5)
    r_title.font.color.rgb = RGBColor(3, 105, 161)

    r_eq = p.add_run(f"    {isi_rumus}\n")
    r_eq.bold = True
    r_eq.font.name = "Consolas"
    r_eq.font.size = Pt(10.0)
    r_eq.font.color.rgb = RGBColor(15, 23, 42)

    r_desc = p.add_run(penjelasan_variabel)
    r_desc.font.size = Pt(8.8)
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
                for r in p.runs:
                    r.font.size = Pt(font_size)
                    r.font.color.rgb = RGBColor(15, 23, 42)
            if col_widths and c_idx < len(col_widths):
                row_cells[c_idx].width = Inches(col_widths[c_idx])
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
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    style_normal = doc.styles["Normal"]
    style_normal.font.name = "Calibri"
    style_normal.font.size = Pt(10.5)
    style_normal.font.color.rgb = RGBColor(30, 41, 59)

    # KOP / HEADER LAPORAN TEKNIS
    p_kop = doc.add_paragraph()
    p_kop.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_inst = p_kop.add_run("LAPORAN TEKNIS SURVEI AWAL HIDROLOGI, HIDROLIKA, SEMPADAN & MITIGASI BANJIR\n")
    r_inst.bold = True
    r_inst.font.size = Pt(13.5)
    r_inst.font.color.rgb = RGBColor(2, 132, 199)

    r_sub = p_kop.add_run(f"LOKUS KAJIAN: {LABEL_WILAYAH_TAMPILAN}\n")
    r_sub.bold = True
    r_sub.font.size = Pt(11.5)
    r_sub.font.color.rgb = RGBColor(15, 23, 42)

    r_meta = p_kop.add_run(
        f"Koordinat Tengah: {LAT_LOKUS:.6f}, {LON_LOKUS:.6f} | Kode Wilayah BMKG (ADM4): {KODE_DESA_BMKG} | "
        f"Waktu Evaluasi: {status['waktu_cek']}"
    )
    r_meta.font.size = Pt(9)
    r_meta.font.color.rgb = RGBColor(100, 116, 139)

    doc.add_paragraph("_" * 92)

    # RINGKASAN EKSEKUTIF
    h_exec = doc.add_heading("RINGKASAN EKSEKUTIF HASIL SURVEI AWAL", level=1)
    h_exec.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    status_hidrolis = (
        f"BERPOTENSI MELUAP (+{puncak_muka_air_m:.2f} m di atas tebing kritis)"
        if puncak_muka_air_m > 0
        else "AMAN TERTAMPUNG DI DALAM PALUNG EKSISTING"
    )
    p_exec = doc.add_paragraph(
        f"Kajian survei awal hidrologi dan hidrolika ini dilaksanakan pada segmen sungai sepanjang {bws['L_m']:.1f} meter "
        f"(Hulu: {active_coords[0][1]:.6f}, {active_coords[0][0]:.6f} hingga Hilir: {active_coords[-1][1]:.6f}, {active_coords[-1][0]:.6f}) "
        f"dengan luas Daerah Tangkapan Air (DTA) efektif sebesar {bws['area_ha']:.2f} Hektare dan koridor skrining banjir "
        f"radius {RADIUS_SKRINING_M} meter di kiri-kanan alur. Berdasarkan analisis mode '{mode_simulasi}', debit puncak "
        f"aliran tercatat sebesar {q_puncak_simulasi:.2f} m³/detik (rata-rata 72 jam: {q_rata_rata_simulasi:.2f} m³/detik) "
        f"terhadap kapasitas tampung penampang eksisting sebesar {bws['Q_kap']:.2f} m³/detik. Status hidrolis alur "
        f"dinyatakan {status_hidrolis}. Dari total {bws['jml_total_skrining']} unit bangunan terdeteksi dalam koridor 150 meter, "
        f"sebanyak {bws['jml_sempadan']} unit berada di dalam zona sempadan sungai ({radius_sempadan} meter sesuai Permen PUPR No. 28/2015) "
        f"dan {jml_rumah_terdampak} unit bangunan berpotensi terdampak genangan luapan."
    )
    p_exec.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    # BAB 1: METODOLOGI KAJIAN, DATA MASUKAN & FORMULASI MATEMATIS
    h1 = doc.add_heading("1. METODOLOGI KAJIAN, DATA MASUKAN & FORMULASI MATEMATIS", level=1)
    h1.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    doc.add_heading("1.1 Sumber Data Masukan (Input Dataset) & Parameter Pengguna", level=2)
    p_d1 = doc.add_paragraph(
        "Pemodelan ini menggabungkan penginderaan jauh berbasis komputasi awan Google Earth Engine (GEE), "
        "API meteorologi real-time BMKG, serta parameter geometri lapangan yang dimasukkan oleh surveyor:"
    )
    p_d1.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    df_inputs = pd.DataFrame([
        ["Topografi & Elevasi Digital", "Copernicus DEM GLO-30 (ESA)", "30 meter (resampled 10m)", "Ekstraksi elevasi hulu-hilir, kemiringan (S), profil memanjang & HAND"],
        ["Tutupan & Penggunaan Lahan", "ESA WorldCover v200 (10m)", "10 meter (11 kelas)", f"Hutan {bws['pct_forest']:.1f}%, Terbuka/Pertanian {bws['pct_open']:.1f}%, Terbangun {bws['pct_built']:.1f}%"],
        ["Jejak Tapak Bangunan", "Google Open Buildings v3 + ESA", "Poligon atap & centroid", f"Inventarisasi {bws['jml_total_skrining']} unit bangunan dalam radius {RADIUS_SKRINING_M}m"],
        ["Curah Hujan & Cuaca Real-Time", "API Publik & Nowcast BMKG", "Interval 3-jaman (72 jam)", f"Kode wilayah ADM4 {KODE_DESA_BMKG} + peringatan dini cuaca ekstrem"],
        ["Citra Satelit Resolusi Tinggi", "Esri WorldImagery / Sentinel-2", "Sub-meter – 10 meter", "Peta dasar situasi 2D dan tekstur permukaan medan 3D"],
        ["Trase / Alur Sungai", sumber_alur, f"{len(active_coords)} titik simpul koordinat", f"Panjang terukur L = {bws['L_m']:.1f} m dari hulu ke hilir"],
        ["Geometri Penampang Saluran", "Input Surveyor Lapangan", f"{bentuk_penampang}", f"Lebar dasar B = {b_width:.2f} m, Tinggi tebing H = {h_bank:.2f} m, Manning n = {n_manning:.3f}"],
        ["Kriteria Garis Sempadan", "Permen PUPR No. 28/2015", f"Buffer {radius_sempadan} m", label_sempadan_pilihan],
    ], columns=["Jenis Data / Masukan", "Sumber / Dataset", "Resolusi / Nilai Input", "Fungsi dalam Perhitungan"])
    tambah_tabel_df(doc, df_inputs, col_widths=[1.5, 1.6, 1.5, 2.4], font_size=8.0)

    doc.add_heading("1.2 Rincian Metode & Persamaan Matematis yang Digunakan", level=2)
    p_m1 = doc.add_paragraph(
        "Seluruh angka debit, kapasitas saluran, waktu tiba banjir, dan elevasi genangan dalam laporan ini "
        "dihitung secara deterministik menggunakan enam tahapan persamaan hidrologi-hidrolika berikut:"
    )
    p_m1.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    tambah_kotak_rumus(
        doc,
        "A. Metode Pembobotan Koefisien Limpasan Permukaan (Composite Runoff Coefficient - C)",
        "C = [ (A_hutan × 0.25) + (A_terbuka × 0.55) + (A_terbangun × 0.85) + (A_lain × 0.45) ] / A_total",
        f"Hasil perhitungan pada DTA seluas {bws['area_ha']:.2f} Ha menghasilkan nilai C = {bws['c_runoff']:.3f} "
        f"(artinya {bws['c_runoff']*100:.1f}% volume air hujan menjadi aliran permukaan langsung menuju sungai)."
    )

    tambah_kotak_rumus(
        doc,
        "B. Kemiringan Memanjang Sungai (S) & Waktu Konsentrasi Kirpich (Tc)",
        "S = (Z_hulu - Z_hilir) / L    |    Tc = 0.0195 × (L ^ 0.77) × (S ^ -0.385)",
        f"Dengan elevasi hulu {bws['elev_start']:.2f} mdpl, elevasi hilir {bws['elev_end']:.2f} mdpl, dan panjang L = {bws['L_m']:.1f} m, "
        f"diperoleh gradien S = {bws['S_slope']:.5f} m/m dan waktu konsentrasi Tc = {bws['tc_min']:.1f} menit "
        f"(waktu puncak hidrograf Tp ≈ 0.6 × Tc = {0.6*bws['tc_min']:.1f} menit)."
    )

    tambah_kotak_rumus(
        doc,
        "C. Perhitungan Debit Puncak Limpasan — Metode Rasional (US Soil Conservation / SNI 2415:2016)",
        "Q_limp = 0.00278 × C × I × A",
        f"Dimana Q_limp = debit puncak (m³/detik), 0.00278 = faktor konversi satuan (mm/jam × Ha ke m³/detik), "
        f"C = {bws['c_runoff']:.3f}, I = intensitas curah hujan (mm/jam), dan A = {bws['area_ha']:.2f} Ha. "
        f"Pada puncak hujan {intensitas_puncak_bmkg:.1f} mm/jam, diperoleh Q_limp = {q_puncak_simulasi:.2f} m³/detik."
    )

    if bentuk_penampang == "Trapesium Alami (Talud 1:1)":
        rumus_geometri = "A_ch = (B + m·H)·H    |    P_wet = B + 2·H·√(1 + m²)   (dengan m = 1.0)"
    elif bentuk_penampang == "Persegi Beton / Pasangan Batu":
        rumus_geometri = "A_ch = B × H    |    P_wet = B + (2 × H)"
    else:
        rumus_geometri = "A_ch = 0.25 × π × D²    |    P_wet = π × D"

    tambah_kotak_rumus(
        doc,
        f"D. Kapasitas Tampung Penampang Eksisting — Rumus Aliran Seragam Manning ({bentuk_penampang})",
        f"{rumus_geometri}\n    R = A_ch / P_wet    |    Q_kap = (1 / n) × A_ch × (R ^ 2/3) × (S ^ 1/2)",
        f"Dengan B = {b_width:.2f} m, H = {h_bank:.2f} m, n = {n_manning:.3f}, dan S = {bws['S_slope']:.5f}: "
        f"Luas basah A_ch = {bws['A_ch']:.2f} m², Keliling basah P_wet = {bws['P_wet']:.2f} m, Jari-jari hidraulis R = {bws['R_hyd']:.3f} m, "
        f"sehingga Kapasitas Palung Eksisting Q_kap = {bws['Q_kap']:.2f} m³/detik."
    )

    tambah_kotak_rumus(
        doc,
        "E. Ambang Hujan Kritis (I_kritis) & Tinggi Luapan Bantaran (h_luap)",
        "I_kritis = Q_kap / (0.00278 × C × A)    |    h_luap = [ (Q_luap × n_bantaran) / (W_dataran × S^0.5) ] ^ 0.6",
        f"Debit luapan Q_luap = max(0, Q_limp - Q_kap). Dengan lebar dataran banjir efektif W_dataran = {bws['lebar_dataran_banjir_m']:.1f} m "
        f"dan kekasaran bantaran n_bantaran = 0.060, alur mulai meluap jika hujan melebihi I_kritis = {bws['I_meluap']:.1f} mm/jam."
    )

    tambah_kotak_rumus(
        doc,
        "F. Pemodelan Genangan Spasial — Metode HAND (Height Above Nearest Drainage) & Konektivitas Biaya",
        "HAND = Z_piksel - Z_sungai_terdekat    |    h_air_efektif(x) = max(0, h_luap - [0.45 × (d_sungai / 150)])",
        "Bangunan dinyatakan terdampak apabila terhubung secara hidraulis ke palung sungai (cumulative hydro-cost ≤ 330) "
        "dan tinggi muka air efektif melampaui ambang kontur efektif elevasi lantai bangunan (HAND_eff)."
    )

    # BAB 2: REKAPITULASI PARAMETER MORFOMETRI & HIDROLIKA EKSISTING
    doc.add_page_break()
    h2 = doc.add_heading("2. REKAPITULASI PARAMETER MORFOMETRI & HIDROLIKA EKSISTING", level=1)
    h2.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    df_param = pd.DataFrame([
        ["Luas Daerah Tangkapan Air (DTA)", f"{bws['area_ha']:.2f} Ha", "Buffer hidrologis 500 m koridor aliran"],
        ["Panjang Segmen Sungai Disurvei (L)", f"{bws['L_m']:.1f} m", "Hasil digitasi / ekstraksi alur sungai"],
        ["Elevasi Hulu / Elevasi Hilir", f"{bws['elev_start']:.2f} / {bws['elev_end']:.2f} mdpl", f"Beda tinggi ΔH = {abs(bws['elev_start']-bws['elev_end']):.2f} m"],
        ["Kemiringan Memanjang Rata-rata (S)", f"{bws['S_slope']:.5f} m/m", "Gradien memanjang palung sungai"],
        ["Koefisien Limpasan Gabungan (C)", f"{bws['c_runoff']:.3f}", f"Hutan {bws['pct_forest']:.1f}%, Terbuka {bws['pct_open']:.1f}%, Terbangun {bws['pct_built']:.1f}%"],
        ["Waktu Konsentrasi Aliran (Tc)", f"{bws['tc_min']:.1f} menit", f"Waktu puncak hidrograf Tp = {0.6*bws['tc_min']:.1f} menit"],
        ["Dimensi Penampang Eksisting", f"B={b_width:.2f}m, H={h_bank:.2f}m", f"{bentuk_penampang} (n = {n_manning:.3f})"],
        ["Luas & Jari-Jari Hidraulis (A / R)", f"{bws['A_ch']:.2f} m² / {bws['R_hyd']:.3f} m", f"Keliling basah P_wet = {bws['P_wet']:.2f} m"],
        ["Kapasitas Palung Eksisting (Q_kap)", f"{bws['Q_kap']:.2f} m³/detik", "Debit maksimum sebelum air meluap ke bantaran"],
        ["Ambang Intensitas Hujan Kritis (I_kritis)", f"{bws['I_meluap']:.1f} mm/jam", "Batas intensitas hujan penyebab luapan awal"],
        ["Tinggi Muka Air Maksimum (Tirante)", f"{tinggi_air_dalam_saluran:.2f} m", f"Tinggi luapan di atas tebing: +{puncak_muka_air_m:.2f} m"],
        ["Luas Potensi Genangan HAND <= 2.0m", f"{bws['luas_gen_ha']:.2f} Ha", f"Permukiman: {bws['luas_mukim_ha']:.2f} Ha | Sawah/Kebun: {bws['luas_sawah_ha']:.2f} Ha"],
        ["Kriteria Garis Sempadan (Permen PUPR 28/2015)", f"{radius_sempadan} meter", f"{bws['jml_sempadan']} unit bangunan berada dalam sempadan"],
    ], columns=["Parameter Teknis", "Nilai Hasil Analisis", "Keterangan / Interpretasi"])
    tambah_tabel_df(doc, df_param, col_widths=[2.4, 1.8, 2.8], font_size=8.5)

    # BAB 3: VISUALISASI PETA & GRAFIK HIDROLIKA
    doc.add_page_break()
    h3 = doc.add_heading("3. VISUALISASI PETA SITUASI, MEDAN 3D & GRAFIK HIDROLIKA", level=1)
    h3.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    doc.add_heading("3.1 Peta Situasi Koridor 150 m, Zona Sempadan & Sebaran Bangunan", level=2)
    p_img1 = doc.add_paragraph()
    p_img1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img1.add_run().add_picture(img_peta_2d_buf, width=Inches(6.3))
    p_cap1 = doc.add_paragraph(
        f"Gambar 1. Peta sebaran bangunan dalam radius {RADIUS_SKRINING_M} m, garis sempadan {radius_sempadan} m (arsiran kuning), "
        "dan klasifikasi tingkat kerawanan luapan bangunan."
    )
    p_cap1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap1.runs[0].italic = True
    p_cap1.runs[0].font.size = Pt(8.5)

    doc.add_heading("3.2 Model Medan Digital 3D & Elevasi Alur Sungai", level=2)
    p_img2 = doc.add_paragraph()
    p_img2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img2.add_run().add_picture(img_peta_3d_buf, width=Inches(6.3))
    p_cap2 = doc.add_paragraph(
        "Gambar 2. Visualisasi morfologi lembah sungai 3D (Copernicus DEM 30m) beserta trase sungai dan titik bangunan terdampak."
    )
    p_cap2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap2.runs[0].italic = True
    p_cap2.runs[0].font.size = Pt(8.5)

    doc.add_page_break()
    doc.add_heading("3.3 Grafik Penampang Melintang Saluran (Cross Section Eksisting)", level=2)
    p_img3 = doc.add_paragraph()
    p_img3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img3.add_run().add_picture(img_cross_buf, width=Inches(6.3))
    p_cap3 = doc.add_paragraph(
        f"Gambar 3. Profil penampang melintang ({bentuk_penampang}, B={b_width:.2f} m, H={h_bank:.2f} m) terhadap tinggi muka air simulasi."
    )
    p_cap3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap3.runs[0].italic = True
    p_cap3.runs[0].font.size = Pt(8.5)

    doc.add_heading("3.4 Grafik Profil Memanjang Sungai (Long Section Hulu – Hilir)", level=2)
    p_img4 = doc.add_paragraph()
    p_img4.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img4.add_run().add_picture(img_profil_buf, width=Inches(6.3))
    p_cap4 = doc.add_paragraph(
        f"Gambar 4. Profil kemiringan memanjang alur sungai sepanjang {bws['L_m']:.1f} m dengan gradien rata-rata S = {bws['S_slope']:.5f}."
    )
    p_cap4.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap4.runs[0].italic = True
    p_cap4.runs[0].font.size = Pt(8.5)

    # BAB 4: SIMULASI SKENARIO HUJAN & PRAKIRAAN BMKG 72 JAM
    doc.add_page_break()
    h4 = doc.add_heading("4. ANALISIS SKENARIO DEBIT RENCANA & PRAKIRAAN BMKG 72 JAM", level=1)
    h4.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    doc.add_heading("4.1 Uji Sensitivitas Skenario Hujan Ekstrem", level=2)
    doc.add_paragraph(
        "Tabel berikut menyajikan respon kapasitas palung eksisting dan jumlah unit rumah terdampak pada "
        "empat skenario intensitas hujan rencana (15 mm/jam hingga 80 mm/jam):"
    )
    tambah_tabel_df(doc, bws["df_sim"], col_widths=[1.6, 1.0, 1.1, 0.9, 1.0, 1.4], font_size=8.0)

    doc.add_heading("4.2 Jadwal Prakiraan Cuaca & Debit Aliran BMKG (72 Jam Ke Depan)", level=2)
    df_bmkg_doc = pd.DataFrame(bmkg_rows_3hari).drop(columns=["waktu_iso"], errors="ignore")
    tambah_tabel_df(doc, df_bmkg_doc, col_widths=[1.1, 1.5, 1.0, 1.0, 1.1, 1.3], font_size=7.8)

    # BAB 5: ANALISIS DISTRIBUSI SPASIAL BANGUNAN & SEMPADAN
    doc.add_page_break()
    h5 = doc.add_heading("5. ANALISIS ZONASI JARAK BANGUNAN & PELANGGARAN SEMPADAN", level=1)
    h5.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    df_b = bws["df_bldg"]
    if not df_b.empty:
        z1 = df_b[df_b["Jarak Sungai (m)"] <= radius_sempadan]
        z2 = df_b[(df_b["Jarak Sungai (m)"] > radius_sempadan) & (df_b["Jarak Sungai (m)"] <= 50)]
        z3 = df_b[(df_b["Jarak Sungai (m)"] > 50) & (df_b["Jarak Sungai (m)"] <= 100)]
        z4 = df_b[(df_b["Jarak Sungai (m)"] > 100) & (df_b["Jarak Sungai (m)"] <= 150)]

        df_zonasi = pd.DataFrame([
            [f"Zona 1: Garis Sempadan (0 – {radius_sempadan} m)", len(z1), f"{z1['Luas Atap (m²)'].sum():.1f} m²", "Sangat Tinggi — Melanggar batas sempadan & prioritas penertiban/relokasi"],
            [f"Zona 2: Bantaran Dekat ({radius_sempadan} – 50 m)", len(z2), f"{z2['Luas Atap (m²)'].sum():.1f} m²", "Tinggi — Rawan luapan langsung saat debit melampaui kapasitas"],
            ["Zona 3: Koridor Menengah (50 – 100 m)", len(z3), f"{z3['Luas Atap (m²)'].sum():.1f} m²", "Sedang — Terdampak pada cekungan rendah (HAND < 1.0 m)"],
            ["Zona 4: Koridor Luar (100 – 150 m)", len(z4), f"{z4['Luas Atap (m²)'].sum():.1f} m²", "Rendah — Relatif aman kecuali pada kejadian hujan badai ekstrem"],
            ["TOTAL KORIDOR SKRINING (0 – 150 m)", len(df_b), f"{df_b['Luas Atap (m²)'].sum():.1f} m²", f"Total terdampak simulasi aktif: {jml_rumah_terdampak} unit"],
        ], columns=["Klasifikasi Zona Jarak", "Jumlah Unit", "Total Luas Atap", "Tingkat Kerawanan & Implikasi Teknis"])
        tambah_tabel_df(doc, df_zonasi, col_widths=[1.9, 0.9, 1.1, 3.1], font_size=8.2)
    else:
        doc.add_paragraph("Tidak ada bangunan teridentifikasi di koridor 150 m pada segmen ini.")

    # BAB 6: MATRIKS PERTANYAAN & KLARIFIKASI INSTANSI TERKAIT
    h6 = doc.add_heading("6. ANTISIPASI PERTANYAAN TEKNIS & KLARIFIKASI INSTANSI TERKAIT", level=1)
    h6.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    p_q_intro = doc.add_paragraph(
        "Dalam proses ekspose hasil survei awal kepada pemangku kepentingan lintas instansi "
        "(Balai Wilayah Sungai / BWS, BPBD, Dinas PUPR Kabupaten/Provinsi, Bappeda, dan Pemerintah Desa/Kecamatan), "
        "berikut daftar pertanyaan teknis yang paling sering diajukan beserta jawaban dan dasar metodologisnya:"
    )
    p_q_intro.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    df_qa = pd.DataFrame([
        [
            "BWS (Perencanaan & OP)",
            "Seberapa akurat elevasi palung sungai dan kemiringan (S) dari Copernicus DEM 30m dibanding pengukuran terestris lapangan?",
            "Data DEM 30m digunakan sebagai skrining makro (SID tahap pendahuluan) untuk menentukan kemiringan lembah rata-rata dan prioritas lokasi kritis. Untuk tahap DED konstruksi (tanggul/talud), wajib divalidasi dengan pengukuran Cross Section & Long Section setiap STA 25–50 m menggunakan Total Station / GPS RTK."
        ],
        [
            "BWS (Hidrologi)",
            "Mengapa menggunakan Metode Rasional dan intensitas prakiraan 3-jaman BMKG, bukan hidrograf banjir rancangan kala ulang Q25 atau Q50?",
            f"Metode Rasional sangat efektif untuk DTA kecil-menengah (Luas DTA = {bws['area_ha']:.1f} Ha, Tc = {bws['tc_min']:.1f} menit) dan respons cepat peringatan dini real-time BMKG. Untuk desain bangunan air permanen BWS, kurva IDF stasiun hujan terdekat (kala ulang Q2, Q5, Q10, Q25, Q50) dapat langsung diinputkan ke tabel uji sensitivitas Bab 4.1."
        ],
        [
            "BWS & Dinas PUPR",
            "Bagaimana penentuan nilai kekasaran Manning (n) dan dimensi saluran pada kondisi eksisting yang mengalami sedimentasi?",
            f"Nilai Manning (n = {n_manning:.3f}) merepresentasikan saluran alami dengan vegetasi/sedimen sedang. Jika hasil survei lapangan menemukan penyempitan ekstrem (bottleneck) atau timbunan sedimen tebal, nilai n dapat dinaikkan (0.050–0.070) atau tinggi tebing efektif (H) dikurangi sesuai kondisi aktual."
        ],
        [
            "BWS & Bappeda",
            f"Apa dasar penetapan garis sempadan {radius_sempadan} meter dan bagaimana status {bws['jml_sempadan']} bangunan yang terdeteksi di dalamnya?",
            f"Mengacu pada Permen PUPR No. 28/PRT/M/2015 tentang Penetapan Garis Sempadan Sungai dan Garis Sempadan Danau ({label_sempadan_pilihan}). Hasil deteksi satelit Google Open Buildings v3 merupakan indikasi awal spasial; tim BWS dan Pemerintah Desa perlu melakukan verifikasi status kepemilikan lahan dan patok batas sempadan di lapangan."
        ],
        [
            "BPBD & Pemerintah Desa",
            "Pada ambang curah hujan berapa peringatan dini harus disampaikan kepada warga di koridor Dumati – Talumelito?",
            f"Berdasarkan kapasitas eksisting Q_kap = {bws['Q_kap']:.2f} m³/dtk, warga di bantaran rendah wajib berstatus SIAGA apabila intensitas hujan mencapai 75% kapasitas ({0.75*bws['I_meluap']:.1f} mm/jam) dan AWAS/EVAKUASI apabila hujan melebihi {bws['I_meluap']:.1f} mm/jam secara kontinu selama ≥ {bws['tc_min']:.0f} menit."
        ],
        [
            "Dinas PUPR & Pemda",
            "Bagaimana pembagian kewenangan penanganan antara drainase permukiman sekitar dan alur sungai utama?",
            "Alur sungai utama berada di bawah kewenangan pengelolaan sumber daya air (BWS/Dinas PSDA sesuai status sungai), sedangkan saluran drainase sekunder/tersier permukiman serta penertiban IMB/PBG di zona sempadan menjadi kewenangan Pemerintah Kabupaten Gorontalo (Dinas PUPR & Satpol PP)."
        ],
    ], columns=["Instansi Terkait", "Pertanyaan Kritis yang Sering Diajukan", "Jawaban Teknis & Dasar Metodologis"])
    tambah_tabel_df(doc, df_qa, col_widths=[1.3, 2.3, 3.4], font_size=8.0)

    # BAB 7: KESIMPULAN & REKOMENDASI TINDAK LANJUT BWS
    h7 = doc.add_heading("7. KESIMPULAN & REKOMENDASI TINDAK LANJUT BWS", level=1)
    h7.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    rekom_list = [
        f"Pengukuran Terestris Detail (Topografi & Batimetri): Tim survei BWS disarankan memasang patok STA setiap 25–50 meter "
        f"pada segmen alur yang berdekatan dengan {jml_rumah_terdampak} unit rumah terdampak untuk memvalidasi dimensi penampang aktual.",
        f"Pengendalian & Penertiban Garis Sempadan Sungai: Ditemukan {bws['jml_sempadan']} unit bangunan berada di dalam radius "
        f"{radius_sempadan} meter dari as/tepi sungai sesuai {label_sempadan_pilihan}. Perlu dilakukan sosialisasi dan pemasangan patok batas sempadan.",
        "Operasi & Pemeliharaan (Pembersihan Sedimen): Menjaga nilai kekasaran Manning mendekati kondisi saluran bersih untuk mempertahankan "
        f"kapasitas tampung minimum {bws['Q_kap']:.2f} m³/detik sebelum pekerjaan normalisasi/tanggul direncanakan pada tahap DED.",
        "Integrasi Peringatan Dini Berbasis Prakiraan BMKG: Memantau ambang batas hujan kritis sebesar "
        f"{bws['I_meluap']:.1f} mm/jam sebagai pemicu status siaga warga di koridor Dumati – Talumelito."
    ]
    for item_rek in rekom_list:
        p_r = doc.add_paragraph(item_rek, style="List Bullet")
        p_r.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    # LAMPIRAN: DAFTAR KOORDINAT BANGUNAN KORIDOR 150M
    doc.add_page_break()
    h_lamp = doc.add_heading("LAMPIRAN: INVENTARISASI KOORDINAT BANGUNAN KORIDOR 150 METER", level=1)
    h_lamp.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    if not bws["df_bldg"].empty:
        df_lampiran = bws["df_bldg"].drop(columns=["_is_conn", "_warna", "_poly_ring"], errors="ignore")
        doc.add_paragraph(
            f"Total bangunan terdeteksi dalam radius {RADIUS_SKRINING_M} meter dari alur sungai: {len(df_lampiran)} unit. "
            "Data diurutkan berdasarkan jarak terdekat dengan alur sungai:"
        )
        tambah_tabel_df(doc, df_lampiran, font_size=7.2)
    else:
        doc.add_paragraph("Tidak ditemukan bangunan terdeteksi dalam radius 150 meter pada segmen alur ini.")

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
    f"v23_bws_complete_report_{sumber_alur}_{bentuk_penampang}_{radius_sempadan}_{json.dumps(active_coords)}".encode("utf-8")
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
        cache_ver="v23_bws_complete_report"
    )

    with st.expander("📄 UNDUH LAPORAN SURVEI AWAL BWS LENGKAP & DETAIL (WORD .DOCX + RUMUS + PETA + TANYA JAWAB INSTANSI)", expanded=True):
        col_exp_info, col_exp_btn1, col_exp_btn2 = st.columns([2.2, 1.1, 1.0])
        with col_exp_info:
            st.markdown(
                "**Paket Laporan Teknis 7 Bab + Lampiran:** Memuat sumber data input, **rumus matematis lengkap (Rasional, Kirpich, Manning, HAND)**, "
                "**Peta Situasi 2D & Sempadan**, **Model Medan 3D**, **Grafik Cross & Long Section (300 DPI)**, zonasi bangunan, "
                "**matriks tanya-jawab teknis instansi terkait (BWS, BPBD, PUPR)**, serta koordinat seluruh bangunan."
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
                    st.session_state["ready_docx_name"] = f"Laporan_Survei_Awal_Hidrolika_BWS_{datetime.now().strftime('%Y%m%d_%H%M')}.docx"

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
