# Zarzis, escale de croisière : prototype de données, de graphe, d'optimisation et de tableau de bord

Ce dossier accompagne le poster. Il contient des données structurées, un script de chargement du graphe Neo4j, un modèle d'optimisation des vitesses, des analyses de sensibilité et un tableau de bord Streamlit.

**Les résultats chiffrés reposent sur des hypothèses** (voir `donnees/hypotheses.csv`, qui donne le statut et la source de chaque valeur). Ils servent à valider la démarche, pas à conclure sur Zarzis.

## Contenu

| Dossier | Contenu |
|---|---|
| `donnees/` | Ports, distances, escales, zones météo, réglementation, paramètres. `hypotheses.csv` donne le statut de chaque valeur : confirmé par le port, public (avec source), norme, hypothèse raisonnée. |
| `modele/optimiser_vitesses.py` | Modèle d'optimisation (OR-Tools CP-SAT) et comparaison avec deux références. |
| `modele/analyses.py` | Sensibilité aux hypothèses et scénario « vent ≥ 20 nœuds à Zarzis ». |
| `modele/figure_poster.py` | Refait la figure du poster à partir de `resultats/resultats.csv`. |
| `neo4j/` | `generer_cypher.py` produit `charger_graphe.cypher` ; `requetes.cypher` contient cinq requêtes d'exemple. |
| `tableau_de_bord/` | `app.py` (Streamlit), `calculs.py`, `test_app.py` (test automatique). |
| `resultats/` | `resultats.csv`, `sensibilite.csv`, `scenario_vent.csv`, graphiques et journaux d'exécution. |

## Lancer

```
pip install ortools matplotlib pandas streamlit
python3 modele/optimiser_vitesses.py
python3 modele/analyses.py
python3 tableau_de_bord/test_app.py
streamlit run tableau_de_bord/app.py
```

Pour le graphe (Neo4j 4.4 ou plus) :

```
python3 neo4j/generer_cypher.py
cypher-shell -u neo4j -p <mot_de_passe> -f neo4j/charger_graphe.cypher
```

Le script Cypher et les requêtes **n'ont pas été testés sur une vraie base Neo4j** : un premier chargement peut demander des corrections. Le tableau de bord lit les fichiers CSV, pas la base.

## Le problème modélisé

- **Itinéraire :** La Valette → Zarzis → La Goulette → Palerme → La Valette, départ le jour 1 à 17:00 (itinéraire fictif).
- **Navire :** *Le Boréal* (142,1 m ; 4,7 m de tirant d'eau ; vitesse de service 16 nœuds ; propulsion de 2 × 2 300 kW).
- **Décision :** une vitesse par tronçon, de 8 à 16 nœuds par pas de 0,5.
- **Contraintes :** fenêtres d'arrivée de 07:00 à 12:00, escales de 9 h, vitesse limitée à 12 nœuds si Hs dépasse 3 m.
- **Objectif :** 0,7 × carburant + 0,1 × durée en mer + 0,2 × inconfort, chaque terme étant normalisé par la solution « vitesse de service ».

## Ce qui a été vérifié

- **Port de Zarzis (OMMP) :** pilotage obligatoire au-delà de 300 TJB ; remorqueurs et pilotines disponibles à toute heure ; barème de 2017 en euros (4 € par passager, 300 € par passerelle, −50 % sur abri et stationnement pour la croisière).
- **Navire :** propulsion 2 × 2 300 kW et quatre groupes de 1 600 kW (Bureau Veritas, cargos-paquebots.net) ; la puissance de propulsion du modèle (4 600 kW) en découle. Consommation spécifique des moteurs Wärtsilä 20 : 196 à 201 g/kWh à 75–100 % de charge.
- **Normes :** facteur de CO₂ 3,206 t/t (règlement UE 2015/757) ; CII pour les navires de 5 000 GT et plus ; ISPS pour les navires à passagers en voyage international ; zone SOx de la Méditerranée.
- **Distances :** recoupées par la distance orthodromique. Deux valeurs `searoute` trop longues (Palerme–La Valette 259,9 mn ; La Valette–La Goulette 249,8 mn) ont été remplacées par 225 et 215 mn.
- **Vagues :** aucune valeur régionale publiée pour le canal de Sicile n'a été trouvée. Les scénarios (0,6–1,0 m et 2,0–2,5 m) sont encadrés par la climatologie méditerranéenne (médiane d'été ≈ 1,25 m, d'hiver ≈ 1,5 m, 99e percentile d'hiver ≈ 5,5 m) mais restent des hypothèses.
- **Non vérifié :** charge hôtelière (1 400 kW, hypothèse raisonnée : 6 400 kW installés − 4 600 kW), fenêtres d'arrivée, durées d'escale, gabarit des ports autres que Zarzis, nombre de remorqueurs requis, formule exacte des redevances de pilotage et de remorquage.

## Résultats

| Scénario | A. Vitesse de service + attente | B. Meilleure vitesse unique | C. Optimisation |
|---|---|---|---|
| Mer calme | 68,5 t de carburant | 59,7 t | **56,5 t** |
| Mer agitée | 78,5 t | 67,9 t | **63,9 t** |

- **Gain de C sur A :** 17,4 % (mer calme) et 18,6 % (mer agitée), soit 38 à 47 t de CO₂ évitées sur l'itinéraire.
- **Gain de C sur B :** 5,3 % et 5,9 %.
- **Plan optimal :** 14 / 14,5 / 13,5 / 13 nœuds, identique dans les deux scénarios. Arrivées : Zarzis jour 2 à 09:27, La Goulette jour 3 à 11:47, Palerme jour 4 à 09:39, La Valette jour 5 à 11:58.
- **Vérification :** le solveur et l'énumération complète des plans de vitesses donnent le même optimum dans tous les cas de `analyses.py` ; un tronçon a aussi été recalculé à la main (tronçon 4 : 13,73 t, 17,3 h).
- **Sensibilité (`resultats/sensibilite.csv`) :** le gain reste de 16 à 20 % si la propulsion varie de ±20 %, de 15 à 21 % si la charge hôtelière varie de 800 à 2 000 kW, et change peu avec les vagues et la consommation spécifique. Il dépend surtout des **distances** : de 6 % (+10 %) à 29 % (−10 %). Le gain vient de l'écart entre le temps que laisse le calendrier et le temps nécessaire à la vitesse de service.
- **Vent ≥ 20 nœuds à Zarzis (`resultats/scenario_vent.csv`) :** si l'escale est annulée, le navire arrive à La Goulette trop tôt. Même à 8 nœuds, il attend 11 h à l'ancre : le calendrier devrait être révisé. « Escale annulée » est une hypothèse de modélisation : le port n'a pas précisé la conséquence.

## Limites à connaître

1. **Hypothèses fortes restantes :** charge hôtelière, vagues, fenêtres d'arrivée, distances. La sensibilité montre leur poids.
2. **Taux d'occupation du poste (40 %) :** non modélisé comme contrainte de calendrier.
3. **Ports autres que Zarzis :** aucune donnée sur leurs limites.
4. **Redevances :** le calcul du tableau de bord (≈ 1,7 k€ par escale, hors pilotage et remorquage) suppose 264 passagers et le volume L × l × Te ; le barème date de 2017.
5. **Neo4j :** script non testé sur une vraie base.
6. **Arrivée à La Valette à 11:58 :** la fenêtre est presque saturée, l'itinéraire est serré.
