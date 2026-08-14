import cloudscraper
import html
import re
import os
import sys
import logging
import threading
from bs4 import BeautifulSoup
from flask import Flask
from waitress import serve
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 📋 LOGGING
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("idekfx_bot")
logging.getLogger("apscheduler").setLevel(logging.WARNING)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# ⚙️ CONFIGURACIÓN
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

if not TELEGRAM_TOKEN or not CHAT_ID:
    logger.error(
        "FALTAN variables de entorno TELEGRAM_TOKEN y/o CHAT_ID. "
        "Configúralas en Railway (Settings > Variables). "
        "El bot NO arrancará sin ellas."
    )
    sys.exit(1)

# Día y hora en TIEMPO REAL de Nueva York — sin importar si Railway
# corre el contenedor en UTC. APScheduler + CronTrigger(timezone=...)
# maneja automáticamente el cambio de horario de verano (DST) de EE.UU.
DIA_SEMANAL = os.environ.get("DIA_SEMANAL", "sun")   # formato cron: mon,tue,wed,thu,fri,sat,sun
HORA_NY = int(os.environ.get("HORA_NY", "5"))         # 0-23
MINUTO_NY = int(os.environ.get("MINUTO_NY", "0"))     # 0-59
TIMEZONE_NY = "America/New_York"

DIVISAS_INTERES = ["EUR", "GBP", "JPY", "NZD", "AUD", "USD", "CAD", "CHF"]

FF_CALENDAR_URL = "https://www.forexfactory.com/calendar?week=this"

MAPA_IMPACTO = {"red": "HIGH", "ora": "MEDIUM", "yel": "LOW", "gra": "NON_ECONOMIC"}

PALABRAS_INDICADOR_INVERSO = [
    "UNEMPLOYMENT", "CLAIMS", "JOBLESS", "DESEMPLEO", "REDUNDANC",
    "JOB CUTS", "INVENTORIES", "DEFICIT",
]

scheduler = BackgroundScheduler(timezone=TIMEZONE_NY)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 🌐 SERVIDOR FANTASMA (Para la Nube)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
app = Flask(__name__)

@app.route('/')
def home():
    job = scheduler.get_job("resumen_semanal")
    proxima = job.next_run_time if job else "SIN JOB REGISTRADO"
    return (
        "IDEKFX Fundamental Server is ALIVE and RUNNING 24/7 🪐<br>"
        f"Próxima ejecución (America/New_York): {proxima}"
    )

@app.route('/health')
def health():
    job = scheduler.get_job("resumen_semanal")
    if not job:
        return "NO JOB SCHEDULED", 500
    return f"OK - próxima ejecución: {job.next_run_time}", 200

def run_server():
    puerto = int(os.environ.get("PORT", 10000))
    logger.info(f"Iniciando servidor Waitress en puerto {puerto}...")
    serve(app, host="0.0.0.0", port=puerto)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 🧠 MOTOR FUNDAMENTAL — SCRAPING DE FOREX FACTORY (cloudscraper)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def _limpiar_texto(texto_crudo):
    if texto_crudo is None:
        return "---"
    texto_html = html.unescape(str(texto_crudo).strip())
    texto_limpio = re.sub(r'<[^>]+>', '', texto_html).strip()
    return texto_limpio if texto_limpio else "---"


def _a_numero(texto_limpio):
    if texto_limpio in ("---", "", None):
        return None
    val = texto_limpio.upper().replace('%', '').replace(',', '').replace('+', '').replace('−', '-').strip()
    mult = 1
    if val.endswith('K'):
        mult = 1000; val = val[:-1]
    elif val.endswith('M'):
        mult = 1000000; val = val[:-1]
    elif val.endswith('B'):
        mult = 1000000000; val = val[:-1]
    elif val.endswith('T'):
        mult = 1000000000000; val = val[:-1]
    try:
        return float(val) * mult
    except ValueError:
        return None


def _es_pagina_de_bloqueo(html_text):
    marcadores_bloqueo = [
        "just a moment", "checking your browser", "cf-browser-verification",
        "attention required", "performing security verification",
        "access denied", "captcha",
    ]
    texto_lower = html_text.lower()[:3000]
    return any(m in texto_lower for m in marcadores_bloqueo)


def obtener_historial():
    scraper = cloudscraper.create_scraper(
        browser={"browser": "chrome", "platform": "windows", "mobile": False}
    )
    try:
        res = scraper.get(FF_CALENDAR_URL, timeout=25)
        res.raise_for_status()
    except Exception as e:
        logger.error(f"FALLO de red/cloudscraper al pedir el calendario: {e}")
        return []

    if _es_pagina_de_bloqueo(res.text):
        logger.error(
            "BLOQUEADO: Forex Factory devolvió una página de verificación "
            "incluso con cloudscraper. Reintenta más tarde o actualiza "
            "cloudscraper: pip install --upgrade cloudscraper"
        )
        return []

    soup = BeautifulSoup(res.text, "html.parser")
    filas = soup.select("table.calendar__table tr.calendar__row")

    if not filas:
        logger.error(
            "0 filas encontradas. Forex Factory probablemente cambió su "
            "HTML — revisa los selectores CSS de esta función."
        )
        return []

    logger.info(f"OK  {FF_CALENDAR_URL}  -> {len(filas)} filas de calendario encontradas")

    eventos = []
    for fila in filas:
        celda_moneda = fila.select_one("td.calendar__currency")
        celda_evento = fila.select_one("td.calendar__event .calendar__event-title")
        celda_impacto = fila.select_one("td.calendar__impact span")
        celda_actual = fila.select_one("td.calendar__actual span")
        celda_forecast = fila.select_one("td.calendar__forecast span")
        celda_previous = fila.select_one("td.calendar__previous span")

        if not (celda_moneda and celda_evento):
            continue

        divisa = celda_moneda.get_text(strip=True).upper()
        if divisa not in DIVISAS_INTERES:
            continue

        impacto = "NON_ECONOMIC"
        if celda_impacto:
            clases = celda_impacto.get("class", [])
            for clase in clases:
                if clase.startswith("icon--ff-impact-"):
                    sufijo = clase.replace("icon--ff-impact-", "")
                    impacto = MAPA_IMPACTO.get(sufijo, "NON_ECONOMIC")

        sesgo_nativo = None
        if celda_actual:
            clases_actual = celda_actual.get("class", [])
            if "better" in clases_actual:
                sesgo_nativo = "better"
            elif "worse" in clases_actual:
                sesgo_nativo = "worse"

        eventos.append({
            "country": divisa,
            "title": celda_evento.get_text(strip=True),
            "impact": impacto,
            "actual": _limpiar_texto(celda_actual.get_text(strip=True) if celda_actual else ""),
            "forecast": _limpiar_texto(celda_forecast.get_text(strip=True) if celda_forecast else ""),
            "previous": _limpiar_texto(celda_previous.get_text(strip=True) if celda_previous else ""),
            "sesgo_nativo": sesgo_nativo,
        })

    logger.info(f"Total eventos relevantes extraídos: {len(eventos)}")
    return eventos


def generar_resumen():
    eventos = obtener_historial()
    if not eventos:
        logger.error("No se obtuvo NINGÚN evento. Ver logs arriba para la causa exacta.")
        return "❌ Error: No se pudo leer el calendario de Forex Factory (ver logs para la causa exacta)."

    resumen_divisas = {d: {"alcista": 0, "bajista": 0, "neutral": 0, "eventos": []} for d in DIVISAS_INTERES}

    for item in eventos:
        divisa = item["country"]
        if item["impact"] not in ["HIGH", "MEDIUM"]:
            continue

        evento_nombre = item["title"]
        icono_impacto = "🔥" if item["impact"] == "HIGH" else "⚡"
        act_str = item["actual"]
        forecast_str = item["forecast"]
        previous_str = item["previous"]
        benchmark_str = forecast_str if forecast_str != "---" else previous_str

        if act_str == "---":
            estado = "⚪"
            act_str = "[Sin publicar aún]"
        elif item["sesgo_nativo"] == "better":
            estado = "🟢"; resumen_divisas[divisa]["alcista"] += 1
        elif item["sesgo_nativo"] == "worse":
            estado = "🔴"; resumen_divisas[divisa]["bajista"] += 1
        else:
            act_num = _a_numero(act_str)
            benchmark_num = _a_numero(benchmark_str)
            es_inverso = any(p in evento_nombre.upper() for p in PALABRAS_INDICADOR_INVERSO)

            if act_num is not None and benchmark_num is not None and act_num != benchmark_num:
                mejor_si_mayor = not es_inverso
                fue_mejor = (act_num > benchmark_num) == mejor_si_mayor
                if fue_mejor:
                    estado = "🟢"; resumen_divisas[divisa]["alcista"] += 1
                else:
                    estado = "🔴"; resumen_divisas[divisa]["bajista"] += 1
            else:
                estado = "⚪"; resumen_divisas[divisa]["neutral"] += 1

        ref_texto = f"(Ref: {benchmark_str})" if benchmark_str != "---" else "(Sin Ref)"
        resumen_divisas[divisa]["eventos"].append(f"  {estado} {icono_impacto} {evento_nombre}: {act_str} {ref_texto}")

    texto_reporte = "🏛️ **RESUMEN MACROECONÓMICO INSTITUCIONAL** 🏛️\n*(Semana Actual — Forex Factory)*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    hay_datos = False
    for divisa, data in resumen_divisas.items():
        if (data["alcista"] + data["bajista"] + data["neutral"] + len(data["eventos"])) > 0:
            hay_datos = True
            texto_reporte += f"🌍 **{divisa}** | Sesgo Fundamental: "
            if data["alcista"] > data["bajista"]:
                texto_reporte += "**ALCISTA 🟢**\n"
            elif data["bajista"] > data["alcista"]:
                texto_reporte += "**BAJISTA 🔴**\n"
            else:
                texto_reporte += "**NEUTRAL ⚪**\n"
            for ev in data["eventos"]:
                texto_reporte += f"{ev}\n"
            texto_reporte += "\n"

    if not hay_datos:
        texto_reporte += "📉 No hubo eventos de alto/medio impacto para las divisas seleccionadas.\n"
    texto_reporte += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n🪐 IDEKFX – Confirmación Direccional"
    return texto_reporte


def enviar_telegram(mensaje):
    import requests
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": mensaje, "parse_mode": "Markdown"}
    try:
        r = requests.post(url, json=payload, timeout=15)
        if r.status_code != 200:
            logger.error(f"Telegram respondió {r.status_code}: {r.text}")
        else:
            logger.info("Mensaje enviado a Telegram correctamente.")
    except Exception as e:
        logger.error(f"FALLO al enviar a Telegram: {e}")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# ⚙️ AUTOMATIZACIÓN CONTINUA — APScheduler con timezone real
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def tarea_programada():
    """Wrapper defensivo: SIEMPRE atrapa excepciones."""
    try:
        logger.info(f"Ejecutando tarea programada ({HORA_NY:02d}:{MINUTO_NY:02d} NY)...")
        reporte = generar_resumen()
        enviar_telegram(reporte)
        logger.info("Tarea programada completada.")
    except Exception as e:
        logger.exception(f"FALLÓ tarea_programada con excepción no controlada: {e}")


def _registrar_job():
    trigger = CronTrigger(
        day_of_week=DIA_SEMANAL,
        hour=HORA_NY,
        minute=MINUTO_NY,
        timezone=TIMEZONE_NY,
    )
    scheduler.add_job(
        tarea_programada,
        trigger=trigger,
        id="resumen_semanal",
        name="Resumen Semanal Fundamental",
        replace_existing=True,
        # Si Railway reinicia el contenedor y el job "perdió" su ventana
        # por hasta 1 hora, lo ejecuta igual al arrancar en vez de
        # esperar 7 días a la próxima ejecución.
        misfire_grace_time=3600,
    )
    scheduler.start()
    job = scheduler.get_job("resumen_semanal")
    logger.info(
        f"Job registrado: '{DIA_SEMANAL}' a las {HORA_NY:02d}:{MINUTO_NY:02d} "
        f"({TIMEZONE_NY}). Próxima ejecución: {job.next_run_time}"
    )


if __name__ == "__main__":
    t = threading.Thread(target=run_server, daemon=True)
    t.start()

    _registrar_job()

    # El hilo principal se mantiene vivo indefinidamente; el
    # BackgroundScheduler corre en su propio hilo interno.
    try:
        while True:
            threading.Event().wait(3600)
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()
