"""Genera docs/vista_ejemplo.pdf con las capturas del dashboard.

Requisitos (solo para documentacion):
    pip install -r requirements-docs.txt

Uso:
    python scripts/generar_pdf_ejemplo.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
IMG_DIR = ROOT / "docs" / "vista"
OUTPUT = ROOT / "docs" / "vista_ejemplo.pdf"

TOP_RATIO = 0.4731  # 0 - 869 px: cabecera, tarjetas y las tres tendencias
LOWER_RATIO = 0.9706  # 869 - 1783 px: celdas, alarmas y controles

INK = (25, 30, 40)
MUTED = (110, 118, 130)
ACCENT = (31, 111, 235)


class Report(FPDF):
    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 8, f"BMS Virtual - pagina {self.page_no()}/{{nb}}", align="C")


def load_image(name: str) -> Image.Image:
    return Image.open(IMG_DIR / name).convert("RGB")


def crop(image: Image.Image, start_ratio: float, end_ratio: float) -> Image.Image:
    width, height = image.size
    return image.crop((0, int(height * start_ratio), width, int(height * end_ratio)))


def heading(pdf: FPDF, text: str) -> None:
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_text_color(*ACCENT)
    pdf.cell(0, 9, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*INK)
    pdf.ln(1)


def paragraph(pdf: FPDF, text: str, size: float = 10, height: float = 5.2) -> None:
    pdf.set_font("Helvetica", "", size)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, height, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def bullets(pdf: FPDF, items: list[str]) -> None:
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(*INK)
    for item in items:
        pdf.multi_cell(0, 5.4, f"-  {item}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def table(pdf: FPDF, rows: list[tuple[str, str]]) -> None:
    label_width = 52
    for index, (label, value) in enumerate(rows):
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_fill_color(242, 244, 248)
        pdf.set_text_color(*MUTED)
        pdf.cell(label_width, 7, f"  {label}", border=0, fill=True)
        pdf.set_font("Helvetica", "", 9.5)
        pdf.set_text_color(*INK)
        pdf.cell(0, 7, f"  {value}", border=0, fill=index % 2 == 0,
                 new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def add_image(pdf: FPDF, image: Image.Image, width_mm: float, caption: str) -> None:
    px_w, px_h = image.size
    height_mm = width_mm * px_h / px_w
    available = pdf.h - pdf.b_margin - pdf.get_y() - 10
    if height_mm > available:
        pdf.add_page()
    pdf.image(image, w=width_mm)
    pdf.ln(1.5)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 4.4, caption, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*INK)


def add_page_title(pdf: FPDF, title: str, subtitle: str) -> None:
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(*INK)
    pdf.cell(0, 11, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 5.2, subtitle, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*INK)


def chip(pdf: FPDF, x: float, y: float, text: str, fill: tuple[int, int, int],
         color: tuple[int, int, int]) -> float:
    pdf.set_font("Helvetica", "B", 8.5)
    width = pdf.get_string_width(text) + 8
    pdf.set_fill_color(*fill)
    pdf.rect(x, y, width, 6.2, style="F")
    pdf.set_text_color(*color)
    pdf.set_xy(x, y)
    pdf.cell(width, 6.2, text, align="C")
    pdf.set_text_color(*INK)
    return width


def control_row(
    pdf: FPDF,
    y: float,
    label: str,
    value: str,
    button: str,
    primary: bool = False,
) -> float:
    value_width, button_width = 62.0, 46.0
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(*MUTED)
    pdf.set_xy(15, y)
    pdf.cell(120, 4.5, label)

    pdf.set_fill_color(240, 242, 246)
    pdf.rect(15, y + 4.6, value_width, 8.5, style="F")
    pdf.set_text_color(*INK)
    pdf.set_xy(17, y + 4.6)
    pdf.cell(value_width - 4, 8.5, value)

    if primary:
        pdf.set_fill_color(31, 111, 235)
        pdf.set_text_color(255, 255, 255)
    else:
        pdf.set_fill_color(232, 236, 242)
        pdf.set_text_color(40, 46, 56)
    pdf.rect(15 + value_width + 3, y + 4.6, button_width, 8.5, style="F")
    pdf.set_xy(15 + value_width + 3, y + 4.6)
    pdf.cell(button_width, 8.5, button, align="C")
    pdf.set_text_color(*INK)
    return y + 15.5


def main() -> int:
    for name in ("dashboard_reposo.png", "dashboard_descarga.png", "dashboard_fallo.png"):
        if not (IMG_DIR / name).is_file():
            print(f"Falta la captura {IMG_DIR / name}")
            return 1

    reposo = load_image("dashboard_reposo.png")
    descarga = load_image("dashboard_descarga.png")
    fallo = load_image("dashboard_fallo.png")

    pdf = Report(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)
    pdf.alias_nb_pages()
    pdf.set_title("BMS Virtual - vista de ejemplo")
    pdf.set_author("Bateria Virtual")
    pdf.set_creator("scripts/generar_pdf_ejemplo.py")

    # --- Pagina 1: portada -------------------------------------------------
    add_page_title(
        pdf,
        "BMS Virtual - vista de ejemplo",
        "Batería LiFePO4 16S y BMS simulado, consumible por Modbus TCP, HTTP y WebSocket.",
    )
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(*MUTED)
    today = date.today().strftime("%d/%m/%Y")
    pdf.cell(0, 6, f"Capturas del dashboard real - {today}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)
    paragraph(
        pdf,
        "El banco de pruebas simula una batería de 16 celdas (51,2 V nominales, 100 Ah, "
        "unos 5,1 kWh) con su BMS: modelo eléctrico 1-RC por celda, modelo térmico, "
        "protecciones con retardos, balanceo pasivo e inyección de fallos. El panel se "
        "actualiza en vivo por WebSocket a 2 Hz y publica el mismo estado por Modbus TCP.",
    )
    pdf.ln(2)
    add_image(
        pdf,
        crop(reposo, 0.0, TOP_RATIO),
        163,
        "Figura 1. En reposo: SoC 62 %, 52,99 V, 0 A, 23 grados C y límites CCL/DCL de 50/100 A.",
    )

    # --- Pagina 2: el pack y sus canales -----------------------------------
    add_page_title(pdf, "El pack simulado", "Configuración y canales de acceso.")
    table(
        pdf,
        [
            ("Configuración", "16S1P LiFePO4 (100 Ah)"),
            ("Energía nominal", "5,12 kWh"),
            ("Tensión nominal", "51,2 V"),
            ("Rango de tensión", "44,8 V (DVL) a 55,2 V (CVL)"),
            ("Curva OCV", "LFP, 22 puntos editables en CSV"),
            ("Circuito equivalente", "R0 0,6 mOhm, R1 0,35 mOhm, tau 52,5 s"),
            ("Térmico", "un nodo, 45 kJ/K y 15 W/K de disipación"),
            ("Protecciones", "10 (OVP, UVP, OTP, UTP, OCCP, DOCP, cortocircuito, sensor, soldado, pre-carga)"),
            ("Fallos inyectables", "12 códigos (celda, temperatura, corriente, contactor, comunicación)"),
        ],
    )
    pdf.ln(4)
    heading(pdf, "Canales de acceso")
    table(
        pdf,
        [
            ("Modbus TCP", "tcp://IP:502 - registros 0x0000 a 0x0140"),
            ("HTTP/JSON", "/api/v1/state, /limits, /protections, /faults"),
            ("WebSocket", "/api/v1/ws - telemetría a 2 Hz"),
            ("Persistencia", "/data/bms_state.json con el SoC de cada celda"),
        ],
    )
    pdf.ln(4)
    paragraph(
        pdf,
        "La misma información se puede leer por cualquiera de los canales: la aplicación de "
        "control elige el que hable su hardware (Modbus para inversores y EMS, HTTP o "
        "WebSocket para aplicaciones propias).",
    )

    # --- Pagina 3: descarga ------------------------------------------------
    add_page_title(pdf, "Descarga controlada", "-60 A impuestos desde el panel.")
    bullets(
        pdf,
        [
            "Corriente: -60 A (descarga) y potencia de -3139 W.",
            "Tensión del pack: 52,32 V, con la caída óhmica respecto al reposo.",
            "Desbalance entre celdas: 6 mV, y crece con la corriente.",
            "Temperatura: 23,4 grados C; el calor se genera en R0 y en la rama RC.",
            "SoC en descenso y gráficas de tendencia de los últimos 5 minutos.",
        ],
    )
    pdf.ln(2)
    add_image(
        pdf,
        crop(descarga, 0.0, TOP_RATIO),
        163,
        "Figura 2. Descargando a 60 A: caida de tension, corriente negativa y SoC bajando.",
    )

    # --- Pagina 4: fallo inyectado -----------------------------------------
    add_page_title(pdf, "Fallo inyectado: sobretemperatura", "Código 4 del catálogo (+42 grados C en los sensores).")
    bullets(
        pdf,
        [
            "El BMS dispara OTP tras 2 s por encima de 60 grados C.",
            "El contactor se abre y la corriente cae a 0 A de inmediato.",
            "Límites publicados: CCL/DCL a 0 A con el motivo 'fallo activo'.",
            "Los avisos OTP y OVERTEMP aparecen en el panel de alarmas.",
        ],
    )
    pdf.ln(2)
    add_image(
        pdf,
        crop(fallo, 0.0, TOP_RATIO),
        163,
        "Figura 3. En fallo: contactor abierto, 65 grados C medidos y límites a cero.",
    )

    # --- Pagina 5: detalle de celdas y controles ----------------------------
    add_page_title(pdf, "Detalle de celdas y controles", "Estado del fallo y herramientas del banco de pruebas.")
    add_image(
        pdf,
        crop(fallo, TOP_RATIO, LOWER_RATIO),
        145,
        "Figura 4. 16 celdas con lectura de 0,1 mV, alarmas del BMS y controles.",
    )
    pdf.ln(2)
    bullets(
        pdf,
        [
            "Cada celda publica tensión, temperatura (4 sensores) y estado de balanceo.",
            "El selector 'Fallo a inyectar' contiene los 12 fallos del catálogo.",
            "Los botones permiten abrir/cerrar el contactor, reponer fallos y variar la corriente.",
        ],
    )

    # --- Pagina 6: controles ------------------------------------------------
    add_page_title(
        pdf,
        "Controles del banco de pruebas",
        "Todo lo que se puede hacer desde el panel, sin tocar código.",
    )

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 6, "Panel de alarmas (ejemplo con OTP)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    chip_y = pdf.get_y() + 1
    chip_x = 15.0
    chip_x += chip(pdf, chip_x, chip_y, "OTP", (61, 26, 26), (248, 81, 73)) + 3
    chip_x += chip(pdf, chip_x, chip_y, "OVERTEMP", (42, 35, 18), (210, 153, 34)) + 5
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(*MUTED)
    pdf.set_xy(chip_x, chip_y)
    pdf.cell(0, 6.2, "derrateo: fallo activo")
    pdf.set_text_color(*INK)
    pdf.ln(13)

    row_y = pdf.get_y()
    row_y = control_row(pdf, row_y, "Corriente (A, + carga / - descarga)", "0", "Aplicar corriente", primary=True)
    row_y = control_row(pdf, row_y, "Temperatura ambiente (°C)", "22", "Aplicar ambiente")
    row_y = control_row(pdf, row_y, "Velocidad de simulación (x)", "1", "Aplicar velocidad")
    row_y = control_row(pdf, row_y, "Contactor", "cerrado", "Abrir contactor")
    row_y = control_row(pdf, row_y, "Fallo a inyectar", "4. Sobretemperatura", "Inyectar fallo", primary=True)
    row_y = control_row(pdf, row_y, "Catálogo de fallos", "12 disponibles", "Limpiar fallos")
    pdf.set_y(row_y + 4)

    bullets(
        pdf,
        [
            "La corriente impuesta mueve el pack y las gráficas responden al instante.",
            "El selector inyecta cualquiera de los 12 fallos; 'Limpiar fallos' los retira.",
            "El contactor se abre solo ante un fallo y se cierra con pre-carga de 0,5 s.",
            "Con BMS_API_TOKEN los POST exigen la cabecera X-API-Token.",
            "Las mismas acciones existen por HTTP (/api/v1/control/* y /api/v1/faults/*).",
        ],
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(OUTPUT))
    print(f"PDF generado: {OUTPUT} ({pdf.page_no()} paginas, {OUTPUT.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
