import os
import json
import requests
import pandas as pd
from datetime import datetime
import gspread
from google.oauth2.service_account import Credentials

# --- CONFIGURACIÓN DESDE VARIABLES DE ENTORNO ---
TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
SHEET_NAME = os.environ.get("SHEET_NAME", "Inventario_Farmacia")
GOOGLE_CREDS_JSON = os.environ["GOOGLE_CREDS_JSON"]

def conectar_sheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds_dict = json.loads(GOOGLE_CREDS_JSON)
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    client = gspread.authorize(creds)
    return client.open(SHEET_NAME).sheet1

def enviar_telegram(mensaje: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": mensaje,
        "parse_mode": "Markdown"
    }
    resp = requests.post(url, json=payload, timeout=15)
    resp.raise_for_status()
    print("Alerta enviada por Telegram correctamente.")

def main():
    sheet = conectar_sheet()
    records = sheet.get_all_records()
    if not records:
        print("Inventario vacío.")
        return

    df = pd.DataFrame(records)
    hoy = datetime.now().date()
    alertas = []

    for _, row in df.iterrows():
        fecha_str = str(row.get("fecha_vencimiento", "")).strip()
        if not fecha_str:
            continue
        try:
            fecha_venc = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            continue

        dias_restantes = (fecha_venc - hoy).days
        medicamento = row.get("nombre_medicamento", "Sin nombre")
        lote = row.get("lote", "-")
        stock = int(row.get("cantidad", 0) or 0)

        # Avisa cuando faltan 60 días o menos (solo si aún hay stock)
        if stock > 0 and dias_restantes <= 60:
            if dias_restantes < 0:
                estado = f"VENCIDO hace {abs(dias_restantes)} días"
            elif dias_restantes == 0:
                estado = "VENCE HOY"
            else:
                estado = f"Faltan {dias_restantes} días"
            alertas.append(f"• *{medicamento}* (Lote: {lote}) | Stock: {stock} | {estado}")

    if alertas:
        mensaje = "🚨 *ALERTA DE VENCIMIENTO - INVENTARIO*\n\n" + "\n".join(alertas)
        enviar_telegram(mensaje)
    else:
        print("No hay medicamentos próximos a vencer.")

if __name__ == "__main__":
    main()
