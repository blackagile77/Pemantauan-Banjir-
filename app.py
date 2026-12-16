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
        <span style="font-size: 12px; letter-spacing: 1px; color: #cccccc;">● LIVE DASHBOARD PEMANTAUAN BANJIR (AUTO-REFRESH 5 MENIT)</span>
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

# Tambahkan alat gambar garis sungai (Polyline) langsung di peta
Draw(
    export=False,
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

    # Perluas ROI kajian otomatis mengikuti seluruh panjang garis sungai + 800m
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
        riparian_geom = stream_vectors.geometry().buffer(15)
        add_ee_layer(m, natural_stream_mask.selfMask(), {"palette": ["#00ffff"]}, "Alur Sungai Alami (MERIT Hydro)", show=True, opacity=0.9)
    else:
        flood_corridor = river_line.buffer(300)
        river_fc = ee.FeatureCollection([ee.Feature(river_line)])
        river_raster = river_fc.reduceToImage(properties=[], reducer=ee.Reducer.countEvery()).unmask(0)
        river_elev = dem.updateMask(river_raster.gt(0))
        nearest_river_elev = river_elev.focalMean(radius=150, units="meters").unmask(dem)
        local_hand = dem.subtract(nearest_river_elev).max(0).clip(flood_corridor)
        riparian_geom = river_line.buffer(15)
        add_ee_layer(m, river_fc, {"color": "#00ffff", "width": 3}, "Alur Sungai Kajian (Manual)", show=True)

    zone_high = local_hand.lte(1.5).selfMask()
    zone_med = local_hand.gt(1.5).And(local_hand.lte(3.0)).selfMask()
    zone_low = local_hand.gt(3.0).And(local_hand.lte(5.0)).selfMask()
    riparian_buffer = ee.FeatureCollection([ee.Feature(riparian_geom)])

    buildings = ee.FeatureCollection("GOOGLE/Research/open-buildings/v3/polygons").filterBounds(flood_corridor)
    def check_flooded_building(feat):
        centroid = feat.geometry().centroid(1)
        hand_at_bldg = local_hand.reduceRegion(ee.Reducer.first(), centroid, 10).get(local_hand.bandNames().get(0))
        return ee.Feature(centroid).set({"hand_m": hand_at_bldg})

    bldg_centroids = buildings.map(check_flooded_building).filter(ee.Filter.notNull(["hand_m"]))
    impacted_buildings = bldg_centroids.filter(ee.Filter.lte("hand_m", 2.5))

    add_ee_layer(m, riparian_buffer, {"color": "#ffff00", "fillColor": "#ffff0044"}, "Zona Bantaran / Koridor Sungai (15m)", show=True, opacity=0.4)
    add_ee_layer(m, zone_low, {"palette": ["#ffff00"]}, "Zona Banjir Ekstrem (3 - 5m)", show=level.startswith("AWAS"), opacity=0.45)
    add_ee_layer(m, zone_med, {"palette": ["#ff8800"]}, "Zona Banjir Sedang (1.5 - 3m)", show=(not level.startswith("AMAN")), opacity=0.55)
    add_ee_layer(m, zone_high, {"palette": ["#ff0000"]}, "Zona Bahaya Tinggi (0 - 1.5m)", show=True, opacity=0.65)
    add_ee_layer(m, impacted_buildings, {"color": "#ff00ff", "pointSize": 4}, "Titik Bangunan Zona Rawan (<2.5m)", show=True)

    if not level.startswith("AMAN"):
        add_ee_layer(
            m,
            impacted_buildings,
            {"color": "yellow", "fillColor": "red", "pointSize": 7, "width": 2},
            "ALERT: Bangunan Terdampak Aktif",
            show=True
        )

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
    popup=f"<b>Lokus Pantau</b><br>Status: {level}<br>Hujan: {hujan} mm"
).add_to(m)

folium.LayerControl(collapsed=False).add_to(m)

# Key dinamis memastikan coretan gambar lama bersih otomatis saat garis baru selesai dibuat
map_key = f"peta_banjir_{len(active_coords)}_{round(active_coords[0][0], 5)}_{round(active_coords[-1][1], 5)}"
map_output = st_folium(
    m,
    width=None,
    height=600,
    key=map_key,
    returned_objects=["all_drawings", "last_active_drawing"]
)

# Tangkap garis baru baik dari last_active_drawing maupun all_drawings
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

if drawn_coords and len(drawn_coords) >= 2 and drawn_coords != st.session_state["custom_river_coords"]:
    st.session_state["custom_river_coords"] = drawn_coords
    st.session_state["sumber_alur_radio"] = "Gambar Manual di Peta / Default"
    st.rerun()

# Tampilkan koordinat aktif di sidebar agar bisa disalin permanen ke kode
with st.sidebar:
    with st.expander("📋 Koordinat Sungai Aktif (Simpan Permanen)"):
        st.code(json.dumps(st.session_state["custom_river_coords"]), language="json")

# ==============================================================================
# 7. PANEL ANALISIS HIDROLOGI MANNING & SIMULASI DEBIT
# ==============================================================================
if gee_aktif and tampilkan_hidrologi:
    st.divider()
    st.subheader("📊 Analisis Kapasitas Palung Sungai & Simulasi Luapan")

    @st.cache_data(ttl=3600)
    def hitung_hidrologi(b_w, h_b, n_man, coords_tuple):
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
        elev_start = dem_c.reduceRegion(ee.Reducer.first(), ee.Geometry.Point(coords[0]), 10).get("DEM").getInfo() or 100
        elev_end = dem_c.reduceRegion(ee.Reducer.first(), ee.Geometry.Point(coords[-1]), 10).get("DEM").getInfo() or 90
        H_m = max(abs(elev_start - elev_end), 1.0)
        S_slope = H_m / L_m
        tc_min = 0.0195 * (L_m ** 0.77) * (S_slope ** -0.385)

        A_ch = b_w * h_b
        P_wet = b_w + (2 * h_b)
        R_hyd = A_ch / P_wet
        Q_kap = (1.0 / n_man) * A_ch * (R_hyd ** (2 / 3)) * (S_slope ** 0.5)
        I_meluap = Q_kap / (0.00278 * c_runoff * area_ha)

        skenario = [
            ("Hujan Sedang (15 mm/jam)", 15.0),
            ("Hujan Lebat (30 mm/jam)", 30.0),
            ("Hujan Sangat Lebat (50 mm/jam)", 50.0),
            ("Hujan Badai Ekstrem (80 mm/jam)", 80.0)
        ]
        rows = []
        for nama, intensitas in skenario:
            Q_limp = 0.00278 * c_runoff * intensitas * area_ha
            Q_luap = max(0.0, Q_limp - Q_kap)
            tinggi_gen = 0.0 if Q_luap == 0 else (Q_luap / (40.0 * 1.2)) ** 0.6
            ket = "AMAN (Tertampung di palung)" if Q_luap == 0 else ("BANJIR MERENDAM RUMAH" if tinggi_gen >= 0.8 else "WASPADA (Meluap ke bantaran)")
            rows.append({
                "Skenario Hujan": nama,
                "Debit Limpasan (m³/dtk)": round(Q_limp, 2),
                "Debit Meluap (m³/dtk)": round(Q_luap, 2),
                "Tinggi Luapan (m)": round(tinggi_gen, 2),
                "Status Dampak": ket
            })

        return {
            "c_runoff": c_runoff,
            "tc_min": tc_min,
            "Q_kap": Q_kap,
            "I_meluap": I_meluap,
            "df_sim": pd.DataFrame(rows)
        }

    with st.spinner("Menghitung parameter hidrologi DAS & kapasitas palung..."):
        hidro = hitung_hidrologi(b_width, h_bank, n_manning, tuple(tuple(c) for c in active_coords))

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Kapasitas Palung (Q_max)", f"{hidro['Q_kap']:.2f} m³/dtk")
    col2.metric("Ambang Hujan Meluap", f"{hidro['I_meluap']:.1f} mm/jam")
    col3.metric("Waktu Konsentrasi (Tc)", f"{hidro['tc_min']:.1f} menit")
    col4.metric("Koefisien Limpasan (C)", f"{hidro['c_runoff']:.2f}")

    st.dataframe(hidro["df_sim"], width="stretch", hide_index=True)
