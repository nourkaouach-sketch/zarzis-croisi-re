#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Génère neo4j/charger_graphe.cypher à partir des fichiers de ../donnees.

Schéma (celui du poster) :
  (Ship)-[:FOLLOWS]->(Route)-[:HAS_LEG]->(Leg)
  (Leg)-[:DEPARTS_FROM]->(Port) ; (Leg)-[:ARRIVES_AT]->(Port)
  (Leg)-[:CROSSES]->(WeatherZone)
  (Port)-[:SUBJECT_TO]->(Regulation)-[:APPLIES_TO]->(Ship)

Usage : python3 neo4j/generer_cypher.py
Puis dans Neo4j : cypher-shell -u neo4j -p <mot_de_passe> -f neo4j/charger_graphe.cypher
(ou coller le fichier dans Neo4j Browser).
"""
import csv
import json
import pathlib

RACINE = pathlib.Path(__file__).resolve().parent.parent
DONNEES = RACINE / "donnees"
SORTIE = pathlib.Path(__file__).resolve().parent / "charger_graphe.cypher"


def lire_csv(nom):
    with open(DONNEES / nom, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def q(v):
    """Littéral Cypher."""
    if v is None or v == "":
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def nombre(s):
    return float(s) if s not in (None, "") else None


def main():
    with open(DONNEES / "parametres.json", encoding="utf-8") as f:
        prm = json.load(f)
    nav = prm["navire"]
    ports = lire_csv("ports.csv")
    dist = {}
    for r in lire_csv("distances.csv"):
        dist[(r["depart"], r["arrivee"])] = float(r["distance_nm"])
        dist[(r["arrivee"], r["depart"])] = float(r["distance_nm"])
    escales = lire_csv("escales.csv")
    zones = lire_csv("zones.csv")
    traversees = lire_csv("traversees.csv")
    regs = lire_csv("reglementation.csv")

    out = ["// Fichier généré par generer_cypher.py : ne pas modifier à la main.",
           "// Non testé sur une base Neo4j réelle au moment de la génération."]
    for lab, cle in [("Ship", "name"), ("Port", "code"), ("Route", "id"), ("Leg", "id"),
                     ("WeatherZone", "id"), ("Regulation", "id")]:
        out.append(f"CREATE CONSTRAINT {lab.lower()}_{cle} IF NOT EXISTS FOR (n:{lab}) REQUIRE n.{cle} IS UNIQUE;")

    out.append(f"MERGE (s:Ship {{name:{q(nav['nom'])}}}) SET s.operator={q(nav['operateur'])}, "
               f"s.length_m={q(nav['longueur_m'])}, s.beam_m={q(nav['largeur_m'])}, "
               f"s.draft_m={q(nav['tirant_eau_m'])}, s.gross_tonnage={q(nav['jauge_brute'])}, "
               f"s.service_speed_kn={q(nav['vitesse_service_kn'])}, s.cabins={q(nav['cabines'])};")
    for p in ports:
        out.append(f"MERGE (p:Port {{code:{q(p['code'])}}}) SET p.name={q(p['nom'])}, p.lat={q(nombre(p['lat']))}, "
                   f"p.lon={q(nombre(p['lon']))}, p.max_length_m={q(nombre(p['longueur_max_m']))}, "
                   f"p.max_draft_m={q(nombre(p['tirant_eau_max_m']))}, p.max_beam_m={q(nombre(p['largeur_max_m']))}, "
                   f"p.berth_occupancy={q(nombre(p['taux_occupation_poste']))}, p.data_status={q(p['statut'])};")
    for z in zones:
        out.append(f"MERGE (w:WeatherZone {{id:{q(z['id'])}}}) SET w.name={q(z['nom'])}, "
                   f"w.sensitivity={q(z['sensibilite'])}, w.status={q(z['statut'])};")
    for r in regs:
        out.append(f"MERGE (g:Regulation {{id:{q(r['id'])}}}) SET g.title={q(r['titre'])}, g.rule={q(r['regle'])}, "
                   f"g.status={q(r['statut'])}, g.source={q(r['source'])};")
        out.append(f"MATCH (g:Regulation {{id:{q(r['id'])}}}), (s:Ship {{name:{q(nav['nom'])}}}) MERGE (g)-[:APPLIES_TO]->(s);")
        for code in filter(None, r["ports"].split(";")):
            out.append(f"MATCH (p:Port {{code:{q(code)}}}), (g:Regulation {{id:{q(r['id'])}}}) MERGE (p)-[:SUBJECT_TO]->(g);")

    out.append("MERGE (r:Route {id:'R1'}) SET r.name='Valette - Zarzis - La Goulette - Palerme - Valette (itinéraire fictif)';")
    out.append(f"MATCH (s:Ship {{name:{q(nav['nom'])}}}), (r:Route {{id:'R1'}}) MERGE (s)-[:FOLLOWS]->(r);")
    sc = prm["scenarios"]
    precedent = prm["depart"]["port"]
    for e in escales:
        seq = int(e["seq"])
        lid = f"R1-L{seq}"
        hs = {nom: s["hs_m"][seq - 1] for nom, s in sc.items()}
        props = ", ".join([f"l.seq={seq}", f"l.distance_nm={q(dist[(precedent, e['port'])])}"]
                          + [f"l.hs_{nom}_m={q(v)}" for nom, v in hs.items()]
                          + [f"l.window_start={q(e['heure_debut'])}", f"l.window_end={q(e['heure_fin'])}",
                             f"l.arrival_day={q(int(e['jour']))}", f"l.stay_h={q(float(e['duree_escale_h']))}"])
        out.append(f"MERGE (l:Leg {{id:{q(lid)}}}) SET {props};")
        out.append(f"MATCH (r:Route {{id:'R1'}}), (l:Leg {{id:{q(lid)}}}) MERGE (r)-[:HAS_LEG]->(l);")
        out.append(f"MATCH (l:Leg {{id:{q(lid)}}}), (p:Port {{code:{q(precedent)}}}) MERGE (l)-[:DEPARTS_FROM]->(p);")
        out.append(f"MATCH (l:Leg {{id:{q(lid)}}}), (p:Port {{code:{q(e['port'])}}}) MERGE (l)-[:ARRIVES_AT]->(p);")
        precedent = e["port"]
    for t in traversees:
        out.append(f"MATCH (l:Leg {{id:{q('R1-L' + t['seq_troncon'])}}}), (w:WeatherZone {{id:{q(t['zone_id'])}}}) "
                   f"MERGE (l)-[:CROSSES]->(w);")
    SORTIE.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{len(out)} instructions écrites dans {SORTIE}")


if __name__ == "__main__":
    main()
