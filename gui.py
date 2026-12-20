"""Albion Market — app gráfica: órdenes de compra en la ciudad para venderle al Mercado Negro.

Solo escucha el tráfico del juego y escribe en el portapapeles. Nunca toca el juego.
Requiere ejecutarse como administrador (el .exe lo pide solo).
"""
import ctypes
import json
import os
import queue
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

import customtkinter as ctk

from albion_market import clipboard, hotkey, procmap, rutas, sonido
from albion_market.catalog import CALIDADES, Catalogo
from albion_market.sesion import Sesion, cargar_config, guardar_config
from albion_market.sniffer import Sniffer
from albion_market.store import Store

# --- paleta -------------------------------------------------------------
BG = "#121418"
CARD = "#1b1e24"
CARD2 = "#22262e"
BORDE = "#2c313a"
TEXTO = "#e9e7e2"
TENUE = "#8a909b"
ORO = "#e2b553"
ORO_OSC = "#b98d32"
VERDE = "#4fbf85"
ROJO = "#e26464"
NARANJA = "#e99a4a"
FUENTE = "Segoe UI"

# Ajustes: (campo de Config, texto, tipo)
AJUSTES = (
    ("impuesto_venta", "Impuesto de venta al MN (0.08 = 8% sin premium, 0.04 con premium)", float),
    ("tarifa_orden", "Tarifa de publicar la orden de compra (0.025 = 2,5%)", float),
    ("margen_min", "Ganancia mínima de la orden (%)", float),
    ("ganancia_min", "Ganancia mínima por unidad (silver)", int),
    ("precio_mn_min", "Ignorar órdenes del MN que pagan menos de", int),
    ("ventas_min_dia", "Ventas mínimas por día (promedio de 7 días) para que se llene en un día", float),
    ("ventas_min_promedio_24h", "Ventas en 24 h para usar el promedio de 24 h (si no, el de 7 días)", int),
    ("sobrepuja", "Superar la orden de compra más alta en (0.10 = 10%)", float),
    ("descuento_sin_competencia", "Sin otras órdenes: por debajo del promedio de venta (0.15 = 15%)", float),
    ("ahorro_min_oferta", "La orden tiene que salir más barata que la oferta en (0.03 = 3%)", float),
    ("unidades_orden_max", "Unidades máximas por orden", int),
    ("tecla_saltar_bloque", "Tecla para saltar bloque desde el juego (F1–F24, al reiniciar)", str),
)


def m(n):
    return f"{n:,}".replace(",", ".")


def hace(segundos):
    if segundos < 60:
        return "ahora"
    minutos = int(segundos // 60)
    if minutos < 60:
        return f"hace {minutos} min"
    if minutos < 60 * 24:
        return f"hace {minutos // 60} h {minutos % 60} min"
    return f"hace {minutos // (60 * 24)} días"


ESTADO = os.path.join(rutas.BASE, "estado.json")  # último silver conocido


def leer_estado():
    try:
        with open(ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def guardar_estado(**datos):
    estado = leer_estado()
    estado.update(datos)
    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f)


def es_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def F(size, bold=False):
    return ctk.CTkFont(family=FUENTE, size=size, weight="bold" if bold else "normal")


class Tarjeta(ctk.CTkFrame):
    def __init__(self, master, **kw):
        kw.setdefault("fg_color", CARD)
        kw.setdefault("corner_radius", 14)
        kw.setdefault("border_width", 1)
        kw.setdefault("border_color", BORDE)
        super().__init__(master, **kw)


def boton(master, texto, comando, primario=False, **kw):
    if primario:
        kw.setdefault("fg_color", ORO)
        kw.setdefault("hover_color", ORO_OSC)
        kw.setdefault("text_color", "#16130b")
    else:
        kw.setdefault("fg_color", CARD2)
        kw.setdefault("hover_color", BORDE)
        kw.setdefault("text_color", TEXTO)
    kw.setdefault("height", 38)
    kw.setdefault("corner_radius", 10)
    return ctk.CTkButton(master, text=texto, command=comando, font=F(13, primario), **kw)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.title("Albion Market · Órdenes de compra → Mercado Negro")
        self.geometry("1260x760")
        self.minsize(980, 600)
        self.after(0, lambda: self.state("zoomed"))  # maximizada: entra en cualquier pantalla
        self.configure(fg_color=BG)

        self.cola = queue.Queue()
        self.cat = Catalogo()
        self.cfg = cargar_config()
        self.store = Store()
        estado = leer_estado()
        self.silver_conocido = estado.get("silver")
        self.silver_fecha = estado.get("fecha")
        self.sesion = self._nueva_sesion()
        self.tabla_sucia = False
        self.vars_bloques = {}
        self.filas = {}

        self._estilo_tabla()
        self._construir()
        self._mostrar("mn")
        self._iniciar_sniffer()
        self._iniciar_tecla()
        self._mostrar_silver()
        self.bind("<Return>", lambda _e: self._enter())
        self.after(40, self._drenar)
        self.after(500, self._chequear_albion)
        self.after(300, self._poner_icono)  # customtkinter pone su ícono al arrancar; se reemplaza después

    def _poner_icono(self):
        icono = os.path.join(rutas.RECURSOS, "assets", "icono.ico")
        if os.path.exists(icono):
            self.iconbitmap(icono)

    def _nueva_sesion(self):
        sesion = Sesion(self.cat, self.cfg, self.store, self._evento)
        sesion.motor.silver = self.silver_conocido
        return sesion

    # =====================================================================
    # Construcción de la interfaz
    # =====================================================================
    def _estilo_tabla(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.layout("Op.Treeview", [("Op.Treeview.treearea", {"sticky": "nswe"})])  # sin borde blanco
        st.configure("Op.Treeview", background=CARD2, fieldbackground=CARD2, foreground=TEXTO,
                     rowheight=30, borderwidth=0, font=(FUENTE, 10))
        st.configure("Op.Treeview.Heading", background=CARD, foreground=TENUE, relief="flat",
                     font=(FUENTE, 10, "bold"), padding=(6, 6))
        st.map("Op.Treeview", background=[("selected", "#3a3220")], foreground=[("selected", ORO)])
        st.map("Op.Treeview.Heading", background=[("active", CARD2)])
        st.configure("Op.Vertical.TScrollbar", background=CARD2, troughcolor=CARD, borderwidth=0,
                     arrowcolor=TENUE)

    def _construir(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # --- cabecera ---
        cab = ctk.CTkFrame(self, fg_color="transparent")
        cab.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 8))
        cab.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(cab, text="Albion Market", font=F(24, True), text_color=TEXTO).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(cab, text="   Órdenes de compra → Mercado Negro", font=F(14), text_color=TENUE).grid(
            row=0, column=1, sticky="w")
        self.lbl_estado = ctk.CTkLabel(cab, text="● Buscando Albion…", font=F(12), text_color=NARANJA)
        self.lbl_estado.grid(row=0, column=2, padx=12)
        self.lbl_silver = ctk.CTkLabel(cab, text="💰  —", font=F(14, True), text_color=ORO,
                                       fg_color=CARD, corner_radius=10, padx=14, pady=6)
        self.lbl_silver.grid(row=0, column=3, padx=6)
        boton(cab, "⚙  Ajustes", self._ajustes, width=110).grid(row=0, column=4, padx=(6, 0))

        # --- panel izquierdo (pasos) ---
        self.panel = Tarjeta(self, width=410)
        self.panel.grid(row=1, column=0, sticky="nsew", padx=(20, 10), pady=(4, 20))
        self.panel.grid_propagate(False)
        self.panel.grid_columnconfigure(0, weight=1)
        self.panel.grid_rowconfigure(0, weight=1)
        self.etapas = {"mn": self._etapa_mn(), "bloques": self._etapa_bloques(), "ciudad": self._etapa_ciudad()}

        # --- panel derecho (órdenes + registro) ---
        der = ctk.CTkFrame(self, fg_color="transparent")
        der.grid(row=1, column=1, sticky="nsew", padx=(10, 20), pady=(4, 20))
        der.grid_columnconfigure(0, weight=1)
        der.grid_rowconfigure(0, weight=1)
        self._panel_ordenes(der)
        self.registro = self._panel_registro(der)

    def _titulo(self, master, numero, texto, sub):
        """Título del paso. Devuelve el primer widget, para empaquetar los botones de abajo
        antes que el resto (así nunca quedan tapados si falta altura)."""
        titulo = ctk.CTkLabel(master, text=f"{numero}  ·  {texto}", font=F(18, True), text_color=TEXTO,
                              anchor="w")
        titulo.pack(fill="x", padx=22, pady=(20, 2))
        ctk.CTkLabel(master, text=sub, font=F(12), text_color=TENUE, anchor="w", justify="left",
                     wraplength=360).pack(fill="x", padx=22, pady=(0, 14))
        return titulo

    # --- paso 1: Mercado Negro ---
    def _etapa_mn(self):
        f = ctk.CTkFrame(self.panel, fg_color="transparent")
        arriba = self._titulo(f, "1", "Mercado Negro",
                              "En Caerleon abrí el Mercado Negro (pestaña Vender) y pasá las páginas que quieras. "
                              "Cada orden queda guardada.")
        caja = ctk.CTkFrame(f, fg_color=CARD2, corner_radius=12)
        caja.pack(fill="x", padx=22)
        self.lbl_mn_total = ctk.CTkLabel(caja, text="0", font=F(46, True), text_color=ORO)
        self.lbl_mn_total.pack(pady=(16, 0))
        ctk.CTkLabel(caja, text="órdenes capturadas", font=F(12), text_color=TENUE).pack()
        self.lbl_mn_pagina = ctk.CTkLabel(caja, text="Esperando la primera página…", font=F(12), text_color=TENUE)
        self.lbl_mn_pagina.pack(pady=(8, 16))

        caja_ultimo = ctk.CTkFrame(f, fg_color=CARD2, corner_radius=12)
        caja_ultimo.pack(fill="x", padx=22, pady=14)
        self.lbl_ultimo = ctk.CTkLabel(caja_ultimo, text="", font=F(12), text_color=TEXTO,
                                       justify="left", anchor="w", wraplength=330)
        self.lbl_ultimo.pack(fill="x", padx=14, pady=(12, 6))
        self.btn_ultimo = boton(caja_ultimo, "↺  Usar último escaneo", self._usar_ultimo)
        self.btn_ultimo.pack(fill="x", padx=14, pady=(0, 12))

        boton(f, "Terminar escaneo  →", self._terminar_mn, primario=True, height=46).pack(
            fill="x", side="bottom", padx=22, pady=22, before=arriba)
        return f

    # --- paso 2: elegir bloques ---
    def _etapa_bloques(self):
        f = ctk.CTkFrame(self.panel, fg_color="transparent")
        arriba = self._titulo(f, "2", "Elegí los bloques",
                              "Tier.encantamiento a revisar. Cada bloque = poner los filtros una sola vez.")
        fila = ctk.CTkFrame(f, fg_color="transparent")
        fila.pack(fill="x", padx=22)
        boton(fila, "Todos", lambda: self._marcar_bloques(True), width=90, height=30).pack(side="left")
        boton(fila, "Ninguno", lambda: self._marcar_bloques(False), width=90, height=30).pack(side="left", padx=8)
        self.lista_bloques = ctk.CTkScrollableFrame(f, fg_color=CARD2, corner_radius=12)
        self.lista_bloques.pack(fill="both", expand=True, padx=22, pady=12)
        abajo = ctk.CTkFrame(f, fg_color="transparent")
        abajo.pack(fill="x", side="bottom", padx=22, pady=(0, 22), before=arriba)
        boton(abajo, "←", lambda: self._mostrar("mn"), width=50, height=46).pack(side="left")
        boton(abajo, "Empezar  →", self._empezar_barrido, primario=True,
              height=46).pack(side="left", fill="x", expand=True, padx=(10, 0))
        return f

    # --- paso 3: ítem por ítem en la ciudad ---
    def _etapa_ciudad(self):
        f = ctk.CTkFrame(self.panel, fg_color="transparent")
        arriba = self._titulo(f, "3", "Ítem por ítem",
                              f"Ctrl+V  ·  Enter  ·  clic en la imagen del ítem. Con el historial la app decide "
                              f"y copia el siguiente nombre. {self.cfg.tecla_saltar_bloque} salta el bloque.")

        self.banner = ctk.CTkFrame(f, fg_color="#2b2414", corner_radius=12, border_width=2, border_color=ORO)
        self.banner.pack(fill="x", padx=22)
        ctk.CTkLabel(self.banner, text="FILTROS DEL MERCADO", font=F(11, True), text_color=ORO_OSC).pack(pady=(10, 0))
        self.lbl_filtros = ctk.CTkLabel(self.banner, text="—", font=F(21, True), text_color=ORO)
        self.lbl_filtros.pack(pady=(0, 10))

        tarjeta = ctk.CTkFrame(f, fg_color=CARD2, corner_radius=12)
        tarjeta.pack(fill="x", padx=22, pady=14)
        ctk.CTkLabel(tarjeta, text="📋  EN EL PORTAPAPELES", font=F(11, True), text_color=TENUE,
                     anchor="w").pack(fill="x", padx=16, pady=(12, 0))
        self.lbl_nombre = ctk.CTkLabel(tarjeta, text="—", font=F(17, True), text_color=TEXTO, anchor="w",
                                       justify="left", wraplength=300)
        self.lbl_nombre.pack(fill="x", padx=16, pady=(2, 0))
        self.lbl_paso = ctk.CTkLabel(tarjeta, text="", font=F(12, True), text_color=TENUE, anchor="w")
        self.lbl_paso.pack(fill="x", padx=16, pady=(2, 12))

        self.caja_decision = ctk.CTkFrame(f, fg_color=CARD2, corner_radius=12, border_width=2, border_color=BORDE)
        self.caja_decision.pack(fill="x", padx=22)
        self.lbl_decision = ctk.CTkLabel(self.caja_decision, text="Todavía no analizaste ningún ítem.", font=F(13),
                                         text_color=TENUE, anchor="w", justify="left", wraplength=340)
        self.lbl_decision.pack(fill="x", padx=16, pady=12)

        self.lbl_progreso = ctk.CTkLabel(f, text="", font=F(12), text_color=TENUE, anchor="w")
        self.lbl_progreso.pack(fill="x", padx=22, pady=(14, 0))
        self.bar_total = ctk.CTkProgressBar(f, progress_color=ORO, fg_color=CARD2, height=10)
        self.bar_total.pack(fill="x", padx=22, pady=(2, 8))
        self.lbl_aviso = ctk.CTkLabel(f, text="", font=F(13, True), text_color=ROJO, wraplength=360)
        self.lbl_aviso.pack(fill="x", padx=22, pady=4)

        abajo = ctk.CTkFrame(f, fg_color="transparent")
        abajo.pack(fill="x", side="bottom", padx=22, pady=(0, 22), before=arriba)
        abajo.grid_columnconfigure((0, 1), weight=1)
        boton(abajo, "Saltar ítem", lambda: self.sesion.saltar_nombre()).grid(
            row=0, column=0, sticky="ew", padx=(0, 4))
        boton(abajo, f"Saltar bloque ({self.cfg.tecla_saltar_bloque})", lambda: self.sesion.saltar_bloque()).grid(
            row=0, column=1, sticky="ew", padx=(4, 0))
        boton(abajo, "⟳  Nuevo escaneo del Mercado Negro", self._reiniciar).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        return f

    def _panel_ordenes(self, master):
        t = Tarjeta(master)
        t.grid(row=0, column=0, sticky="nsew")
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)
        cab = ctk.CTkFrame(t, fg_color="transparent")
        cab.grid(row=0, column=0, sticky="ew", padx=20, pady=(14, 8))
        ctk.CTkLabel(cab, text="Órdenes para poner", font=F(16, True), text_color=TEXTO).pack(side="left")
        self.lbl_cant = ctk.CTkLabel(cab, text="0", font=F(12, True), text_color="#16130b",
                                     fg_color=ORO, corner_radius=8, width=34)
        self.lbl_cant.pack(side="left", padx=10)
        ctk.CTkLabel(cab, text="doble clic = copiar nombre  ·  clic derecho = más opciones", font=F(11),
                     text_color=TENUE).pack(side="right")

        marco = ctk.CTkFrame(t, fg_color=CARD2, corner_radius=10)
        marco.grid(row=1, column=0, sticky="nsew", padx=16)
        marco.grid_columnconfigure(0, weight=1)
        marco.grid_rowconfigure(0, weight=1)
        columnas = [("pct", "%", 60, "e"), ("item", "Ítem", 260, "w"), ("calidad", "Calidad", 90, "w"),
                    ("precio", "Poner orden a", 110, "e"), ("uds", "Uds.", 50, "center"),
                    ("gan", "Ganancia/u", 100, "e"), ("mn", "MN paga", 100, "e"),
                    ("ventas", "Vendidas 24h · 7d", 130, "center"), ("nota", "Nota", 240, "w")]
        self.tabla = ttk.Treeview(marco, columns=[c[0] for c in columnas], show="headings", style="Op.Treeview")
        for col, txt, ancho, ancla in columnas:
            self.tabla.heading(col, text=txt, anchor=ancla)
            self.tabla.column(col, width=ancho, anchor=ancla, stretch=(col in ("item", "nota")))
        self.tabla.tag_configure("alta", foreground=VERDE)
        self.tabla.tag_configure("media", foreground=ORO)
        self.tabla.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=6)
        sb = ttk.Scrollbar(marco, orient="vertical", command=self.tabla.yview, style="Op.Vertical.TScrollbar")
        sb.grid(row=0, column=1, sticky="ns", pady=6)
        self.tabla.configure(yscrollcommand=sb.set)
        self.tabla.bind("<Double-1>", lambda _e: self._copiar("nombre"))
        self.tabla.bind("<Button-3>", self._menu_orden)

        self.lbl_total = ctk.CTkLabel(t, text="", font=F(13, True), text_color=TENUE, anchor="w")
        self.lbl_total.grid(row=2, column=0, sticky="ew", padx=20, pady=(10, 14))

    def _panel_registro(self, master):
        t = Tarjeta(master, height=170)
        t.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        t.grid_propagate(False)
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(t, text="Registro", font=F(13, True), text_color=TEXTO, anchor="w").grid(
            row=0, column=0, sticky="w", padx=18, pady=(8, 0))
        caja = ctk.CTkTextbox(t, fg_color=CARD2, text_color=TEXTO, font=ctk.CTkFont(family="Consolas", size=11),
                              corner_radius=10, wrap="none")
        caja.grid(row=1, column=0, sticky="nsew", padx=14, pady=(4, 12))
        caja.configure(state="disabled")
        return caja

    # =====================================================================
    # Navegación
    # =====================================================================
    def _mostrar(self, etapa):
        for nombre, frame in self.etapas.items():
            if nombre == etapa:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_remove()
        self.etapa_visible = etapa
        if etapa == "mn":
            self._refrescar_ultimo()

    def _refrescar_ultimo(self):
        ruta, datos = self.sesion.ultimo_escaneo_previo()
        if ruta:
            self.lbl_ultimo.configure(text=f"Último escaneo guardado\n{len(datos['ordenes'])} órdenes · "
                                           f"{hace(time.time() - datos['fecha'])}")
            self.btn_ultimo.configure(state="normal")
        else:
            self.lbl_ultimo.configure(text="Todavía no hay escaneos guardados.")
            self.btn_ultimo.configure(state="disabled")

    def _usar_ultimo(self):
        usado = self.sesion.reutilizar_escaneo()
        if usado:
            ruta, datos = usado
            self.log(f"Usando el escaneo de {hace(time.time() - datos['fecha'])} ({len(datos['ordenes'])} órdenes)")
            self._terminar_mn()

    def _terminar_mn(self):
        bloques = self.sesion.bloques()
        if not bloques:
            messagebox.showinfo("Albion Market", "Todavía no hay órdenes del Mercado Negro.\n\n"
                                "Pasá algunas páginas en el Mercado Negro o usá el último escaneo.")
            return
        for w in self.lista_bloques.winfo_children():
            w.destroy()
        self.vars_bloques = {}
        for bloque, nombres, mejor in bloques:
            var = tk.BooleanVar(value=True)
            self.vars_bloques[bloque] = var
            fila = ctk.CTkFrame(self.lista_bloques, fg_color="transparent")
            fila.pack(fill="x", pady=3, padx=4)
            ctk.CTkCheckBox(fila, text=f"  {bloque}", variable=var, font=F(15, True), text_color=TEXTO,
                            fg_color=ORO, hover_color=ORO_OSC, checkmark_color="#16130b",
                            border_color=TENUE, width=90).pack(side="left")
            ctk.CTkLabel(fila, text=f"{nombres} ítems", font=F(12), text_color=TEXTO).pack(side="left", padx=6)
            ctk.CTkLabel(fila, text=f"MN paga hasta {m(mejor)}", font=F(12), text_color=TENUE).pack(
                side="right", padx=6)
        self._mostrar("bloques")

    def _marcar_bloques(self, valor):
        for var in self.vars_bloques.values():
            var.set(valor)

    def _empezar_barrido(self):
        elegidos = {b for b, v in self.vars_bloques.items() if v.get()}
        if not elegidos:
            messagebox.showinfo("Albion Market", "Elegí al menos un bloque.")
            return
        self._mostrar("ciudad")
        self.lbl_aviso.configure(text="")
        self.sesion.iniciar_barrido(elegidos)
        self.log(f"Empezado: {', '.join(sorted(elegidos, reverse=True))}")

    def _reiniciar(self):
        if not messagebox.askyesno("Albion Market", "¿Empezar un escaneo nuevo del Mercado Negro?\n\n"
                                   "La lista de órdenes se limpia."):
            return
        self.sesion = self._nueva_sesion()
        self.lbl_mn_total.configure(text="0")
        self.lbl_mn_pagina.configure(text="Esperando la primera página…")
        self.tabla_sucia = True
        self._mostrar("mn")
        self.log("Nueva sesión: escaneá el Mercado Negro.")

    def _enter(self):
        if self.etapa_visible == "ciudad":
            self.sesion.saltar_bloque()

    # =====================================================================
    # Eventos de la sesión (siempre en el hilo de la interfaz)
    # =====================================================================
    def _evento(self, tipo, **d):
        if tipo == "silver":
            self.silver_conocido, self.silver_fecha = d["cantidad"], time.time()
            guardar_estado(silver=self.silver_conocido, fecha=self.silver_fecha)
            self._mostrar_silver(en_vivo=True)
        elif tipo == "mn":
            self.lbl_mn_total.configure(text=m(d["total"]))
            self.lbl_mn_pagina.configure(text=f"Última página: +{d['nuevas']} órdenes  ·  "
                                              f"{m(d['minimo'])} – {m(d['maximo'])}")
        elif tipo == "nombre":
            g = d["grupo"]
            if d["cambio_bloque"]:
                sonido.cambio_bloque()
                self.lbl_filtros.configure(text=f"TIER {g.tier}   ·   ENCANTAMIENTO {g.encantamiento}")
                self._destello()
            self.lbl_aviso.configure(text="" if d.get("copiado", True)
                                     else "⚠  No se pudo copiar al portapapeles: tocá «Saltar ítem» y volvé")
            self.lbl_nombre.configure(text=f"{g.nombre}  {g.bloque}")
            self.lbl_paso.configure(text="👉  Ctrl+V · Enter en el buscador", text_color=TENUE)
            self.lbl_progreso.configure(text=f"Ítem {d['indice'] + 1} de {d['total']}  ·  "
                                             f"quedan {d['faltan_bloque']} en el bloque {g.bloque}")
            self.bar_total.set(d["indice"] / max(1, d["total"]))
        elif tipo == "buscado":
            self.lbl_paso.configure(text="👉  Ahora hacé clic en la imagen del ítem", text_color=NARANJA)
        elif tipo == "analisis":
            self._mostrar_analisis(d["grupo"], d["recs"])
        elif tipo == "recopiado":
            if not d["ok"]:
                self.lbl_aviso.configure(text="⚠  No se pudo copiar al portapapeles")
        elif tipo == "filtro_mal":
            sonido.error()
            self.lbl_aviso.configure(text=f"⚠  El filtro de {d['campo']} está en {d['puesto']}: "
                                          f"ponelo en {d['esperado']} y repetí Ctrl+V · Enter")
        elif tipo == "salto":
            self.log(f"Bloque {d['bloque']} saltado ({d['saltados']} ítems)")
        elif tipo == "fin":
            self.lbl_nombre.configure(text="✅  Terminaste la lista")
            self.lbl_paso.configure(text="Poné las órdenes de la derecha.", text_color=TENUE)
            self.lbl_progreso.configure(text="Completo")
            self.bar_total.set(1)

    def _mostrar_analisis(self, grupo, recs):
        ordenes = [r for r in recs if r.accion == "orden"]
        if not recs:
            texto, color = f"{grupo.nombre} {grupo.bloque}\nEl MN ya no pide unidades.", BORDE
        elif ordenes:
            sonido.oportunidad()
            texto = "\n\n".join(
                f"📝 PONER ORDEN  ·  {CALIDADES[r.calidad]}\n{m(r.precio)} × {r.unidades} u.   "
                f"(+{m(r.ganancia)} c/u, +{r.porcentaje:.0f}%)\n{r.motivo}" for r in ordenes)
            texto = f"{grupo.nombre} {grupo.bloque}\n\n{texto}"
            color = VERDE
        else:
            texto = f"{grupo.nombre} {grupo.bloque}\n\n⏭ SALTAR: {recs[0].motivo}"
            color = BORDE
        self.lbl_decision.configure(text=texto, text_color=TEXTO)
        self.caja_decision.configure(border_color=color)
        for r in recs:
            nombre = f"{self.cat.etiqueta(r.item_id)} · {CALIDADES[r.calidad]}"
            if r.accion == "orden":
                self.log(f"📝 {nombre}: orden a {m(r.precio)} × {r.unidades} → +{r.porcentaje:.0f}%")
            else:
                self.log(f"⏭ {nombre}: {r.motivo}")
        self.tabla_sucia = True

    def _mostrar_silver(self, en_vivo=False):
        if self.silver_conocido is None:
            self.lbl_silver.configure(text="💰  —", text_color=TENUE)
        elif en_vivo:
            self.lbl_silver.configure(text=f"💰  {m(self.silver_conocido)}", text_color=ORO)
        else:  # último valor guardado: se actualiza cuando cambie el silver en el juego
            self.lbl_silver.configure(text=f"💰  {m(self.silver_conocido)}  ·  {hace(time.time() - self.silver_fecha)}",
                                      text_color=TENUE)

    def _destello(self, n=6):
        if n <= 0:
            self.banner.configure(border_color=ORO)
            return
        self.banner.configure(border_color=TEXTO if n % 2 else ORO)
        self.after(140, lambda: self._destello(n - 1))

    # =====================================================================
    # Tabla de órdenes
    # =====================================================================
    def _refrescar_tabla(self):
        recs = self.sesion.ordenes_recomendadas()
        self.tabla.delete(*self.tabla.get_children())
        self.filas = {}
        for r in recs:
            tag = "alta" if r.porcentaje >= 2 * self.cfg.margen_min else "media"
            iid = self.tabla.insert("", "end", tags=(tag,), values=(
                f"{r.porcentaje:.0f}%", self.cat.etiqueta(r.item_id), CALIDADES[r.calidad], m(r.precio),
                r.unidades, f"+{m(r.ganancia)}", m(r.mn_precio), f"{r.vendidas_24h}  ·  {r.vendidas_7d}", r.motivo))
            self.filas[iid] = r
        self.lbl_cant.configure(text=str(len(recs)))
        if recs:
            invertir = sum(int(r.precio * (1 + self.cfg.tarifa_orden)) * r.unidades for r in recs)
            ganancia = sum(r.ganancia * r.unidades for r in recs)
            texto = (f"Si se llenan todas:  dejás {m(invertir)} en órdenes  →  ganás {m(ganancia)}  "
                     f"(+{100 * ganancia / invertir:.0f}%)")
            color = VERDE
            if self.sesion.motor.silver is not None and invertir > self.sesion.motor.silver:
                texto += "   ·   tu silver no alcanza para todas: empezá por arriba"
                color = NARANJA
            self.lbl_total.configure(text=texto, text_color=color)
        else:
            self.lbl_total.configure(text="Todavía no hay órdenes para poner.", text_color=TENUE)

    def _seleccionada(self):
        sel = self.tabla.selection()
        return self.filas.get(sel[0]) if sel else None

    def _copiar(self, que):
        r = self._seleccionada()
        if not r:
            return
        texto = self.cat.nombre(r.item_id) if que == "nombre" else str(r.precio)
        clipboard.copiar(texto)
        self.log(f"📋 Copiado: {texto}")

    def _menu_orden(self, evento):
        fila = self.tabla.identify_row(evento.y)
        if not fila:
            return
        self.tabla.selection_set(fila)
        menu = tk.Menu(self, tearoff=0, bg=CARD2, fg=TEXTO, activebackground="#3a3220",
                       activeforeground=ORO, bd=0, font=(FUENTE, 10))
        menu.add_command(label="📋  Copiar nombre", command=lambda: self._copiar("nombre"))
        menu.add_command(label="📋  Copiar precio", command=lambda: self._copiar("precio"))
        menu.add_separator()
        menu.add_command(label="✔  Ya la puse (quitar de la lista)", command=self._quitar)
        menu.tk_popup(evento.x_root, evento.y_root)

    def _quitar(self):
        r = self._seleccionada()
        if r:
            self.sesion.quitar_orden(r.item_id, r.calidad)
            self.tabla_sucia = True

    def log(self, texto):
        caja = self.registro
        caja.configure(state="normal")
        caja.insert("end", f"{datetime.now():%H:%M:%S}  {texto}\n")
        lineas = int(caja.index("end-1c").split(".")[0])
        if lineas > 500:
            caja.delete("1.0", f"{lineas - 500}.0")
        caja.see("end")
        caja.configure(state="disabled")

    # =====================================================================
    # Captura de red
    # =====================================================================
    def _iniciar_sniffer(self):
        self.sniffer = Sniffer(lambda pid, dato: self.cola.put(("dato", pid, dato)))

        def correr():
            try:
                self.sniffer.correr()
            except Exception as e:  # se muestra en la interfaz
                self.cola.put(("error", str(e)))

        threading.Thread(target=correr, daemon=True).start()
        self.log("Escuchando el tráfico del juego (solo lectura).")

    def _iniciar_tecla(self):
        tecla = self.cfg.tecla_saltar_bloque
        try:
            ok = hotkey.escuchar(tecla, lambda: self.cola.put(("tecla",)))
        except ValueError as e:
            self.log(f"❌ {e}")
            return
        if not ok:
            self.log(f"❌ No se pudo usar {tecla}: otra app la está usando. Cambiala en Ajustes.")

    def _drenar(self):
        """Procesa lo que llegó de la red. Un error en un dato no frena la app: se anota y sigue."""
        try:
            for _ in range(500):
                try:
                    item = self.cola.get_nowait()
                except queue.Empty:
                    break
                try:
                    if item[0] == "dato":
                        self.sesion.procesar(item[1], item[2])
                    elif item[0] == "tecla":
                        self._enter()
                    else:
                        self.log(f"❌ Error de captura: {item[1]}")
                except Exception as e:
                    self._error_interno(e)
            self.sesion.tick()
            if self.tabla_sucia:
                self.tabla_sucia = False
                self._refrescar_tabla()
        except Exception as e:
            self._error_interno(e)
        finally:
            self.after(40, self._drenar)

    def _error_interno(self, e):
        import traceback
        os.makedirs(rutas.LOGS, exist_ok=True)
        with open(os.path.join(rutas.LOGS, "errores.log"), "a", encoding="utf-8") as f:
            f.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S}\n{traceback.format_exc()}\n")
        self.log(f"❌ Error interno (guardado en logs/errores.log): {e}")

    def _chequear_albion(self):
        if procmap.albion_processes():
            self.lbl_estado.configure(text="● Albion detectado", text_color=VERDE)
        else:
            self.lbl_estado.configure(text="● Esperando Albion…", text_color=NARANJA)
        self.after(3000, self._chequear_albion)

    # =====================================================================
    # Ajustes
    # =====================================================================
    def _ajustes(self):
        v = ctk.CTkToplevel(self)
        v.title("Ajustes")
        v.geometry("520x640")
        v.configure(fg_color=BG)
        v.transient(self)
        v.grab_set()
        lista = ctk.CTkScrollableFrame(v, fg_color=BG)
        lista.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        entradas = {}
        for clave, texto, _tipo in AJUSTES:
            ctk.CTkLabel(lista, text=texto, font=F(12), text_color=TENUE, anchor="w", justify="left",
                         wraplength=440).pack(fill="x", padx=16, pady=(12, 2))
            e = ctk.CTkEntry(lista, font=F(14), fg_color=CARD2, border_color=BORDE, text_color=TEXTO)
            e.insert(0, str(getattr(self.cfg, clave)))
            e.pack(fill="x", padx=16)
            entradas[clave] = e

        def guardar():
            try:
                for clave, _texto, tipo in AJUSTES:
                    valor = entradas[clave].get().strip()
                    if tipo is str:
                        hotkey.codigo_tecla(valor)  # valida
                        setattr(self.cfg, clave, valor.upper())
                    else:
                        setattr(self.cfg, clave, tipo(valor.replace(",", ".")))
            except ValueError:
                messagebox.showerror("Ajustes", "Revisá los valores: números, y la tecla entre F1 y F24.", parent=v)
                return
            guardar_config(self.cfg)
            self.tabla_sucia = True
            self.log(f"Ajustes guardados: margen mínimo {self.cfg.margen_min:.0f}% · "
                     f"impuesto {self.cfg.impuesto_venta:.0%}")
            v.destroy()

        boton(v, "Guardar", guardar, primario=True, height=42).pack(fill="x", padx=24, pady=16)


def main():
    if not es_admin():
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("Albion Market", "Abrí Albion Market como administrador\n"
                             "(clic derecho → Ejecutar como administrador).\n\n"
                             "Windows lo exige para poder leer el tráfico del juego.")
        return
    App().mainloop()


if __name__ == "__main__":
    main()
