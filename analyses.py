#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Analyses complémentaires du prototype :
 1. sensibilité du résultat aux hypothèses principales (puissance, charge hôtelière, vagues, distances, poids) ;
 2. scénario « vent ≥ 20 nœuds à Zarzis » : le port limite les mouvements des navires ; hypothèse retenue :
    l'escale de Zarzis est annulée ce jour-là et le navire rejoint directement La Goulette.
Chaque cas est résolu par CP-SAT puis recoupé par énumération complète.
Écrit resultats/sensibilite.csv, resultats/scenario_vent.csv et resultats/sensibilite.png.
"""
import copy
import csv
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from optimiser_vitesses import Probleme, DONNEES, SORTIE, resoudre, force_brute  # noqa: E402


def charger():
    with open(DONNEES / "parametres.json", encoding="utf-8") as f:
        return json.load(f)


def evaluer(params, hs, ignorer=(), facteur_distance=1.0, hs_adapte=None, attente=False):
    """Résout un cas et renvoie les indicateurs pour A (service + attente) et C (optimisation)."""
    P = Probleme(copy.deepcopy(params), ignorer=ignorer, facteur_distance=facteur_distance)
    h = hs_adapte if hs_adapte is not None else hs
    ref = P.references(h)
    opt, statut = resoudre(P, h, ref, attente)
    if opt is None:
        return {"statut": statut}
    bf = force_brute(P, h, ref, attente)
    ro = P.simuler(opt, h, ref, attente)
    ra = P.simuler([P.v_ref] * P.n, h, ref, True)
    return {
        "statut": "OPTIMAL", "verif_enumeration": bool(bf and abs(bf[0] - ro["objectif"]) < 1e-5),
        "ports": " > ".join(P.ports), "vitesses_kn": " ".join(f"{v:g}" for v in opt),
        "carburant_A_t": round(ra["carburant_t"], 2), "carburant_C_t": round(ro["carburant_t"], 2),
        "gain_carburant_pct": round(100 * (1 - ro["carburant_t"] / ra["carburant_t"]), 1),
        "co2_evite_t": round(ra["co2_t"] - ro["co2_t"], 1),
        "heures_en_mer_C": round(ro["heures_navigation"], 1),
        "heures_attente_C": round(ro["heures_attente"], 1),
    }


def cas_sensibilite(base):
    def mod(chemin, val):
        p = copy.deepcopy(base)
        d = p
        for k in chemin[:-1]:
            d = d[k]
        d[chemin[-1]] = val
        return p
    c = [("Référence", base, 1.0)]
    m = base["modele"]
    c += [
        ("Puissance de propulsion −20 %", mod(("modele", "puissance_propulsion_service_kw"), m["puissance_propulsion_service_kw"] * 0.8), 1.0),
        ("Puissance de propulsion +20 %", mod(("modele", "puissance_propulsion_service_kw"), m["puissance_propulsion_service_kw"] * 1.2), 1.0),
        ("Charge hôtelière 800 kW", mod(("modele", "puissance_hotel_kw"), 800), 1.0),
        ("Charge hôtelière 2 000 kW", mod(("modele", "puissance_hotel_kw"), 2000), 1.0),
        ("Consommation spécifique 190 g/kWh", mod(("modele", "consommation_specifique_g_par_kwh"), 190), 1.0),
        ("Consommation spécifique 210 g/kWh", mod(("modele", "consommation_specifique_g_par_kwh"), 210), 1.0),
        ("Effet des vagues ×0,5", mod(("modele", "coefficient_vagues"), 0.02), 1.0),
        ("Effet des vagues ×2", mod(("modele", "coefficient_vagues"), 0.08), 1.0),
        ("Distances −10 %", base, 0.90),
        ("Distances +10 %", base, 1.10),
        ("Poids : carburant seul", mod(("poids",), {"carburant": 1.0, "duree": 0.0, "confort": 0.0}), 1.0),
        ("Poids : confort prioritaire", mod(("poids",), {"carburant": 0.3, "duree": 0.1, "confort": 0.6}), 1.0),
    ]
    return c


def main():
    base = charger()
    lignes = []
    for sc, d in base["scenarios"].items():
        for nom, params, fd in cas_sensibilite(base):
            r = evaluer(params, d["hs_m"], facteur_distance=fd)
            lignes.append({"scenario": sc, "cas": nom, **r})
            print(f"{sc:7s} {nom:40s} {r.get('vitesses_kn','-'):22s} gain={r.get('gain_carburant_pct','-')} % "
                  f"CO2 évité={r.get('co2_evite_t','-')} t vérif={r.get('verif_enumeration')}")
    cles = ["scenario", "cas", "statut", "verif_enumeration", "ports", "vitesses_kn", "carburant_A_t",
            "carburant_C_t", "gain_carburant_pct", "co2_evite_t", "heures_en_mer_C"]
    with open(SORTIE / "sensibilite.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cles, extrasaction="ignore")
        w.writeheader()
        w.writerows(lignes)

    # Scénario vent : Zarzis annulée (mer agitée sur les trois tronçons restants)
    print("\n--- Scénario vent ≥ 20 nœuds à Zarzis (escale annulée) ---")
    vent = []
    for sc, d in base["scenarios"].items():
        hs = d["hs_m"]
        avec = evaluer(base, hs)
        # tronçons restants : La Valette > La Goulette (Hs du canal de Sicile = 1er tronçon), puis 3 et 4
        hs_sans = [hs[0], hs[2], hs[3]]
        sans = evaluer(base, hs, ignorer=("ZARZIS",), hs_adapte=hs_sans, attente=True)
        for nom, r in (("Itinéraire prévu (avec Zarzis)", avec), ("Zarzis annulée (vent ≥ 20 nœuds)", sans)):
            vent.append({"scenario_mer": sc, "cas": nom, **r})
            print(sc, nom, r.get("ports"), r.get("vitesses_kn"), r.get("carburant_C_t"), "t attente", r.get("heures_attente_C"), "h", r.get("statut"), "vérif", r.get("verif_enumeration"))
    with open(SORTIE / "scenario_vent.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["scenario_mer", "cas", "statut", "verif_enumeration", "ports",
                                          "vitesses_kn", "carburant_A_t", "carburant_C_t",
                                          "gain_carburant_pct", "co2_evite_t", "heures_en_mer_C", "heures_attente_C"],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(vent)
    graphique(lignes)


def graphique(lignes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True)
    for ax, sc in zip(axes, ["calme", "agitee"]):
        sel = [l for l in lignes if l["scenario"] == sc and l.get("gain_carburant_pct") is not None]
        noms = [l["cas"] for l in sel][::-1]
        vals = [l["gain_carburant_pct"] for l in sel][::-1]
        couleurs = ["#1f4e9c" if n == "Référence" else "#7f9fd0" for n in noms]
        ax.barh(noms, vals, color=couleurs)
        for y, v in enumerate(vals):
            ax.text(v + 0.1, y, f"{v:.1f}", va="center", fontsize=7)
        ax.set_xlim(0, max(vals) + 2.5)
        ax.set_title("Mer " + sc.replace("agitee", "agitée"), fontsize=10)
        ax.set_xlabel("Gain de carburant de C vs A (%)", fontsize=8)
        ax.tick_params(labelsize=7)
    fig.tight_layout()
    fig.savefig(SORTIE / "sensibilite.png", dpi=150)
    print("Graphique :", SORTIE / "sensibilite.png")


if __name__ == "__main__":
    main()
