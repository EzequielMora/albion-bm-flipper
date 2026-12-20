"""Recomendación por ítem al estilo PotatoSky: poner una orden de compra o saltarlo.

Para cada ítem que pide el Mercado Negro se mira, en la ciudad:
  - la oferta de venta más barata             (op 81)
  - la orden de compra más alta               (op 82, comprador = jugador)
  - el historial: promedio y unidades vendidas (op 95)
  - el valor estimado del juego               (op 417 → evento 466)

Historial: el juego manda uno solo, el de 4 semanas en tramos de 6 horas. De ahí salen las
ventas de las últimas 24 h y de los últimos 7 días. La idea es poner órdenes que se llenen en
un día: si el ítem se vende menos que `ventas_min_dia` por día (promedio de 7 días), se salta.

Regla de calidad: el MN acepta calidad IGUAL O MAYOR a la que pide, pero una orden de compra
de la ciudad solo recibe la calidad EXACTA. Por eso la orden se pone en la calidad que pide el MN.
"""
import time
from dataclasses import dataclass

DIA = 24 * 3600


@dataclass
class Recomendacion:
    accion: str                 # "orden" | "saltar"
    item_id: str
    calidad: int
    precio: int                 # precio de la orden (0 si se salta)
    unidades: int
    mn_precio: int              # la orden del MN que más paga para esta calidad
    ganancia: int               # por unidad, ya con impuesto y tarifa
    porcentaje: float
    motivo: str
    oferta_min: int | None = None
    orden_max: int | None = None
    estimado: int | None = None
    prom_24h: int | None = None
    vendidas_24h: int = 0
    prom_7d: int | None = None
    vendidas_7d: int = 0
    historial_de: int | None = None   # calidad del historial usado (puede ser otra si no se abrió esa)
    visto: float = 0.0


def _promedio(tramos, desde):
    cant = sum(c for t, c, _s in tramos if t >= desde)
    silver = sum(s for t, _c, s in tramos if t >= desde)
    return (silver // cant if cant else None), cant


class Analista:
    def __init__(self, catalogo, cfg):
        self.cat = catalogo
        self.cfg = cfg
        self.ordenes_ciudad = {}   # (item_id, calidad) -> {id: (precio, cantidad)}
        self.historial = {}        # (índice, calidad) -> tramos [(fecha, cantidad, silver)]
        self.estimado = {}         # (índice, calidad) -> valor

    # --- carga de datos -------------------------------------------------
    def cargar_ordenes(self, pagina):
        """Órdenes de compra de jugadores. Cada página trae la lista completa de lo que muestra:
        se reemplaza lo anterior de esos ítems y calidades."""
        nuevas = {}
        for o in pagina.ordenes:
            if not o.es_mercado_negro:
                nuevas.setdefault((o.item_id, o.calidad), {})[o.id] = (o.precio, o.cantidad)
        if pagina.offset == 0:
            calidad = pagina.filtros.get("calidad")
            for indice in pagina.filtros.get("indices") or []:
                item_id = self.cat.por_indice.get(indice)
                for clave in [k for k in self.ordenes_ciudad if k[0] == item_id]:
                    if calidad in (None, -1, -2) or clave[1] == calidad:
                        del self.ordenes_ciudad[clave]
        for clave, ordenes in nuevas.items():
            self.ordenes_ciudad.setdefault(clave, {}).update(ordenes)

    def cargar_historial(self, h):
        self.historial[(h.indice, h.calidad)] = h.tramos

    def cargar_estimado(self, v):
        self.estimado[(v.indice, v.calidad or 1)] = v.valor

    def _dato(self, tabla, indice, calidad):
        """El dato de esa calidad; si no está, el de la calidad más cercana por debajo."""
        for q in range(calidad, 0, -1):
            if (indice, q) in tabla:
                return tabla[(indice, q)], q
        return None, None

    # --- análisis -------------------------------------------------------
    def analizar(self, item_id, motor):
        """Una recomendación por cada calidad que pide el MN para este ítem."""
        objetivos = [o for o in motor.objetivos.values() if o.item_id == item_id and o.cantidad > 0]
        indice = (self.cat.get(item_id) or {}).get("indice")
        ahora = time.time()
        recs = []
        for q in sorted({o.calidad for o in objetivos}):
            destinos = sorted((o for o in objetivos if o.calidad <= q), key=lambda o: -o.precio)
            ofertas = [precio for _id, (cal, precio, _cant, _v) in motor.ofertas.get(item_id, {}).items()
                       if cal >= q and precio]
            ordenes = self.ordenes_ciudad.get((item_id, q), {})
            tramos, q_hist = self._dato(self.historial, indice, q)
            estimado, _ = self._dato(self.estimado, indice, q)
            r = Recomendacion("saltar", item_id, q, 0, 0, destinos[0].precio, 0, 0.0, "",
                              oferta_min=min(ofertas) if ofertas else None,
                              orden_max=max(p for p, _c in ordenes.values()) if ordenes else None,
                              estimado=estimado, historial_de=q_hist, visto=ahora)
            if tramos:
                r.prom_24h, r.vendidas_24h = _promedio(tramos, ahora - DIA)
                r.prom_7d, r.vendidas_7d = _promedio(tramos, ahora - 7 * DIA)
            self._decidir(r, destinos, motor.silver)
            recs.append(r)
        return recs

    def _decidir(self, r, destinos, silver):
        cfg = self.cfg
        neto = destinos[0].neto(cfg)

        # Que se llene en un día: tiene que venderse lo suficiente.
        ventas_dia = r.vendidas_7d / 7
        if r.historial_de is None:
            r.motivo = "sin historial: abrí la imagen del ítem"
            return
        if ventas_dia < cfg.ventas_min_dia:
            r.motivo = f"se vende poco: {r.vendidas_7d} en 7 días, {r.vendidas_24h} en 24 h"
            return

        # Precio: un poco arriba de la orden más alta, nunca más de lo que se vende de verdad
        # ni tan caro que no deje el margen mínimo.
        ref = (r.prom_24h if r.vendidas_24h >= cfg.ventas_min_promedio_24h else r.prom_7d) or r.estimado
        tope = int(neto / (1 + cfg.margen_min / 100) / (1 + cfg.tarifa_orden))
        techo = min(tope, ref) if ref else tope
        if r.orden_max:
            precio = min(techo, max(r.orden_max + 1, int(r.orden_max * (1 + cfg.sobrepuja))))
        else:
            precio = min(techo, int(ref * (1 - cfg.descuento_sin_competencia))) if ref else techo
        if r.orden_max and precio <= r.orden_max:
            r.motivo = (f"la orden más alta ({r.orden_max:,}) ya paga más de lo que te deja "
                        f"{cfg.margen_min:.0f}%").replace(",", ".")
            return
        if r.oferta_min and precio >= r.oferta_min * (1 - cfg.ahorro_min_oferta):
            r.motivo = "la orden casi no ahorra frente a la oferta más barata"
            return
        costo = int(precio * (1 + cfg.tarifa_orden))
        ganancia = neto - costo
        if precio <= 0 or ganancia < cfg.ganancia_min:
            r.motivo = "la ganancia por unidad no llega a tu mínimo"
            return

        # Unidades: las que pide el MN a ese margen, sin pasar lo que se vende en un día.
        pedidas = sum(o.cantidad for o in destinos
                      if o.neto(cfg) - costo >= cfg.ganancia_min
                      and 100 * (o.neto(cfg) - costo) / costo >= cfg.margen_min)
        unidades = min(cfg.unidades_orden_max, pedidas, max(1, round(ventas_dia)))
        if silver is not None:
            unidades = min(unidades, silver // costo)
        if unidades <= 0:
            r.motivo = "no te alcanza el silver"
            return

        r.accion, r.precio, r.unidades = "orden", precio, unidades
        r.ganancia, r.porcentaje = ganancia, 100 * ganancia / costo
        avisos = [f"se venden ~{ventas_dia:.0f} por día"]
        if r.vendidas_24h == 0:
            avisos.append("ninguna en las últimas 24 h")
        if r.historial_de != r.calidad:
            avisos.append("historial de otra calidad")
        r.motivo = " · ".join(avisos)
