# -*- coding: utf-8 -*-
"""Tableau de bord d'aide à la navigation : Zarzis, escale de croisière (Le Boréal).
Lancement : streamlit run tableau_de_bord/app.py
Les données viennent des fichiers CSV du dossier donnees/ (le graphe Neo4j contient les mêmes informations)."""
import sys
import pathlib

import pandas as pd
import streamlit as st

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import calculs as c  # noqa: E402

st.set_page_config(page_title="Zarzis, escale de croisière", layout="wide")
params = c.parametres()
scen = params["scenarios"]

st.title("Zarzis, escale de croisière : aide à la navigation")
st.caption("Étude prospective sur le navire Le Boréal. Les résultats dépendent d'hypothèses signalées dans l'onglet Hypothèses.")

with st.sidebar:
    st.header("Scénario")
    choix = st.selectbox("Mer", ["calme", "agitée", "personnalisée"])
    base = scen["calme"]["hs_m"] if choix == "calme" else scen["agitee"]["hs_m"] if choix == "agitée" else [1.5] * 4
    hs = [st.slider(f"Hs tronçon {i+1} (m)", 0.0, 5.0, float(h), 0.1, key=f"hs{i}{choix}") for i, h in enumerate(base)]
    vent = st.checkbox("Vent ≥ 20 nœuds à Zarzis (escale annulée)", value=False)
    st.header("Paramètres du modèle")
    params["modele"]["puissance_hotel_kw"] = st.slider("Charge hôtelière (kW)", 800, 2000, params["modele"]["puissance_hotel_kw"], 100)
    params["modele"]["puissance_propulsion_service_kw"] = st.slider("Propulsion à 16 nœuds (kW)", 3500, 5500, params["modele"]["puissance_propulsion_service_kw"], 100)
    wc = st.slider("Poids carburant", 0.0, 1.0, params["poids"]["carburant"], 0.05)
    wd = st.slider("Poids durée", 0.0, 1.0, params["poids"]["duree"], 0.05)
    wi = st.slider("Poids confort", 0.0, 1.0, params["poids"]["confort"], 0.05)
    total = (wc + wd + wi) or 1.0
    params["poids"] = {"carburant": wc / total, "duree": wd / total, "confort": wi / total}

res, P, statut = c.comparer(params, hs, zarzis_annulee=vent)
onglets = st.tabs(["Navire et port", "Itinéraire", "Résultats", "Alertes", "Hypothèses"])

with onglets[0]:
    n = params["navire"]
    a, b, d, e = st.columns(4)
    a.metric("Longueur", f"{n['longueur_m']} m", "limite Zarzis 185 m")
    b.metric("Tirant d'eau", f"{n['tirant_eau_m']} m", "limite Zarzis 9 m")
    d.metric("Vitesse de service", f"{n['vitesse_service_kn']:g} nœuds")
    e.metric("Jauge brute", f"{n['jauge_brute']:,}".replace(",", " ") + " GT")
    st.subheader("Redevances portuaires indicatives à Zarzis (barème 2017, hors pilotage et remorquage)")
    f = c.redevances_indicatives(params)
    st.write(f"Volume L×l×Te = {f['volume_m3']:,} m³ ; {f['passagers']} passagers supposés (2 par cabine).".replace(",", " "))
    st.dataframe(pd.DataFrame({"Poste": ["Stationnement (−50 % croisière)", "Passagers (4 € chacun)", "Passerelle", "Sûreté (5 %)", "Total"],
                               "Euros": [f["stationnement_eur"], f["passagers_eur"], f["passerelle_eur"], f["surete_eur"], f["total_eur"]]}), hide_index=True)

with onglets[1]:
    ports = pd.DataFrame(c.lire_csv("ports.csv"))
    ports["lat"] = ports["lat"].astype(float)
    ports["lon"] = ports["lon"].astype(float)
    st.map(ports[["lat", "lon"]], zoom=5)
    legs = pd.DataFrame({"De": P.ports[:-1], "Vers": P.ports[1:], "Distance (mn)": P.dist,
                         "Fenêtre d'arrivée (min après le départ)": [f"{x} à {y}" for x, y in zip(P.a, P.b)],
                         "Escale (h)": [t / 60 for t in P.tau]})
    st.dataframe(legs, hide_index=True)

with onglets[2]:
    if res is None:
        st.error(f"Aucun plan ne respecte les contraintes ({statut}).")
    else:
        tab = pd.DataFrame([{"Méthode": k, "Vitesses (nœuds)": " / ".join(f"{v:g}" for v in r["vitesses"]),
                             "Carburant (t)": round(r["carburant_t"], 1), "CO₂ (t)": round(r["co2_t"], 1),
                             "Heures en mer": round(r["heures_navigation"], 1), "Attente (h)": round(r["heures_attente"], 1),
                             "Inconfort": round(r["inconfort_m2h"], 1)} for k, r in res.items()])
        st.dataframe(tab, hide_index=True)
        A = res["A. Vitesse de service + attente"]
        C = res["C. Optimisation (CP-SAT)"]
        g1, g2 = st.columns(2)
        g1.metric("Carburant économisé (C vs A)", f"{100 * (1 - C['carburant_t'] / A['carburant_t']):.1f} %")
        g2.metric("CO₂ évité (C vs A)", f"{A['co2_t'] - C['co2_t']:.1f} t")
        st.bar_chart(tab.set_index("Méthode")[["Carburant (t)"]])
        prof = pd.DataFrame({k: r["vitesses"] for k, r in res.items()}, index=[f"{a}→{b}" for a, b in zip(P.ports[:-1], P.ports[1:])])
        st.line_chart(prof)

with onglets[3]:
    vit = res["C. Optimisation (CP-SAT)"]["vitesses"] if res else []
    hs_eff = [hs[0]] + hs[2:] if vent else hs
    for niveau, texte in c.alertes(params, hs_eff, vit, P):
        {"ok": st.success, "erreur": st.error, "attention": st.warning, "info": st.info}[niveau](texte)

with onglets[4]:
    st.dataframe(pd.DataFrame(c.lire_csv("hypotheses.csv")), hide_index=True)
    st.subheader("Sensibilité (résultats pré-calculés)")
    sens = pathlib.Path(c.RACINE / "resultats" / "sensibilite.csv")
    if sens.exists():
        st.dataframe(pd.read_csv(sens)[["scenario", "cas", "vitesses_kn", "gain_carburant_pct", "co2_evite_t"]], hide_index=True)
