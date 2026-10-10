# Albion Market

Asistente de **flipping Ciudad → Mercado Negro** para Albion Online.

Lee las órdenes de compra del **Mercado Negro** de Caerleon y las cruza con las ofertas de venta de una **ciudad real**. Después te muestra, ordenadas por porcentaje, las compras que dejan ganancia **después del 8% de impuesto**.

![icono](assets/icono.png)

## Qué hace (y qué no)

| ✅ Hace | ❌ No hace |
|---|---|
| Lee **de forma pasiva** el tráfico de red del juego (solo datos del mercado) | Hacer clics, escribir o presionar teclas dentro del juego |
| Copia nombres al **portapapeles** para que los pegues vos | Comprar o vender por vos |
| Calcula, ordena y avisa con un sonido | Modificar o enviar paquetes |
| Guarda escaneos, compras e historial **en tu PC** | Subir datos a internet |

Sandbox Interactive ha dicho que **mirar y analizar** el tráfico está permitido, y que **modificar o interferir** no lo está. Esta app se queda del lado de mirar. Igual, usala bajo tu propia responsabilidad: no está afiliada a Sandbox Interactive.

## Cómo se usa

1. **Mercado Negro (en Caerleon).** Abrí el Mercado Negro en la pestaña *Vender* y pasá páginas. La app guarda cada orden: ítem, tier, encantamiento, calidad mínima, precio y cantidad.
2. **Elegí los bloques.** La app agrupa los objetivos por `tier.encantamiento` (8.4, 7.3, 6.2…). Marcá los que quieras barrer.
3. **Barrido en la ciudad.** Poné los filtros de **tier** y **encantamiento** que indica la app. Después, en el buscador del mercado: **Ctrl+V · Enter**, una y otra vez. Cuando llega el resultado, la app copia sola el siguiente nombre. Si aparece una ganga, suena un *pip* y queda en la tabla.

Teclas y atajos:

- **F8** (desde el juego): saltar al siguiente bloque. La app solo *escucha* la tecla.
- **Clic derecho en una oportunidad:** *Comprado* (pasa a "Para vender"), *Copiar nombre* o *Descartar*.
- **Para vender:** marcás *Vendido* y queda en el **Historial** con la ganancia real.

### Reglas del cálculo

- La oferta de la ciudad sirve si es **el mismo ítem** (tier y encantamiento) y tiene **calidad igual o superior** a la que pide el Mercado Negro.
- Ganancia = `precio MN × (1 − impuesto) − precio en la ciudad`.
- Tiene que cumplir **las dos condiciones**: ganancia mínima en silver **y** porcentaje mínimo.
- Respeta cuántas unidades pide cada orden, no usa dos veces la misma oferta y no sugiere más unidades de las que te alcanzan con tu silver.

## Ajustes (⚙)

| Ajuste | Por defecto | Qué hace |
|---|---|---|
| Impuesto de venta | `0.08` | 8% sin premium |
| Ganancia mínima por ítem | `50000` | Silver neto mínimo por unidad |
| Porcentaje mínimo | `10` | Ganancia ÷ precio de compra |
| Ignorar órdenes del MN que pagan menos de | `200000` | Si lo subís, el barrido es más corto |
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
| `compras.json` | Lo que marcaste como comprado y vendido |
| `estado.json` | Último silver conocido |
| `data/mercado.db` | Todo lo capturado (SQLite) |
| `logs/errores.log` | Errores internos, si los hay |

Ninguno de estos archivos se sube al repositorio (ver `.gitignore`).

## Estructura

```
albion_market/
  capture.py    captura UDP pasiva (socket raw de Windows / Npcap opcional)
  photon.py     decodificador Photon Protocol18
  market.py     interpreta órdenes del mercado (op 81 ciudad, op 82 MN) y el silver (evento 81)
  catalog.py    ID interno → nombre en español, tier, encantamiento, categoría
  engine.py     cálculo de oportunidades
  sesion.py     flujo de una sesión (escaneo MN → bloques → barrido)
  compras.py    compras e historial de ventas
  sniffer.py    une captura + decodificador por cliente
  clipboard.py, hotkey.py, sonido.py, store.py, procmap.py, rutas.py
gui.py          app gráfica (customtkinter)
app.py          app de consola
fase0_prueba.py, fase1_consola.py   diagnóstico de captura
PLAN.md         plan y hallazgos técnicos del protocolo
```

## Si algo no funciona

- **"Error de captura [WinError 10013]":** no se abrió como administrador.
- **No llegan datos:** si usás VPN o ExitLag, puede que la interfaz de red sea otra. Corré `py fase0_prueba.py --ip <tu IP>`.
- **Después de un parche de Albion deja de leer:** pueden haber cambiado los códigos de operación o el catálogo. Borrá `data/items.json` y `data/items.xml`, volvé a correr `build.bat` y revisá con `fase0_prueba.py`.
