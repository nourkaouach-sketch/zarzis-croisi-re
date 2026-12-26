#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prototype d'optimisation des vitesses d'un paquebot (poster « Zarzis, escale de croisière »).

Pour chaque tronçon i, on choisit une vitesse v_s dans un ensemble discret S (x_is = 1).
Contraintes : fenêtres d'arrivée [a_i, b_i], durées d'escale tau_i, vitesses limitées par la mer.
Objectif : alpha*carburant + beta*durée en mer + gamma*inconfort, chaque terme étant normalisé
par la solution « vitesse de service sur tous les tronçons » du même scénario.

Résolution avec OR-Tools CP-SAT, puis vérification par énumération complète.
Toutes les données sont dans ../donnees ; leur statut (confirmé / hypothèse) est dans hypotheses.csv.
"""
import csv
import itertools
import json
import math
import pathlib

from ortools.sat.python import cp_model

RACINE = pathlib.Path(__file__).resolve().parent.parent
DONNEES = RACINE / "donnees"
SORTIE = RACINE / "resultats"


def minutes_du_jour(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def lire_csv(nom):
    with open(DONNEES / nom, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Probleme:
    def __init__(self, params=None, ignorer=(), facteur_distance=1.0):
        """params : dictionnaire de paramètres (par défaut parametres.json).
        ignorer : escales supprimées de l'itinéraire (ex. ("ZARZIS",)).
        facteur_distance : multiplicateur appliqué à toutes les distances (analyse de sensibilité)."""
        if params is None:
            with open(DONNEES / "parametres.json", encoding="utf-8") as f:
                params = json.load(f)
        p = params
        self.p = p
        m = p["modele"]
        self.v_ref = p["navire"]["vitesse_service_kn"]
        self.p_ref = m["puissance_propulsion_service_kw"]
        self.p_hotel = m["puissance_hotel_kw"]
        self.sfc = m["consommation_specifique_g_par_kwh"]
        self.f_co2 = m["facteur_co2_t_par_t_carburant"]
        self.k_vagues = m["coefficient_vagues"]
        self.hs_lim = m["hs_limite_m"]
        self.v_max_mer = m["vitesse_max_si_hs_limite_kn"]
        w = p["poids"]
        self.alpha, self.beta, self.gamma = w["carburant"], w["duree"], w["confort"]
        v = p["vitesses_kn"]
        n = int(round((v["max"] - v["min"]) / v["pas"])) + 1
        self.vitesses = [round(v["min"] + k * v["pas"], 3) for k in range(n)]

        dist = {}
        for r in lire_csv("distances.csv"):
            dist[(r["depart"], r["arrivee"])] = float(r["distance_nm"])
            dist[(r["arrivee"], r["depart"])] = float(r["distance_nm"])
        dep = p["depart"]
        t0 = minutes_du_jour(dep["heure"])
        self.ports = [dep["port"]]
        self.dist, self.a, self.b, self.tau = [], [], [], []
        for e in lire_csv("escales.csv"):
            if e["port"] in ignorer:
                continue
            self.ports.append(e["port"])
            self.dist.append(facteur_distance * dist[(self.ports[-2], self.ports[-1])])
            jours = int(e["jour"]) - dep["jour"]
            self.a.append(jours * 1440 + minutes_du_jour(e["heure_debut"]) - t0)
            self.b.append(jours * 1440 + minutes_du_jour(e["heure_fin"]) - t0)
            self.tau.append(int(round(float(e["duree_escale_h"]) * 60)))
        self.n = len(self.dist)

    # --- physique simplifiée (hypothèses documentées dans hypotheses.csv) ---
    def puissance_propulsion(self, v, hs):
        return self.p_ref * (v / self.v_ref) ** 3 * (1 + self.k_vagues * hs ** 2)

    def carburant(self, d, v, hs):
        """Tonnes de carburant sur un tronçon de d milles à la vitesse v (nœuds)."""
        heures = d / v
        return (self.puissance_propulsion(v, hs) + self.p_hotel) * heures * self.sfc / 1e6

    def inconfort(self, d, v, hs):
        return hs ** 2 * (v / self.v_ref) ** 2 * d / v

    @staticmethod
    def minutes(d, v):
        return math.ceil(d / v * 60 - 1e-9)

    def interdit(self, v, hs):
        return hs > self.hs_lim and v > self.v_max_mer

    # --- normalisation et objectif ---
    def references(self, hs):
        c = sum(self.carburant(d, self.v_ref, h) for d, h in zip(self.dist, hs))
        t = sum(d / self.v_ref for d in self.dist)
        i = sum(self.inconfort(d, self.v_ref, h) for d, h in zip(self.dist, hs))
        return c, t, i

    def cout_option(self, i, v, hs, ref):
        c, t, inc = ref
        d = self.dist[i]
        return (self.alpha * self.carburant(d, v, hs[i]) / c
                + self.beta * (d / v) / t
                + self.gamma * self.inconfort(d, v, hs[i]) / inc)

    # --- évaluation d'un plan de vitesses ---
    def simuler(self, vit, hs, ref, attente):
        """Évalue un plan. Si attente=True, un navire en avance attend à l'ancre (feu hôtelier)."""
        t = 0
        carb = conf = mer = att_h = 0.0
        violations = 0
        for i, (d, v) in enumerate(zip(self.dist, vit)):
            arr = t + self.minutes(d, v)
            if arr < self.a[i]:
                if attente:
                    w = self.a[i] - arr
                    carb += self.p_hotel * (w / 60) * self.sfc / 1e6
                    att_h += w / 60
                    arr = self.a[i]
                else:
                    violations += 1
            elif arr > self.b[i]:
                violations += 1
            carb += self.carburant(d, v, hs[i])
            conf += self.inconfort(d, v, hs[i])
            mer += d / v
            t = arr + self.tau[i]
        c, tref, inc = ref
        obj = self.alpha * carb / c + self.beta * mer / tref + self.gamma * conf / inc
        return {
            "carburant_t": carb, "co2_t": carb * self.f_co2, "heures_navigation": mer,
            "heures_attente": att_h, "inconfort_m2h": conf, "violations": violations,
            "objectif": obj,
        }


def resoudre(P, hs, ref, attente=False):
    m = cp_model.CpModel()
    n, ns = P.n, len(P.vitesses)
    x = [[m.NewBoolVar(f"x_{i}_{s}") for s in range(ns)] for i in range(n)]
    arr = [m.NewIntVar(P.a[i], P.b[i], f"A_{i}") for i in range(n)]
    dep = [m.NewIntVar(0, P.b[-1], f"D_{i}") for i in range(n)]
    m.Add(dep[0] == 0)
    for i in range(n):
        m.AddExactlyOne(x[i])
        trajet = sum(P.minutes(P.dist[i], v) * x[i][s] for s, v in enumerate(P.vitesses))
        if attente:   # le navire peut attendre à l'ancre (feu hôtelier) avant l'escale
            m.Add(arr[i] >= dep[i] + trajet)
        else:
            m.Add(arr[i] == dep[i] + trajet)
        if i + 1 < n:
            m.Add(dep[i + 1] == arr[i] + P.tau[i])
        for s, v in enumerate(P.vitesses):
            if P.interdit(v, hs[i]):
                m.Add(x[i][s] == 0)
    echelle = 1e7
    objectif = sum(int(round(echelle * P.cout_option(i, v, hs, ref))) * x[i][s]
                   for i in range(n) for s, v in enumerate(P.vitesses))
    if attente:
        # coût d'une minute d'attente : feu hôtelier, normalisé comme le carburant
        c_min = P.alpha * P.p_hotel / 60 * P.sfc / 1e6 / ref[0]
        for i in range(n):
            objectif += int(round(echelle * c_min)) * (arr[i] - dep[i] - sum(
                P.minutes(P.dist[i], v) * x[i][s] for s, v in enumerate(P.vitesses)))
    m.Minimize(objectif)
    solveur = cp_model.CpSolver()
    solveur.parameters.max_time_in_seconds = 30
    statut = solveur.Solve(m)
    if statut not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, solveur.StatusName(statut)
    vit = [next(v for s, v in enumerate(P.vitesses) if solveur.Value(x[i][s])) for i in range(n)]
    return vit, solveur.StatusName(statut)


def force_brute(P, hs, ref, attente=False):
    """Vérification indépendante : énumère tous les plans de vitesses."""
    choix = [[v for v in P.vitesses if not P.interdit(v, hs[i])] for i in range(P.n)]
    meilleur = None
    for vit in itertools.product(*choix):
        r = P.simuler(vit, hs, ref, attente=attente)
        if r["violations"]:
            continue
        if meilleur is None or r["objectif"] < meilleur[0] - 1e-12:
            meilleur = (r["objectif"], list(vit))
    return meilleur


def meilleure_vitesse_unique(P, hs, ref):
    candidats = []
    for v in P.vitesses:
        if any(P.interdit(v, h) for h in hs):
            continue
        r = P.simuler([v] * P.n, hs, ref, attente=False)
        if not r["violations"]:
            candidats.append((r["objectif"], v))
    return min(candidats)[1] if candidats else None


def main():
    P = Probleme()
    SORTIE.mkdir(exist_ok=True)
    lignes = []
    print("Itinéraire :", " -> ".join(P.ports))
    print("Distances (mn) :", P.dist)
    print(f"Vitesses autorisées : {P.vitesses[0]} à {P.vitesses[-1]} nœuds ({len(P.vitesses)} valeurs)\n")
    for nom, sc in P.p["scenarios"].items():
        hs = sc["hs_m"]
        ref = P.references(hs)
        plans = {}
        plans["A. Vitesse de service + attente"] = [P.v_ref] * P.n, True
        vu = meilleure_vitesse_unique(P, hs, ref)
        if vu is not None:
            plans["B. Meilleure vitesse unique (sans attente)"] = [vu] * P.n, False
        opt, statut = resoudre(P, hs, ref)
        if opt is not None:
            plans["C. Optimisation (CP-SAT)"] = opt, False
        print(f"=== Scénario : {nom} (Hs par tronçon = {hs}) ===")
        if vu is None:
            print("Aucune vitesse unique ne respecte toutes les fenêtres d'arrivée.")
        if opt is None:
            print("Modèle infaisable :", statut)
        else:
            bf = force_brute(P, hs, ref)
            ro = P.simuler(opt, hs, ref, False)
            ok = bf is not None and abs(bf[0] - ro["objectif"]) < 1e-5
            print(f"Vérification par énumération : {'concordante' if ok else 'DIFFÉRENTE'} "
                  f"(objectif CP-SAT {ro['objectif']:.6f} ; énumération {bf[0]:.6f})")
        base = None
        for methode, (vit, attente) in plans.items():
            r = P.simuler(vit, hs, ref, attente)
            if base is None:
                base = r
            gain = 100 * (1 - r["carburant_t"] / base["carburant_t"])
            print(f"{methode:45s} vitesses={vit} carburant={r['carburant_t']:.1f} t "
                  f"CO2={r['co2_t']:.1f} t mer={r['heures_navigation']:.1f} h "
                  f"attente={r['heures_attente']:.1f} h inconfort={r['inconfort_m2h']:.2f} "
                  f"violations={r['violations']} gain carburant vs A={gain:.1f} %")
            lignes.append({
                "scenario": nom, "methode": methode,
                "vitesses_kn": " ".join(f"{v:g}" for v in vit),
                **{k: (round(val, 4) if isinstance(val, float) else val) for k, val in r.items()},
                "gain_carburant_vs_A_pct": round(gain, 2),
            })
        print()
    with open(SORTIE / "resultats.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0].keys()))
        w.writeheader()
        w.writerows(lignes)
    print("Résultats écrits dans", SORTIE / "resultats.csv")
    try:
        graphique(P, lignes)
    except ImportError:
        print("matplotlib absent : graphique non produit.")


def graphique(P, lignes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    scen = list(P.p["scenarios"].keys())
    fig, axes = plt.subplots(1, len(scen), figsize=(11, 4), sharey=True)
    etiquettes = [f"{a[:3]}→{b[:3]}" for a, b in zip(P.ports[:-1], P.ports[1:])]
    couleurs = {"A": "#999999", "B": "#d98c00", "C": "#1f4e9c"}
    for ax, nom in zip(axes, scen):
        sel = [l for l in lignes if l["scenario"] == nom]
        largeur = 0.8 / len(sel)
        for k, l in enumerate(sel):
            vit = [float(v) for v in l["vitesses_kn"].split()]
            xs = [i + k * largeur for i in range(P.n)]
            ax.bar(xs, vit, width=largeur, label=l["methode"], color=couleurs[l["methode"][0]])
        ax.set_xticks([i + 0.4 - largeur / 2 for i in range(P.n)])
        ax.set_xticklabels(etiquettes)
        ax.set_title("Scénario : " + nom.replace("agitee", "agitée"))
        ax.set_ylabel("Vitesse (nœuds)")
    poignees, noms = axes[0].get_legend_handles_labels()
    fig.legend(poignees, noms, loc="lower center", ncol=3, fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(SORTIE / "profils_vitesse.png", dpi=150)
    print("Graphique écrit dans", SORTIE / "profils_vitesse.png")


if __name__ == "__main__":
    main()
