import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageChops, ImageTk
import textwrap
import datetime
import subprocess
import threading
import queue
import random
import re
import tempfile
import types
import ctypes
import io
import os
import sys
import json
import shutil

VERSION = "4.4.0"

# Las librerías PDF tardan en importarse: se cargan en un hilo mientras se ve la pantalla de carga.
pdfplumber  = None
canvas_mod  = None
PdfReader   = None
PdfWriter   = None
ImageReader = None
colors_mod  = None
pdfium      = None
error_carga = None


def _cargar_librerias():
    global pdfplumber, canvas_mod, PdfReader, PdfWriter, ImageReader, colors_mod, pdfium, error_carga
    try:
        import pdfplumber as _pp
        from reportlab.pdfgen import canvas as _c
        from reportlab.lib.utils import ImageReader as _IR
        from reportlab.lib import colors as _col
        from PyPDF2 import PdfReader as _PR, PdfWriter as _PW
        import pypdfium2 as _pdfium
    except Exception as e:
        error_carga = e
        return
    pdfplumber, canvas_mod = _pp, _c
    ImageReader, colors_mod = _IR, _col
    PdfReader, PdfWriter = _PR, _PW
    pdfium = _pdfium


def ruta_recurso(rel_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, rel_path)


def abrir_archivo(ruta):
    if hasattr(os, "startfile"):
        os.startfile(ruta)
    else:
        subprocess.Popen(["xdg-open", ruta])


PERFILES_DEFAULT = {
    "600438": {"nombre": "Sebastian Ochoa",  "firma": "600438_firma.png"},
}


def ruta_datos_usuario():
    """Carpeta persistente fuera del .exe (sys._MEIPASS es de solo lectura)."""
    base = os.getenv("APPDATA", os.path.expanduser("~"))
    carpeta = os.path.join(base, "StockControl")
    os.makedirs(os.path.join(carpeta, "Firmas"), exist_ok=True)
    return carpeta


def ruta_perfiles_json():
    return os.path.join(ruta_datos_usuario(), "perfiles.json")


def cargar_perfiles():
    """Si perfiles.json no existe, lo crea con PERFILES_DEFAULT y copia sus firmas empaquetadas."""
    ruta = ruta_perfiles_json()
    if not os.path.exists(ruta):
        perfiles_sembrados = {}
        for codigo, datos in PERFILES_DEFAULT.items():
            origen = ruta_recurso(os.path.join("Firmas", datos["firma"]))
            destino = os.path.join(ruta_datos_usuario(), "Firmas", datos["firma"])
            if os.path.exists(origen):
                try:
                    shutil.copy(origen, destino)
                except Exception:
                    pass
            perfiles_sembrados[codigo] = {"nombre": datos["nombre"], "firma": destino}
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(perfiles_sembrados, f, ensure_ascii=False, indent=2)
        return perfiles_sembrados
    with open(ruta, "r", encoding="utf-8") as f:
        return json.load(f)


def guardar_perfiles(perfiles):
    with open(ruta_perfiles_json(), "w", encoding="utf-8") as f:
        json.dump(perfiles, f, ensure_ascii=False, indent=2)


def agregar_perfil(codigo, nombre, ruta_imagen_firma):
    """Copia la firma a la carpeta persistente y guarda el perfil (nuevo o editado)."""
    perfiles = cargar_perfiles()
    _, ext = os.path.splitext(ruta_imagen_firma)
    destino = os.path.join(ruta_datos_usuario(), "Firmas", f"{codigo}_firma{ext or '.png'}")
    shutil.copy(ruta_imagen_firma, destino)
    perfiles[codigo] = {"nombre": nombre, "firma": destino}
    guardar_perfiles(perfiles)
    global PERFILES
    PERFILES = perfiles
    return perfiles


def renombrar_perfil(codigo, nombre):
    perfiles = cargar_perfiles()
    perfiles[codigo]["nombre"] = nombre
    guardar_perfiles(perfiles)
    global PERFILES
    PERFILES = perfiles
    return perfiles


def eliminar_perfil(codigo):
    perfiles = cargar_perfiles()
    if codigo in perfiles:
        del perfiles[codigo]
        guardar_perfiles(perfiles)
    global PERFILES
    PERFILES = perfiles
    return perfiles


PERFILES = cargar_perfiles()

# "" deja la hora original del PDF.
SEDES = {"": "Sin cambio", "centro": "Centro", "modulo": "Módulo"}

# Minutos desde medianoche, extremos incluidos: AM es la apertura y PM el cierre.
RANGOS_HORA = {
    ("centro", "AM"): (7 * 60 + 45, 8 * 60),
    ("modulo", "AM"): (9 * 60 + 45, 10 * 60),
    ("centro", "PM"): (20 * 60, 20 * 60 + 15),
    ("modulo", "PM"): (22 * 60, 22 * 60 + 10),
}

CONFIG_DEFAULT = {
    "tema": "dark",
    "ultimo_perfil": "",
    "carpeta_origen": "",
    "carpeta_destino": "",
    "vista_previa_abierta": False,
    "sede_hora": "",
    "sede_caja": "",
    "marcar_y_firmar": True,
}


def ruta_config_json():
    return os.path.join(ruta_datos_usuario(), "config.json")


def cargar_config():
    config = dict(CONFIG_DEFAULT)
    try:
        with open(ruta_config_json(), "r", encoding="utf-8") as f:
            config.update(json.load(f))
    except (OSError, ValueError):
        pass
    if config["tema"] not in ("light", "dark"):
        config["tema"] = "dark"
    for clave in ("sede_hora", "sede_caja"):
        if config[clave] not in SEDES:
            config[clave] = ""
    return config


def guardar_config(**cambios):
    CONFIG.update(cambios)
    try:
        with open(ruta_config_json(), "w", encoding="utf-8") as f:
            json.dump(CONFIG, f, ensure_ascii=False, indent=2)
    except OSError:
        pass  # perder una preferencia no debe interrumpir el trabajo


def carpeta_inicial(clave):
    carpeta = CONFIG.get(clave) or ""
    return carpeta if os.path.isdir(carpeta) else None


CONFIG = cargar_config()

# Cada color es (tema claro, tema oscuro); CustomTkinter elige según el modo activo.
PALETA = {
    "fondo":         ("#F2F5F3", "#111413"),
    "panel":         ("#FFFFFF", "#1A1F1C"),
    "panel_alt":     ("#EDF1EE", "#232925"),
    "campo":         ("#FAFBFA", "#141816"),
    "borde":         ("#D6DED9", "#2E3632"),
    "hover_suave":   ("#E7EDE9", "#262D29"),
    "texto":         ("#16201A", "#E5EBE7"),
    "texto_suave":   ("#5B6961", "#8D9A93"),
    "acento":        ("#15803D", "#1A8F47"),
    "acento_hover":  ("#166534", "#15803D"),
    "texto_acento":  ("#FFFFFF", "#FFFFFF"),
    "acento_suave":  ("#DCFCE7", "#15301F"),
    "acento_texto":  ("#166534", "#86EFAC"),
    "peligro":       ("#B91C1C", "#DC2626"),
    "peligro_hover": ("#991B1B", "#B91C1C"),
    "peligro_fondo": ("#FEE2E2", "#4A1D1D"),
    "peligro_texto": ("#991B1B", "#FCA5A5"),
    "aviso_texto":   ("#B45309", "#FBBF24"),
    "scroll":        ("#C5CEC9", "#38423D"),
    "scroll_hover":  ("#A9B5AF", "#4B5650"),
    "switch_off":    ("#AAB5AF", "#3A443F"),
    "previa_fondo":  ("#E3E8E5", "#0C0F0D"),
    "previa_sombra": ("#C4CCC7", "#050605"),
}

# La pantalla de carga usa colores fijos de marca, igual que la imagen que genera el .spec.
SPLASH_FONDO  = "#0F1A14"
SPLASH_TEXTO  = "#9FB3A8"
SPLASH_ACENTO = "#22C55E"
SPLASH_PISTA  = "#1E3A2A"

# Tonos pastel: con fusión Multiply el texto de abajo sigue negro, como un marcador.
COLORES_RESALTADO = [
    ("Amarillo", "#FFE45C"),
    ("Verde",    "#9BE89B"),
    ("Celeste",  "#8FD3FF"),
    ("Rosa",     "#FFA6D2"),
    ("Naranja",  "#FFC078"),
]

ESCALA_PREVIA = 3


def aplicar_tema():
    ctk.set_default_color_theme("green")
    t, p = ctk.ThemeManager.theme, PALETA
    t["CTk"]["fg_color"] = p["fondo"]
    t["CTkToplevel"]["fg_color"] = p["fondo"]
    t["CTkFrame"].update(fg_color=p["panel"], top_fg_color=p["panel_alt"], border_color=p["borde"])
    t["CTkButton"].update(fg_color=p["acento"], hover_color=p["acento_hover"],
                          border_color=p["borde"], text_color=p["texto_acento"])
    t["CTkLabel"]["text_color"] = p["texto"]
    t["CTkEntry"].update(fg_color=p["campo"], border_color=p["borde"], border_width=1,
                         text_color=p["texto"], placeholder_text_color=p["texto_suave"])
    t["CTkTextbox"].update(fg_color=p["campo"], border_color=p["borde"], border_width=1,
                           text_color=p["texto"], scrollbar_button_color=p["scroll"],
                           scrollbar_button_hover_color=p["scroll_hover"])
    t["CTkOptionMenu"].update(fg_color=p["panel_alt"], button_color=p["hover_suave"],
                              button_hover_color=p["borde"], text_color=p["texto"])
    t["DropdownMenu"].update(fg_color=p["panel"], hover_color=p["hover_suave"], text_color=p["texto"])
    t["CTkSwitch"].update(fg_color=p["switch_off"], progress_color=p["acento"],
                          button_color=("#FFFFFF", "#E5EBE7"), button_hover_color=("#F2F5F3", "#FFFFFF"),
                          text_color=p["texto"])
    t["CTkScrollbar"].update(button_color=p["scroll"], button_hover_color=p["scroll_hover"])
    t["CTkProgressBar"].update(fg_color=p["panel_alt"], progress_color=p["acento"])


ctk.set_appearance_mode(CONFIG["tema"])
aplicar_tema()


def agregar_firma_y_nombre(can, perfil_id, y_firma=325):
    perfil = PERFILES.get(perfil_id)
    if not perfil:
        return
    nombre     = perfil["nombre"]
    ruta_firma = perfil["firma"]
    # Perfiles viejos guardan solo el nombre del archivo: se busca en el recurso empaquetado.
    if not os.path.isabs(ruta_firma):
        ruta_firma = ruta_recurso(os.path.join("Firmas", ruta_firma))
    can.setFillColor(colors_mod.black)
    can.setFont("Helvetica", 15)
    can.drawString(350, y_firma, nombre)
    if os.path.exists(ruta_firma):
        firma_img = ImageReader(ruta_firma)
        can.drawImage(firma_img, 470, y_firma, width=120, height=40, mask='auto')


_cache_analisis = {}


def _analizar_con_cache(funcion, ruta_pdf):
    """Evita volver a parsear el mismo PDF cada vez que se redibuja la vista previa."""
    if not os.path.isfile(ruta_pdf):
        raise ValueError(f"No se encontró el archivo:\n{ruta_pdf}")
    clave = (funcion.__name__, os.path.abspath(ruta_pdf), os.path.getmtime(ruta_pdf))
    if clave not in _cache_analisis:
        _cache_analisis[clave] = funcion(ruta_pdf)
    return _cache_analisis[clave]


PATRON_HORA = re.compile(r"^(\d{1,2}):(\d{2})(:\d{2})?(\s*)([AaPp]\.?\s?[Mm]\.?)?$")


def elegir_hora(sede, turno, anterior=None):
    """Hora al azar dentro del rango de la sede; distinta de la anterior para que "Otra hora" siempre cambie."""
    inicio, fin = RANGOS_HORA[(sede, turno)]
    minutos = [m for m in range(inicio, fin + 1)
               if anterior is None or m != anterior.hour * 60 + anterior.minute]
    m = random.choice(minutos)
    return datetime.time(m // 60, m % 60, random.randint(0, 59))


def formatear_hora(hora, muestra="10:13 AM"):
    """Escribe la hora con el formato de la original: cero inicial, segundos y estilo de AM/PM."""
    partes = PATRON_HORA.match(muestra) or PATRON_HORA.match("10:13 AM")
    hh, _, segundos, espacio, meridiano = partes.groups()
    h = hora.hour
    if meridiano:
        letra = "P" if h >= 12 else "A"
        meridiano = (letra if meridiano[0].isupper() else letra.lower()) + meridiano[1:]
        h = h % 12 or 12
    texto = f"{h:02d}" if len(hh) == 2 else str(h)
    texto += f":{hora.minute:02d}"
    if segundos:
        texto += f":{hora.second:02d}"
    if meridiano:
        texto += espacio + meridiano
    return texto


def fuente_reportlab(nombre_pdf):
    """Fuente estándar más parecida a la del PDF; Arial y Helvetica tienen las mismas medidas."""
    n = nombre_pdf.split("+")[-1].lower()
    estilo = ("bold" in n or "black" in n) + 2 * ("italic" in n or "oblique" in n)
    if "courier" in n or "mono" in n:
        return "Courier" + ("", "-Bold", "-Oblique", "-BoldOblique")[estilo]
    if "times" in n:
        return "Times" + ("-Roman", "-Bold", "-Italic", "-BoldItalic")[estilo]
    return "Helvetica" + ("", "-Bold", "-Oblique", "-BoldOblique")[estilo]


PATRON_FECHA = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")


def _palabra_siguiente(palabras, palabra):
    """La palabra que sigue a la derecha en la misma línea."""
    derecha = [p for p in palabras if abs(p["top"] - palabra["top"]) < 2 and p["x0"] >= palabra["x1"]]
    return min(derecha, key=lambda p: p["x0"], default=None)


def _hora_en_linea(pagina, linea):
    inicio = next((i for i, p in enumerate(linea) if re.match(r"\d{1,2}:\d{2}", p["text"])), None)
    if inicio is None:
        return None
    # "AM" y "a. m." llegan como palabras aparte: se toma el grupo más largo que siga siendo una hora.
    partes = None
    for n in (1, 2, 3):
        grupo = linea[inicio:inicio + n]
        if len(grupo) == n and PATRON_HORA.match(" ".join(p["text"] for p in grupo)):
            partes = grupo
    if partes is None:
        return None
    primera = partes[0]
    fecha = next((p for p in reversed(linea[:inicio]) if PATRON_FECHA.match(p["text"])), None)
    char = next((c for c in pagina.chars
                 if abs(c["x0"] - primera["x0"]) < 0.5 and abs(c["top"] - primera["top"]) < 1), None)
    base = char["matrix"][5] if char and "matrix" in char else pagina.height - primera["bottom"] + primera["size"] * 0.21
    return {
        "texto": " ".join(p["text"] for p in partes),
        "x0": primera["x0"], "x1": partes[-1]["x1"],
        "top": min(p["top"] for p in partes), "bottom": max(p["bottom"] for p in partes),
        "fecha": {"texto": fecha["text"], "x0": fecha["x0"]} if fecha else None,
        # Una línea en la mitad derecha va alineada a la derecha: el texto nuevo conserva el borde derecho.
        "derecha": partes[-1]["x1"] > pagina.width / 2,
        "base": base, "fuente": fuente_reportlab(primera["fontname"]), "tamano": primera["size"],
    }


def _ubicar_hora(pagina):
    """Ubica la fecha y la hora de la línea "Date: dd/mm/aaaa hh:mm AM" de la cabecera."""
    palabras = pagina.extract_words(extra_attrs=["fontname", "size"])
    for etiqueta in palabras:
        if etiqueta["top"] > pagina.height / 4 or etiqueta["text"].lower().rstrip(":") not in ("date", "fecha"):
            continue
        linea = sorted((p for p in palabras if abs(p["top"] - etiqueta["top"]) < 2 and p["x0"] > etiqueta["x0"]),
                       key=lambda p: p["x0"])
        ubicacion = _hora_en_linea(pagina, linea)
        if ubicacion:
            return ubicacion
    return None


def dibujar_hora(can, hora, ubicacion, alto_pagina, fecha=None):
    """Tapa la hora original (y la fecha, si se pasa una) con blanco y escribe la nueva en el mismo lugar y fuente."""
    u = ubicacion
    texto, x0 = formatear_hora(hora, u["texto"]), u["x0"]
    if fecha and u["fecha"]:
        texto, x0 = f"{fecha} {texto}", u["fecha"]["x0"]
    can.saveState()
    can.setFillColor(colors_mod.white)
    can.rect(x0 - 0.5, alto_pagina - u["bottom"] - 0.5, u["x1"] - x0 + 1, u["bottom"] - u["top"] + 1,
             stroke=0, fill=1)
    can.setFillColor(colors_mod.black)
    can.setFont(u["fuente"], u["tamano"])
    if u["derecha"]:
        can.drawRightString(u["x1"], u["base"], texto)
    else:
        can.drawString(x0, u["base"], texto)
    can.restoreState()


def _leer_existencia(ruta_pdf):
    with pdfplumber.open(ruta_pdf) as pdf:
        pagina   = pdf.pages[0]
        tabla    = pagina.extract_table()
        palabras = pagina.extract_words()
        tamano   = (pagina.width, pagina.height)
        hora     = _ubicar_hora(pagina)
    if not tabla:
        raise ValueError("No se encontró la tabla de libros. ¿Es un PDF de Existencia de Textos?")

    posiciones = {p["text"]: p["top"] for p in palabras
                  if p["text"].isdigit() and len(p["text"]) == 6 and p["text"].startswith("0")}
    filas = []
    for fila in tabla[1:]:
        erp = fila[1]
        if erp in posiciones:
            total = int(fila[7]) if fila[7] else 0
            filas.append({"erp": erp, "descripcion": fila[2], "y": posiciones[erp], "total": total})

    # La línea "Nombre y Firma" se mueve según la cantidad de libros; +16 apoya la firma sobre los guiones.
    y_firma = next(((835 - p["top"]) + 16 for p in palabras if p["text"] in ("Firma", "Nombre")), None)
    return {"filas": filas, "y_firma": y_firma, "tamano": tamano, "hora": hora}


def analizar_existencia(ruta_pdf):
    return _analizar_con_cache(_leer_existencia, ruta_pdf)


def nombre_reporte_existencia(turno):
    return f"Inventory Report {datetime.datetime.now():%Y%m%d}-{turno}.pdf"


def dibujar_marcas_existencia(can, datos, excepciones, perfil_id, comentario):
    """Checks, diferencias por libro, comentarios y firma."""
    can.setFont("Helvetica", 8)

    x_stock_ok = 495
    x_faltante = 533
    x_sobrante = 568

    for fila in datos["filas"]:
        y_corregido = 835 - fila["y"]
        valor = int(excepciones.get(fila["erp"], 0))
        if valor == 0:
            can.drawString(x_stock_ok, y_corregido, "✔")
            continue
        stock_real = fila["total"] + valor
        can.drawString(x_faltante if valor < 0 else x_sobrante, y_corregido, str(abs(valor)))
        offset = -4 if stock_real > 100 else (-2 if stock_real > 10 else 0)
        can.drawString(x_stock_ok + offset, y_corregido, str(stock_real))

    if comentario:
        can.setFont("Helvetica-Bold", 9)
        can.drawString(20, 350, "Comentarios:")
        can.setFont("Helvetica", 9)
        y = 335
        for parrafo in comentario.splitlines():
            for linea in textwrap.wrap(parrafo, width=100) or [""]:
                can.drawString(20, y, linea)
                y -= 12

    y_firma = datos["y_firma"]
    if y_firma is None:
        y_firma = 325  # el formato cambió y no se detectó la línea de firma
    agregar_firma_y_nombre(can, perfil_id, y_firma)


def construir_existencia(ruta_pdf, excepciones, perfil_id, comentario, hora=None, marcar=True):
    """Devuelve el PDF de Existencia de Textos en bytes. Con hora, reemplaza la de la cabecera;
    con marcar=False solo cambia la hora (sin checks, comentarios ni firma)."""
    datos  = analizar_existencia(ruta_pdf)
    packet = io.BytesIO()
    # El overlay debe medir lo mismo que la página: merge_page recorta lo que quede fuera de su tamaño.
    can    = canvas_mod.Canvas(packet, pagesize=datos["tamano"])
    if hora and datos["hora"]:
        dibujar_hora(can, hora, datos["hora"], datos["tamano"][1])
    if marcar:
        dibujar_marcas_existencia(can, datos, excepciones, perfil_id, comentario)
    can.save()
    packet.seek(0)

    page = PdfReader(ruta_pdf).pages[0]
    page.merge_page(PdfReader(packet).pages[0])
    writer = PdfWriter()
    writer.add_page(page)
    salida = io.BytesIO()
    writer.write(salida)
    return salida.getvalue()


# El Reporte de Caja (A4 horizontal) no trae línea de firma: se dibuja completa al costado del
# cuadro "RESUMEN FINAL PARA EL ÁREA DE CONTABILIDAD", que siempre está en la última página.

def obtener_iniciales(nombre):
    return "".join(p[0].upper() for p in nombre.split() if p)


def _fecha_transacciones(palabras):
    """Último día de "Del dd/mm/aaaa al dd/mm/aaaa"; si no está, el de "FECHA: dd/mm/aaaa"."""
    for etiquetas in (("al",), ("fecha:", "fecha")):
        for p in palabras:
            if p["text"].lower() in etiquetas:
                siguiente = _palabra_siguiente(palabras, p)
                if siguiente and PATRON_FECHA.match(siguiente["text"]):
                    return siguiente["text"]
    return None


def _leer_caja(ruta_pdf):
    with pdfplumber.open(ruta_pdf) as pdf:
        tamanos  = [(p.width, p.height) for p in pdf.pages]
        horas    = [_ubicar_hora(p) for p in pdf.pages]
        fecha    = _fecha_transacciones(pdf.pages[0].extract_words())
        palabras = pdf.pages[-1].extract_words()
    alto = tamanos[-1][1]

    ancla = None
    top_cabecera = next((p["top"] for p in palabras if p["text"] == "CONTABILIDAD"), None)
    filas_total  = [p for p in palabras if p["text"] == "TOTAL"]
    if top_cabecera is not None and filas_total:
        fila_total = max(filas_total, key=lambda p: p["top"])  # la más baja es la del resumen
        banda = [p for p in palabras if top_cabecera - 2 <= p["top"] <= fila_total["bottom"] + 2]
        ancla = {"x": max(p["x1"] for p in banda) + 20, "y": alto - top_cabecera}

    y_leyenda = next((alto - p["bottom"] for p in palabras if p["text"].startswith("Leyenda")), None)
    return {"tamanos": tamanos, "ancla": ancla, "y_leyenda": y_leyenda, "horas": horas, "fecha": fecha}


def analizar_caja(ruta_pdf):
    return _analizar_con_cache(_leer_caja, ruta_pdf)


def dibujar_resaltados(can, resaltados, alto_pagina):
    if not resaltados:
        return
    can.saveState()
    can.setBlendMode("Multiply")
    for r in resaltados:
        can.setFillColor(colors_mod.HexColor(r["color"]))
        can.rect(r["x0"], alto_pagina - r["bottom"], r["x1"] - r["x0"], r["bottom"] - r["top"],
                 stroke=0, fill=1)
    can.restoreState()


def dibujar_firma_caja(can, perfil, ancla, ancho_pagina):
    x, y = (ancla["x"], ancla["y"]) if ancla else (ancho_pagina - 200, 120)  # sin resumen: esquina inferior derecha

    can.setFillColor(colors_mod.black)
    can.setFont("Helvetica", 9)
    can.drawString(x, y, perfil["nombre"])

    ruta_firma = perfil["firma"]
    if not os.path.isabs(ruta_firma):
        ruta_firma = ruta_recurso(os.path.join("Firmas", ruta_firma))
    if os.path.exists(ruta_firma):
        can.drawImage(ImageReader(ruta_firma), x, y - 42, width=110, height=32, mask="auto")

    can.setStrokeColor(colors_mod.black)
    can.line(x, y - 48, x + 130, y - 48)
    can.setFont("Helvetica", 7)
    can.setFillColor(colors_mod.grey)
    can.drawString(x, y - 58, "Nombre y Firma")


def dibujar_comentario_caja(can, comentario, y_leyenda):
    y_comentario = (y_leyenda - 18) if y_leyenda is not None else 40  # sin "Leyenda:": pie de página
    can.setFillColor(colors_mod.black)
    can.setFont("Helvetica-Bold", 8)
    can.drawString(20, y_comentario, "Comentarios:")
    can.setFont("Helvetica", 8)
    yy = y_comentario - 12
    for parrafo in comentario.splitlines():
        for linea in textwrap.wrap(parrafo, width=140) or [""]:
            can.drawString(20, yy, linea)
            yy -= 11


def construir_caja(ruta_pdf, perfil_id, comentario="", resaltados=(), hora=None):
    """Devuelve el Reporte de Caja firmado, en bytes. Los resaltados usan puntos PDF desde arriba.
    Con hora, la cabecera pasa a decir el día de las transacciones a esa hora."""
    datos   = analizar_caja(ruta_pdf)
    tamanos = datos["tamanos"]
    ultima  = len(tamanos) - 1
    perfil  = PERFILES.get(perfil_id)
    con_hora = {i for i, u in enumerate(datos["horas"]) if u} if hora else set()

    packet = io.BytesIO()
    can = canvas_mod.Canvas(packet, pagesize=tamanos[0])
    for i, (ancho, alto) in enumerate(tamanos):
        can.setPageSize((ancho, alto))
        if i in con_hora:
            dibujar_hora(can, hora, datos["horas"][i], alto, fecha=datos["fecha"])
        dibujar_resaltados(can, [r for r in resaltados if r["pagina"] == i], alto)
        if i == ultima:
            if perfil:
                dibujar_firma_caja(can, perfil, datos["ancla"], ancho)
            if comentario:
                dibujar_comentario_caja(can, comentario, datos["y_leyenda"])
        can.showPage()
    can.save()
    packet.seek(0)

    original = PdfReader(ruta_pdf)
    overlay  = PdfReader(packet)
    con_overlay = {r["pagina"] for r in resaltados} | {ultima} | con_hora
    writer = PdfWriter()
    for i, pagina in enumerate(original.pages):
        if i in con_overlay:
            pagina.merge_page(overlay.pages[i])
        writer.add_page(pagina)
    salida = io.BytesIO()
    writer.write(salida)
    return salida.getvalue()


def renderizar_pdf(datos_pdf, escala):
    """Rasteriza todas las páginas; devuelve (imágenes PIL, tamaños en puntos)."""
    doc = pdfium.PdfDocument(datos_pdf)
    try:
        imagenes, tamanos = [], []
        for i in range(len(doc)):
            pagina = doc[i]
            tamanos.append(pagina.get_size())
            imagenes.append(pagina.render(scale=escala).to_pil().convert("RGB"))
    finally:
        doc.close()
    return imagenes, tamanos


class RenderizadorPDF:
    """Genera vistas previas en un hilo. Por cada clave solo atiende la solicitud más reciente."""

    def __init__(self, raiz):
        self._raiz = raiz
        self._pendientes = {}
        self._resultados = queue.Queue()
        self._condicion = threading.Condition()
        self._activo = True
        threading.Thread(target=self._trabajar, daemon=True).start()
        self._raiz.after(60, self._entregar)

    def solicitar(self, clave, trabajo, al_terminar):
        with self._condicion:
            self._pendientes[clave] = (trabajo, al_terminar)
            self._condicion.notify()

    def detener(self):
        with self._condicion:
            self._activo = False
            self._condicion.notify()

    def _trabajar(self):
        while True:
            with self._condicion:
                while self._activo and not self._pendientes:
                    self._condicion.wait()
                if not self._activo:
                    return
                clave, (trabajo, al_terminar) = self._pendientes.popitem()
            try:
                resultado, error = trabajo(), None
            except Exception as e:
                resultado, error = None, e
            self._resultados.put((clave, al_terminar, resultado, error))

    def _entregar(self):
        # Tk solo se toca desde el hilo principal: el resultado se recoge acá.
        while True:
            try:
                clave, al_terminar, resultado, error = self._resultados.get_nowait()
            except queue.Empty:
                break
            with self._condicion:
                obsoleto = clave in self._pendientes
            if not obsoleto:
                al_terminar(resultado, error)
        if self._activo:
            self._raiz.after(60, self._entregar)


HORZRES, VERTRES, LOGPIXELSX, LOGPIXELSY = 8, 10, 88, 90
PD_NOSELECTION, PD_NOPAGENUMS, PD_RETURNDC = 0x4, 0x8, 0x100
PD_USEDEVMODECOPIESANDCOLLATE, PD_HIDEPRINTTOFILE = 0x40000, 0x100000
PDERR_NODEFAULTPRN = 0x1008

_api_impresion = None


def api_impresion():
    """Funciones de Windows para imprimir. Los argtypes son obligatorios: sin ellos ctypes corta los handles de 64 bits."""
    global _api_impresion
    if _api_impresion is not None:
        return _api_impresion
    from ctypes import wintypes

    class PRINTDLGW(ctypes.Structure):
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            _pack_ = 1  # commdlg.h empaqueta a 1 byte en 32 bits
        _fields_ = [
            ("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND),
            ("hDevMode", wintypes.HGLOBAL), ("hDevNames", wintypes.HGLOBAL), ("hDC", wintypes.HDC),
            ("Flags", wintypes.DWORD), ("nFromPage", wintypes.WORD), ("nToPage", wintypes.WORD),
            ("nMinPage", wintypes.WORD), ("nMaxPage", wintypes.WORD), ("nCopies", wintypes.WORD),
            ("hInstance", wintypes.HINSTANCE), ("lCustData", wintypes.LPARAM),
            ("lpfnPrintHook", ctypes.c_void_p), ("lpfnSetupHook", ctypes.c_void_p),
            ("lpPrintTemplateName", wintypes.LPCWSTR), ("lpSetupTemplateName", wintypes.LPCWSTR),
            ("hPrintTemplate", wintypes.HGLOBAL), ("hSetupTemplate", wintypes.HGLOBAL),
        ]

    class DOCINFOW(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_int), ("lpszDocName", wintypes.LPCWSTR), ("lpszOutput", wintypes.LPCWSTR),
                    ("lpszDatatype", wintypes.LPCWSTR), ("fwType", wintypes.DWORD)]

    comdlg32 = ctypes.WinDLL("comdlg32")
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    firmas = [
        (comdlg32.PrintDlgW, [ctypes.POINTER(PRINTDLGW)], wintypes.BOOL),
        (comdlg32.CommDlgExtendedError, [], wintypes.DWORD),
        (gdi32.StartDocW, [wintypes.HDC, ctypes.POINTER(DOCINFOW)], ctypes.c_int),
        (gdi32.StartPage, [wintypes.HDC], ctypes.c_int),
        (gdi32.EndPage, [wintypes.HDC], ctypes.c_int),
        (gdi32.EndDoc, [wintypes.HDC], ctypes.c_int),
        (gdi32.AbortDoc, [wintypes.HDC], ctypes.c_int),
        (gdi32.GetDeviceCaps, [wintypes.HDC, ctypes.c_int], ctypes.c_int),
        (gdi32.DeleteDC, [wintypes.HDC], wintypes.BOOL),
        (kernel32.GlobalFree, [wintypes.HGLOBAL], wintypes.HGLOBAL),
    ]
    for funcion, argumentos, retorno in firmas:
        funcion.argtypes, funcion.restype = argumentos, retorno
    _api_impresion = types.SimpleNamespace(PRINTDLGW=PRINTDLGW, DOCINFOW=DOCINFOW,
                                           comdlg32=comdlg32, gdi32=gdi32, kernel32=kernel32)
    return _api_impresion


class TrabajoImpresion:
    """Una impresión elegida en el diálogo de Windows. Las páginas llegan rasterizadas por pdfium y se mandan por GDI."""

    PPP_MAX = 300  # más resolución no se nota en texto impreso y multiplica la memoria por página

    def __init__(self, hdc, nombre):
        self.hdc, self.nombre = hdc, nombre
        caps = api_impresion().gdi32.GetDeviceCaps
        self.ppp = (caps(hdc, LOGPIXELSX), caps(hdc, LOGPIXELSY))
        self.area = (caps(hdc, HORZRES), caps(hdc, VERTRES))
        self.escala = min(max(self.ppp), self.PPP_MAX) / 72

    @classmethod
    def preguntar(cls, ventana, nombre):
        """Abre el diálogo de impresión. Devuelve None si el usuario cancela."""
        api = api_impresion()
        dialogo = api.PRINTDLGW(lStructSize=ctypes.sizeof(api.PRINTDLGW), nCopies=1,
                                Flags=PD_RETURNDC | PD_USEDEVMODECOPIESANDCOLLATE | PD_NOSELECTION
                                | PD_NOPAGENUMS | PD_HIDEPRINTTOFILE)
        try:
            dialogo.hwndOwner = int(ventana.wm_frame(), 16)
        except (tk.TclError, ValueError):
            pass
        aceptado = api.comdlg32.PrintDlgW(ctypes.byref(dialogo))
        api.kernel32.GlobalFree(dialogo.hDevMode)
        api.kernel32.GlobalFree(dialogo.hDevNames)
        if not aceptado:
            codigo = api.comdlg32.CommDlgExtendedError()
            if codigo == 0:
                return None
            if codigo == PDERR_NODEFAULTPRN:
                raise OSError("No hay ninguna impresora instalada en Windows.")
            raise OSError(f"El diálogo de impresión falló (código 0x{codigo:X}).")
        return cls(dialogo.hDC, nombre)

    def _colocar(self, ancho_pt, alto_pt):
        """Caja en píxeles del dispositivo: tamaño real, reducido solo si no entra en el área imprimible."""
        area_x, area_y = self.area
        rotar = (ancho_pt > alto_pt) != (area_x > area_y)
        if rotar:
            ancho_pt, alto_pt = alto_pt, ancho_pt
        ancho, alto = ancho_pt / 72 * self.ppp[0], alto_pt / 72 * self.ppp[1]
        factor = min(1, area_x / ancho, area_y / alto)
        ancho, alto = round(ancho * factor), round(alto * factor)
        x, y = (area_x - ancho) // 2, (area_y - alto) // 2
        return (x, y, x + ancho, y + alto), rotar

    def imprimir(self, imagenes, tamanos):
        from PIL import ImageWin
        api = api_impresion()
        gdi = api.gdi32
        info = api.DOCINFOW(cbSize=ctypes.sizeof(api.DOCINFOW), lpszDocName=self.nombre)
        try:
            if gdi.StartDocW(self.hdc, ctypes.byref(info)) <= 0:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                for imagen, (ancho_pt, alto_pt) in zip(imagenes, tamanos):
                    caja, rotar = self._colocar(ancho_pt, alto_pt)
                    if rotar:
                        imagen = imagen.rotate(90, expand=True)
                    if gdi.StartPage(self.hdc) <= 0:
                        raise ctypes.WinError(ctypes.get_last_error())
                    ImageWin.Dib(imagen).draw(self.hdc, caja)
                    if gdi.EndPage(self.hdc) <= 0:
                        raise ctypes.WinError(ctypes.get_last_error())
            except Exception:
                gdi.AbortDoc(self.hdc)
                raise
            gdi.EndDoc(self.hdc)
        finally:
            self.cancelar()

    def cancelar(self):
        if self.hdc:
            api_impresion().gdi32.DeleteDC(self.hdc)
            self.hdc = None


def fuente(tamano, negrita=False):
    return ctk.CTkFont(size=tamano, weight="bold" if negrita else "normal")


def tarjeta(master):
    return ctk.CTkFrame(master, corner_radius=12, border_width=1)


def etiqueta_seccion(master, texto):
    return ctk.CTkLabel(master, text=texto, font=fuente(10, True), text_color=PALETA["texto_suave"])


def ajustar_al_ancho(etiqueta, contenedor, margen=0):
    """Parte el texto en líneas según el ancho disponible en vez de recortarlo."""
    def ajustar(event):
        ancho = (event.width - margen) / etiqueta._get_widget_scaling()
        etiqueta.configure(wraplength=max(ancho, 120))
    contenedor.bind("<Configure>", ajustar, add="+")


def boton_secundario(master, **kwargs):
    opciones = dict(fg_color="transparent", border_width=1, text_color=PALETA["texto"],
                    hover_color=PALETA["hover_suave"])
    opciones.update(kwargs)
    return ctk.CTkButton(master, **opciones)


def pintar_opcion(boton, activo):
    boton.configure(fg_color=PALETA["acento"] if activo else "transparent",
                    hover_color=PALETA["acento_hover"] if activo else PALETA["hover_suave"],
                    text_color=PALETA["texto_acento"] if activo else PALETA["texto_suave"],
                    border_width=0 if activo else 1)


class SelectorHora(ctk.CTkFrame):
    """Botones Sin cambio / Centro / Módulo con "Otra hora". Llama a al_cambiar cada vez que cambia la hora."""

    def __init__(self, master, clave_config, turno, al_cambiar, texto_sin_cambio, ancho_boton=110):
        super().__init__(master, fg_color="transparent")
        self.clave_config = clave_config
        self.turno = turno
        self.al_cambiar = al_cambiar
        self.texto_sin_cambio = texto_sin_cambio
        self.sede = CONFIG[clave_config]
        self.hora = None
        self.grid_columnconfigure(0, weight=1)

        fila = ctk.CTkFrame(self, fg_color="transparent")
        fila.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        self.botones = {}
        for valor, texto in SEDES.items():
            boton = ctk.CTkButton(fila, text=texto, width=ancho_boton, height=36, corner_radius=8,
                                  font=fuente(13, True), command=lambda v=valor: self.elegir_sede(v))
            boton.pack(side="left", padx=(0, 8))
            pintar_opcion(boton, valor == self.sede)
            self.botones[valor] = boton

        self.lbl = ctk.CTkLabel(self, text="", font=fuente(11), justify="left", anchor="w")
        self.lbl.grid(row=1, column=0, sticky="ew")
        ajustar_al_ancho(self.lbl, self, margen=130)
        self.btn_otra = boton_secundario(self, text="↻  Otra hora", width=110, height=30, corner_radius=8,
                                         font=fuente(12), command=self.nueva_hora)
        self.btn_otra.grid(row=1, column=1, sticky="e", padx=(10, 0))
        self._sortear()

    def cambiar_turno(self, turno):
        self.turno = turno
        self.nueva_hora()

    def elegir_sede(self, sede):
        self.sede = sede
        for valor, boton in self.botones.items():
            pintar_opcion(boton, valor == sede)
        guardar_config(**{self.clave_config: sede})
        self.nueva_hora()

    def nueva_hora(self):
        self._sortear()
        self.al_cambiar()

    def _sortear(self):
        self.hora = elegir_hora(self.sede, self.turno, self.hora) if self.sede else None

    def mostrar(self, muestra="10:13 AM", fecha=None, aviso=None):
        """Resume lo que se escribirá en el PDF, con el formato de la hora original (muestra)."""
        if not self.sede:
            self.btn_otra.grid_remove()
            self.lbl.configure(text=self.texto_sin_cambio, text_color=PALETA["texto_suave"])
            return
        self.btn_otra.grid()
        if aviso:
            self.lbl.configure(text=aviso, text_color=PALETA["aviso_texto"])
            return
        inicio, fin = RANGOS_HORA[(self.sede, self.turno)]
        rango = " – ".join(formatear_hora(datetime.time(m // 60, m % 60), "9:00 AM") for m in (inicio, fin))
        momento = "Apertura" if self.turno == "AM" else "Cierre"
        hora = formatear_hora(self.hora, muestra)
        if fecha:
            hora = f"{fecha} {hora}"
        self.lbl.configure(text=f"{hora}\n{momento} en {SEDES[self.sede].lower()}: {rango}",
                           text_color=PALETA["acento_texto"])


class VistaPreviaPDF(ctk.CTkFrame):
    """Páginas renderizadas con zoom y desplazamiento. Con resaltable=True se marcan áreas arrastrando."""

    MARGEN = 18
    ZOOMS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)

    def __init__(self, master, mensaje="", resaltable=False, al_cambiar_resaltados=None):
        super().__init__(master, corner_radius=12, border_width=1)
        self.resaltable = resaltable
        self.al_cambiar_resaltados = al_cambiar_resaltados
        self.resaltados = []
        self.color_resaltado = COLORES_RESALTADO[0][1]
        self._mensaje = mensaje
        self._mensaje_es_aviso = False
        self._paginas = []
        self._tamanos = []
        self._escaladas = {}
        self._items = []   # por página: (id en el canvas, x, y, ancho, alto, px por punto)
        self._fotos = []
        self._zoom = 1.0
        self._arrastre = None
        self._redibujo_pendiente = None
        self._ancho_previo = 0

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=0, column=0, columnspan=2, sticky="ew", padx=(20, 14), pady=(12, 8))
        barra.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(barra, "VISTA PREVIA").grid(row=0, column=0, sticky="w")

        zoom = ctk.CTkFrame(barra, fg_color="transparent")
        zoom.grid(row=0, column=1, sticky="e")
        boton_secundario(zoom, text="−", width=30, height=28, font=fuente(14),
                         command=lambda: self._cambiar_zoom(-1)).pack(side="left")
        self._lbl_zoom = ctk.CTkLabel(zoom, text="100%", width=52, font=fuente(11),
                                      text_color=PALETA["texto_suave"])
        self._lbl_zoom.pack(side="left")
        boton_secundario(zoom, text="+", width=30, height=28, font=fuente(14),
                         command=lambda: self._cambiar_zoom(1)).pack(side="left")
        boton_secundario(zoom, text="Ajustar", width=70, height=28, font=fuente(11),
                         command=lambda: self._aplicar_zoom(1.0)).pack(side="left", padx=(8, 0))

        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, yscrollincrement=20, xscrollincrement=20,
                                bg=self._color("previa_fondo"))
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=(12, 0), pady=(0, 12))
        self._scroll_y = ctk.CTkScrollbar(self, command=self.canvas.yview)
        self._scroll_y.grid(row=1, column=1, sticky="ns", padx=(2, 6), pady=(0, 12))
        self._scroll_x = ctk.CTkScrollbar(self, orientation="horizontal", command=self.canvas.xview)
        self._scroll_x.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        self._scroll_x.grid_remove()
        self.canvas.configure(yscrollcommand=self._scroll_y.set, xscrollcommand=self._scroll_x.set)

        self.canvas.bind("<Configure>", self._al_redimensionar)
        self.canvas.bind_all("<MouseWheel>", self._rueda, add="+")
        self.canvas.bind("<Button-4>", self._rueda)
        self.canvas.bind("<Button-5>", self._rueda)
        if resaltable:
            self.canvas.bind("<ButtonPress-1>", self._iniciar_arrastre)
            self.canvas.bind("<B1-Motion>", self._mover_arrastre)
            self.canvas.bind("<ButtonRelease-1>", self._terminar_arrastre)
            self.canvas.bind("<Button-3>", self._quitar_en_punto)

    def _color(self, nombre):
        return self._apply_appearance_mode(PALETA[nombre])

    def _set_appearance_mode(self, mode_string):
        super()._set_appearance_mode(mode_string)
        if hasattr(self, "canvas"):
            self.canvas.configure(bg=self._color("previa_fondo"))
            self._redibujar()

    def mostrar_mensaje(self, texto, aviso=False):
        self._mensaje, self._mensaje_es_aviso = texto, aviso
        self._paginas, self._tamanos, self._escaladas = [], [], {}
        self._redibujar()

    def mostrar_paginas(self, imagenes, tamanos):
        self._paginas, self._tamanos, self._escaladas = imagenes, tamanos, {}
        self._redibujar()

    def deshacer(self):
        if self.resaltados:
            self._refrescar_paginas({self.resaltados.pop()["pagina"]})

    def quitar_resaltados(self):
        paginas = {r["pagina"] for r in self.resaltados}
        self.resaltados.clear()
        self._refrescar_paginas(paginas)

    def _refrescar_paginas(self, paginas):
        for i in paginas:
            if i < len(self._items):
                self._actualizar_pagina(i)
        if self.al_cambiar_resaltados:
            self.al_cambiar_resaltados()

    def _al_redimensionar(self, event):
        if event.width != self._ancho_previo or not self._paginas:
            self._ancho_previo = event.width
            if self._redibujo_pendiente:
                self.after_cancel(self._redibujo_pendiente)
            self._redibujo_pendiente = self.after(80, self._redibujar)

    def _redibujar(self):
        self._redibujo_pendiente = None
        self.canvas.delete("all")
        self._items, self._fotos = [], []
        ancho_canvas = max(self.canvas.winfo_width(), 1)

        if not self._paginas:
            alto_canvas = max(self.canvas.winfo_height(), 1)
            self.canvas.create_text(ancho_canvas / 2, alto_canvas / 2, text=self._mensaje, justify="center",
                                    width=max(ancho_canvas - 40, 50), font=("Segoe UI", 11),
                                    fill=self._color("aviso_texto" if self._mensaje_es_aviso else "texto_suave"))
            self.canvas.configure(scrollregion=(0, 0, ancho_canvas, alto_canvas), cursor="")
            self._scroll_x.grid_remove()
            return

        ancho_max_pt = max(w for w, _ in self._tamanos)
        escala = max(ancho_canvas - 2 * self.MARGEN, 100) / ancho_max_pt * self._zoom
        previas, self._escaladas = self._escaladas, {}
        y = self.MARGEN
        ancho_total = 0
        for i, (w_pt, h_pt) in enumerate(self._tamanos):
            w, h = max(1, round(w_pt * escala)), max(1, round(h_pt * escala))
            x = max(self.MARGEN, (ancho_canvas - w) // 2)
            if (i, w, h) in previas:
                self._escaladas[(i, w, h)] = previas[(i, w, h)]
            self.canvas.create_rectangle(x + 3, y + 3, x + w + 3, y + h + 3,
                                         fill=self._color("previa_sombra"), outline="")
            foto = ImageTk.PhotoImage(self._componer(i, w, h, escala))
            item = self.canvas.create_image(x, y, image=foto, anchor="nw")
            self._fotos.append(foto)
            self._items.append((item, x, y, w, h, escala))
            y += h + self.MARGEN
            ancho_total = max(ancho_total, x + w + self.MARGEN)

        self.canvas.configure(scrollregion=(0, 0, max(ancho_total, ancho_canvas), y),
                              cursor="crosshair" if self.resaltable else "")
        if ancho_total > ancho_canvas + 1:
            self._scroll_x.grid()
        else:
            self._scroll_x.grid_remove()
            self.canvas.xview_moveto(0)
        self._lbl_zoom.configure(text=f"{round(self._zoom * 100)}%")

    def _componer(self, i, w, h, escala):
        base = self._escaladas.get((i, w, h))
        if base is None:
            base = self._paginas[i].resize((w, h), Image.LANCZOS)
            self._escaladas[(i, w, h)] = base
        propios = [r for r in self.resaltados if r["pagina"] == i]
        if not propios:
            return base
        img = base.copy()
        for r in propios:
            caja = (max(0, round(r["x0"] * escala)), max(0, round(r["top"] * escala)),
                    min(w, round(r["x1"] * escala)), min(h, round(r["bottom"] * escala)))
            if caja[2] <= caja[0] or caja[3] <= caja[1]:
                continue
            zona = img.crop(caja)
            img.paste(ImageChops.multiply(zona, Image.new("RGB", zona.size, r["color"])), caja[:2])
        return img

    def _actualizar_pagina(self, i):
        item, _, _, w, h, escala = self._items[i]
        foto = ImageTk.PhotoImage(self._componer(i, w, h, escala))
        self._fotos[i] = foto
        self.canvas.itemconfigure(item, image=foto)

    def _cambiar_zoom(self, paso):
        actual = min(range(len(self.ZOOMS)), key=lambda k: abs(self.ZOOMS[k] - self._zoom))
        self._aplicar_zoom(self.ZOOMS[min(max(actual + paso, 0), len(self.ZOOMS) - 1)])

    def _aplicar_zoom(self, zoom):
        if zoom == self._zoom:
            return
        fx, fy = self.canvas.xview()[0], self.canvas.yview()[0]
        self._zoom = zoom
        self._redibujar()
        self.canvas.xview_moveto(fx)
        self.canvas.yview_moveto(fy)

    def _rueda(self, event):
        # En Windows la rueda puede llegar al widget con foco: se decide por la posición del puntero.
        try:
            if self.winfo_containing(event.x_root, event.y_root) is not self.canvas:
                return
        except (KeyError, tk.TclError):
            return
        hacia_arriba = event.num == 4 or getattr(event, "delta", 0) > 0
        paso = -1 if hacia_arriba else 1
        if event.state & 0x0004:
            self._cambiar_zoom(-paso)
        else:
            self.canvas.yview_scroll(paso * 3, "units")
        return "break"

    def _pagina_en(self, cx, cy):
        for i, (_, x, y, w, h, _) in enumerate(self._items):
            if x <= cx <= x + w and y <= cy <= y + h:
                return i
        return None

    def _limitar(self, i, cx, cy):
        _, x, y, w, h, _ = self._items[i]
        return min(max(cx, x), x + w), min(max(cy, y), y + h)

    def _iniciar_arrastre(self, event):
        cx, cy = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        i = self._pagina_en(cx, cy)
        self._arrastre = None
        if i is not None:
            rect = self.canvas.create_rectangle(cx, cy, cx, cy, outline="#374151", dash=(4, 3), width=2)
            self._arrastre = {"pagina": i, "x": cx, "y": cy, "rect": rect}

    def _mover_arrastre(self, event):
        if self._arrastre:
            cx, cy = self._limitar(self._arrastre["pagina"],
                                   self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
            self.canvas.coords(self._arrastre["rect"], self._arrastre["x"], self._arrastre["y"], cx, cy)

    def _terminar_arrastre(self, event):
        arrastre, self._arrastre = self._arrastre, None
        if not arrastre:
            return
        self.canvas.delete(arrastre["rect"])
        i = arrastre["pagina"]
        _, x, y, _, _, escala = self._items[i]
        cx, cy = self._limitar(i, self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        x0, x1 = sorted((arrastre["x"], cx))
        y0, y1 = sorted((arrastre["y"], cy))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return  # fue un clic, no un arrastre
        self.resaltados.append({
            "pagina": i, "color": self.color_resaltado,
            "x0": (x0 - x) / escala, "top": (y0 - y) / escala,
            "x1": (x1 - x) / escala, "bottom": (y1 - y) / escala,
        })
        self._refrescar_paginas({i})

    def _quitar_en_punto(self, event):
        cx, cy = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        i = self._pagina_en(cx, cy)
        if i is None:
            return
        _, x, y, _, _, escala = self._items[i]
        px, py = (cx - x) / escala, (cy - y) / escala
        for r in reversed(self.resaltados):
            if r["pagina"] == i and r["x0"] <= px <= r["x1"] and r["top"] <= py <= r["bottom"]:
                self.resaltados.remove(r)
                self._refrescar_paginas({i})
                return


class VistaExistencia(ctk.CTkFrame):
    MENSAJE_SIN_PDF = "Selecciona el PDF de Existencia de Textos para ver la vista previa."

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.ruta_cargada = ""
        self.libros = []
        self.diferencias = {}
        self.botones = {}
        self.frames = {}
        self.turno = "AM" if datetime.datetime.now().hour < 13 else "PM"
        self._panel_visible = False
        self._previa_pendiente = None

        self.grid_rowconfigure(0, weight=1)
        self.form = ctk.CTkScrollableFrame(self, corner_radius=0, fg_color="transparent")
        self.form.grid(row=0, column=0, sticky="nsew")
        self.form.grid_columnconfigure(0, weight=1)
        self.previa = VistaPreviaPDF(self, mensaje=self.MENSAJE_SIN_PDF)

        self._construir_formulario()
        self.elegir_turno(self.turno)
        self._aplicar_marcar()
        self._mostrar_panel(CONFIG["vista_previa_abierta"], guardar=False)

    def _construir_formulario(self):
        f = self.form

        cabecera = ctk.CTkFrame(f, fg_color="transparent")
        cabecera.grid(row=0, column=0, sticky="ew", padx=32, pady=(32, 20))
        cabecera.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(cabecera, text="Existencia de Textos", font=fuente(22, True)).grid(
            row=0, column=0, sticky="w")
        subtitulo = ctk.CTkLabel(
            cabecera, text="Selecciona el archivo fuente, marca las diferencias por libro y genera el PDF firmado.",
            font=fuente(12), text_color=PALETA["texto_suave"], justify="left")
        subtitulo.grid(row=1, column=0, sticky="w", pady=(2, 0))
        ajustar_al_ancho(subtitulo, cabecera, margen=200)
        self.btn_previa = boton_secundario(cabecera, text="Vista previa", width=170, height=34,
                                           command=lambda: self._mostrar_panel(not self._panel_visible))
        self.btn_previa.grid(row=0, column=1, rowspan=2, sticky="e", padx=(16, 0))

        card_pdf = tarjeta(f)
        card_pdf.grid(row=1, column=0, sticky="ew", padx=32, pady=(0, 14))
        card_pdf.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(card_pdf, "ARCHIVO FUENTE").grid(row=0, column=0, columnspan=2, sticky="w",
                                                          padx=20, pady=(16, 6))
        self.entry_pdf = ctk.CTkEntry(card_pdf, placeholder_text="Ruta del archivo PDF…", height=40, corner_radius=8)
        self.entry_pdf.grid(row=1, column=0, sticky="ew", padx=(20, 8), pady=(0, 14))
        self.entry_pdf.bind("<Return>", lambda e: self.cargar_libros())
        ctk.CTkButton(card_pdf, text="Buscar", width=110, height=40, corner_radius=8,
                      command=self.elegir_pdf).grid(row=1, column=1, padx=(0, 20), pady=(0, 14))
        modo = ctk.CTkFrame(card_pdf, fg_color="transparent")
        modo.grid(row=2, column=0, columnspan=2, sticky="ew", padx=20, pady=(0, 16))
        self.marcar_var = ctk.BooleanVar(master=self, value=CONFIG["marcar_y_firmar"])
        ctk.CTkSwitch(modo, text="Marcar libros y firmar", variable=self.marcar_var, font=fuente(12),
                      command=self._cambiar_marcar).pack(side="left")
        self.lbl_modo = ctk.CTkLabel(modo, text="", font=fuente(11), text_color=PALETA["texto_suave"])
        self.lbl_modo.pack(side="left", padx=(14, 0))

        card_libros = self.card_libros = tarjeta(f)
        card_libros.grid(row=2, column=0, sticky="ew", padx=32, pady=(0, 14))
        card_libros.grid_columnconfigure(0, weight=1)
        cab_libros = ctk.CTkFrame(card_libros, fg_color="transparent")
        cab_libros.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        cab_libros.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(cab_libros, "LIBROS").grid(row=0, column=0, sticky="w")
        self.lbl_count = ctk.CTkLabel(cab_libros, text="Sin cargar", font=fuente(11),
                                      text_color=PALETA["texto_suave"])
        self.lbl_count.grid(row=0, column=1, padx=12)
        boton_secundario(cab_libros, text="Recargar", width=100, height=30, corner_radius=8,
                         command=self.cargar_libros).grid(row=0, column=2)
        ayuda = ctk.CTkLabel(
            cab_libros, text="Clic en un libro para ingresar la diferencia  ( negativo = faltante · positivo = sobrante"
                             " · Enter guarda · Esc cancela · vacío o 0 la quita )",
            font=fuente(10), text_color=PALETA["texto_suave"], justify="left")
        ayuda.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ajustar_al_ancho(ayuda, cab_libros)
        self.frame_libros = ctk.CTkFrame(card_libros, fg_color="transparent")
        self.frame_libros.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 16))
        for col in range(3):
            self.frame_libros.grid_columnconfigure(col, weight=1, uniform="libros")
        self._mostrar_sin_libros("Elige un PDF para ver sus libros.")

        card_turno = tarjeta(f)
        card_turno.grid(row=3, column=0, sticky="ew", padx=32, pady=(0, 14))
        etiqueta_seccion(card_turno, "TURNO").grid(row=0, column=0, sticky="w", padx=20, pady=(16, 10))
        botones_turno = ctk.CTkFrame(card_turno, fg_color="transparent")
        botones_turno.grid(row=1, column=0, sticky="w", padx=20, pady=(0, 10))
        self.btn_am = ctk.CTkButton(botones_turno, text="AM", width=110, height=44, corner_radius=8,
                                    font=fuente(15, True), command=lambda: self.elegir_turno("AM"))
        self.btn_am.pack(side="left", padx=(0, 8))
        self.btn_pm = ctk.CTkButton(botones_turno, text="PM", width=110, height=44, corner_radius=8,
                                    font=fuente(15, True), command=lambda: self.elegir_turno("PM"))
        self.btn_pm.pack(side="left")
        self.lbl_nombre = ctk.CTkLabel(card_turno, text="", font=fuente(11), text_color=PALETA["texto_suave"])
        self.lbl_nombre.grid(row=2, column=0, sticky="w", padx=20, pady=(0, 16))
        card_turno.grid_columnconfigure(0, weight=1)
        ctk.CTkFrame(card_turno, height=1, fg_color=PALETA["borde"]).grid(row=3, column=0, sticky="ew", padx=20)
        etiqueta_seccion(card_turno, "HORA EN EL PDF").grid(row=4, column=0, sticky="w", padx=20, pady=(16, 10))
        self.selector_hora = SelectorHora(card_turno, "sede_hora", self.turno, self._hora_cambiada,
                                          "Se mantiene la hora original del PDF.")
        self.selector_hora.grid(row=5, column=0, sticky="ew", padx=20, pady=(0, 16))

        card_opciones = self.card_opciones = tarjeta(f)
        card_opciones.grid(row=4, column=0, sticky="ew", padx=32, pady=(0, 14))
        card_opciones.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(card_opciones, "PERFIL").grid(row=0, column=0, sticky="w", padx=20, pady=(16, 6))
        self.app.crear_selector_perfil(card_opciones).grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 16))
        ctk.CTkFrame(card_opciones, height=1, fg_color=PALETA["borde"]).grid(row=2, column=0, sticky="ew", padx=20)
        etiqueta_seccion(card_opciones, "COMENTARIOS").grid(row=3, column=0, sticky="w", padx=20, pady=(16, 6))
        self.txt_comentarios = ctk.CTkTextbox(card_opciones, height=90, corner_radius=8, wrap="word")
        self.txt_comentarios.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 20))
        self.txt_comentarios.bind("<KeyRelease>", lambda e: self.programar_vista_previa())

        pie = ctk.CTkFrame(f, fg_color="transparent")
        pie.grid(row=5, column=0, sticky="ew", padx=32, pady=(4, 40))
        pie.grid_columnconfigure(0, weight=1)
        self.lbl_estado = ctk.CTkLabel(pie, text="", font=fuente(12), text_color=PALETA["acento_texto"])
        self.lbl_estado.grid(row=0, column=0, sticky="e", padx=(0, 10))
        self.btn_abrir = boton_secundario(pie, text="Abrir PDF", width=100, height=36)
        self.btn_abrir.grid(row=0, column=1, padx=(0, 12))
        self.btn_abrir.grid_remove()
        boton_secundario(pie, text="Imprimir", font=fuente(15, True), width=130, height=52, corner_radius=12,
                         command=self.imprimir).grid(row=0, column=2, padx=(0, 10))
        ctk.CTkButton(pie, text="  Generar PDF  →", font=fuente(15, True), height=52, corner_radius=12,
                      command=self.generar).grid(row=0, column=3)

    def _mostrar_panel(self, visible, guardar=True):
        self._panel_visible = visible
        if visible:
            self.grid_columnconfigure(0, weight=3, uniform="columnas")
            self.grid_columnconfigure(1, weight=2, uniform="columnas")
            self.previa.grid(row=0, column=1, sticky="nsew", padx=(0, 24), pady=24)
            self.btn_previa.configure(text="Ocultar vista previa", fg_color=PALETA["acento_suave"],
                                      hover_color=PALETA["acento_suave"], text_color=PALETA["acento_texto"],
                                      border_width=0)
            self.programar_vista_previa(0)
        else:
            self.previa.grid_remove()
            self.grid_columnconfigure(0, weight=1, uniform="")
            self.grid_columnconfigure(1, weight=0, uniform="")
            self.btn_previa.configure(text="Vista previa", fg_color="transparent",
                                      hover_color=PALETA["hover_suave"], text_color=PALETA["texto"], border_width=1)
        if guardar:
            guardar_config(vista_previa_abierta=visible)

    def elegir_pdf(self):
        ruta = self.app.pedir_pdf("Seleccionar Existencia de Textos")
        if ruta:
            self.entry_pdf.delete(0, "end")
            self.entry_pdf.insert(0, ruta)
            self.cargar_libros()

    def _mostrar_sin_libros(self, texto):
        ctk.CTkLabel(self.frame_libros, text=texto, font=fuente(11), text_color=PALETA["texto_suave"]).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=4)

    def cargar_libros(self):
        ruta = self.entry_pdf.get().strip()
        if not ruta:
            self.app.avisar("Seleccione un PDF primero")
            return
        try:
            libros = analizar_existencia(ruta)["filas"]
        except Exception as e:
            self.app.mostrar_error("No se pudo leer el PDF", e)
            return

        self.ruta_cargada = ruta
        self.libros = libros
        self.diferencias.clear()
        self.botones.clear()
        self.frames.clear()
        for widget in self.frame_libros.winfo_children():
            widget.destroy()
        if not libros:
            self._mostrar_sin_libros("No se encontraron libros con código ERP en este PDF.")

        for i, libro in enumerate(libros):
            frame = ctk.CTkFrame(self.frame_libros, fg_color="transparent")
            frame.grid(row=i // 3, column=i % 3, padx=5, pady=5, sticky="ew")
            btn = ctk.CTkButton(frame, text=libro["descripcion"], height=36, corner_radius=8, font=fuente(11),
                                command=lambda l=libro: self.editar_diferencia(l))
            btn.pack(fill="x")
            self.botones[libro["erp"]] = btn
            self.frames[libro["erp"]] = frame
            self._pintar_libro(libro)
        self._actualizar_contador()
        self._mostrar_hora()
        self.programar_vista_previa(0)

    def _pintar_libro(self, libro):
        valor = self.diferencias.get(libro["erp"], 0)
        btn = self.botones[libro["erp"]]
        if valor == 0:
            btn.configure(text=libro["descripcion"], fg_color="transparent", hover_color=PALETA["hover_suave"],
                          text_color=PALETA["texto"], border_width=1)
        elif valor < 0:
            btn.configure(text=f"{libro['descripcion']}  ·  {valor}", fg_color=PALETA["peligro_fondo"],
                          hover_color=PALETA["peligro_fondo"], text_color=PALETA["peligro_texto"], border_width=0)
        else:
            btn.configure(text=f"{libro['descripcion']}  ·  +{valor}", fg_color=PALETA["acento_suave"],
                          hover_color=PALETA["acento_suave"], text_color=PALETA["acento_texto"], border_width=0)

    def _actualizar_contador(self):
        if self.libros:
            texto = f"{len(self.libros)} libros · {len(self.diferencias)} con diferencia"
        else:
            texto = "Sin cargar"
        self.lbl_count.configure(text=texto)

    def editar_diferencia(self, libro):
        erp = libro["erp"]
        frame = self.frames[erp]
        for widget in frame.winfo_children():
            if isinstance(widget, ctk.CTkEntry):
                widget.focus_set()
                return

        entry = ctk.CTkEntry(frame, width=90, height=30, corner_radius=6, justify="center",
                             placeholder_text="ej: -2 / +3", font=fuente(11))
        entry.pack(pady=(4, 0))
        if erp in self.diferencias:
            entry.insert(0, f"{self.diferencias[erp]:+d}")

        def guardar(event=None):
            if not entry.winfo_exists():
                return
            texto = entry.get().strip()
            try:
                valor = int(texto) if texto else 0
            except ValueError:
                entry.configure(border_color=PALETA["peligro"])
                return
            if valor:
                self.diferencias[erp] = valor
            else:
                self.diferencias.pop(erp, None)
            entry.destroy()
            self._pintar_libro(libro)
            self._actualizar_contador()
            self.programar_vista_previa()

        def cancelar(event=None):
            entry.destroy()

        entry.bind("<Return>", guardar)
        entry.bind("<KP_Enter>", guardar)
        entry.bind("<FocusOut>", guardar)
        entry.bind("<Escape>", cancelar)
        entry.focus()

    def elegir_turno(self, turno):
        self.turno = turno
        for boton, valor in ((self.btn_am, "AM"), (self.btn_pm, "PM")):
            pintar_opcion(boton, valor == turno)
        self.lbl_nombre.configure(text=nombre_reporte_existencia(turno))
        self.selector_hora.cambiar_turno(turno)

    def _cambiar_marcar(self):
        guardar_config(marcar_y_firmar=self.marcar_var.get())
        self._aplicar_marcar()
        self.programar_vista_previa(0)

    def _aplicar_marcar(self):
        """Sin marcar, los libros, el perfil y los comentarios no se usan: se ocultan."""
        if self.marcar_var.get():
            self.card_libros.grid()
            self.card_opciones.grid()
            self.lbl_modo.configure(text="")
        else:
            self.card_libros.grid_remove()
            self.card_opciones.grid_remove()
            self.lbl_modo.configure(text="Apagado: solo se cambia la hora del PDF.")

    def _hora_cambiada(self):
        self._mostrar_hora()
        self.programar_vista_previa()

    def _ubicacion_hora(self):
        if not self.ruta_cargada:
            return None
        try:
            return analizar_existencia(self.ruta_cargada)["hora"]
        except Exception:
            return None

    def _mostrar_hora(self):
        ubicacion = self._ubicacion_hora()
        aviso = None
        if self.ruta_cargada and ubicacion is None:
            aviso = "No se encontró la hora (Date: …) en la cabecera de este PDF."
        self.selector_hora.mostrar(ubicacion["texto"] if ubicacion else "10:13 AM", aviso=aviso)

    def programar_vista_previa(self, demora=400):
        if not self._panel_visible:
            return
        if self._previa_pendiente:
            self.after_cancel(self._previa_pendiente)
        self._previa_pendiente = self.after(demora, self._pedir_vista_previa)

    def _pedir_vista_previa(self):
        self._previa_pendiente = None
        if not self.ruta_cargada:
            self.previa.mostrar_mensaje(self.MENSAJE_SIN_PDF)
            return
        ruta, diferencias = self.ruta_cargada, dict(self.diferencias)
        hora, marcar = self.selector_hora.hora, self.marcar_var.get()
        perfil = self.app.perfil_actual()
        comentario = self.txt_comentarios.get("1.0", "end").strip()
        self.app.renderizador.solicitar(
            "existencia",
            lambda: renderizar_pdf(construir_existencia(ruta, diferencias, perfil, comentario, hora, marcar),
                                   ESCALA_PREVIA),
            self._recibir_vista_previa)

    def _recibir_vista_previa(self, resultado, error):
        if error:
            self.previa.mostrar_mensaje(f"No se pudo generar la vista previa:\n{error}", aviso=True)
        else:
            self.previa.mostrar_paginas(*resultado)

    def _construir_pdf(self):
        """Valida el formulario y devuelve el PDF en bytes, o None si falta algo."""
        if not self.ruta_cargada:
            self.app.avisar("Seleccione un PDF")
            return None
        if self.entry_pdf.get().strip() != self.ruta_cargada:
            self.app.avisar("La ruta cambió: presiona Enter o Recargar para cargar los libros del nuevo PDF.")
            return None
        hora, marcar = self.selector_hora.hora, self.marcar_var.get()
        perfil = self.app.perfil_actual()
        if marcar and perfil not in PERFILES:
            self.app.avisar("Seleccione un perfil valido")
            return None
        if not marcar and not hora:
            self.app.avisar("No hay nada que cambiar: elige Centro o Módulo, o activa «Marcar libros y firmar».")
            return None
        if hora and self._ubicacion_hora() is None:
            self.app.avisar("No se encontró la hora en la cabecera del PDF. Elige «Sin cambio» para generarlo "
                            "con la hora original.")
            return None
        comentario = self.txt_comentarios.get("1.0", "end").strip()
        try:
            return construir_existencia(self.ruta_cargada, self.diferencias, perfil, comentario, hora, marcar)
        except Exception as e:
            self.app.mostrar_error("No se pudo generar el PDF", e)
            return None

    def generar(self):
        datos = self._construir_pdf()
        if datos is None:
            return
        destino = self.app.pedir_destino(nombre_reporte_existencia(self.turno), "Guardar reporte como")
        if destino:
            self.app.guardar_pdf(datos, destino, self.lbl_estado, self.btn_abrir)

    def imprimir(self):
        datos = self._construir_pdf()
        if datos is not None:
            self.app.imprimir(datos, nombre_reporte_existencia(self.turno), self.lbl_estado, self.btn_abrir)


class VistaCaja(ctk.CTkFrame):
    MENSAJE_SIN_PDF = "Selecciona un Reporte de Caja para ver la vista previa y resaltar."

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.ruta_cargada = ""
        self._datos = None
        self._previa_pendiente = None
        self._muestras = {}

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.controles = ctk.CTkScrollableFrame(self, width=360, corner_radius=0, fg_color="transparent")
        self.controles.grid(row=0, column=0, sticky="nsew")
        self.controles.grid_columnconfigure(0, weight=1)
        self.previa = VistaPreviaPDF(self, mensaje=self.MENSAJE_SIN_PDF, resaltable=True,
                                     al_cambiar_resaltados=self._actualizar_resaltados)
        self.previa.grid(row=0, column=1, sticky="nsew", padx=(4, 24), pady=(24, 24))

        self._construir_controles()
        self._mostrar_hora()

    def _construir_controles(self):
        c = self.controles
        ctk.CTkLabel(c, text="Reporte de Caja", font=fuente(22, True)).grid(
            row=0, column=0, sticky="w", padx=(32, 8), pady=(24, 2))
        ctk.CTkLabel(c, text="Selecciona el Reporte de Caja Detallado, resalta lo que haga falta y fírmalo.",
                     font=fuente(12), text_color=PALETA["texto_suave"], wraplength=320, justify="left").grid(
            row=1, column=0, sticky="w", padx=(32, 8), pady=(0, 16))

        card_pdf = tarjeta(c)
        card_pdf.grid(row=2, column=0, sticky="ew", padx=(32, 8), pady=(0, 10))
        card_pdf.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(card_pdf, "ARCHIVO FUENTE").grid(row=0, column=0, columnspan=2, sticky="w",
                                                          padx=20, pady=(16, 6))
        self.entry_pdf = ctk.CTkEntry(card_pdf, placeholder_text="Ruta del Reporte de Caja…", height=40,
                                      corner_radius=8)
        self.entry_pdf.grid(row=1, column=0, sticky="ew", padx=(20, 8), pady=(0, 16))
        self.entry_pdf.bind("<Return>", lambda e: self.cargar())
        ctk.CTkButton(card_pdf, text="Buscar", width=90, height=40, corner_radius=8,
                      command=self.elegir_pdf).grid(row=1, column=1, padx=(0, 20), pady=(0, 16))

        card_hora = tarjeta(c)
        card_hora.grid(row=3, column=0, sticky="ew", padx=(32, 8), pady=(0, 10))
        card_hora.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(card_hora, "FECHA Y HORA DEL CIERRE").grid(row=0, column=0, sticky="w", padx=20,
                                                                    pady=(16, 10))
        self.selector_hora = SelectorHora(card_hora, "sede_caja", "PM", self._hora_cambiada,
                                          "Se mantiene la fecha y hora original del PDF.", ancho_boton=80)
        self.selector_hora.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 16))

        card_resaltar = tarjeta(c)
        card_resaltar.grid(row=4, column=0, sticky="ew", padx=(32, 8), pady=(0, 10))
        self._construir_resaltado(card_resaltar)

        card_perfil = tarjeta(c)
        card_perfil.grid(row=5, column=0, sticky="ew", padx=(32, 8), pady=(0, 10))
        card_perfil.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(card_perfil, "PERFIL").grid(row=0, column=0, sticky="w", padx=20, pady=(16, 6))
        self.app.crear_selector_perfil(card_perfil).grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 16))
        ctk.CTkFrame(card_perfil, height=1, fg_color=PALETA["borde"]).grid(row=2, column=0, sticky="ew", padx=20)
        etiqueta_seccion(card_perfil, "COMENTARIOS").grid(row=3, column=0, sticky="w", padx=20, pady=(16, 6))
        self.txt_comentarios = ctk.CTkTextbox(card_perfil, height=80, corner_radius=8, wrap="word")
        self.txt_comentarios.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 20))
        self.txt_comentarios.bind("<KeyRelease>", lambda e: self.programar_vista_previa())

        ctk.CTkButton(c, text="  Firmar y guardar  →", font=fuente(15, True), height=52, corner_radius=12,
                      command=self.generar).grid(row=6, column=0, sticky="ew", padx=(32, 8), pady=(4, 0))
        self.lbl_estado = ctk.CTkLabel(c, text="", font=fuente(12), text_color=PALETA["acento_texto"],
                                       wraplength=320, justify="left")
        self.lbl_estado.grid(row=7, column=0, sticky="w", padx=(32, 8), pady=(8, 0))
        self.btn_abrir = boton_secundario(c, text="Abrir PDF", width=100, height=32)
        self.btn_abrir.grid(row=8, column=0, sticky="w", padx=(32, 8), pady=(6, 32))
        self.btn_abrir.grid_remove()

    def _construir_resaltado(self, card):
        card.grid_columnconfigure(0, weight=1)
        cabecera = ctk.CTkFrame(card, fg_color="transparent")
        cabecera.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        cabecera.grid_columnconfigure(0, weight=1)
        etiqueta_seccion(cabecera, "RESALTAR").grid(row=0, column=0, sticky="w")
        self.lbl_resaltados = ctk.CTkLabel(cabecera, text="", font=fuente(11), text_color=PALETA["texto_suave"])
        self.lbl_resaltados.grid(row=0, column=1, sticky="e")

        muestras = ctk.CTkFrame(card, fg_color="transparent")
        muestras.grid(row=1, column=0, sticky="w", padx=17, pady=(0, 10))
        for _, color in COLORES_RESALTADO:
            muestra = ctk.CTkButton(muestras, text="", width=30, height=30, corner_radius=15, fg_color=color,
                                    hover_color=color, border_color=PALETA["texto"],
                                    command=lambda c=color: self.elegir_color(c))
            muestra.pack(side="left", padx=3)
            self._muestras[color] = muestra

        acciones = ctk.CTkFrame(card, fg_color="transparent")
        acciones.grid(row=2, column=0, sticky="w", padx=20, pady=(0, 8))
        boton_secundario(acciones, text="Deshacer", width=92, height=30, font=fuente(11),
                         command=self.previa.deshacer).pack(side="left", padx=(0, 8))
        boton_secundario(acciones, text="Quitar todos", width=104, height=30, font=fuente(11),
                         command=self.previa.quitar_resaltados).pack(side="left")

        ayuda = ctk.CTkLabel(card, text="Arrastra sobre la página para resaltar. Clic derecho sobre un resaltado "
                                        "lo quita; Ctrl+Z deshace el último.",
                             font=fuente(11), text_color=PALETA["texto_suave"], justify="left")
        ayuda.grid(row=3, column=0, sticky="w", padx=20, pady=(0, 14))
        ajustar_al_ancho(ayuda, card, margen=44)
        self.elegir_color(self.previa.color_resaltado)

    def elegir_color(self, color):
        self.previa.color_resaltado = color
        for valor, muestra in self._muestras.items():
            muestra.configure(border_width=3 if valor == color else 0)

    def _actualizar_resaltados(self):
        n = len(self.previa.resaltados)
        self.lbl_resaltados.configure(text=f"{n} resaltado{'s' if n != 1 else ''}" if n else "")

    def _hora_cambiada(self):
        self._mostrar_hora()
        self.programar_vista_previa()

    @staticmethod
    def _aviso_hora(datos):
        ubicacion = next((u for u in datos["horas"] if u), None)
        if ubicacion is None or ubicacion["fecha"] is None:
            return "No se encontró la fecha y hora (Date: …) en la cabecera de este PDF."
        if not datos["fecha"]:
            return "No se encontró el día de las transacciones (Del … al …) en este PDF."
        return None

    def _mostrar_hora(self):
        # self._datos llega con la vista previa: así el PDF no se analiza en el hilo de la interfaz.
        datos = self._datos
        if datos is None:
            self.selector_hora.mostrar()
            return
        aviso = self._aviso_hora(datos)
        ubicacion = next((u for u in datos["horas"] if u), None)
        self.selector_hora.mostrar(ubicacion["texto"] if ubicacion else "10:13 AM", fecha=datos["fecha"],
                                   aviso=aviso)

    def elegir_pdf(self):
        ruta = self.app.pedir_pdf("Seleccionar Reporte de Caja")
        if ruta:
            self.entry_pdf.delete(0, "end")
            self.entry_pdf.insert(0, ruta)
            self.cargar()

    def cargar(self):
        ruta = self.entry_pdf.get().strip()
        if not ruta:
            self.app.avisar("Seleccione un PDF primero")
            return
        self.ruta_cargada = ruta
        self._datos = None
        self._mostrar_hora()
        self.previa.resaltados.clear()
        self._actualizar_resaltados()
        self.previa.mostrar_mensaje("Generando vista previa…")
        self.programar_vista_previa(0)

    def programar_vista_previa(self, demora=400):
        if self._previa_pendiente:
            self.after_cancel(self._previa_pendiente)
        self._previa_pendiente = self.after(demora, self._pedir_vista_previa)

    def _pedir_vista_previa(self):
        self._previa_pendiente = None
        if not self.ruta_cargada:
            return
        ruta, perfil, hora = self.ruta_cargada, self.app.perfil_actual(), self.selector_hora.hora
        comentario = self.txt_comentarios.get("1.0", "end").strip()
        # Los resaltados se componen sobre la imagen en la vista previa; acá no hace falta dibujarlos.
        self.app.renderizador.solicitar(
            "caja",
            lambda: (renderizar_pdf(construir_caja(ruta, perfil, comentario, hora=hora), ESCALA_PREVIA),
                     analizar_caja(ruta)),
            self._recibir_vista_previa)

    def _recibir_vista_previa(self, resultado, error):
        if error:
            self.previa.mostrar_mensaje(f"No se pudo generar la vista previa:\n{error}", aviso=True)
            return
        paginas, self._datos = resultado
        self.previa.mostrar_paginas(*paginas)
        self._mostrar_hora()

    def _construir_pdf(self):
        """Valida el formulario y devuelve el PDF en bytes, o None si falta algo."""
        if not self.ruta_cargada:
            self.app.avisar("Seleccione un PDF")
            return None
        if self.entry_pdf.get().strip() != self.ruta_cargada:
            self.app.avisar("La ruta cambió: presiona Enter para cargar el nuevo PDF antes de firmarlo.")
            return None
        perfil = self.app.perfil_actual()
        if perfil not in PERFILES:
            self.app.avisar("Seleccione un perfil valido")
            return None
        hora = self.selector_hora.hora
        comentario = self.txt_comentarios.get("1.0", "end").strip()
        try:
            aviso = self._aviso_hora(analizar_caja(self.ruta_cargada)) if hora else None
            if aviso:
                self.app.avisar(f"{aviso} Elige «Sin cambio» para firmarlo con la fecha y hora originales.")
                return None
            return construir_caja(self.ruta_cargada, perfil, comentario, self.previa.resaltados, hora)
        except Exception as e:
            self.app.mostrar_error("No se pudo generar el PDF", e)
            return None

    def generar(self):
        datos = self._construir_pdf()
        if datos is None:
            return
        iniciales = obtener_iniciales(PERFILES[self.app.perfil_actual()]["nombre"])
        nombre = f"{iniciales} - {datetime.datetime.now():%Y%m%d}.pdf"
        destino = self.app.pedir_destino(nombre, "Guardar reporte de caja como")
        if destino:
            self.app.guardar_pdf(datos, destino, self.lbl_estado, self.btn_abrir)


class App:
    def __init__(self, ventana):
        self.ventana = ventana
        self.menus_perfil = []
        self.vista_actual = None
        self._impresiones = 0
        ventana.title("Sistema Control de Stock")
        ventana.geometry("1180x820")
        ventana.minsize(1000, 640)
        self._poner_icono()
        ventana.grid_columnconfigure(1, weight=1)
        ventana.grid_rowconfigure(0, weight=1)

        self.renderizador = RenderizadorPDF(ventana)
        self.perfil_var = ctk.StringVar(master=ventana, value=self._opcion_de(CONFIG["ultimo_perfil"]))
        self.vistas = {"existencia": VistaExistencia(ventana, self), "caja": VistaCaja(ventana, self)}
        self._construir_sidebar()
        self.perfil_var.trace_add("write", self._perfil_cambiado)
        self.mostrar_vista("existencia")

        ventana.protocol("WM_DELETE_WINDOW", self.cerrar)
        ventana.bind("<Control-z>", self._deshacer)
        ventana.bind("<Control-Z>", self._deshacer)

    def cerrar(self):
        self.renderizador.detener()
        self.ventana.destroy()

    def _poner_icono(self):
        ruta_ico = ruta_recurso("Icono.ico")
        ruta_png = ruta_recurso("Icono.png")
        try:
            if os.path.exists(ruta_ico):
                self.ventana.iconbitmap(ruta_ico)
            elif os.path.exists(ruta_png):
                self._icono = ImageTk.PhotoImage(Image.open(ruta_png).resize((64, 64)))
                self.ventana.wm_iconphoto(True, self._icono)
        except Exception:
            pass

    def _construir_sidebar(self):
        sidebar = ctk.CTkFrame(self.ventana, width=220, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(6, weight=1)
        ctk.CTkFrame(sidebar, width=1, corner_radius=0, fg_color=PALETA["borde"]).grid(
            row=0, column=1, rowspan=9, sticky="ns")

        ruta_png = ruta_recurso("Icono.png")
        logo = None
        if os.path.exists(ruta_png):
            try:
                img = Image.open(ruta_png).resize((52, 52))
                logo = ctk.CTkLabel(sidebar, image=ctk.CTkImage(light_image=img, dark_image=img, size=(52, 52)),
                                    text="")
            except Exception:
                logo = None
        if logo is None:
            logo = ctk.CTkLabel(sidebar, text="📦", font=fuente(34))
        logo.grid(row=0, column=0, pady=(28, 4), padx=24)

        ctk.CTkLabel(sidebar, text="Stock\nControl", font=fuente(18, True), justify="center").grid(
            row=1, column=0, padx=24, pady=(0, 24))
        ctk.CTkFrame(sidebar, height=1, fg_color=PALETA["borde"]).grid(row=2, column=0, sticky="ew", padx=16,
                                                                       pady=(0, 10))

        self.botones_nav = {}
        entradas = [
            ("existencia", "📄", "Existencia Textos", lambda: self.mostrar_vista("existencia")),
            ("caja",       "💵", "Reporte Caja",      lambda: self.mostrar_vista("caja")),
            ("perfiles",   "⚙️", "Perfiles",          self.abrir_perfiles),
        ]
        for fila, (clave, icono, texto, comando) in enumerate(entradas, start=3):
            boton = ctk.CTkButton(sidebar, text=f"  {icono}  {texto}", anchor="w", fg_color="transparent",
                                  text_color=PALETA["texto"], hover_color=PALETA["hover_suave"],
                                  corner_radius=8, height=40, font=fuente(13), command=comando)
            boton.grid(row=fila, column=0, padx=12, pady=2, sticky="ew")
            self.botones_nav[clave] = boton

        self.tema_var = ctk.BooleanVar(master=self.ventana, value=CONFIG["tema"] == "dark")
        ctk.CTkSwitch(sidebar, text="Tema oscuro", variable=self.tema_var, font=fuente(12),
                      command=self._cambiar_tema).grid(row=7, column=0, sticky="w", padx=24, pady=(8, 6))
        ctk.CTkLabel(sidebar, text=f"v{VERSION}", font=fuente(11), text_color=PALETA["texto_suave"]).grid(
            row=8, column=0, pady=(4, 16))

    def mostrar_vista(self, clave):
        for nombre, vista in self.vistas.items():
            if nombre == clave:
                vista.grid(row=0, column=1, sticky="nsew")
            else:
                vista.grid_remove()
        for nombre, boton in self.botones_nav.items():
            activo = nombre == clave
            boton.configure(fg_color=PALETA["acento_suave"] if activo else "transparent",
                            hover_color=PALETA["acento_suave"] if activo else PALETA["hover_suave"],
                            text_color=PALETA["acento_texto"] if activo else PALETA["texto"])
        self.vista_actual = clave

    def _cambiar_tema(self):
        modo = "dark" if self.tema_var.get() else "light"
        ctk.set_appearance_mode(modo)
        guardar_config(tema=modo)

    def _deshacer(self, event):
        if self.vista_actual == "caja" and not isinstance(self.ventana.focus_get(), tk.Text):
            self.vistas["caja"].previa.deshacer()

    def opciones_perfiles(self):
        return [self._opcion_de(codigo) for codigo in PERFILES]

    def _opcion_de(self, codigo):
        if codigo not in PERFILES:
            codigo = next(iter(PERFILES), "")
        return f"{codigo} — {PERFILES[codigo]['nombre']}" if codigo else ""

    def perfil_actual(self):
        return self.perfil_var.get().split(" — ")[0].strip()

    def crear_selector_perfil(self, master):
        menu = ctk.CTkOptionMenu(master, variable=self.perfil_var, values=self.opciones_perfiles(),
                                 height=40, corner_radius=8, dynamic_resizing=False)
        self.menus_perfil.append(menu)
        return menu

    def refrescar_perfiles(self):
        for menu in self.menus_perfil:
            menu.configure(values=self.opciones_perfiles())
        self.perfil_var.set(self._opcion_de(self.perfil_actual()))

    def _perfil_cambiado(self, *_):
        guardar_config(ultimo_perfil=self.perfil_actual())
        for vista in self.vistas.values():
            vista.programar_vista_previa()

    def pedir_pdf(self, titulo):
        ruta = filedialog.askopenfilename(parent=self.ventana, title=titulo, filetypes=[("PDF files", "*.pdf")],
                                          initialdir=carpeta_inicial("carpeta_origen"))
        if ruta:
            guardar_config(carpeta_origen=os.path.dirname(ruta))
        return ruta

    def pedir_destino(self, nombre, titulo):
        ruta = filedialog.asksaveasfilename(parent=self.ventana, title=titulo, defaultextension=".pdf",
                                            filetypes=[("PDF files", "*.pdf")], initialfile=nombre,
                                            initialdir=carpeta_inicial("carpeta_destino"))
        if ruta:
            guardar_config(carpeta_destino=os.path.dirname(ruta))
        return ruta

    def avisar(self, mensaje):
        messagebox.showerror("Error", mensaje, parent=self.ventana)

    def mostrar_error(self, titulo, error):
        messagebox.showerror(titulo, str(error) or type(error).__name__, parent=self.ventana)

    def mostrar_guardado(self, etiqueta, boton_abrir, ruta):
        etiqueta.configure(text=f"✔  PDF guardado: {os.path.basename(ruta)}", text_color=PALETA["acento_texto"])

        def abrir():
            try:
                abrir_archivo(ruta)
            except Exception as e:
                self.mostrar_error("No se pudo abrir el PDF", e)

        boton_abrir.configure(command=abrir)
        boton_abrir.grid()

    def guardar_pdf(self, datos_pdf, destino, etiqueta, boton_abrir):
        try:
            with open(destino, "wb") as f:
                f.write(datos_pdf)
        except Exception as e:
            self.mostrar_error("No se pudo guardar el PDF", e)
            return
        self.mostrar_guardado(etiqueta, boton_abrir, destino)

    def imprimir(self, datos_pdf, nombre, etiqueta, boton_abrir):
        if os.name != "nt":
            # Sin el diálogo de Windows: se abre el PDF para imprimirlo desde el visor.
            try:
                ruta = os.path.join(tempfile.mkdtemp(prefix="stockcontrol-"), nombre)
                with open(ruta, "wb") as f:
                    f.write(datos_pdf)
                abrir_archivo(ruta)
            except Exception as e:
                self.mostrar_error("No se pudo abrir el PDF para imprimir", e)
            return
        try:
            trabajo = TrabajoImpresion.preguntar(self.ventana, nombre)
        except Exception as e:
            self.mostrar_error("No se pudo imprimir", e)
            return
        if trabajo is None:
            return
        boton_abrir.grid_remove()
        etiqueta.configure(text="Enviando a la impresora…", text_color=PALETA["texto_suave"])

        def al_terminar(resultado, error):
            try:
                if error:
                    raise error
                trabajo.imprimir(*resultado)
            except Exception as e:
                trabajo.cancelar()
                etiqueta.configure(text="")
                self.mostrar_error("No se pudo imprimir", e)
                return
            etiqueta.configure(text="✔  Enviado a la impresora", text_color=PALETA["acento_texto"])

        # pdfium no admite hilos en paralelo: se rasteriza en el mismo hilo que las vistas previas.
        self._impresiones += 1
        self.renderizador.solicitar(f"impresion-{self._impresiones}",
                                    lambda: renderizar_pdf(datos_pdf, trabajo.escala), al_terminar)

    def abrir_perfiles(self):
        """Ventana para agregar, editar o eliminar perfiles (código, nombre, firma)."""
        win = ctk.CTkToplevel(self.ventana)
        win.title("Perfiles")
        win.geometry("900x550")
        win.transient(self.ventana)

        def tomar_foco():
            try:
                win.grab_set()
            except tk.TclError:
                pass  # la ventana todavía no es visible

        win.after(100, tomar_foco)
        ruta_ico = ruta_recurso("Icono.ico")
        if os.path.exists(ruta_ico):
            win.after(250, lambda: win.iconbitmap(ruta_ico))

        ctk.CTkLabel(win, text="Perfiles", font=fuente(16, True)).pack(pady=(20, 4), padx=20, anchor="w")
        ctk.CTkLabel(win, text="Agrega o edita un asesor. El código es el mismo que se usa como Usuario en Campus.",
                     font=fuente(11), text_color=PALETA["texto_suave"], wraplength=600, justify="left").pack(
            padx=20, anchor="w")

        frame_form = tarjeta(win)
        frame_form.pack(fill="x", padx=20, pady=16)
        frame_form.grid_columnconfigure(0, weight=1)

        entry_codigo = ctk.CTkEntry(frame_form, placeholder_text="Código (ej: 600438)", height=36)
        entry_codigo.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        entry_nombre = ctk.CTkEntry(frame_form, placeholder_text="Nombre completo", height=36)
        entry_nombre.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))

        lbl_firma_sel = ctk.CTkLabel(frame_form, text="Sin imagen seleccionada", font=fuente(11),
                                     text_color=PALETA["texto_suave"])
        ruta_firma_elegida = {"valor": None}

        def elegir_firma():
            ruta = filedialog.askopenfilename(parent=win, title="Seleccionar imagen de firma",
                                              filetypes=[("Imágenes", "*.png *.jpg *.jpeg")])
            if ruta:
                ruta_firma_elegida["valor"] = ruta
                lbl_firma_sel.configure(text=os.path.basename(ruta))

        boton_secundario(frame_form, text="Elegir imagen de firma…", height=36, command=elegir_firma).grid(
            row=2, column=0, sticky="ew", padx=16, pady=(0, 4))
        lbl_firma_sel.grid(row=3, column=0, sticky="w", padx=16, pady=(0, 16))

        def limpiar_formulario():
            entry_codigo.delete(0, "end")
            entry_nombre.delete(0, "end")
            ruta_firma_elegida["valor"] = None
            lbl_firma_sel.configure(text="Sin imagen seleccionada")

        def guardar():
            codigo = entry_codigo.get().strip()
            nombre = entry_nombre.get().strip()
            firma  = ruta_firma_elegida["valor"]
            if not codigo or not nombre:
                messagebox.showerror("Error", "Ingrese código y nombre", parent=win)
                return
            if not firma and codigo not in PERFILES:
                messagebox.showerror("Error", "Seleccione una imagen de firma", parent=win)
                return
            if firma:
                agregar_perfil(codigo, nombre, firma)
            else:
                renombrar_perfil(codigo, nombre)
            refrescar_lista()
            self.refrescar_perfiles()
            limpiar_formulario()

        ctk.CTkButton(frame_form, text="Guardar perfil", height=38, command=guardar).grid(
            row=4, column=0, sticky="ew", padx=16, pady=(0, 16))

        etiqueta_seccion(win, "PERFILES EXISTENTES").pack(padx=20, anchor="w")
        frame_lista = ctk.CTkScrollableFrame(win, height=140)
        frame_lista.pack(fill="both", expand=True, padx=20, pady=(4, 20))

        def editar(codigo):
            limpiar_formulario()
            entry_codigo.insert(0, codigo)
            entry_nombre.insert(0, PERFILES[codigo]["nombre"])
            lbl_firma_sel.configure(text="Se mantiene la firma actual (elige otra imagen para cambiarla)")

        def refrescar_lista():
            for w in frame_lista.winfo_children():
                w.destroy()
            for codigo, datos in PERFILES.items():
                fila = ctk.CTkFrame(frame_lista, fg_color="transparent")
                fila.pack(fill="x", pady=2)
                ctk.CTkLabel(fila, text=f"{codigo} — {datos['nombre']}", font=fuente(12)).pack(side="left")

                def hacer_eliminar(cod=codigo):
                    if messagebox.askyesno("Confirmar", f"¿Eliminar el perfil {cod}?", parent=win):
                        eliminar_perfil(cod)
                        refrescar_lista()
                        self.refrescar_perfiles()

                ctk.CTkButton(fila, text="Eliminar", width=70, height=24, fg_color=PALETA["peligro"],
                              hover_color=PALETA["peligro_hover"], command=hacer_eliminar).pack(side="right")
                boton_secundario(fila, text="Editar", width=60, height=24,
                                 command=lambda cod=codigo: editar(cod)).pack(side="right", padx=6)

        refrescar_lista()


def maximizar(ventana):
    try:
        ventana.state("zoomed")
    except tk.TclError:  # X11 no acepta "zoomed" como estado
        ventana.deiconify()
        ventana.attributes("-zoomed", True)


def crear_splash_ctk(raiz):
    splash = ctk.CTkToplevel(raiz, fg_color=SPLASH_FONDO)
    splash.overrideredirect(True)
    splash.resizable(False, False)
    ancho, alto = 340, 280
    x = (splash.winfo_screenwidth() - ancho) // 2
    y = (splash.winfo_screenheight() - alto) // 2
    splash.geometry(f"{ancho}x{alto}+{x}+{y}")

    icono = None
    ruta_png = ruta_recurso("Icono.png")
    if os.path.exists(ruta_png):
        try:
            img = Image.open(ruta_png).resize((90, 90))
            icono = ctk.CTkLabel(splash, image=ctk.CTkImage(light_image=img, dark_image=img, size=(90, 90)), text="")
        except Exception:
            icono = None
    if icono is None:
        icono = ctk.CTkLabel(splash, text="📦", font=fuente(56))
    icono.pack(pady=(36, 8))

    ctk.CTkLabel(splash, text="Stock Control", font=fuente(20, True), text_color="white").pack(pady=(0, 4))
    lbl_estado = ctk.CTkLabel(splash, text="Iniciando…", font=fuente(12), text_color=SPLASH_TEXTO)
    lbl_estado.pack()
    barra = ctk.CTkProgressBar(splash, width=240, mode="indeterminate", fg_color=SPLASH_PISTA,
                               progress_color=SPLASH_ACENTO)
    barra.pack(pady=20)
    barra.start()
    return splash, lbl_estado


class PantallaCarga:
    """En el .exe usa el splash nativo de PyInstaller, visible desde el doble clic; si no, una ventana CTk."""

    def __init__(self, raiz):
        try:
            import pyi_splash
            self._nativo = pyi_splash if pyi_splash.is_alive() else None
        except Exception:
            self._nativo = None
        self._ventana = self._lbl = None
        if self._nativo is None:
            self._ventana, self._lbl = crear_splash_ctk(raiz)

    def texto(self, mensaje):
        try:
            if self._nativo:
                self._nativo.update_text(mensaje)
            elif self._ventana:
                self._lbl.configure(text=mensaje)
                self._ventana.update_idletasks()
        except Exception:
            pass

    def cerrar(self):
        try:
            if self._nativo:
                self._nativo.close()
            elif self._ventana:
                self._ventana.destroy()
        except Exception:
            pass
        self._nativo = self._ventana = None


def main():
    # Una sola raíz Tk: al cerrarla termina el mainloop y el proceso sale.
    ventana = ctk.CTk()
    ventana.withdraw()
    carga = PantallaCarga(ventana)
    hilo = threading.Thread(target=_cargar_librerias, daemon=True)
    hilo.start()

    def fallar(error):
        carga.cerrar()
        messagebox.showerror("Stock Control", f"No se pudo iniciar el programa:\n{error}", parent=ventana)
        ventana.destroy()

    def construir():
        carga.texto("Cargando interfaz…")
        try:
            App(ventana)
        except Exception as e:
            fallar(e)
            return
        esperar_librerias()

    def esperar_librerias():
        if hilo.is_alive():
            carga.texto("Cargando librerías PDF…")
            ventana.after(100, esperar_librerias)
            return
        if error_carga is not None:
            fallar(error_carga)
            return
        carga.cerrar()
        maximizar(ventana)

    # La espera deja que el splash termine de dibujarse antes de construir la interfaz.
    ventana.after(150, construir)
    ventana.mainloop()


if __name__ == "__main__":
    main()
