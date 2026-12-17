import streamlit as st
import pandas as pd
import requests
from datetime import datetime, date
import gspread
from google.oauth2.service_account import Credentials

# --- CONFIGURACIÓN ---
st.set_page_config(page_title="Inventario Farmacia", page_icon="💊", layout="wide")
COLUMNAS = ["id_lote", "nombre_medicamento", "lote", "cantidad", "fecha_vencimiento", "precio"]

SHEET_ID = st.secrets["SHEET_ID"]
TELEGRAM_TOKEN = st.secrets["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = st.secrets["TELEGRAM_CHAT_ID"]

# --- CONEXIÓN A GOOGLE SHEETS ---
def obtener_hoja():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(SHEET_ID).sheet1

def cargar_datos():
    hoja = obtener_hoja()
    records = hoja.get_all_records()
    if not records:
        return pd.DataFrame(columns=COLUMNAS)
    df = pd.DataFrame(records)
    for col in COLUMNAS:
        if col not in df.columns:
            df[col] = ""
    df["cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce").fillna(0).astype(int)
    df["precio"] = pd.to_numeric(df["precio"], errors="coerce").fillna(0.0)
    return df[COLUMNAS]

def guardar_datos(df):
    hoja = obtener_hoja()
    hoja.clear()
    datos = [COLUMNAS] + df[COLUMNAS].astype(str).values.tolist()
    hoja.update("A1", datos)

def calcular_estado(fecha_str):
    try:
        fecha_venc = datetime.strptime(str(fecha_str).strip(), "%Y-%m-%d").date()
        dias = (fecha_venc - date.today()).days
        if dias < 0:
            return dias, f"🔴 VENCIDO ({abs(dias)} d)"
        elif dias <= 30:
            return dias, f"🔴 Urgente ({dias} d)"
        elif dias <= 60:
            return dias, f"🟡 Por vencer ({dias} d)"
        else:
            return dias, f"🟢 OK ({dias} d)"
    except Exception:
        return 9999, "⚪ Fecha inválida"

def enviar_alerta_telegram(mensaje):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": mensaje, "parse_mode": "Markdown"}
    resp = requests.post(url, json=payload, timeout=15)
    return resp.status_code == 200

# --- INTERFAZ PRINCIPAL ---
st.title("💊 Control de Inventario - Farmacia")
st.caption("Conectado en tiempo real a Google Sheets y alertas por Telegram")

df = cargar_datos()

with st.sidebar:
    st.header("➕ Registrar Medicamento")
    with st.form("form_registro", clear_on_submit=True):
        nombre = st.text_input("Nombre del medicamento")
        lote = st.text_input("Número de lote")
        cantidad = st.number_input("Cantidad en stock", min_value=1, step=1, value=10)
        fecha_venc = st.date_input("Fecha de vencimiento", value=date.today())
        precio = st.number_input("Precio unitario (S/)", min_value=0.0, step=0.5, format="%.2f")
        submitted = st.form_submit_button("Guardar en inventario", use_container_width=True)

        if submitted:
            if not nombre.strip() or not lote.strip():
                st.error("Ingresa el nombre del medicamento y el lote.")
            else:
                nuevo_id = f"L-{len(df) + 1:04d}"
                nueva_fila = pd.DataFrame([{
                    "id_lote": nuevo_id,
                    "nombre_medicamento": nombre.strip(),
                    "lote": lote.strip(),
                    "cantidad": int(cantidad),
                    "fecha_vencimiento": fecha_venc.strftime("%Y-%m-%d"),
                    "precio": float(precio)
                }])
                df = pd.concat([df, nueva_fila], ignore_index=True)
                guardar_datos(df)
                st.success(f"Guardado en Google Sheets: {nombre}")
                st.rerun()

    st.divider()
    st.header("🔔 Alerta Manual a Telegram")
    if st.button("Enviar alertas de vencimiento ahora", use_container_width=True):
        if df.empty:
            st.warning("No hay medicamentos registrados.")
        else:
            alertas = []
            for _, row in df.iterrows():
                dias, estado = calcular_estado(row["fecha_vencimiento"])
                if int(row["cantidad"]) > 0 and dias <= 60:
                    alertas.append(f"• *{row['nombre_medicamento']}* (Lote: {row['lote']}) | Stock: {row['cantidad']} | {estado}")
            if alertas:
                texto = "🚨 *ALERTA DE VENCIMIENTO - INVENTARIO*\n\n" + "\n".join(alertas)
                if enviar_alerta_telegram(texto):
                    st.success("¡Alerta enviada a Telegram!")
                else:
                    st.error("Error al enviar. Revisa el token o Chat ID.")
            else:
                st.info("No hay medicamentos con 60 días o menos para vencer.")

if not df.empty:
    estados = df["fecha_vencimiento"].apply(calcular_estado)
    df["dias_restantes"] = [e[0] for e in estados]
    df["estado"] = [e[1] for e in estados]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total de lotes", len(df))
    col2.metric("Unidades en stock", int(df["cantidad"].sum()))
    col3.metric("🟡 Por vencer (≤ 60 d)", int(((df["dias_restantes"] > 30) & (df["dias_restantes"] <= 60) & (df["cantidad"] > 0)).sum()))
    col4.metric("🔴 Urgente / Vencido (≤ 30 d)", int(((df["dias_restantes"] <= 30) & (df["cantidad"] > 0)).sum()))

    st.divider()

    busqueda = st.text_input("🔍 Buscar medicamento o lote:")
    df_vista = df.copy()
    if busqueda:
        df_vista = df_vista[
            df_vista["nombre_medicamento"].str.contains(busqueda, case=False, na=False) |
            df_vista["lote"].str.contains(busqueda, case=False, na=False)
        ]

    df_vista = df_vista.sort_values(by="dias_restantes")
    st.dataframe(
        df_vista[["id_lote", "nombre_medicamento", "lote", "cantidad", "fecha_vencimiento", "precio", "estado"]],
        use_container_width=True,
        hide_index=True
    )

    st.subheader("📉 Descontar Stock (Venta / Salida)")
    c1, c2, c3 = st.columns([3, 1, 1])
    opciones = [f"{r['id_lote']} | {r['nombre_medicamento']} (Lote: {r['lote']} - Stock: {r['cantidad']})" for _, r in df.iterrows()]
    seleccion = c1.selectbox("Selecciona el lote", opciones)
    cant_desc = c2.number_input("Cantidad a descontar", min_value=1, step=1, value=1)
    if c3.button("Descontar", use_container_width=True):
        id_sel = seleccion.split(" | ")[0]
        idx = df.index[df["id_lote"] == id_sel][0]
        stock_actual = int(df.at[idx, "cantidad"])
        if cant_desc > stock_actual:
            st.error("No hay suficiente stock.")
        else:
            df.at[idx, "cantidad"] = stock_actual - int(cant_desc)
            guardar_datos(df)
            st.success("Stock actualizado en Google Sheets.")
            st.rerun()
else:
    st.info("Tu inventario en Google Sheets está vacío. Usa el formulario de la izquierda para registrar tu primer medicamento.")
