"""Convierte mensajes Photon de Albion en datos de mercado.

Códigos confirmados en la fase 0 (2026-10-09):
- Operación 81: órdenes de venta del mercado normal (pestaña Comprar)
- Operación 82: órdenes de compra del Mercado Negro (pestaña Vender)
- Evento 81:   silver del jugador (parámetro 1, ×10000)

Confirmados el 2026-10-10 (clic en la imagen de un ítem, en un mercado normal):
- Operación 82 también trae las órdenes de compra de la ciudad (comprador = un jugador).
- Operación 95: historial de ventas. Solicitud: 1 = índice del ítem, 2 = calidad, 3 = escala.
                Respuesta: 0 = cantidades vendidas, 1 = silver total (×10000), 2 = fecha
                (ticks de .NET) de cada tramo de 6 horas.
- Operación 417: pide el valor estimado (0 = índice, 1 = calidad). No tiene respuesta: llega
                el evento 466 (0 = índices, 1 = valores ×10000).
"""
import json
from dataclasses import dataclass

from .photon import MSG_EVENT, MSG_REQUEST, MSG_RESPONSE, albion_code

OP_OFERTAS = 81
OP_PEDIDOS_MN = 82
OP_HISTORIAL = 95
OP_VALOR_ESTIMADO = 417
EV_SILVER = 81
EV_VALOR_ESTIMADO = 466
ESCALA = 10000
TICKS_UNIX = 621_355_968_000_000_000  # ticks de .NET del 1/1/1970


@dataclass
class Orden:
    id: int
    item_id: str
    tier: int
    encantamiento: int
    calidad: int
    precio: int          # silver por unidad
    cantidad: int
    tipo: str            # "offer" (venta en ciudad) / "request" (compra, ej. Mercado Negro)
    comprador: str | None

    @property
    def es_mercado_negro(self):
        return self.comprador == "@BLACK_MARKET"


@dataclass
class Pagina:
    """Una respuesta de mercado (50 órdenes como máximo) con los filtros que la pidieron."""
    operacion: int
    ordenes: list
    filtros: dict
    offset: int | None   # None si la respuesta llegó sin solicitud (el juego a veces repite páginas)


@dataclass
class Silver:
    cantidad: int


@dataclass
class Historial:
    """Ventas de un ítem y calidad en este mercado: [(fecha unix, cantidad, silver total)]."""
    indice: int
    calidad: int
    tramos: list


@dataclass
class ValorEstimado:
    indice: int
    calidad: int | None
    valor: int


def _orden(texto):
    o = json.loads(texto)
    return Orden(
        id=o["Id"], item_id=o["ItemTypeId"], tier=o.get("Tier"),
        encantamiento=o.get("EnchantmentLevel", 0), calidad=o.get("QualityLevel", 1),
        precio=o["UnitPriceSilver"] // ESCALA, cantidad=o.get("Amount", 1),
        tipo=o.get("AuctionType"), comprador=o.get("BuyerName"),
    )


def _filtros(params):
    """Filtros de la solicitud 81/82: categoría, subcategoría, tier, encantamiento, índices de ítems."""
    return {
        "categoria": params.get(1) or None,
        "subcategoria": params.get(2) or None,
        "tier": params.get(7) or None,
        "encantamiento": params.get(10) if params.get(10) not in ("", None) else None,
        "indices": params.get(8),
        "calidad": params.get(11),
    }


def _historial(solicitud, p):
    if not isinstance(solicitud.get(1), int):
        return None
    cantidades, silver, fechas = list(p.get(0) or []), p.get(1) or [], p.get(2) or []
    tramos = [((f - TICKS_UNIX) / 10_000_000, c, s // ESCALA)
              for c, s, f in zip(cantidades, silver, fechas) if c > 0]
    return Historial(solicitud[1], solicitud.get(2) or 1, sorted(tramos))


class Interprete:
    """Uno por cuenta. Relaciona cada respuesta con su solicitud (parámetro 255)."""

    def __init__(self):
        self._solicitudes = {}
        self._calidad_estimado = {}   # índice -> calidad del último pedido de valor estimado

    def procesar(self, msg):
        tipo = msg.get("type")
        if tipo not in (MSG_REQUEST, MSG_RESPONSE, MSG_EVENT):
            return None
        codigo = albion_code(msg)
        p = msg["params"]

        if tipo == MSG_EVENT:
            if codigo == EV_SILVER and isinstance(p.get(1), int):
                return Silver(p[1] // ESCALA)
            if codigo == EV_VALOR_ESTIMADO:
                return self._valores_estimados(p)
            return None

        if codigo == OP_VALOR_ESTIMADO:
            if tipo == MSG_REQUEST and isinstance(p.get(0), int):
                self._calidad_estimado[p[0]] = p.get(1)
            return None
        if codigo == OP_HISTORIAL:
            clave = (codigo, p.get(255))
            if tipo == MSG_REQUEST:
                self._solicitudes[clave] = p
                return None
            solicitud = self._solicitudes.pop(clave, None)
            return _historial(solicitud, p) if solicitud else None

        if codigo not in (OP_OFERTAS, OP_PEDIDOS_MN):
            return None
        if tipo == MSG_REQUEST:
            self._solicitudes[(codigo, p.get(255))] = p
            if len(self._solicitudes) > 100:
                self._solicitudes.pop(next(iter(self._solicitudes)))
            return None

        solicitud = self._solicitudes.pop((codigo, p.get(255)), {})
        ordenes = []
        for texto in p.get(0) or []:
            try:
                ordenes.append(_orden(texto))
            except (ValueError, KeyError, TypeError):
                continue
        offset = (solicitud.get(13) or 0) if solicitud else None
        return Pagina(codigo, ordenes, _filtros(solicitud), offset)

    def _valores_estimados(self, p):
        """Evento 466. Casi siempre trae un solo ítem (el que pediste); si trae varios, el primero."""
        indices, valores = p.get(0) or [], p.get(1) or []
        for indice, valor in zip(indices, valores):
            if isinstance(indice, int) and isinstance(valor, int) and valor > 0:
                return ValorEstimado(indice, self._calidad_estimado.get(indice), valor // ESCALA)
        return None
