#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Figure du poster : carburant par méthode et par scénario, à partir de resultats/resultats.csv."""
import csv
import pathlib
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = pathlib.Path(__file__).resolve().parent.parent / "resultats"
rows = list(csv.DictReader(open(R / "resultats.csv", encoding="utf-8")))
noms = {"A": "Vitesse de service + attente", "B": "Meilleure vitesse unique", "C": "Optimisation"}
cols = {"A": "#999999", "B": "#d98c00", "C": "#1f4e9c"}
fig, ax = plt.subplots(figsize=(6.4, 3.6))
for k, m in enumerate("ABC"):
    vals = [float(next(r for r in rows if r["scenario"] == s and r["methode"][0] == m)["carburant_t"]) for s in ("calme", "agitee")]
    xs = [i + (k - 1) * 0.26 for i in range(2)]
    ax.bar(xs, vals, 0.26, color=cols[m], label=noms[m])
    for x, v in zip(xs, vals):
        ax.text(x, v + 1, f"{v:.1f}", ha="center", fontsize=9)
ax.set_xticks([0, 1]); ax.set_xticklabels(["Mer calme", "Mer agitée"])
ax.set_ylabel("Carburant (t)"); ax.set_ylim(0, 100)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
fig.legend(loc="lower center", ncol=3, fontsize=7.5, frameon=False)
fig.tight_layout(rect=(0, 0.08, 1, 1))
dest = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else R / "fig_resultats.png"
fig.savefig(dest, dpi=150)
print("écrit", dest)
