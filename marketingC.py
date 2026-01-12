# marketingC.py (batch: top N resultados del mismo query)
import os, re, time, requests
from pathlib import Path
from typing import Optional, Dict, List, Tuple

# .env opcional
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

API_KEY = "AIzaSyDZKICJeIbrMC_2QVWaY_rtsCYg-d1jogY"   
SHEET_ID = "1-9h8RaRXEbgZ_adYQWoAGqDT3t3kMt9pnyjgV_bYzBw"       
assert API_KEY, "Falta GOOGLE_PLACES_API_KEY"

# ====== Google Sheets (opcional) ======
USE_SHEETS = False
BASE_DIR = Path(__file__).resolve().parent
CRED_PATH = BASE_DIR / "credentials.json"
WORKSHEET_TITLE = "RestosCampaña"   # 👈 cambia si tu pestaña tiene otro nombre

if SHEET_ID and CRED_PATH.exists():
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        CREDS = Credentials.from_service_account_file(
            str(CRED_PATH),
            scopes=[
                "https://www.googleapis.com/auth/spreadsheets",
                "https://www.googleapis.com/auth/drive",
            ],
        )
        GSPREAD = gspread.authorize(CREDS)
        SPREAD = GSPREAD.open_by_key(SHEET_ID)
        try:
            SHEET = SPREAD.worksheet(WORKSHEET_TITLE)
        except gspread.exceptions.WorksheetNotFound:
            SHEET = SPREAD.add_worksheet(title=WORKSHEET_TITLE, rows=200, cols=20)

        USE_SHEETS = True
        print("🟢 Sheets listo →", SHEET.title, "|", SPREAD.url)
    except Exception as e:
        print("🔴 No se pudo inicializar Google Sheets:", repr(e))
else:
    if not SHEET_ID: print("🟡 SHEET_ID no definido.")
    if not CRED_PATH.exists(): print("🟡 credentials.json no encontrado junto al script.")

# ====== Constantes ======
HEADERS = ["Nombre","Dirección","Teléfono","Web","Instagram","Facebook","Email","Query"]

def ensure_headers():
    if not USE_SHEETS:
        return
    try:
        first_row = SHEET.row_values(1)
        if first_row != HEADERS:
            SHEET.update('A1', [HEADERS])  # reescribe/crea encabezado
    except Exception as e:
        print("⚠️ No se pudo asegurar encabezados:", repr(e))

def format_whatsapp(phone: Optional[str]) -> Optional[str]:
    """Convierte un número a formato wa.me, quitando espacios y símbolos."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)  # quita todo lo que no sea número
    if not digits.startswith("54"):    # 👈 si querés asegurar código país
        digits = "54" + digits
    return f"https://wa.me/{digits}"

# ====== Utilidades ======
def find_socials_and_email(website_url: Optional[str]) -> Dict[str, Optional[str]]:
    out = {"instagram": None, "facebook": None, "email": None}
    if not website_url:
        return out
    try:
        html = requests.get(website_url, timeout=12).text
        ig = re.search(r'https?://(www\.)?instagram\.com/[A-Za-z0-9_.\-]+', html, re.I)
        fb = re.search(r'https?://(www\.)?facebook\.com/[A-Za-z0-9_.\-]+', html, re.I)
        mailto = re.search(r'mailto:([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})', html, re.I)
        email_txt = re.search(r'([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})', html)
        if ig: out["instagram"] = ig.group(0).split('?')[0].rstrip('/')
        if fb: out["facebook"] = fb.group(0).split('?')[0].rstrip('/')
        if mailto: out["email"] = mailto.group(1)
        elif email_txt: out["email"] = email_txt.group(1)
    except Exception:
        pass
    return out

def text_search_pages(query: str, limit: int) -> List[dict]:
    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    params = {"query": query, "key": API_KEY, "language": "es", "region": "ar"}
    out, seen = [], set()
    while len(out) < limit:
        r = requests.get(url, params=params, timeout=15)
        r.raise_for_status()
        j = r.json()
        results = j.get("results", [])
        for res in results:
            pid = res.get("place_id")
            if not pid or pid in seen:
                continue
            out.append(res)
            seen.add(pid)
            if len(out) >= limit:
                break
        nxt = j.get("next_page_token")
        if not nxt or len(out) >= limit:
            break
        time.sleep(2.1)
        params = {"pagetoken": nxt, "key": API_KEY}
    return out[:limit]

def place_details_min(place_id: str) -> Tuple[Optional[dict], str, str]:
    url = "https://maps.googleapis.com/maps/api/place/details/json"
    fields = "name,formatted_address,formatted_phone_number,website,place_id"
    params = {"place_id": place_id, "fields": fields, "key": API_KEY, "language": "es"}
    r = requests.get(url, params=params, timeout=15)
    r.raise_for_status()
    j = r.json()
    return j.get("result"), j.get("status",""), j.get("error_message","")

def row_from_detail(det: dict, query: str) -> Dict[str, Optional[str]]:
    name = det.get("name")
    address = det.get("formatted_address")
    raw_phone = det.get("formatted_phone_number")
    phone = format_whatsapp(raw_phone)
    website = det.get("website")
    socials = find_socials_and_email(website)
    return {
        "Nombre": name,
        "Dirección": address,
        "Teléfono": phone,
        "Web": website,
        "Instagram": socials["instagram"],
        "Facebook": socials["facebook"],
        "Email": socials["email"],
        "Query": query,
    }

def row_from_text_result(res: dict, query: str) -> Dict[str, Optional[str]]:
    name = res.get("name")
    address = res.get("formatted_address")
    return {
        "Nombre": name,
        "Dirección": address,
        "Teléfono": None,
        "Web": None,
        "Instagram": None,
        "Facebook": None,
        "Email": None,
        "Query": query,
    }

def ensure_headers():
    if not USE_SHEETS:
        return
    if not SHEET.get_all_values():
        SHEET.append_row(HEADERS)

def save_rows(rows):
    if not USE_SHEETS:
        return
    ensure_headers()
    values = [[row.get(h) or "" for h in HEADERS] for row in rows]

    try:
        # método confiable del API (Spreadsheet scope)
        SHEET.spreadsheet.values_append(
            f"{SHEET.title}!A1",
            params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
            body={"values": values},
        )
        print(f"📄 Guardadas {len(rows)} filas (values_append).")
    except Exception as e:
        print("⚠️ values_append falló, uso fallback fila por fila:", repr(e))
        try:
            for v in values:
                SHEET.append_row(v, value_input_option="RAW")
                time.sleep(1)  # evita límites
            print(f"📄 Guardadas {len(rows)} filas (fallback secuencial).")
        except Exception as e2:
            print("🔴 Error guardando filas en fallback:", repr(e2))

# ====== Runner batch ======
def run_batch(query: str, limit: int = 11) -> List[Dict[str, Optional[str]]]:
    print(f"🔎 Buscando hasta {limit} lugares para: {query}")
    results = text_search_pages(query, limit)
    if not results:
        print("❌ No se encontraron resultados.")
        return []

    rows = []
    for res in results:
        pid = res.get("place_id")
        det, st, err = place_details_min(pid)
        if st != "OK" or not det:
            print(f"⚠️ Details falló (pid={pid}) status={st} err={err}")
            rows.append(row_from_text_result(res, query))
            continue
        rows.append(row_from_detail(det, query))
    return rows

def reset_sheet():
    if not USE_SHEETS:
        return
    SHEET.clear()                 # borra todo
    SHEET.update('A1', [HEADERS]) # repone encabezados
    print("🧹 Hoja reseteada.")

def whatsapp_exists(phone_url: str) -> bool:
    """Chequea si un número tiene WhatsApp usando wa.me (no oficial)."""
    if not phone_url:
        return False
    try:
        r = requests.get(phone_url, timeout=10)
        if "invalid" in r.text.lower():
            return False
        return True
    except Exception:
        return False


# ====== Main ======
if __name__ == "__main__":
    query = "todos los restaurantes de San Andrés de Giles, Buenos Aires"
    limit = 60

    rows = run_batch(query, limit=limit)
    
    if not rows:
        exit(0)

    print(f"✅ Obtenidos {len(rows)} lugares.")
    for i, r in enumerate(rows, 1):
        print(f"{i:02d}. {r['Nombre']} — {r['Dirección']} — {r['Web'] or 'sin web'}")
    
    # reset_sheet()

    save_rows(rows)
    if not USE_SHEETS:
        print("ℹ️ Para guardar en Sheets, definí SHEET_ID y ubicá credentials.json junto al script.")
