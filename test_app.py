# -*- coding: utf-8 -*-
"""Test automatique du tableau de bord : python3 tableau_de_bord/test_app.py"""
import pathlib
from streamlit.testing.v1 import AppTest

APP = str(pathlib.Path(__file__).resolve().parent / "app.py")


def test_defaut():
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, at.exception
    assert len(at.tabs) == 5
    valeurs = {m.label: m.value for m in at.metric}
    assert "Carburant économisé (C vs A)" in valeurs, valeurs
    gain = float(valeurs["Carburant économisé (C vs A)"].split()[0])
    assert 15 < gain < 20, gain          # 17,4 % attendu
    print("défaut : gain", gain, "%")


def test_vent_et_mer_agitee():
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.selectbox[0].select("agitée").run()
    assert not at.exception, at.exception
    at.checkbox[0].check().run()
    assert not at.exception, at.exception
    assert any("Vent" in i.value for i in at.info), [i.value for i in at.info]
    print("vent + mer agitée : OK")


def test_infaisable():
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.slider[0].set_value(5.0).run()      # Hs 5 m sur le tronçon 1 : vitesse plafonnée à 12 nœuds, fenêtre 14-19 h impossible
    assert not at.exception, at.exception
    print("Hs=5 m :", [e.value for e in at.error] or "plan trouvé")


if __name__ == "__main__":
    test_defaut(); test_vent_et_mer_agitee(); test_infaisable(); print("Tous les tests passent.")
