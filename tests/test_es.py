"""Tests du territoire Espagne (sans internet)."""

import datetime as dt

from analyste import date_relative
from collecteur import es
from trieur import est_rectificatif_es, filtrer_es

SOMMAIRE = {"data": {"sumario": {"diario": [{"seccion": [
    {"codigo": "1", "departamento": [
        {"nombre": "MINISTERIO DE HACIENDA", "epigrafe": [{"nombre": "Impuestos", "item": [
            {"identificador": "BOE-A-2026-1", "titulo": "Real Decreto 1/2026, de 1 de diciembre, por el que se modifica el IVA."}]}]},
        {"nombre": "COMUNIDAD AUTÓNOMA DE CATALUÑA", "epigrafe": {"nombre": "Comercio", "item": {
            "identificador": "BOE-A-2026-2", "titulo": "Ley 14/2026, de 21 de octubre, de las Cámaras Oficiales de Comercio."}}}]},
    {"codigo": "2", "departamento": {"nombre": "MINISTERIO", "epigrafe": {"nombre": "Nombramientos", "item": {
        "identificador": "BOE-A-2026-3", "titulo": "Real Decreto por el que se nombra a X."}}}},
    {"codigo": "3", "departamento": [{"nombre": "MINISTERIO DE TRABAJO", "epigrafe": [
        {"nombre": "Convenios colectivos de trabajo", "item": {"identificador": "BOE-A-2026-4",
                                                               "titulo": "Resolución por la que se registra el Convenio colectivo del sector de la hostelería."}},
        {"nombre": "Subvenciones", "item": {"identificador": "BOE-A-2026-5", "titulo": "Resolución de ayudas."}}]}]},
]}]}}}


def test_lecture_du_sommaire():
    t = es.analyser_sommaire(SOMMAIRE, dt.date(2026, 12, 1))
    assert [x.ident for x in t] == ["BOE-A-2026-1", "BOE-A-2026-2", "BOE-A-2026-4"]   # section II et aides : non
    assert t[0].nature == "Décret royal (Real Decreto)" and t[0].region is None
    assert t[1].nature == "Loi (Ley) — Cataluña"
    assert t[2].nature == "Convention collective (Convenio colectivo)"
    assert t[0].lien == "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1"


def test_regles_es():
    assert not filtrer_es("Real Decreto 1061/2026, por el que se regula la concesión directa de una subvención a la Fundación X",
                          "Décret royal (Real Decreto)")[0]
    assert not filtrer_es("Resolución del Congreso de los Diputados por la que se ordena la publicación del Acuerdo de "
                          "convalidación del Real Decreto-ley 37/2026", "Résolution (Resolución)")[0]
    assert not filtrer_es("Real Decreto 1036/2026, por el que se aprueba el Estatuto de la Agencia estatal X",
                          "Décret royal (Real Decreto)")[0]
    assert filtrer_es("Real Decreto 1035/2026, por el que se regula la Seguridad Social de las personas trabajadoras",
                      "Décret royal (Real Decreto)")[0]
    assert filtrer_es("Convenio entre el Reino de España y Chile para evitar la doble imposición", "Accord (Acuerdo)")[0]
    assert est_rectificatif_es("Corrección de errores del Real Decreto 1044/2026, de 25 de noviembre")
    assert not filtrer_es("Resolución por la que se publican los precios de venta al público de determinadas labores "
                          "de tabaco", "Résolution (Resolución)")[0]
    assert not filtrer_es("Resolución por la que se publica el Acuerdo de verificación de los planes de estudios",
                          "Résolution (Resolución)")[0]
    conv = "Convention collective (Convenio colectivo)"
    assert not filtrer_es("Resolución por la que se registra la revisión salarial del Convenio colectivo de Patentes Talgo, SL", conv)[0]
    assert filtrer_es("Resolución por la que se registra el Convenio colectivo estatal de clubs náuticos", conv)[0]


def test_dates_espagnoles():
    assert date_relative("La presente orden entrará en vigor el día siguiente al de su publicación en el BOE.",
                         "2026-12-01") == ("2026-12-02", "lendemain de la publication")
    assert date_relative("entrará en vigor a los veinte días de su publicación", "2026-12-01")[0] == "2026-12-21"
    assert es.date_vigueur_officielle("[Date d'entrée en vigueur indiquée par le BOE : 2026-12-02]") == "2026-12-02"
    assert es.date_vigueur_officielle("") is None
