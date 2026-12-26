on
Calculs
 · PY
# -*- coding: utf-8 -*-
"""Calculs du tableau de bord (sans dépendance à Streamlit, donc testables)."""
import copy
import csv
import json
import pathlib
import sys
 
ICI = pathlib.Path(__file__).resolve().parent
# Dossier du projet : le parent de tableau_de_bord/, ou le dossier même si les fichiers sont à la racine du dépôt
RACINE = ICI if (ICI / "donnees").exists() else ICI.parent
sys.path.insert(0, str(RACINE / "modele"))
from optimiser_vitesses import Probleme, resoudre, meilleure_vitesse_unique, DONNEES  # noqa: E402
 
 
def lire_csv(nom):
    with open(DONNEES / nom, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
 
 
def parametres():
    with open(DONNEES / "parametres.json", encoding="utf-8") as f:
        return json.load(f)
 
 
def comparer(params, hs, zarzis_annulee=False):
    """Renvoie les trois plans A, B, C avec leurs indicateurs, ou None si le problème est infaisable."""
    params = copy.deepcopy(params)
    P = Probleme(params, ignorer=("ZARZIS",) if zarzis_annulee else ())
    if zarzis_annulee:
        hs = [hs[0]] + list(hs[2:])
    ref = P.references(hs)
    attente = zarzis_annulee            # sans Zarzis, le navire arrive en avance : attente à l'ancre permise
    plans = {"A. Vitesse de service + attente": ([P.v_ref] * P.n, True)}
    if not zarzis_annulee:
        vu = meilleure_vitesse_unique(P, hs, ref)
        if vu is not None:
            plans["B. Meilleure vitesse unique"] = ([vu] * P.n, False)
    opt, statut = resoudre(P, hs, ref, attente)
    if opt is None:
        return None, P, statut
    plans["C. Optimisation (CP-SAT)"] = (opt, attente)
    sortie = {}
    for nom, (vit, att) in plans.items():
        r = P.simuler(vit, hs, ref, att)
        r["vitesses"] = vit
        sortie[nom] = r
    return sortie, P, statut
 
 
def alertes(params, hs, vitesses, P):
    """Alertes affichées : gabarit, mer, réglementation."""
    a = []
    nav = params["navire"]
    if nav["longueur_m"] > 185:
        a.append(("erreur", f"Longueur {nav['longueur_m']} m > 185 m autorisés à Zarzis."))
    else:
        a.append(("ok", f"Longueur {nav['longueur_m']} m ≤ 185 m (confirmé par le port)."))
    if nav["tirant_eau_m"] > 9:
        a.append(("erreur", f"Tirant d'eau {nav['tirant_eau_m']} m > 9 m autorisés à Zarzis."))
    else:
        a.append(("ok", f"Tirant d'eau {nav['tirant_eau_m']} m ≤ 9 m (confirmé par le port)."))
    for i, h in enumerate(hs):
        if h > P.hs_lim:
            a.append(("attention", f"Tronçon {i+1} : Hs = {h:g} m > {P.hs_lim:g} m, vitesse limitée à {P.v_max_mer:g} nœuds."))
    a.append(("info", "Vent ≥ 20 nœuds à Zarzis : mouvements limités (port) ; l'escale peut être annulée."))
    a.append(("info", "Mer Méditerranée : zone ECA SOx, soufre ≤ 0,10 % ; pilotage obligatoire (> 300 TJB) ; ISPS ; CII (≥ 5 000 GT)."))
    return a
 
 
def redevances_indicatives(params, passagers=None):
    """Redevances de Zarzis d'après le barème de 2017 (en euros), hors pilotage et remorquage.
    V = L × l × Te ; stationnement tranche 10 001-25 000 m³ avec abattement de 50 % pour la croisière."""
    n = params["navire"]
    v = n["longueur_m"] * n["largeur_m"] * n["tirant_eau_m"]
    pax = passagers if passagers is not None else 2 * n["cabines"]
    if v <= 10000:
        stat = 0.059 * v
    elif v <= 25000:
        stat = 590 + 0.0536 * (v - 10000)
    else:
        stat = 1394 + 0.0496 * (v - 25000)
    stat *= 0.5
    pax_eur = 4.0 * pax
    passerelle = 300.0
    surete = 0.05 * stat
    return {"volume_m3": round(v), "stationnement_eur": round(stat, 1), "passagers_eur": pax_eur,
            "passerelle_eur": passerelle, "surete_eur": round(surete, 1),
            "total_eur": round(stat + pax_eur + passerelle + surete, 1), "passagers": pax}
 
