# -*- mode: python ; coding: utf-8 -*-
# Compilar con:  pyinstaller --noconfirm Existencia_Textos.spec
# Un solo .exe con la pantalla de carga nativa de PyInstaller: aparece desde el doble clic,
# mientras el .exe se descomprime, que es lo que más tarda en --onefile.
import os
from PIL import Image, ImageDraw, ImageFont
from PyInstaller.utils.hooks import collect_data_files

ICONO_ICO = os.path.join(SPECPATH, "Icono.ico")
ICONO_PNG = os.path.join(SPECPATH, "Icono.png")
FIRMAS = os.path.join(SPECPATH, "Firmas")

datas = collect_data_files("customtkinter")
for ruta in (ICONO_ICO, ICONO_PNG):
    if os.path.exists(ruta):
        datas.append((ruta, "."))
if os.path.isdir(FIRMAS):
    datas.append((FIRMAS, "Firmas"))


def cargar_fuente(tamano, negrita=False):
    nombres = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if negrita else \
              ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")
    for nombre in nombres:
        try:
            return ImageFont.truetype(nombre, tamano)
        except OSError:
            pass
    return ImageFont.load_default()


def crear_imagen_splash(destino):
    # Mismos colores de marca que SPLASH_* en Existencia_Textos.py.
    img = Image.new("RGB", (380, 220), "#0F1A14")
    dibujo = ImageDraw.Draw(img)
    x_texto = 28
    if os.path.exists(ICONO_PNG):
        icono = Image.open(ICONO_PNG).convert("RGBA").resize((64, 64))
        img.paste(icono, (28, 40), icono)
        x_texto = 108
    dibujo.text((x_texto, 44), "Stock Control", fill="white", font=cargar_fuente(24, negrita=True))
    dibujo.text((x_texto, 80), "Sistema Control de Stock", fill="#9FB3A8", font=cargar_fuente(13))
    dibujo.rectangle((28, 150, 352, 151), fill="#22C55E")
    img.save(destino)


os.makedirs(workpath, exist_ok=True)
imagen_splash = os.path.join(workpath, "splash.png")
crear_imagen_splash(imagen_splash)

a = Analysis(
    [os.path.join(SPECPATH, "Existencia_Textos.py")],
    datas=datas,
)
pyz = PYZ(a.pure)

# text_pos es la esquina inferior izquierda del texto de estado que actualiza la app.
splash = Splash(
    imagen_splash,
    binaries=a.binaries,
    datas=a.datas,
    text_pos=(28, 190),
    text_size=10,
    text_color="#9FB3A8",
    text_default="Iniciando...",
    always_on_top=True,
)

exe = EXE(
    pyz,
    a.scripts,
    splash,
    splash.binaries,
    a.binaries,
    a.datas,
    [],
    name="Existencia_Textos",
    console=False,
    upx=False,
    icon=ICONO_ICO if os.path.exists(ICONO_ICO) else None,
)
