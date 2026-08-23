# radar-mundo

Colector de acontecer mundial **sin claves de API**. Reúne titulares de medios
internacionales por RSS, los agrupa por historia y los ordena por **cuántos medios
distintos cubren lo mismo**.

```bash
python radar_mundo.py                                  # todas las categorías
python radar_mundo.py --categorias mundo economia      # sólo algunas
python radar_mundo.py --json                           # salida estructurada
```

## Las cuatro decisiones que lo definen

**1. Sin claves ni dependencias.** Sólo biblioteca estándar. Se clona y corre.

**2. Un barrido a medias NO se disfraza de barrido completo.** Si tres de nueve fuentes
no responden, el informe lo dice en la primera línea:

```
!! BARRIDO INCOMPLETO: respondieron 8 de 9 fuentes.
   Lo que sigue es parcial. No es que no haya pasado nada.
```

Cero noticias porque no pasó nada y cero porque se cayó la red **se ven igual** en la
salida de casi cualquier colector. Acá no.

**3. Se agrupa por historia, no por titular.** Diez medios cubriendo lo mismo son una
noticia con diez respaldos, no diez noticias. La comparación usa las palabras
significativas del titular (índice de Jaccard), no el texto exacto.

**4. La corroboración cuenta MEDIOS, no feeds.** *BBC Mundo*, *BBC Tech* y *BBC Business*
son el mismo diario. Contarlos como tres respaldos infla exactamente la señal que este
colector dice medir.

> Este cuarto punto no estaba en el diseño: **apareció al correrlo contra fuentes
> reales.** La historia mejor rankeada decía *"2 medios: BBC Business, BBC Tech"* — o
> sea, un solo diario en dos secciones. Se corrigió agrupando por medio y se fijó con
> dos pruebas para que no vuelva.

## Pruebas

**18, ninguna toca la red** — el lector de feeds se inyecta, así que la suite corre
offline y es determinista.

```bash
python -m pytest test_radar_mundo.py -q
```

Varias existen para fijar lo que *no* debe pasar: que una fuente caída no tumbe la
corrida, que XML basura no reviente el parser, que dos secciones del mismo diario no
cuenten como dos respaldos, y que una categoría inexistente se reporte en vez de
tragarse en silencio.

## Códigos de salida

| Código | Significa |
|---|---|
| `0` | Barrido completo, con resultados |
| `2` | **Parcial**: respondieron algunas fuentes |
| `1` | Sin historias |

Un código de salida que distingue "salió bien" de "salió a medias" es la diferencia
entre una tarea programada que uno puede vigilar y una que sólo parece funcionar.
