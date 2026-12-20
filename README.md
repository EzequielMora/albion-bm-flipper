# Albion Market

Asistente de **órdenes de compra para el Mercado Negro** en Albion Online, al estilo PotatoSky.

Lee qué compra el **Mercado Negro** de Caerleon y, ítem por ítem, mira el mercado de una **ciudad real**: historial de ventas, órdenes de compra, ofertas y valor estimado. Te dice a qué precio y cuántas unidades poner una **orden de compra** para que se llene en un día y después venderle al MN, o que **saltes** el ítem.

![icono](assets/icono.png)

## Qué hace (y qué no)

| ✅ Hace | ❌ No hace |
|---|---|
| Lee **de forma pasiva** el tráfico de red del juego (solo datos del mercado) | Hacer clics, escribir o presionar teclas dentro del juego |
| Copia nombres y precios al **portapapeles** para que los pegues vos | Poner órdenes, comprar o vender por vos |
| Calcula, ordena y avisa con un sonido | Modificar o enviar paquetes |
| Guarda los escaneos **en tu PC** | Subir datos a internet |

Sandbox Interactive ha dicho que **mirar y analizar** el tráfico está permitido, y que **modificar o interferir** no lo está. Esta app se queda del lado de mirar. Igual, usala bajo tu propia responsabilidad: no está afiliada a Sandbox Interactive.

## Cómo se usa

1. **Mercado Negro (en Caerleon).** Abrí el Mercado Negro en la pestaña *Vender* y pasá páginas. La app guarda cada orden: ítem, tier, encantamiento, calidad mínima, precio y cantidad.
2. **Elegí los bloques.** La app agrupa los ítems por `tier.encantamiento` (8.4, 7.3, 6.2…). Marcá los que quieras revisar.
3. **Ítem por ítem en la ciudad.** Poné los filtros de **tier** y **encantamiento** que indica la app. Por cada ítem: **Ctrl+V · Enter** en el buscador y **clic en la imagen del ítem**. Con el historial la app decide y copia sola el siguiente nombre. Si conviene poner una orden, suena un *pip*.
4. **Órdenes para poner.** La tabla de la derecha junta todas las órdenes recomendadas, de mayor a menor %. Doble clic copia el nombre; clic derecho copia el precio o la quita cuando ya la pusiste.

**F8** (desde el juego) salta al siguiente bloque. La app solo *escucha* la tecla.

## Cómo decide

- **Que se llene en un día.** Al hacer clic en la imagen, el juego manda un solo historial: 4 semanas en tramos de 6 horas. De ahí salen las ventas de las últimas 24 h y de los últimos 7 días. Si el ítem se vende menos de 1 por día (promedio de 7 días), **se salta**.
- **Calidad.** Una orden de compra de la ciudad recibe solo la **calidad exacta**, así que se pone en la calidad que pide el MN.
- **Precio.** Un 10% por encima de la orden de compra más alta (para que no te pasen por 1 silver), pero nunca más que el **promedio real de venta** (24 h si hubo al menos 3 ventas; si no, 7 días; si no, el valor estimado) y nunca tan caro que no deje el margen mínimo. Sin otras órdenes, un 15% por debajo del promedio.
- **Ganancia** = `precio MN × (1 − impuesto) − precio de la orden × (1 + tarifa)`.
- **Unidades.** Las que pide el MN a ese margen, sin pasar lo que se vende en un día, ni 20 por orden, ni tu silver. Mejor órdenes chicas y reponer cada día.

## Ajustes (⚙)

Todos los números del cálculo se cambian desde Ajustes (se guardan en `config.json`).

| Ajuste | Por defecto | Qué hace |
|---|---|---|
| Impuesto de venta al MN | `0.08` | 8% sin premium, 4% con premium |
| Tarifa de la orden de compra | `0.025` | 2,5% al publicar la orden |
| Ganancia mínima de la orden | `40` | % mínimo para recomendarla |
| Ganancia mínima por unidad | `50000` | Silver neto mínimo por unidad |
| Ignorar órdenes del MN que pagan menos de | `200000` | Si lo subís, hay menos ítems para revisar |
| Ventas mínimas por día | `1` | Promedio de 7 días; con menos, el ítem se salta |
| Ventas en 24 h para usar ese promedio | `3` | Con menos, se usa el promedio de 7 días |
| Superar la orden más alta en | `0.10` | 10% por encima de la mejor orden de compra |
| Sin otras órdenes: por debajo del promedio | `0.15` | 15% por debajo del promedio de venta |
| Ahorro mínimo frente a la oferta | `0.03` | Si la orden sale casi igual que comprar la oferta, se salta |
| Unidades máximas por orden | `20` | Tope de unidades por orden |
| Tecla para saltar bloque | `F8` | F1–F24; se aplica al reiniciar |

## Instalación

Requisitos: Windows y Python 3.12 o superior. La captura usa un socket *raw* de Windows, así que hay que **ejecutar como administrador**.

```bash
py -m pip install -r requirements.txt pyinstaller
```

**Generar el ejecutable.** Si falta el catálogo de ítems, `build.bat` lo descarga solo desde [ao-data/ao-bin-dumps](https://github.com/ao-data/ao-bin-dumps):

```bash
build.bat
```

El resultado queda en `dist\AlbionMarket.exe`. **Copialo a una carpeta propia** (por ejemplo `Escritorio\Albion Market\`): la app guarda sus datos **al lado del .exe**.

**Correr sin compilar** (en una terminal como administrador):

```bash
py gui.py
```

```bash
py app.py
```

`gui.py` es la versión gráfica y `app.py` la de consola.

## Archivos que crea la app (junto al .exe)

| Archivo | Contenido |
|---|---|
| `config.json` | Tus ajustes |
| `escaneos/mn_*.json` | Un archivo por cada escaneo del Mercado Negro |
| `estado.json` | Último silver conocido |
| `data/mercado.db` | Todo lo capturado (SQLite) |
| `logs/errores.log` | Errores internos, si los hay |

Ninguno de estos archivos se sube al repositorio (ver `.gitignore`).

## Estructura

```
albion_market/
  capture.py    captura UDP pasiva (socket raw de Windows / Npcap opcional)
  photon.py     decodificador Photon Protocol18
  market.py     interpreta el mercado: ofertas (op 81), órdenes de compra (op 82), historial (op 95),
                valor estimado (op 417 → evento 466) y el silver (evento 81)
  catalog.py    ID interno → nombre en español, tier, encantamiento, categoría
  engine.py     configuración, órdenes del MN y ofertas vistas
  ordenes.py    decisión por ítem: poner orden de compra o saltar
  sesion.py     flujo de una sesión (escaneo MN → bloques → ítem por ítem)
  sniffer.py    une captura + decodificador por cliente
  clipboard.py, hotkey.py, sonido.py, store.py, procmap.py, rutas.py
gui.py          app gráfica (customtkinter)
app.py          app de consola
fase0_prueba.py diagnóstico de captura (para revisar después de un parche)
```

## Si algo no funciona

- **"Error de captura [WinError 10013]":** no se abrió como administrador.
- **No llegan datos:** si usás VPN o ExitLag, puede que la interfaz de red sea otra. Corré `py fase0_prueba.py --ip <tu IP>`.
- **Después de un parche de Albion deja de leer:** pueden haber cambiado los códigos de operación o el catálogo. Borrá `data/items.json` y `data/items.xml`, volvé a correr `build.bat` y revisá con `fase0_prueba.py`.
