// Requêtes d'exemple (à exécuter après charger_graphe.cypher).
// Non testées sur une base Neo4j réelle : à valider lors du premier chargement.

// 1. Contraintes applicables à un navire sur sa route : règles du navire et règles des ports visités
MATCH (s:Ship {name:'Le Boréal'})-[:FOLLOWS]->(:Route)-[:HAS_LEG]->(l:Leg)-[:ARRIVES_AT]->(p:Port)
OPTIONAL MATCH (p)-[:SUBJECT_TO]->(g:Regulation)-[:APPLIES_TO]->(s)
RETURN l.seq AS troncon, p.name AS port, collect(DISTINCT g.title) AS reglementations
ORDER BY troncon;

// 2. Ports compatibles avec les caractéristiques techniques du navire
//    (« inconnu » quand le port n'a pas communiqué ses limites)
MATCH (s:Ship {name:'Le Boréal'}), (p:Port)
RETURN p.name AS port,
       CASE
         WHEN p.max_length_m IS NULL OR p.max_draft_m IS NULL THEN 'inconnu'
         WHEN s.length_m <= p.max_length_m AND s.draft_m <= p.max_draft_m THEN 'compatible'
         ELSE 'incompatible'
       END AS compatibilite,
       p.max_length_m AS longueur_max, p.max_draft_m AS tirant_eau_max;

// 3. Zones météo sensibles traversées, par tronçon
MATCH (l:Leg)-[:CROSSES]->(w:WeatherZone)
RETURN l.seq AS troncon, collect(w.name + ' (' + w.sensitivity + ')') AS zones
ORDER BY troncon;

// 4. Extraction des données du modèle d'optimisation (tronçons, distances, mer, fenêtres)
MATCH (:Route {id:'R1'})-[:HAS_LEG]->(l:Leg)-[:DEPARTS_FROM]->(a:Port),
      (l)-[:ARRIVES_AT]->(b:Port)
RETURN l.seq AS troncon, a.code AS depart, b.code AS arrivee, l.distance_nm AS distance_nm,
       l.hs_calme_m AS hs_calme, l.hs_agitee_m AS hs_agitee,
       l.arrival_day AS jour, l.window_start AS debut, l.window_end AS fin, l.stay_h AS escale_h
ORDER BY troncon;

// 5. Règles propres à un port (ici Zarzis)
MATCH (p:Port {code:'ZARZIS'})-[:SUBJECT_TO]->(g:Regulation)
RETURN g.title AS regle, g.rule AS detail, g.status AS statut;
