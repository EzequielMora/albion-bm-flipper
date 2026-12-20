"""Configuración y datos base: qué pide el Mercado Negro y qué se ve en la ciudad."""
import time
from dataclasses import dataclass, field


@dataclass
class Config:
    impuesto_venta: float = 0.08      # sin premium; vender a una orden del MN paga solo este impuesto
    tarifa_orden: float = 0.025       # tarifa de publicar una orden de compra
    ganancia_min: int = 50_000        # silver netos mínimos por unidad
    margen_min: float = 40.0          # % mínimo de ganancia de la orden
    precio_mn_min: int = 200_000      # ignorar órdenes del MN que pagan menos que esto
    ventas_min_dia: float = 1.0       # ventas por día (promedio de 7 días) para que la orden se llene en un día
    ventas_min_promedio_24h: int = 3  # con menos ventas en 24 h se usa el promedio de 7 días
    sobrepuja: float = 0.10           # cuánto por encima de la orden de compra más alta
    descuento_sin_competencia: float = 0.15  # sin otras órdenes: tanto % por debajo del promedio de venta
    ahorro_min_oferta: float = 0.03   # la orden tiene que salir al menos tanto % más barata que la oferta
    unidades_orden_max: int = 20      # órdenes chicas: reponer cada día en vez de poner 500 de golpe
    tecla_saltar_bloque: str = "F8"   # tecla global (desde el juego) para saltar el bloque actual

    @classmethod
    def desde_dict(cls, d):
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Objetivo:
    """Una orden de compra del Mercado Negro."""
    id: int
    item_id: str
    calidad: int
    precio: int
    cantidad: int

    def neto(self, cfg):
        return int(self.precio * (1 - cfg.impuesto_venta))


@dataclass
class Grupo:
    """Objetivos que se cubren con una búsqueda: nombre + filtros de tier y encantamiento."""
    nombre: str
    tier: int
    encantamiento: int
    item_ids: set = field(default_factory=set)
    objetivos: list = field(default_factory=list)

    @property
    def bloque(self):
        """'7.3': lo que hay que poner en los filtros de tier y encantamiento."""
        return f"{self.tier}.{self.encantamiento}"

    @property
    def mejor_precio(self):
        return max(o.precio for o in self.objetivos)


class Motor:
    def __init__(self, catalogo, cfg):
        self.cat = catalogo
        self.cfg = cfg
        self.objetivos = {}     # id -> Objetivo
        self.ofertas = {}       # item_id -> {id_oferta: (calidad, precio, cantidad, visto)}
        self.silver = None

    def cargar_objetivos(self, ordenes):
        for o in ordenes:
            if o.precio >= self.cfg.precio_mn_min:
                self.objetivos[o.id] = Objetivo(o.id, o.item_id, o.calidad, o.precio, o.cantidad)

    def cargar_ofertas(self, ordenes, reemplazar=()):
        """Guarda una página de ofertas de venta.

        `reemplazar`: ítems cuya lista de ofertas llegó COMPLETA en esta página; lo que se había
        visto antes de ellos se borra (si una oferta ya no aparece, alguien la compró).
        """
        ahora = time.time()
        for item_id in reemplazar:
            self.ofertas.pop(item_id, None)
        for o in ordenes:
            self.ofertas.setdefault(o.item_id, {})[o.id] = (o.calidad, o.precio, o.cantidad, ahora)

    def grupos(self):
        """Objetivos agrupados por (nombre, tier, encantamiento).

        Sin filtro de encantamiento la primera página se llena de versiones .0 baratas,
        así que se ordena en bloques tier.encantamiento (8.4, 8.3, …, 7.4, …): el usuario
        cambia los filtros una vez por bloque y dentro del bloque va del objetivo más caro
        al más barato.
        """
        por_clave = {}
        for obj in self.objetivos.values():
            it = self.cat.get(obj.item_id) or {}
            clave = (self.cat.nombre(obj.item_id), it.get("tier") or 0, it.get("encantamiento", 0))
            g = por_clave.setdefault(clave, Grupo(*clave))
            g.item_ids.add(obj.item_id)
            g.objetivos.append(obj)
        return sorted(por_clave.values(), key=lambda g: (-g.tier, -g.encantamiento, -g.mejor_precio))

    def indices(self, grupo):
        return {self.cat.get(i)["indice"] for i in grupo.item_ids if self.cat.get(i)}
