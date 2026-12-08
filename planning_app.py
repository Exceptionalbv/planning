import streamlit as st
import csv
import os
import json
from datetime import date, time, datetime, timedelta
import urllib.parse
import re
from io import StringIO

st.set_page_config(page_title="Uitzend Planning", layout="wide")

# ========== LOGIN ==========
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False

USERS = {"planner": "planner123", "admin": "admin2026"}

if not st.session_state.logged_in:
    st.title("🔒 Inloggen")
    st.caption("Prototype Uitzendbureau Planning Tool")
    with st.form("login"):
        username = st.text_input("Gebruikersnaam")
        password = st.text_input("Wachtwoord", type="password")
        if st.form_submit_button("Inloggen", type="primary"):
            if username in USERS and USERS[username] == password:
                st.session_state.logged_in = True
                st.session_state.username = username
                st.rerun()
            else:
                st.error("Onjuiste gegevens")
    st.info("Demo accounts:\n- planner / planner123\n- admin / admin2026")
    st.stop()

# ========== DATA ==========
def load_medewerkers():
    medewerkers = []
    if os.path.exists('medewerkers_cleaned.csv'):
        with open('medewerkers_cleaned.csv', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                row['Eigen_vervoer'] = str(row.get('Eigen_vervoer', '')).lower() in ['true', '1', 'ja', 'yes']
                medewerkers.append(row)
    return medewerkers

if 'medewerkers' not in st.session_state:
    st.session_state.medewerkers = load_medewerkers()

if 'planning' not in st.session_state:
    st.session_state.planning = []

if 'chauffeurs' not in st.session_state:
    st.session_state.chauffeurs = ["Arsoy", "Ridvan", "Erdo", "Sahin", "Mahmut", "Eigen vervoer"]

if 'opdrachtgevers' not in st.session_state:
    st.session_state.opdrachtgevers = [
        "Polderland - Spruiten Binnen", "Polderland - Bloemkool Snijden",
        "Erdotex", "ZZR Agro", "Ammerlaan", "Jami Rotterdam", "Jami Den Haag"
    ]

# ========== HEADER ==========
col_h1, col_h2 = st.columns([4, 1])
with col_h1:
    st.title("📋 Uitzendbureau Planning Tool")
    st.caption(f"Ingelogd als **{st.session_state.username}** | {len(st.session_state.medewerkers)} medewerkers")
with col_h2:
    if st.button("Uitloggen"):
        st.session_state.logged_in = False
        st.rerun()

tab1, tab2, tab3, tab4, tab5 = st.tabs(["👥 Medewerkers", "📅 Planning", "🚗 Chauffeurlijsten + WhatsApp", "➕ Nieuwe medewerker", "⚙️ Beheer"])

def show_table(data, columns):
    if not data:
        st.info("Geen data.")
        return
    header = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join(["---"] * len(columns)) + " |"
    rows = []
    for item in data:
        row = "| " + " | ".join(str(item.get(c, "")) for c in columns) + " |"
        rows.append(row)
    st.markdown(header + "\n" + sep + "\n" + "\n".join(rows))

def optimize_order(stops):
    def sort_key(item):
        adres = item.get('Adres', '').lower()
        for part in adres.split():
            if len(part) == 6 and part[:4].isdigit():
                return part
        return adres
    return sorted(stops, key=sort_key)

def detect_separator(line):
    if "\t" in line:
        return "\t"
    if ";" in line:
        return ";"
    return ","

def looks_like_phone(val):
    digits = re.sub(r'\D', '', str(val))
    return len(digits) >= 8

def looks_like_gender(val):
    return str(val).strip().upper() in ["M", "V", "MAN", "VROUW", "MALE", "FEMALE"]

def looks_like_address(val):
    v = str(val).lower()
    return any(x in v for x in ["straat", "weg", "laan", "plein", "dijk", "kade", "hof", "park", "rotterdam", "den haag", "amsterdam"]) or (len(v) > 15 and any(c.isdigit() for c in v))

def parse_paste(text):
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
    if not lines:
        return [], "Geen data gevonden."

    sep = detect_separator(lines[0])
    rows = [[c.strip() for c in line.split(sep)] for line in lines]

    first_lower = [c.lower() for c in rows[0]]
    has_header = any(x in " ".join(first_lower) for x in ["naam", "name", "telefoon", "tel", "phone", "adres", "address", "geslacht", "gender"])

    if has_header:
        headers = [c.lower() for c in rows[0]]
        data_rows = rows[1:]
    else:
        headers = None
        data_rows = rows

    if not data_rows:
        return [], "Geen data-rijen gevonden."

    col_map = {"Naam": None, "Telefoon": None, "Adres": None, "Geslacht": None, "Eigen_vervoer": None}

    if headers:
        for i, h in enumerate(headers):
            if any(x in h for x in ["naam", "name"]):
                col_map["Naam"] = i
            elif any(x in h for x in ["telefoon", "tel", "phone", "mobiel"]):
                col_map["Telefoon"] = i
            elif any(x in h for x in ["adres", "address", "straat"]):
                col_map["Adres"] = i
            elif any(x in h for x in ["geslacht", "gender"]):
                col_map["Geslacht"] = i
            elif any(x in h for x in ["eigen", "vervoer"]):
                col_map["Eigen_vervoer"] = i
    else:
        num_cols = max(len(r) for r in data_rows)
        scores = {i: {"phone": 0, "gender": 0, "address": 0, "name": 0} for i in range(num_cols)}
        for row in data_rows[:10]:
            for i, val in enumerate(row):
                if i >= num_cols:
                    continue
                if looks_like_phone(val):
                    scores[i]["phone"] += 1
                if looks_like_gender(val):
                    scores[i]["gender"] += 1
                if looks_like_address(val):
                    scores[i]["address"] += 1
                if val and not looks_like_phone(val) and not looks_like_gender(val) and len(val) > 2:
                    scores[i]["name"] += 1
        used = set()
        for field, key in [("Telefoon", "phone"), ("Geslacht", "gender"), ("Adres", "address"), ("Naam", "name")]:
            best = max((i for i in range(num_cols) if i not in used), key=lambda i: scores[i][key], default=None)
            if best is not None and scores[best][key] > 0:
                col_map[field] = best
                used.add(best)
        if col_map["Naam"] is None:
            for i in range(num_cols):
                if i not in used:
                    col_map["Naam"] = i
                    break

    result = []
    for parts in data_rows:
        naam_idx = col_map.get("Naam")
        if naam_idx is None or naam_idx >= len(parts) or not parts[naam_idx]:
            continue
        naam = parts[naam_idx]
        telefoon = parts[col_map["Telefoon"]] if col_map.get("Telefoon") is not None and col_map["Telefoon"] < len(parts) else ""
        adres = parts[col_map["Adres"]] if col_map.get("Adres") is not None and col_map["Adres"] < len(parts) else ""
        geslacht = "M"
        if col_map.get("Geslacht") is not None and col_map["Geslacht"] < len(parts):
            g = parts[col_map["Geslacht"]].upper()
            geslacht = "V" if g in ["V", "VROUW", "FEMALE"] else "M"
        eigen = False
        if col_map.get("Eigen_vervoer") is not None and col_map["Eigen_vervoer"] < len(parts):
            eigen = parts[col_map["Eigen_vervoer"]].lower() in ["ja", "yes", "true", "1"]
        result.append({
            'Naam': naam, 'Telefoon': telefoon, 'Adres': adres,
            'Geslacht': geslacht, 'Eigen_vervoer': eigen,
            'Chauffeur': '', 'Email': ''
        })

    detected = ", ".join([f"{k}={v}" for k, v in col_map.items() if v is not None])
    return result, f"Gevonden: {len(result)} medewerkers (herkend: {detected})"

with tab1:
    st.subheader(f"Medewerkersdatabase ({len(st.session_state.medewerkers)} personen)")
    col1, col2, col3 = st.columns(3)
    with col1:
        search = st.text_input("Zoek op naam", "")
    with col2:
        filter_geslacht = st.selectbox("Filter geslacht", ["Alle", "M", "V"])
    with col3:
        filter_vervoer = st.selectbox("Eigen vervoer", ["Alle", "Ja", "Nee"])

    filtered = st.session_state.medewerkers
    if search:
        filtered = [m for m in filtered if search.lower() in m.get('Naam', '').lower()]
    if filter_geslacht != "Alle":
        filtered = [m for m in filtered if m.get('Geslacht') == filter_geslacht]
    if filter_vervoer == "Ja":
        filtered = [m for m in filtered if m.get('Eigen_vervoer')]
    elif filter_vervoer == "Nee":
        filtered = [m for m in filtered if not m.get('Eigen_vervoer')]

    show_table(filtered, ["Naam", "Telefoon", "Adres", "Geslacht", "Eigen_vervoer"])

    st.subheader("Medewerker verwijderen")
    if st.session_state.medewerkers:
        te_verwijderen = st.selectbox("Kies medewerker om te verwijderen", [""] + [m.get('Naam') for m in st.session_state.medewerkers])
        if te_verwijderen and st.button("Verwijderen", type="secondary"):
            st.session_state.medewerkers = [m for m in st.session_state.medewerkers if m.get('Naam') != te_verwijderen]
            st.success(f"{te_verwijderen} verwijderd.")
            st.rerun()

with tab2:
    st.subheader("Dagelijkse planning maken")
    col1, col2 = st.columns(2)
    with col1:
        plan_datum = st.date_input("Datum", value=date.today())
        klant = st.selectbox("Klant / Opdrachtgever", st.session_state.opdrachtgevers + ["Anders"])
    with col2:
        ophaaltijd = st.time_input("Standaard ophaaltijd", value=time(5, 30))
        chauffeur_keuze = st.selectbox("Chauffeur", st.session_state.chauffeurs + ["Anders"])

    with st.expander("➕ Snel nieuwe medewerker toevoegen"):
        with st.form("snel_toevoegen", clear_on_submit=True):
            s_naam = st.text_input("Naam")
            s_tel = st.text_input("Telefoon")
            s_adres = st.text_input("Adres")
            s_geslacht = st.selectbox("Geslacht", ["M", "V"], key="snel_g")
            s_eigen = st.checkbox("Eigen vervoer")
            if st.form_submit_button("Direct toevoegen"):
                if s_naam:
                    st.session_state.medewerkers.append({
                        'Naam': s_naam, 'Telefoon': s_tel, 'Adres': s_adres,
                        'Geslacht': s_geslacht, 'Eigen_vervoer': s_eigen,
                        'Chauffeur': '', 'Email': ''
                    })
                    st.success(f"{s_naam} toegevoegd!")
                    st.rerun()

    st.write("**Selecteer medewerkers (vink meerdere aan):**")
    filter_col1, filter_col2, filter_col3 = st.columns(3)
    with filter_col1:
        alleen_zonder_eigen = st.checkbox("Alleen zonder eigen vervoer", value=True)
    with filter_col2:
        filter_g = st.selectbox("Alleen geslacht", ["Alle", "M", "V"], key="plan_g")
    with filter_col3:
        zoek_plan = st.text_input("Zoek naam", key="zoek_plan")

    beschikbare = st.session_state.medewerkers
    if alleen_zonder_eigen:
        beschikbare = [m for m in beschikbare if not m.get('Eigen_vervoer')]
    if filter_g != "Alle":
        beschikbare = [m for m in beschikbare if m.get('Geslacht') == filter_g]
    if zoek_plan:
        beschikbare = [m for m in beschikbare if zoek_plan.lower() in m.get('Naam', '').lower()]

    col_sel1, col_sel2 = st.columns(2)
    with col_sel1:
        if st.button("Alles selecteren"):
            for m in beschikbare:
                st.session_state[f"chk_{m.get('Naam')}"] = True
            st.rerun()
    with col_sel2:
        if st.button("Alles deselecteren"):
            for m in beschikbare:
                st.session_state[f"chk_{m.get('Naam')}"] = False
            st.rerun()

    selected = []
    cols = st.columns(3)
    for i, m in enumerate(beschikbare):
        naam = m.get('Naam', '')
        key = f"chk_{naam}"
        if key not in st.session_state:
            st.session_state[key] = False
        with cols[i % 3]:
            if st.checkbox(f"{naam} ({m.get('Geslacht', '')})", key=key):
                selected.append(naam)

    st.caption(f"**{len(selected)}** geselecteerd")

    if st.button("Toevoegen aan planning", type="primary") and selected:
        for naam in selected:
            med = next((m for m in st.session_state.medewerkers if m.get('Naam') == naam), None)
            if med:
                chauffeur = 'Eigen vervoer' if med.get('Eigen_vervoer') else chauffeur_keuze
                st.session_state.planning.append({
                    'Datum': str(plan_datum),
                    'Klant': klant,
                    'Naam': naam,
                    'Chauffeur': chauffeur,
                    'Ophaaltijd': ophaaltijd.strftime("%H:%M"),
                    'Opmerking': ''
                })
        for naam in selected:
            st.session_state[f"chk_{naam}"] = False
        st.success(f"{len(selected)} medewerkers toegevoegd!")
        st.rerun()

    st.subheader("Huidige planning")
    if st.session_state.planning:
        show_table(st.session_state.planning, ["Datum", "Klant", "Naam", "Chauffeur", "Ophaaltijd"])
        if st.button("Planning wissen"):
            st.session_state.planning = []
            st.rerun()
    else:
        st.info("Nog geen planning.")

with tab3:
    st.subheader("Chauffeurlijsten + WhatsApp + Google Maps")
    if not st.session_state.planning:
        st.warning("Maak eerst een planning aan.")
    else:
        datum_filter = st.date_input("Filter op datum", value=date.today(), key="filter_datum")
        plan_dag = [p for p in st.session_state.planning if p.get('Datum') == str(datum_filter)]

        if not plan_dag:
            st.info(f"Geen planning voor {datum_filter}")
        else:
            st.markdown("### ⏱️ Automatische ophaaltijden")
            col_t1, col_t2 = st.columns(2)
            with col_t1:
                start_tijd = st.time_input("Starttijd eerste stop", value=time(5, 30), key="start_tijd")
            with col_t2:
                minuten_tussen = st.number_input("Minuten tussen stops", min_value=1, max_value=30, value=8, key="minuten_tussen")

            st.markdown("### 🚗 Naar chauffeurs")
            chauffeurs = sorted(set(p.get('Chauffeur') for p in plan_dag if p.get('Chauffeur') != "Eigen vervoer"))
            for chauffeur in chauffeurs:
                lijst = [p for p in plan_dag if p.get('Chauffeur') == chauffeur]
                if not lijst:
                    continue
                st.markdown(f"**{chauffeur}** ({len(lijst)} personen)")

                stops = []
                for p in lijst:
                    med = next((m for m in st.session_state.medewerkers if m.get('Naam') == p.get('Naam')), {})
                    stops.append({
                        'Ophaaltijd': p.get('Ophaaltijd'),
                        'Naam': p.get('Naam'),
                        'Adres': med.get('Adres', ''),
                        'Telefoon': med.get('Telefoon', ''),
                        'Klant': p.get('Klant')
                    })
                optimized = optimize_order(stops)

                huidige_tijd = datetime.combine(date.today(), start_tijd)
                for stop in optimized:
                    stop['Berekende_tijd'] = huidige_tijd.strftime("%H:%M")
                    huidige_tijd += timedelta(minutes=minuten_tussen)

                st.caption(f"Volgorde met automatische tijden (start {start_tijd.strftime('%H:%M')}, +{minuten_tussen} min per stop):")
                show_table(optimized, ["Berekende_tijd", "Naam", "Adres", "Telefoon", "Klant"])

                msg_lines = [
                    f"Goedemorgen {chauffeur} 👋",
                    f"Hier is je ophaallijst voor {datum_filter.strftime('%d-%m-%Y')}:",
                    ""
                ]
                for i, r in enumerate(optimized, 1):
                    msg_lines.append(f"{i}. {r['Berekende_tijd']} – {r['Naam']}")
                    msg_lines.append(f"   📍 {r['Adres']}")
                    msg_lines.append(f"   📞 {r['Telefoon']}")
                    msg_lines.append("")
                msg_lines.append("Succes vandaag! 🚐")
                msg = "\n".join(msg_lines)
                encoded = urllib.parse.quote(msg)
                wa_link = f"https://wa.me/?text={encoded}"

                adressen = [s['Adres'] for s in optimized if s.get('Adres')]
                if adressen:
                    maps_parts = [urllib.parse.quote(a) for a in adressen]
                    maps_url = "https://www.google.com/maps/dir/" + "/".join(maps_parts)
                    col_wa, col_maps = st.columns(2)
                    with col_wa:
                        st.link_button(f"📱 WhatsApp naar {chauffeur}", wa_link, type="primary")
                    with col_maps:
                        st.link_button("🗺️ Google Maps route", maps_url)
                else:
                    st.link_button(f"📱 WhatsApp naar {chauffeur}", wa_link, type="primary")
                st.divider()

            st.markdown("### 👤 Naar medewerkers")
            for p in plan_dag:
                med = next((m for m in st.session_state.medewerkers if m.get('Naam') == p.get('Naam')), {})
                if med.get('Eigen_vervoer'):
                    continue
                tel = str(med.get('Telefoon', '')).replace(" ", "").replace("-", "").replace("+", "")
                if tel.startswith("06"):
                    tel = "31" + tel[1:]
                elif not tel.startswith("31") and len(tel) >= 9:
                    tel = "31" + tel.lstrip("0")

                msg_med = (
                    f"Hallo {p.get('Naam')} 👋\n\n"
                    f"Je wordt morgen om *{p.get('Ophaaltijd')}* opgehaald door *{p.get('Chauffeur')}*.\n"
                    f"📍 Ophaaladres: {med.get('Adres', '')}\n\n"
                    f"Zorg dat je op tijd klaarstaat. Tot dan!"
                )
                encoded_med = urllib.parse.quote(msg_med)
                wa_med = f"https://wa.me/{tel}?text={encoded_med}" if tel and len(tel) > 8 else f"https://wa.me/?text={encoded_med}"
                col_m1, col_m2 = st.columns([3, 1])
                with col_m1:
                    st.write(f"**{p.get('Naam')}** · {p.get('Ophaaltijd')} · {p.get('Chauffeur')}")
                with col_m2:
                    st.link_button("📱 WhatsApp", wa_med)

with tab4:
    st.subheader("Nieuwe medewerker toevoegen")

    with st.form("nieuwe_medewerker"):
        naam = st.text_input("Volledige naam")
        telefoon = st.text_input("Telefoon")
        adres = st.text_input("Adres")
        geslacht = st.selectbox("Geslacht", ["M", "V"])
        eigen_vervoer = st.checkbox("Eigen vervoer")
        chauffeur = st.text_input("Voorkeurschauffeur")
        if st.form_submit_button("Toevoegen"):
            if naam:
                st.session_state.medewerkers.append({
                    'Naam': naam, 'Telefoon': telefoon, 'Adres': adres,
                    'Geslacht': geslacht, 'Eigen_vervoer': eigen_vervoer,
                    'Chauffeur': chauffeur, 'Email': ''
                })
                st.success(f"{naam} toegevoegd!")
                st.rerun()

    st.divider()

    st.subheader("📥 Excel- of CSV-bestand uploaden")
    st.caption("De app herkent automatisch welke kolom wat is, ongeacht de volgorde.")
    uploaded = st.file_uploader("Kies Excel (.xlsx) of CSV", type=["xlsx", "xls", "csv"])
    if uploaded:
        try:
            if uploaded.name.endswith(".csv"):
                content = uploaded.getvalue().decode("utf-8")
                new_meds, msg = parse_paste(content)
            else:
                try:
                    import openpyxl
                    from io import BytesIO
                    wb = openpyxl.load_workbook(BytesIO(uploaded.getvalue()), data_only=True)
                    ws = wb.active
                    data = list(ws.iter_rows(values_only=True))
                    if data:
                        text = "\n".join(["\t".join([str(c) if c is not None else "" for c in row]) for row in data])
                        new_meds, msg = parse_paste(text)
                    else:
                        new_meds, msg = [], "Leeg bestand"
                except ImportError:
                    st.error("Voor Excel: typ in terminal: pip install openpyxl")
                    new_meds, msg = [], ""
            if new_meds:
                st.success(msg)
                show_table(new_meds[:5], ["Naam", "Telefoon", "Adres", "Geslacht"])
                if st.button("Toevoegen aan database", type="primary"):
                    st.session_state.medewerkers.extend(new_meds)
                    st.success(f"{len(new_meds)} medewerkers toegevoegd!")
                    st.rerun()
            elif msg:
                st.warning(msg)
        except Exception as e:
            st.error(f"Fout bij lezen bestand: {e}")

    st.divider()

    st.subheader("📋 Plakken vanuit Excel")
    st.caption("Volgorde maakt niet uit. De app herkent automatisch naam, telefoon, adres en geslacht.")
    paste_data = st.text_area(
        "Plak hier de Excel-gegevens",
        height=180,
        placeholder="Plak hier je gegevens (met of zonder kolomnamen)..."
    )
    if paste_data.strip():
        new_meds, msg = parse_paste(paste_data)
        if new_meds:
            st.info(msg)
            show_table(new_meds[:5], ["Naam", "Telefoon", "Adres", "Geslacht"])
            if st.button("Importeren vanuit plakken", type="primary"):
                st.session_state.medewerkers.extend(new_meds)
                st.success(f"{len(new_meds)} medewerkers toegevoegd!")
                st.rerun()
        else:
            st.warning(msg or "Geen medewerkers herkend.")

with tab5:
    st.subheader("Beheer")

    col_b1, col_b2 = st.columns(2)

    with col_b1:
        st.markdown("### 🚐 Chauffeurs")
        st.write("Huidige chauffeurs:")
        for c in st.session_state.chauffeurs:
            st.write(f"- {c}")
        nieuwe_chauffeur = st.text_input("Nieuwe chauffeur", key="nieuwe_ch")
        if st.button("Chauffeur toevoegen") and nieuwe_chauffeur:
            if nieuwe_chauffeur not in st.session_state.chauffeurs:
                st.session_state.chauffeurs.append(nieuwe_chauffeur)
                st.success(f"{nieuwe_chauffeur} toegevoegd.")
                st.rerun()
        te_verw_ch = st.selectbox("Verwijder chauffeur", [""] + st.session_state.chauffeurs, key="verw_ch")
        if te_verw_ch and st.button("Chauffeur verwijderen"):
            st.session_state.chauffeurs = [c for c in st.session_state.chauffeurs if c != te_verw_ch]
            st.success(f"{te_verw_ch} verwijderd.")
            st.rerun()

    with col_b2:
        st.markdown("### 🏢 Opdrachtgevers")
        st.write("Huidige opdrachtgevers:")
        for o in st.session_state.opdrachtgevers:
            st.write(f"- {o}")
        nieuwe_opdracht = st.text_input("Nieuwe opdrachtgever", key="nieuwe_op")
        if st.button("Opdrachtgever toevoegen") and nieuwe_opdracht:
            if nieuwe_opdracht not in st.session_state.opdrachtgevers:
                st.session_state.opdrachtgevers.append(nieuwe_opdracht)
                st.success(f"{nieuwe_opdracht} toegevoegd.")
                st.rerun()
        te_verw_op = st.selectbox("Verwijder opdrachtgever", [""] + st.session_state.opdrachtgevers, key="verw_op")
        if te_verw_op and st.button("Opdrachtgever verwijderen"):
            st.session_state.opdrachtgevers = [o for o in st.session_state.opdrachtgevers if o != te_verw_op]
            st.success(f"{te_verw_op} verwijderd.")
            st.rerun()

    st.divider()
    st.subheader("💾 Gegevens opslaan en laden")
    st.caption("Download je gegevens om ze te bewaren. Upload ze later weer om ze terug te zetten.")

    # Download
    data_to_save = {
        "medewerkers": st.session_state.medewerkers,
        "chauffeurs": st.session_state.chauffeurs,
        "opdrachtgevers": st.session_state.opdrachtgevers
    }
    json_str = json.dumps(data_to_save, ensure_ascii=False, indent=2)
    st.download_button(
        "⬇️ Download gegevens (JSON)",
        data=json_str,
        file_name="planning_data.json",
        mime="application/json"
    )

    # Upload
    uploaded_data = st.file_uploader("⬆️ Upload eerder opgeslagen gegevens", type=["json"])
    if uploaded_data:
        try:
            loaded = json.load(uploaded_data)
            if st.button("Gegevens laden", type="primary"):
                if "medewerkers" in loaded:
                    st.session_state.medewerkers = loaded["medewerkers"]
                if "chauffeurs" in loaded:
                    st.session_state.chauffeurs = loaded["chauffeurs"]
                if "opdrachtgevers" in loaded:
                    st.session_state.opdrachtgevers = loaded["opdrachtgevers"]
                st.success("Gegevens geladen!")
                st.rerun()
        except Exception as e:
            st.error(f"Fout bij laden: {e}")

st.sidebar.header("Statistieken")
st.sidebar.metric("Totaal medewerkers", len(st.session_state.medewerkers))
st.sidebar.metric("Zonder eigen vervoer", sum(1 for m in st.session_state.medewerkers if not m.get('Eigen_vervoer')))
st.sidebar.metric("In planning", len(st.session_state.planning))
st.sidebar.info("""
**Tip:** Gebruik **Download gegevens** in Beheer  
om je medewerkers, chauffeurs en opdrachtgevers te bewaren.
""")


