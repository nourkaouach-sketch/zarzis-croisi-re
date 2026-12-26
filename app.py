# -*- coding: utf-8 -*-
"""Tableau de bord autonome : Zarzis, escale de croisière (Le Boréal).
Fichier unique : données, modèle d'optimisation (OR-Tools) et interface Streamlit."""
import copy
import csv
import io
import itertools
import json
import math
import types
import pathlib

import pandas as pd
import streamlit as st
from ortools.sat.python import cp_model

DATA = {'parametres.json': '{\n  "depart": {"port": "VALLETTA", "jour": 1, "heure": "17:00"},\n  "vitesses_kn": {"min": 8.0, "max": 16.0, "pas": 0.5},\n  "navire": {\n    "nom": "Le Boréal",\n    "operateur": "Ponant",\n    "longueur_m": 142.1,\n    "largeur_m": 18.0,\n    "tirant_eau_m": 4.7,\n    "jauge_brute": 10950,\n    "vitesse_service_kn": 16.0,\n    "cabines": 132\n  },\n  "modele": {\n    "puissance_propulsion_service_kw": 4600,\n    "puissance_hotel_kw": 1400,\n    "consommation_specifique_g_par_kwh": 200,\n    "facteur_co2_t_par_t_carburant": 3.206,\n    "coefficient_vagues": 0.04,\n    "hs_limite_m": 3.0,\n    "vitesse_max_si_hs_limite_kn": 12.0\n  },\n  "poids": {"carburant": 0.7, "duree": 0.1, "confort": 0.2},\n  "scenarios": {\n    "calme":  {"hs_m": [0.8, 0.6, 0.9, 1.0]},\n    "agitee": {"hs_m": [2.5, 2.0, 2.5, 2.5]}\n  }\n}\n', 'escales.csv': 'seq,port,jour,heure_debut,heure_fin,duree_escale_h\n1,ZARZIS,2,07:00,12:00,9\n2,GOULETTE,3,07:00,12:00,9\n3,PALERMO,4,07:00,12:00,9\n4,VALLETTA,5,07:00,12:00,0\n', 'distances.csv': "depart,arrivee,distance_nm,orthodromie_nm,statut,methode\nVALLETTA,ZARZIS,230.2,221.3,estimation recoupée,searoute ; 4 % au-dessus de l'orthodromie : cohérent\nZARZIS,GOULETTE,251.1,203.8,estimation,searoute ; tracé au large de Kerkennah puis cap Bon (≈ 265 mn estimées à la main) : ordre de grandeur cohérent\nGOULETTE,PALERMO,173.7,165.7,estimation recoupée,searoute ; breezada.com donne 165 mn La Goulette-Palerme\nPALERMO,VALLETTA,225.0,144.3,estimation corrigée,tracé à la main par le cap San Vito et le cap Boeo (≈ 30 + 35 + 152 mn) ; la valeur searoute (259.9) est écartée car trop longue\nVALLETTA,GOULETTE,215.0,210.9,estimation corrigée,breezada.com donne 211 mn La Valette-Tunis ; la valeur searoute (249.8) est écartée\nZARZIS,PALERMO,319.6,298.9,estimation,searoute ; non utilisée dans l'itinéraire de base\n", 'ports.csv': "code,nom,lat,lon,longueur_max_m,tirant_eau_max_m,largeur_max_m,taux_occupation_poste,statut\nVALLETTA,La Valette,35.8989,14.5146,,,,,données portuaires non renseignées\nZARZIS,Zarzis,33.49,11.12,185,9,,0.4,longueur et tirant d'eau confirmés par le port ; largeur non limitée ; poste de croisière n°1 occupé à 40 %\nGOULETTE,La Goulette,36.8183,10.3053,,,,,données portuaires non renseignées\nPALERMO,Palerme,38.122,13.37,,,,,données portuaires non renseignées\n", 'hypotheses.csv': 'parametre,valeur,unite,statut,source_ou_justification\nZarzis : tirant d\'eau maximal autorisé,9,m,confirmé (port),communication écrite du port 24/12/2026 ; la page anglaise de l\'OMMP indique 7.5 m sans date\nZarzis : longueur maximale,185,m,confirmé (port),communication écrite du port 24/12/2026\nZarzis : largeur maximale,non limitée,,confirmé (port),communication écrite du port 24/12/2026\nZarzis : poste de croisière,n°1,,confirmé (port),communication écrite du port 24/12/2026\nZarzis : taux d\'occupation du poste,40,%,confirmé (port),période de référence non précisée\nZarzis : dragage,"février 2027 ; 11 m ; navires de 220 m",,confirmé (port),date prévisionnelle annoncée par le port\nZarzis : vent et houle,20,nœuds,confirmé (port),« mouvements limités » ; hypothèse de modélisation : escale annulée ce jour-là (scenario_vent.csv)\nZarzis : marée,faible,,confirmé (port) + public,OMMP : marnage de 0.3 à 1.1 m\nZarzis : chenal et bassin,"chenal 8.4 km, 125 m, -11 m ; bassin 35 ha",,public (OMMP),https://www.ommp.nat.tn/ports/zarzis/\nZarzis : pilotage,obligatoire (navires > 300 TJB),,public (OMMP),https://www.ommp.nat.tn/services-portuaires ; code des ports maritimes (loi 2009-48)\nZarzis : remorquage,disponible 24 h/24 (hypothèse : 1 remorqueur par manœuvre),,public (OMMP) + hypothèse,OMMP : remorqueurs et pilotines disponibles à toute heure ; le nombre de remorqueurs requis n\'est pas publié\nZarzis : horaires d\'accès,24 h/24,,public (OMMP),hypothèse retenue : entrée de jour (fenêtre 07:00-12:00) par prudence\nZarzis : redevances,"passagers 4 € ; passerelle 300 € ; stationnement et abri −50 % croisière",,public (barème 2017),arrêté du 22 août 2017 (JORT n°67) ; barème exprimé en euros ; à confirmer s\'il a été révisé\nZarzis : sûreté,ISPS applicable,,norme (OMI),ISPS : navires à passagers en voyage international ; accès au port soumis à carte d\'accès (OMMP)\nNavire : dimensions et vitesse de service,142.1 m ; 18 m ; 4.7 m ; 10 950 GT ; 16 nœuds,,donnée constructeur,fiche Fincantieri ; autres sources 10 700 à 10 944 GT et 4.7 à 4.8 m\nNavire : propulsion,2 × 2 300 kW électriques,,public (Bureau Veritas),rapport BEA-mer et cargos-paquebots.net ; soit 4 600 kW\nNavire : groupes électrogènes,4 × Wärtsilä 8L20 de 1 600 kW,,public (Bureau Veritas),6 400 kW installés ; plus groupes auxiliaires et de secours\nPuissance de propulsion à 16 nœuds,4600,kW,cohérent avec la source,les moteurs de propulsion totalisent 4 600 kW ; hypothèse : pleine puissance à 16 nœuds (en pratique la marge de mer fait baisser la valeur)\nPuissance hôtelière,1400,kW,hypothèse raisonnée,6 400 kW installés - 4 600 kW de propulsion = 1 800 kW disponibles ; 1 400 kW supposés en moyenne (≈ 78 %) ; sensibilité testée de 800 à 2 000 kW\nConsommation spécifique,200,g/kWh,cohérent avec la source,Wärtsilä 20 : 196 à 201 g/kWh entre 75 % et 100 % de charge (fiche constructeur) ; testée à 190 et 210\nFacteur d\'émission CO2,3.206,t CO2 / t carburant,norme,règlement (UE) 2015/757 pour le gazole marin\nLoi de puissance,P proportionnelle à v^3,,hypothèse classique,résistance à l\'avancement approchée ; usuelle en pré-étude\nSurconsommation due aux vagues,"1 + 0.04 Hs^2",,hypothèse,non calibrée ; sensibilité testée (×0.5 et ×2) : effet faible\nInconfort,"Hs^2 (v/16)^2 × heures",m²·h,hypothèse,indice simple sans donnée de confort ; sensibilité aux poids testée\nVitesses autorisées,8 à 16 par pas de 0.5,nœuds,hypothèse,grille discrète\nVitesse maximale si Hs > 3 m,12,nœuds,hypothèse,règle de prudence simple\nHauteur significative des vagues,"calme 0.6 à 1.0 ; agitée 2.0 à 2.5",m,hypothèse encadrée,Méditerranée : médiane d\'été jusqu\'à ≈ 1.25 m ; médiane d\'hiver jusqu\'à ≈ 1.5 m ; 99e percentile d\'hiver jusqu\'à ≈ 5.5 m (Barbariol et al. 2021) ; pas de valeur régionale publiée pour le canal de Sicile\nFenêtres d\'arrivée,07:00 à 12:00,,hypothèse,arrivée matinale pour laisser la journée à terre ; à remplacer par le programme réel\nDurée d\'escale,9,h,hypothèse,escale à la journée typique des croisières\nDépart de La Valette,jour 1 à 17:00,,hypothèse,\nDistances,voir distances.csv,mn,estimation recoupée,searoute recoupé par orthodromie et sources publiques ; 2 distances corrigées ; sensibilité testée à ±10 % : c\'est l\'hypothèse qui pèse le plus\nPoids de l\'objectif,"carburant 0.7 ; durée 0.1 ; confort 0.2",,hypothèse,choix de l\'étude ; sensibilité testée\nSensibilité des zones météo,voir zones.csv,,hypothèse,\nPorts de La Valette / La Goulette / Palerme,gabarit supposé compatible avec un navire de 142 m,,hypothèse raisonnée,ports d\'escale usuels des paquebots de cette taille ; données non collectées\n', 'sensibilite.csv': 'scenario,cas,statut,verif_enumeration,ports,vitesses_kn,carburant_A_t,carburant_C_t,gain_carburant_pct,co2_evite_t,heures_en_mer_C\ncalme,Référence,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,68.5,56.55,17.4,38.3,63.9\ncalme,Puissance de propulsion −20 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,58.1,48.82,16.0,29.8,63.9\ncalme,Puissance de propulsion +20 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,78.9,64.28,18.5,46.9,63.9\ncalme,Charge hôtelière 800 kW,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,61.42,48.88,20.4,40.2,63.9\ncalme,Charge hôtelière 2 000 kW,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,75.57,64.22,15.0,36.4,63.9\ncalme,Consommation spécifique 190 g/kWh,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,65.07,53.72,17.4,36.4,63.9\ncalme,Consommation spécifique 210 g/kWh,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,71.92,59.37,17.4,40.2,63.9\ncalme,"Effet des vagues ×0,5",OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,67.8,56.05,17.3,37.7,63.9\ncalme,Effet des vagues ×2,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,69.89,57.55,17.7,39.6,63.9\ncalme,Distances −10 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,12.5 13 12 12,63.3,46.07,27.2,55.2,63.9\ncalme,Distances +10 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,15.5 16 14.5 14.5,74.13,69.47,6.3,14.9,63.8\ncalme,Poids : carburant seul,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,68.5,56.55,17.4,38.3,63.9\ncalme,Poids : confort prioritaire,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14.5 15 13 12.5,68.5,56.95,16.9,37.0,64.0\nagitee,Référence,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,78.46,63.89,18.6,46.7,63.9\nagitee,Puissance de propulsion −20 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,66.07,54.69,17.2,36.5,63.9\nagitee,Puissance de propulsion +20 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,90.85,73.09,19.6,57.0,63.9\nagitee,Charge hôtelière 800 kW,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,71.39,56.22,21.2,48.6,63.9\nagitee,Charge hôtelière 2 000 kW,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,85.54,71.56,16.3,44.8,63.9\nagitee,Consommation spécifique 190 g/kWh,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,74.54,60.69,18.6,44.4,63.9\nagitee,Consommation spécifique 210 g/kWh,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,82.38,67.08,18.6,49.1,63.9\nagitee,"Effet des vagues ×0,5",OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,72.79,59.72,18.0,41.9,63.9\nagitee,Effet des vagues ×2,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,13.5 15 13.5 13,89.81,72.27,19.5,56.2,64.0\nagitee,Distances −10 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,12.5 13 12 12,72.27,51.43,28.8,66.8,63.9\nagitee,Distances +10 %,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,15.5 16 14.5 14.5,85.09,79.27,6.8,18.6,63.8\nagitee,Poids : carburant seul,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,14 14.5 13.5 13,78.46,63.89,18.6,46.7,63.9\nagitee,Poids : confort prioritaire,OPTIMAL,True,VALLETTA > ZARZIS > GOULETTE > PALERMO > VALLETTA,13.5 15 13.5 13,78.46,63.97,18.5,46.4,64.0\n'}


def lire_csv(nom):
    return list(csv.DictReader(io.StringIO(DATA[nom])))


def parametres():
    return json.loads(DATA["parametres.json"])


def minutes_du_jour(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


class Probleme:
    def __init__(self, params=None, ignorer=(), facteur_distance=1.0):
        """params : dictionnaire de paramètres (par défaut parametres.json).
        ignorer : escales supprimées de l'itinéraire (ex. ("ZARZIS",)).
        facteur_distance : multiplicateur appliqué à toutes les distances (analyse de sensibilité)."""
        if params is None:
            params = json.loads(DATA["parametres.json"])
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


def horaires(P, vitesses, hs, attente, params):
    """Heures d'arrivée et de départ de chaque escale pour un plan de vitesses (jour, heure)."""
    dep = params["depart"]
    t0 = int(dep["heure"][:2]) * 60 + int(dep["heure"][3:])
    t, lignes = 0, []
    for i, (d, v) in enumerate(zip(P.dist, vitesses)):
        arr = t + P.minutes(d, v)
        if arr < P.a[i] and attente:
            arr = P.a[i]
        quitte = arr + P.tau[i]
        def fmt(m):
            tot = t0 + m
            return f"jour {dep['jour'] + tot // 1440}, {(tot % 1440) // 60:02d}:{tot % 60:02d}"
        lignes.append({"Escale": P.ports[i + 1], "Arrivée": fmt(arr), "Départ": fmt(quitte) if P.tau[i] else "fin de l'itinéraire"})
        t = quitte
    return lignes


c = types.SimpleNamespace(parametres=parametres, lire_csv=lire_csv, comparer=comparer, alertes=alertes, redevances_indicatives=redevances_indicatives, horaires=horaires)

st.set_page_config(page_title="Zarzis, escale de croisière", page_icon="⚓", layout="wide")

# ---------- imports et palette ----------
import base64  # noqa: E402

CREDITS = {"photo1.jpg": "source : OMMP (ommp.nat.tn/ports/zarzis)"}   # compléter pour chaque photo : "photoN.jpg": "source : …"
TEAL, DEEP, CORAL, SUN, MINT, SAND = "#0e7c86", "#0b3c5d", "#ff7a59", "#ffc857", "#bfe8e0", "#fdf6ec"
ICI = pathlib.Path(__file__).resolve().parent
PHOTOS = sorted(p for p in ICI.iterdir() if p.stem.lower().startswith("photo") and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))


def photo_base64(p):
    mime = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}[p.suffix.lower()]
    return f"data:image/{mime};base64," + base64.b64encode(p.read_bytes()).decode()


fond_hero = f"linear-gradient(120deg, {DEEP} 0%, {TEAL} 55%, #3fb8af 100%)"
if PHOTOS:
    fond_hero = f"linear-gradient(120deg, rgba(11,60,93,.82) 0%, rgba(14,124,134,.55) 60%, rgba(255,122,89,.35) 100%), url({photo_base64(PHOTOS[0])}) center/cover"

st.markdown(f"""
<style>
.stApp {{ background: linear-gradient(180deg, {SAND} 0%, #eaf6f4 60%, #e2f1f6 100%); }}
section[data-testid="stSidebar"] {{ background: linear-gradient(180deg, #d9f0ec 0%, #f3ead9 100%); border-right: 3px solid {SUN}; }}
h1, h2, h3 {{ color: {DEEP}; font-family: Georgia, 'Times New Roman', serif; }}
.hero {{ position: relative; overflow: hidden; border-radius: 22px; padding: 34px 38px 70px 38px; margin-bottom: 18px;
        background: {fond_hero}; color: white; box-shadow: 0 10px 30px rgba(11,60,93,.25); }}
.hero h1 {{ color: white; font-size: 2.3rem; margin: 0 0 6px 0; }}
.hero p {{ margin: 0; font-size: 1.05rem; opacity: .95; max-width: 760px; }}
.hero .pill {{ display:inline-block; background: rgba(255,255,255,.18); border: 1px solid rgba(255,255,255,.45);
              border-radius: 999px; padding: 3px 14px; margin: 12px 8px 0 0; font-size: .85rem; }}
.hero svg {{ position:absolute; left:0; bottom:0; width:100%; height:70px; }}
.hero svg.navire {{ left:auto; right:60px; bottom:26px; width:190px; height:70px; }}
[data-testid="stMetric"] {{ background: white; border-radius: 16px; padding: 14px 18px; border-left: 6px solid {CORAL};
                           box-shadow: 0 4px 14px rgba(11,60,93,.10); }}
[data-testid="stMetricValue"] {{ color: {DEEP}; }}
button[data-baseweb="tab"] {{ font-weight: 600; font-size: 1rem; }}
button[data-baseweb="tab"][aria-selected="true"] {{ color: {CORAL}; }}
div[data-baseweb="tab-highlight"] {{ background-color: {CORAL} !important; }}
.badge {{ display:inline-block; padding: 4px 14px; border-radius: 999px; font-weight:600; margin: 0 8px 8px 0; }}
.ok {{ background:#d8f3e6; color:#17623f; }} .warn {{ background:#fff0cf; color:#8a5a00; }} .info {{ background:#dff0fb; color:#0b4f7a; }}
.carte {{ background:white; border-radius:16px; padding:16px 20px; box-shadow:0 4px 14px rgba(11,60,93,.10); border-top:5px solid {TEAL}; }}
.legende {{ color:#5b6b78; font-size:.9rem; }}
</style>
<div class="hero">
  <h1>⚓ Zarzis, escale de croisière</h1>
  <p>Aide à la navigation d'un paquebot : quelle vitesse choisir, entre deux ports, pour arriver à l'heure en consommant moins ?</p>
  <span class="pill">🚢 Le Boréal (Ponant)</span><span class="pill">📍 Étude prospective</span><span class="pill">🌊 Méditerranée centrale</span>
  <svg class="navire" viewBox="0 0 200 70"><path d="M10 40 H190 L172 58 H30 Z" fill="white"/><rect x="45" y="22" width="110" height="18" rx="3" fill="rgba(255,255,255,.9)"/>
   <rect x="70" y="8" width="60" height="14" rx="3" fill="white"/><rect x="108" y="0" width="10" height="10" fill="{CORAL}"/>
   <g fill="{TEAL}"><circle cx="60" cy="31" r="3"/><circle cx="76" cy="31" r="3"/><circle cx="92" cy="31" r="3"/><circle cx="108" cy="31" r="3"/><circle cx="124" cy="31" r="3"/><circle cx="140" cy="31" r="3"/></g></svg>
  <svg viewBox="0 0 1200 70" preserveAspectRatio="none"><path d="M0 40 C150 10 300 70 450 40 S750 10 900 40 S1100 60 1200 30 V70 H0 Z" fill="rgba(255,255,255,.35)"/>
   <path d="M0 52 C200 25 350 75 600 50 S950 25 1200 52 V70 H0 Z" fill="{SAND}"/></svg>
</div>
""", unsafe_allow_html=True)

params = c.parametres()
scen = params["scenarios"]

with st.sidebar:
    st.markdown("### 🌊 Scénario")
    choix = st.selectbox("Mer", ["calme", "agitée", "personnalisée"])
    base = scen["calme"]["hs_m"] if choix == "calme" else scen["agitee"]["hs_m"] if choix == "agitée" else [1.5] * 4
    hs = [st.slider(f"Hs tronçon {i+1} (m)", 0.0, 5.0, float(h), 0.1, key=f"hs{i}{choix}") for i, h in enumerate(base)]
    vent = st.checkbox("💨 Vent ≥ 20 nœuds à Zarzis (escale annulée)", value=False)
    st.markdown("### ⚙️ Paramètres du modèle")
    params["modele"]["puissance_hotel_kw"] = st.slider("Charge hôtelière (kW)", 800, 2000, params["modele"]["puissance_hotel_kw"], 100)
    params["modele"]["puissance_propulsion_service_kw"] = st.slider("Propulsion à 16 nœuds (kW)", 3500, 5500, params["modele"]["puissance_propulsion_service_kw"], 100)
    wc = st.slider("Poids carburant", 0.0, 1.0, params["poids"]["carburant"], 0.05)
    wd = st.slider("Poids durée", 0.0, 1.0, params["poids"]["duree"], 0.05)
    wi = st.slider("Poids confort", 0.0, 1.0, params["poids"]["confort"], 0.05)
    total = (wc + wd + wi) or 1.0
    params["poids"] = {"carburant": wc / total, "duree": wd / total, "confort": wi / total}

res, P, statut = c.comparer(params, hs, zarzis_annulee=vent)
onglets = st.tabs(["🚢 Navire et port", "🗺️ Itinéraire", "📊 Résultats", "🚨 Alertes", "📚 Hypothèses"])

with onglets[0]:
    n = params["navire"]
    a, b, d, e = st.columns(4)
    a.metric("Longueur", f"{n['longueur_m']} m", "limite Zarzis 185 m")
    b.metric("Tirant d'eau", f"{n['tirant_eau_m']} m", "limite Zarzis 9 m")
    d.metric("Vitesse de service", f"{n['vitesse_service_kn']:g} nœuds")
    e.metric("Jauge brute", f"{n['jauge_brute']:,}".replace(",", " ") + " GT")
    ok_dim = n["longueur_m"] <= 185 and n["tirant_eau_m"] <= 9
    st.markdown(f'<span class="badge {"ok" if ok_dim else "warn"}">{"✅ Compatible avec les limites actuelles du port" if ok_dim else "⚠️ Hors limites du port"}</span>'
                '<span class="badge info">🏗️ Dragage prévu vers février 2027 : 11 m, navires de 220 m</span>', unsafe_allow_html=True)
    g1, g2 = st.columns([1, 1])
    with g1:
        st.markdown("#### ⚓ Poste de croisière n°1")
        st.progress(0.40, text="Occupé à 40 % (communication du port)")
        st.markdown('<p class="legende">Vent ou houle à partir de 20 nœuds : mouvements des navires limités. Marée faible (0,3 à 1,1 m).</p>', unsafe_allow_html=True)
    with g2:
        st.markdown("#### 💶 Redevances indicatives (barème 2017)")
        f = c.redevances_indicatives(params)
        st.markdown(f'<div class="carte"><b style="font-size:1.6rem;color:{DEEP}">≈ {f["total_eur"]:,.0f} €</b> par escale'.replace(",", " ") +
                    f'<br><span class="legende">Stationnement {f["stationnement_eur"]:.0f} € · passagers {f["passagers_eur"]:.0f} € ({f["passagers"]}) · passerelle {f["passerelle_eur"]:.0f} € · sûreté {f["surete_eur"]:.0f} €. Hors pilotage et remorquage.</span></div>', unsafe_allow_html=True)
    if PHOTOS:
        st.markdown("#### 📷 Zarzis, ville portuaire")
        cols = st.columns(min(3, len(PHOTOS)))
        for col, p in zip(cols, PHOTOS[:3]):
            legende = "Le port de Zarzis" + (f" · {CREDITS[p.name]}" if p.name in CREDITS else "")
            try:
                col.image(str(p), width="stretch", caption=legende)
            except TypeError:   # anciennes versions de Streamlit
                col.image(str(p), use_container_width=True, caption=legende)
        st.markdown('<p class="legende">Photos : port de commerce de Zarzis, utilisées pour illustrer ce travail universitaire.</p>', unsafe_allow_html=True)

with onglets[1]:
    ports = pd.DataFrame(c.lire_csv("ports.csv"))
    ports["lat"] = ports["lat"].astype(float)
    ports["lon"] = ports["lon"].astype(float)
    coord = {r["code"]: (r["lon"], r["lat"]) for _, r in ports.iterrows()}
    try:
        import pydeck as pdk
        arcs = pd.DataFrame([{"sx": coord[x][0], "sy": coord[x][1], "tx": coord[y][0], "ty": coord[y][1]}
                             for x, y in zip(P.ports[:-1], P.ports[1:])])
        pts = ports[ports["code"].isin(P.ports)][["code", "lat", "lon"]].copy()
        carte = pdk.Deck(
            layers=[pdk.Layer("ArcLayer", arcs, get_source_position=["sx", "sy"], get_target_position=["tx", "ty"],
                              get_source_color=[14, 124, 134, 220], get_target_color=[255, 122, 89, 220], get_width=5),
                    pdk.Layer("ScatterplotLayer", pts, get_position=["lon", "lat"], get_radius=9000, get_fill_color=[255, 200, 87, 255],
                              get_line_color=[11, 60, 93, 255], stroked=True, line_width_min_pixels=2, radius_min_pixels=7),
                    pdk.Layer("TextLayer", pts, get_position=["lon", "lat"], get_text="code", get_size=15, get_color=[11, 60, 93, 255],
                              get_pixel_offset=[0, -18])],
            initial_view_state=pdk.ViewState(latitude=35.9, longitude=12.2, zoom=5, pitch=0),
            map_style="light")
        st.pydeck_chart(carte)
    except Exception:
        st.map(ports[["lat", "lon"]], zoom=5, color=CORAL)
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
        A = res["A. Vitesse de service + attente"]
        C = res["C. Optimisation (CP-SAT)"]
        g1, g2 = st.columns(2)
        g1.metric("Carburant économisé (C vs A)", f"{100 * (1 - C['carburant_t'] / A['carburant_t']):.1f} %")
        g2.metric("CO₂ évité (C vs A)", f"{A['co2_t'] - C['co2_t']:.1f} t")
        st.dataframe(tab, hide_index=True)
        couleurs = [{"A": "#9aa5b1", "B": SUN, "C": TEAL}[k[0]] for k in res]
        st.markdown("#### ⛽ Carburant par méthode")
        st.bar_chart(tab.set_index("Méthode")[["Carburant (t)"]], color=[CORAL])
        st.markdown("#### 🚀 Vitesses par tronçon")
        prof = pd.DataFrame({k: r["vitesses"] for k, r in res.items()}, index=[f"{x}→{y}" for x, y in zip(P.ports[:-1], P.ports[1:])])
        st.line_chart(prof, color=couleurs)
        st.markdown("#### 🕒 Horaires du plan optimisé")
        st.dataframe(pd.DataFrame(c.horaires(P, C["vitesses"], hs, vent, params)), hide_index=True)
        if vent:
            st.info("Escale de Zarzis annulée : le navire arrive trop tôt à La Goulette et attend à l'ancre. Le calendrier devrait être révisé. "
                    "Le gain affiché est gonflé par l'attente de la référence A.")

with onglets[3]:
    vit = res["C. Optimisation (CP-SAT)"]["vitesses"] if res else []
    hs_eff = [hs[0]] + hs[2:] if vent else hs
    for niveau, texte in c.alertes(params, hs_eff, vit, P):
        {"ok": st.success, "erreur": st.error, "attention": st.warning, "info": st.info}[niveau](texte)

with onglets[4]:
    st.markdown("Chaque valeur du modèle est classée : **confirmée par le port**, **publique** (avec source), **norme**, ou **hypothèse**.")
    st.dataframe(pd.DataFrame(c.lire_csv("hypotheses.csv")), hide_index=True)
    st.markdown("#### 🔬 Sensibilité (résultats pré-calculés)")
    st.dataframe(pd.read_csv(io.StringIO(DATA["sensibilite.csv"]))[["scenario", "cas", "vitesses_kn", "gain_carburant_pct", "co2_evite_t"]], hide_index=True)
