import json
import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import ee
import folium
from folium.plugins import Draw
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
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

def add_ee_layer(folium_map, ee_object, vis_params, name, show=True, opacity=1.0):
    try:
        if isinstance(ee_object, ee.FeatureCollection):
            ee_object = ee_object.style(**vis_params)
            vis_params = {}
        map_id_dict = ee.Image(ee_object).getMapId(vis_params)
        folium.raster_layers.TileLayer(
            tiles=map_id_dict["tile_fetcher"].url_format,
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
# 3. KONFIGURASI LOKUS & PARAMETER HIDROLOGI SUNGAI (DESA DUMATI - TELAGA BIRU)
# ==============================================================================
LAT_LOKUS = 0.658942
LON_LOKUS = 123.017057
KODE_DESA_BMKG = "75.01.02.2007"
KECAMATAN_PANTAU = ["Telaga Biru", "Limboto", "Tilango"]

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

if "custom_river_coords" not in st.session_state:
    st.session_state["custom_river_coords"] = DEFAULT_RIVER_COORDS

if "draw_version" not in st.session_state:
    st.session_state["draw_version"] = 0

if "sumber_alur_radio" not in st.session_state:
    st.session_state["sumber_alur_radio"] = "Gambar Manual di Peta / Default"

with st.sidebar:
    st.header("⚙️ Parameter Sungai & Kajian")
    sumber_alur = st.radio(
        "Sumber Garis Alur Sungai:",
        ["Otomatis Lembah Alami (MERIT Hydro)", "Gambar Manual di Peta / Default"],
        key="sumber_alur_radio"
    )
    if st.button("Reset ke Garis Default"):
        st.session_state["custom_river_coords"] = DEFAULT_RIVER_COORDS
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
    mode_simulasi = st.selectbox(
        "Mode Uji Peringatan Banjir:",
        ["Real-Time Otomatis (BMKG / Satelit)", "Simulasi WASPADA (Hujan 15 mm)", "Simulasi AWAS (Hujan Ekstrem 45 mm)"]
    )
    tampilkan_kontur = st.checkbox("Tampilkan Kontur Lembah 2m", value=True)
    tampilkan_hidrologi = st.checkbox("Tampilkan Analisis Teknis & Grafik BWS", value=True)

# ==============================================================================
# 4. FUNGSI PENARIKAN DATA REAL-TIME BMKG & SATELIT GEE
# ==============================================================================
def pantau_bmkg_lokus(kode_desa, daftar_kecamatan):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, application/xml, text/xml, */*",
        "Referer": "https://www.bmkg.go.id/"
    }
    wita = timezone(timedelta(hours=8))
    hasil = {
        "waktu_cek": datetime.now(wita).strftime("%Y-%m-%d %H:%M:%S WITA"),
        "sumber_data": "BMKG Publik API (Presisi Desa)",
        "wilayah_terbaca": "Desa Dumati, Kec. Telaga Biru",
        "curah_hujan_mm": None,
        "kondisi_cuaca": "-",
        "suhu_c": "-",
        "kelembapan": "-",
        "nowcast_aktif": False,
        "pesan_nowcast": "Tidak ada peringatan dini ekstrem di DAS ini."
    }

    url_cuaca = f"https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={kode_desa}"
    try:
        res = requests.get(url_cuaca, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            lokasi = data.get("lokasi", {})
            hasil["wilayah_terbaca"] = f"{lokasi.get('desa', 'Dumati')}, Kec. {lokasi.get('kecamatan', 'Telaga Biru')}"
            slot = data["data"][0]["cuaca"][0][0]
            hasil["curah_hujan_mm"] = float(slot.get("tp", 0.0))
            hasil["kondisi_cuaca"] = slot.get("weather_desc", "-")
            hasil["suhu_c"] = f"{slot.get('t', '-')}°C"
            hasil["kelembapan"] = f"{slot.get('hu', '-')}%"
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

# ==============================================================================
# 5. EKSEKUSI PEMANTAUAN REAL-TIME & RENDER PANEL STATUS
# ==============================================================================
status = pantau_bmkg_lokus(KODE_DESA_BMKG, KECAMATAN_PANTAU)

if status["curah_hujan_mm"] is None:
    status["curah_hujan_mm"] = cek_hujan_roi_gee()
    status["sumber_data"] = "Satelit JAXA GSMaP (Akumulasi 24 Jam di ROI)"
    status["kondisi_cuaca"] = "Pemantauan Radar/Satelit"

if mode_simulasi == "Simulasi WASPADA (Hujan 15 mm)":
    status["curah_hujan_mm"] = 15.0
    status["sumber_data"] = "SIMULASI UJI SISTEM"
elif mode_simulasi == "Simulasi AWAS (Hujan Ekstrem 45 mm)":
    status["curah_hujan_mm"] = 45.0
    status["nowcast_aktif"] = True
    status["pesan_nowcast"] = "Simulasi Peringatan Dini Hujan Lebat & Luapan Sungai"
    status["sumber_data"] = "SIMULASI UJI SISTEM"

hujan = status["curah_hujan_mm"]
nowcast = status["nowcast_aktif"]

if nowcast or hujan >= 20.0:
    level = "AWAS - POTENSI BANJIR EKSTREM"
    bg_color, border_color, warna_pin = "#4a0e0e", "#ff4d4d", "red"
elif hujan >= 5.0:
    level = "WASPADA - GENANGAN BANTARAN"
    bg_color, border_color, warna_pin = "#4a2c0e", "#ffa64d", "orange"
else:
    level = "AMAN - KONDISI NORMAL"
    bg_color, border_color, warna_pin = "#0e3b1e", "#2ecc71", "#00FF00"

st.markdown(f"""
<div style="background-color:{bg_color}; border-left: 6px solid {border_color}; padding: 16px 20px; border-radius: 8px; color: #ffffff; margin-bottom: 14px;">
    <div style="display: flex; justify-content: space-between; align-items: center;">
        <span style="font-size: 12px; letter-spacing: 1px; color: #cccccc;">● SISTEM MONITORING HIDROLOGI & EARLY WARNING SUNGAI (AUTO-REFRESH 5 MENIT)</span>
        <span style="font-size: 12px; background: rgba(255,255,255,0.15); padding: 3px 10px; border-radius: 4px;">Update: {status['waktu_cek']}</span>
    </div>
    <h2 style="margin: 8px 0 4px 0; color: {border_color};">{level}</h2>
    <div style="font-size: 14px; line-height: 1.6;">
        <b>Lokus:</b> {status['wilayah_terbaca']} (<code>{LAT_LOKUS:.6f}, {LON_LOKUS:.6f}</code>) &nbsp;|&nbsp;
        <b>Curah Hujan:</b> {hujan} mm ({status['sumber_data']})<br>
        <b>Cuaca:</b> {status['kondisi_cuaca']} (Suhu: {status['suhu_c']} | RH: {status['kelembapan']}) &nbsp;|&nbsp;
        <b>Nowcast BMKG:</b> {'⚠️ AKTIF - ' + status['pesan_nowcast'] if nowcast else 'Tidak ada peringatan cuaca ekstrem'}
    </div>
</div>
""", unsafe_allow_html=True)

# ==============================================================================
# 6. PEMODELAN SPASIAL MORFOLOGI LEMBAH, ZONA BANJIR & BANGUNAN (FOLIUM + GEE)
# ==============================================================================
m = folium.Map(location=[LAT_LOKUS, LON_LOKUS], zoom_start=15, tiles=None)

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

active_coords = st.session_state["custom_river_coords"]

if gee_aktif:
    titik_lokus = ee.Geometry.Point([LON_LOKUS, LAT_LOKUS])
    river_line = ee.Geometry.LineString(active_coords)

    roi_kajian = river_line.buffer(800).union(titik_lokus.buffer(1200))

    dem = (ee.ImageCollection("COPERNICUS/DEM/GLO30")
