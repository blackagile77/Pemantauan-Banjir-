import json
import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import ee
import folium
from folium.plugins import Draw
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh
from streamlit_folium import st_folium

# ==============================================================================
# 1. KONFIGURASI HALAMAN & AUTO-REFRESH (SETIAP 5 MENIT)
# ==============================================================================
st.set_page_config(
    page_title="Pemantauan Banjir Real-Time - Sungai KPS Telaga Biru",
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

# Koordinat alur sungai berkelok Desa Dumati - Telaga Biru (menggantikan 5 titik lurus lama)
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

if "sumber_alur_radio" not in st.session_state:
    st.session_state["sumber_alur_radio"] = "Otomatis Lembah Alami (MERIT Hydro)"

with st.sidebar:
    st.header("⚙️ Parameter Sungai & Kajian")
    sumber_alur = st.radio(
        "Sumber Garis Alur Sungai:",
        ["Otomatis Lembah Alami (MERIT Hydro)", "Gambar Manual di Peta / Default"],
        key="sumber_alur_radio"
    )
    if st.button("Reset Garis Gambar Manual"):
        st.session_state["custom_river_coords"] = DEFAULT_RIVER_COORDS
        st.rerun()

    st.divider()
    st.caption("Sesuaikan dimensi palung sungai untuk perhitungan debit Manning:")
    b_width = st.number_input("Lebar Dasar Sungai (m)", min_value=1.0, max_value=50.0, value=4.0, step=0.5)
    h_bank = st.number_input("Tinggi Tebing Sungai (m)", min_value=0.5, max_value=10.0, value=1.2, step=0.1)
    n_manning = st.number_input("Kekasaran Manning (n)", min_value=0.015, max_value=0.150, value=0.045, step=0.005, format="%.3f")
    
    st.divider()
    mode_simulasi = st.selectbox(
        "Mode Uji Peringatan Banjir:",
        ["Real-Time Otomatis (BMKG / Satelit)", "Simulasi WASPADA (Hujan 15 mm)", "Simulasi AWAS (Hujan Ekstrem 45 mm)"]
    )
    tampilkan_kontur = st.checkbox("Tampilkan Kontur Lembah 2m", value=True)
    tampilkan_hidrologi = st.checkbox("Tampilkan Tabel Hidrologi & Simulasi Debit", value=True)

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
        "kond
