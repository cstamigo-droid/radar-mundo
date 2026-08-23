# -*- coding: utf-8 -*-
"""Pruebas de radar_mundo. Ninguna toca la red: el lector se inyecta."""
import unittest
import radar_mundo as rm

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Acuerdo comercial entre bloques reduce aranceles</title>
      <link>https://ej.com/a</link></item>
<item><title><![CDATA[Sube el precio de la energía en Europa]]></title>
      <link>https://ej.com/b</link></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed>
<entry><title>Acuerdo comercial reduce aranceles entre bloques</title>
       <link href="https://otro.com/a"/></entry>
</feed>"""


class LeerFeed(unittest.TestCase):
    def test_lee_rss_con_titulo_y_enlace(self):
        r = rm.leer_feed("u", "Medio A", abrir=lambda _u: RSS)
        self.assertEqual(2, len(r))
        self.assertEqual("Acuerdo comercial entre bloques reduce aranceles", r[0]["titulo"])
        self.assertEqual("https://ej.com/a", r[0]["link"])

    def test_desenvuelve_CDATA(self):
        r = rm.leer_feed("u", "Medio A", abrir=lambda _u: RSS)
        self.assertEqual("Sube el precio de la energía en Europa", r[1]["titulo"])

    def test_lee_atom_con_link_en_atributo(self):
        r = rm.leer_feed("u", "Medio B", abrir=lambda _u: ATOM)
        self.assertEqual(1, len(r))
        self.assertEqual("https://otro.com/a", r[0]["link"])

    def test_una_fuente_caida_devuelve_vacio_no_revienta(self):
        def rota(_u):
            raise OSError("sin red")
        self.assertEqual([], rm.leer_feed("u", "Medio", abrir=rota))

    def test_xml_basura_no_revienta(self):
        self.assertEqual([], rm.leer_feed("u", "M", abrir=lambda _u: "no soy xml"))


class Recolectar(unittest.TestCase):
    def test_cuenta_las_fuentes_que_respondieron(self):
        feeds = [("u1", "A"), ("u2", "B"), ("u3", "C")]

        def abrir(u):
            if u == "u2":
                raise OSError("caida")
            return RSS

        items, ok, total = rm.recolectar(feeds, abrir=abrir)
        self.assertEqual(3, total)
        self.assertEqual(2, ok, "sólo dos fuentes respondieron")
        self.assertEqual(4, len(items))

    def test_sin_feeds_no_revienta(self):
        self.assertEqual(([], 0, 0), rm.recolectar([]))


class Agrupar(unittest.TestCase):
    def test_la_misma_historia_en_dos_medios_es_UN_grupo(self):
        items = [
            {"titulo": "Acuerdo comercial entre bloques reduce aranceles",
             "fuente": "A", "link": "x"},
            {"titulo": "Acuerdo comercial reduce aranceles entre bloques",
             "fuente": "B", "link": "y"},
        ]
        g = rm.agrupar(items)
        self.assertEqual(1, len(g))
        self.assertEqual(2, g[0]["corroboracion"])
        self.assertEqual(["A", "B"], g[0]["medios"])

    def test_historias_distintas_NO_se_mezclan(self):
        items = [
            {"titulo": "Acuerdo comercial reduce aranceles", "fuente": "A", "link": ""},
            {"titulo": "Terremoto deja daños en la costa", "fuente": "B", "link": ""},
        ]
        self.assertEqual(2, len(rm.agrupar(items)))

    def test_el_mismo_medio_repetido_NO_infla_la_corroboracion(self):
        """Dos notas de la MISMA agencia sobre lo mismo son un respaldo, no dos."""
        items = [
            {"titulo": "Acuerdo comercial reduce aranceles", "fuente": "A", "link": ""},
            {"titulo": "Acuerdo comercial reduce los aranceles", "fuente": "A", "link": ""},
        ]
        g = rm.agrupar(items)
        self.assertEqual(1, len(g))
        self.assertEqual(1, g[0]["corroboracion"], "un solo medio = corroboración 1")

    def test_ordena_por_corroboracion_descendente(self):
        items = [
            {"titulo": "Solitaria noticia local sin cobertura", "fuente": "A", "link": ""},
            {"titulo": "Cumbre climática cierra con acuerdo", "fuente": "B", "link": ""},
            {"titulo": "Cumbre climática cierra acuerdo final", "fuente": "C", "link": ""},
        ]
        g = rm.agrupar(items)
        self.assertEqual(2, g[0]["corroboracion"])
        self.assertEqual(1, g[1]["corroboracion"])

    def test_titulo_sin_palabras_significativas_se_descarta(self):
        self.assertEqual([], rm.agrupar([{"titulo": "de la y el", "fuente": "A", "link": ""}]))


class Barrido(unittest.TestCase):
    def test_declara_si_el_barrido_fue_completo(self):
        inf = rm.barrer(["mundo"], abrir=lambda _u: RSS)
        self.assertTrue(inf["barrido_completo"])
        self.assertEqual(inf["fuentes_ok"], inf["fuentes_totales"])

    def test_barrido_parcial_queda_declarado(self):
        estado = {"n": 0}

        def a_medias(_u):
            estado["n"] += 1
            if estado["n"] % 2 == 0:
                raise OSError("caida")
            return RSS

        inf = rm.barrer(["mundo"], abrir=a_medias)
        self.assertFalse(inf["barrido_completo"],
                         "si no respondieron todas, el informe debe decirlo")
        self.assertIn("BARRIDO INCOMPLETO", rm.render(inf))

    def test_categoria_desconocida_se_reporta_no_se_traga(self):
        inf = rm.barrer(["mundo", "inexistente"], abrir=lambda _u: RSS)
        self.assertEqual(["inexistente"], inf["categorias_desconocidas"])

    def test_render_no_revienta_sin_historias(self):
        inf = rm.barrer(["mundo"], abrir=lambda _u: "vacio")
        self.assertIn("Sin historias", rm.render(inf))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class CorroboracionPorMedio(unittest.TestCase):
    """El fallo que apareció contra fuentes reales: dos SECCIONES del mismo
    diario se contaban como dos medios distintos."""

    def test_secciones_del_mismo_diario_no_son_dos_corroboraciones(self):
        items = [
            {"titulo": "Cumbre climática cierra con acuerdo", "fuente": "BBC Tech", "link": ""},
            {"titulo": "Cumbre climática cierra acuerdo final", "fuente": "BBC Business", "link": ""},
        ]
        g = rm.agrupar(items)
        self.assertEqual(1, len(g))
        self.assertEqual(1, g[0]["corroboracion"],
                         "BBC Tech y BBC Business son el mismo diario")

    def test_dos_diarios_distintos_si_corroboran(self):
        items = [
            {"titulo": "Cumbre climática cierra con acuerdo", "fuente": "BBC Tech", "link": ""},
            {"titulo": "Cumbre climática cierra acuerdo final", "fuente": "France 24", "link": ""},
        ]
        self.assertEqual(2, rm.agrupar(items)[0]["corroboracion"])
