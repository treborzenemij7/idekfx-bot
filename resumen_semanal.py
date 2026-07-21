import requests
import html
import re
import time
import schedule
import threading
from datetime import datetime, timezone
from flask import Flask

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# ⚙️ CONFIGURACIÓN
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TELEGRAM_TOKEN = "8902580937:AAF8DF7OICxWGJPo_tPlYlBLtBsgvYmV8IU"
CHAT_ID = "8502646990"
DIVISAS_INTERES = ["EUR", "GBP", "JPY", "NZD", "AUD", "USD", "CAD", "CHF"]

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 🌐 SERVIDOR FANTASMA (Para evadir el apagado de Render)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
app = Flask(__name__)

@app.route('/')
def home():
    return "IDEKFX Fundamental Server is ALIVE and RUNNING 24/7 🪐"

def run_server():
    # Render usa el puerto 10000 por defecto
    app.run(host="0.0.0.0", port=10000)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 🧠 MOTOR FUNDAMENTAL
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def desencriptar_y_limpiar(texto_crudo):
    if texto_crudo is None: return None, "---"
    texto_crudo = str(texto_crudo).strip()
    if texto_crudo in ["", "None", "null"]: return None, "---"
    
    texto_html = html.unescape(texto_crudo)
    texto_limpio = re.sub(r'<[^>]+>', '', texto_html).strip()
    
    if not texto_limpio: return None, "---"

    val = texto_limpio.upper().replace('%', '').replace(',', '').replace('<', '').replace('>', '').replace('+', '').replace('−', '-').strip()
    mult = 1
    if 'K' in val: 
        mult = 1000
        val = val.replace('K', '')
    elif 'M' in val: 
        mult = 1000000
        val = val.replace('M', '')
    elif 'B' in val: 
        mult = 1000000000
        val = val.replace('B', '')
        
    try:
        return float(val) * mult, texto_limpio
    except ValueError:
        return None, texto_limpio

def obtener_historial():
    eventos = []
    urls = [
        "https://nfs.faireconomy.media/ff_calendar_lastweek.json",
        "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    ]
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    for url in urls:
        try:
            res = requests.get(url, headers=headers, timeout=15)
            if res.status_code == 200:
                eventos.extend(res.json())
        except Exception as e:
            print(f"⚠️ Error de red con el servidor: {e}")
            
    return eventos

def generar_resumen():
    eventos = obtener_historial()
    if not eventos:
        return "❌ Error: La base de datos está temporalmente inaccesible."
    
    resumen_divisas = {d: {"alcista": 0, "bajista": 0, "neutral": 0, "eventos": []} for d in DIVISAS_INTERES}
    ahora_utc = datetime.now(timezone.utc)

    for item in eventos:
        divisa = str(item.get("country", "")).upper().strip()
        if divisa not in DIVISAS_INTERES: continue

        impacto_raw = str(item.get("impact", "")).upper().strip()
        if impacto_raw not in ["HIGH", "MEDIUM"]: continue

        fecha_str = item.get("date", "")
        try:
            evento_dt = datetime.fromisoformat(fecha_str)
            if evento_dt > ahora_utc: continue 
        except:
            pass

        evento_nombre = str(item.get("title", "")).strip()
        icono_impacto = "🔥" if impacto_raw == "HIGH" else "⚡"

        act_num, act_str = desencriptar_y_limpiar(item.get("actual"))
        con_num, con_str = desencriptar_y_limpiar(item.get("forecast"))
        prev_num, prev_str = desencriptar_y_limpiar(item.get("previous"))

        benchmark = con_num if con_num is not None else prev_num
        benchmark_str = con_str if con_num is not None else prev_str

        inversos = ["UNEMPLOYMENT", "CLAIMS", "JOBLESS", "DESEMPLEO"]
        es_inverso = any(x in evento_nombre.upper() for x in inversos)

        alcista = bajista = False

        if act_num is None:
            estado = "⚪"
            if act_str == "---": act_str = "[Dato Restringido]" 
        else:
            if benchmark is not None:
                if act_num > benchmark:
                    alcista, bajista = not es_inverso, es_inverso
                elif act_num < benchmark:
                    alcista, bajista = es_inverso, not es_inverso

            if alcista:
                estado = "🟢"
                resumen_divisas[divisa]["alcista"] += 1
            elif bajista:
                estado = "🔴"
                resumen_divisas[divisa]["bajista"] += 1
            else:
                estado = "⚪"
                resumen_divisas[divisa]["neutral"] += 1

        ref_texto = f"(Ref: {benchmark_str})" if benchmark_str != "---" else "(Sin Ref)"
        resumen_divisas[divisa]["eventos"].append(f"  {estado} {icono_impacto} {evento_nombre}: {act_str} {ref_texto}")

    texto_reporte = "🏛️ **RESUMEN MACROECONÓMICO INSTITUCIONAL** 🏛️\n*(Semana Anterior + Actual)*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    
    hay_datos = False
    for divisa, data in resumen_divisas.items():
        total = data["alcista"] + data["bajista"] + data["neutral"] + len(data["eventos"])
        if total > 0:
            hay_datos = True
            texto_reporte += f"🌍 **{divisa}** | Sesgo Fundamental: "
            if data["alcista"] > data["bajista"]: texto_reporte += "**ALCISTA 🟢**\n"
            elif data["bajista"] > data["alcista"]: texto_reporte += "**BAJISTA 🔴**\n"
            else: texto_reporte += "**NEUTRAL ⚪**\n"
            for ev in data["eventos"]: texto_reporte += f"{ev}\n"
            texto_reporte += "\n"

    if not hay_datos:
        texto_reporte += "📉 El servidor no arrojó ningún dato histórico para las divisas seleccionadas.\n"

    texto_reporte += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n🪐 IDEKFX – Confirmación Direccional"
    return texto_reporte

def enviar_telegram(mensaje):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": mensaje, "parse_mode": "Markdown"}
    try:
        requests.post(url, json=payload)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Reporte automático enviado.")
    except Exception as e:
        print(f"❌ Error de red al enviar: {e}")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# ⚙️ AUTOMATIZACIÓN CONTINUA
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def tarea_programada():
    print("Iniciando escaneo automático...")
    reporte = generar_resumen()
    enviar_telegram(reporte)

if __name__ == "__main__":
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("🤖 Servidor IDEKFX Cloud Inicializado...")
    
    # 1. Encender el servidor fantasma en un hilo paralelo
    t = threading.Thread(target=run_server)
    t.start()
    
    # 2. Enviar un reporte inmediato al encender para confirmar conexión
    tarea_programada()
    
    # 3. Programar el ciclo de trabajo (Ejemplo: Cada 8 horas)
    schedule.every(8).hours.do(tarea_programada)
    
    # 4. Mantener el cerebro despierto 24/7
    while True:
        schedule.run_pending()
        time.sleep(60)