"""Génère le schéma de topologie utilisé dans le README et le rapport.

Sortie : docs/topologie.png (1600 x 900). Aucune dépendance réseau.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "topologie.png"

WIDTH, HEIGHT = 1600, 900
BACKGROUND = (250, 251, 253)
SITE_FILL = (238, 243, 250)
SITE_LINE = (150, 170, 200)
ROUTER = (214, 234, 248)
SWITCH = (226, 245, 233)
PC = (255, 243, 205)
TEXT = (25, 35, 50)
MUTED = (85, 100, 120)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def centered(
    draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], text: str, size: int
) -> None:
    fnt = font(size)
    left, top, right, bottom = box
    bbox = draw.multiline_textbbox((0, 0), text, font=fnt, align="center")
    x = left + (right - left - (bbox[2] - bbox[0])) / 2
    y = top + (bottom - top - (bbox[3] - bbox[1])) / 2
    draw.multiline_text((x, y), text, font=fnt, fill=TEXT, align="center")


def device(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    fill: tuple[int, int, int],
) -> None:
    draw.rounded_rectangle(box, radius=14, fill=fill, outline=(90, 110, 135), width=2)
    left, top, right, bottom = box
    draw.multiline_text(
        ((left + right) / 2, top + 14),
        title,
        font=font(24, bold=True),
        fill=TEXT,
        anchor="ma",
    )
    draw.multiline_text(
        ((left + right) / 2, top + 48),
        subtitle,
        font=font(18),
        fill=MUTED,
        anchor="ma",
    )


def link(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    label: str = "",
    dashed: bool = False,
) -> None:
    if dashed:
        draw.line([start, end], fill=(110, 125, 145), width=3)
    else:
        draw.line([start, end], fill=(70, 90, 115), width=4)
    if label:
        mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
        draw.rectangle(
            (mx - len(label) * 5 - 8, my - 16, mx + len(label) * 5 + 8, my + 16),
            fill=BACKGROUND,
        )
        draw.text((mx, my), label, font=font(17), fill=MUTED, anchor="mm")


def main() -> Path:
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)

    draw.text(
        (WIDTH / 2, 28),
        "Campus Groupe-ISI — topologie logique du projet DevNet",
        font=font(32, bold=True),
        fill=TEXT,
        anchor="ma",
    )

    # Deux sites
    draw.rounded_rectangle(
        (55, 85, 760, 840), radius=24, fill=SITE_FILL, outline=SITE_LINE, width=3
    )
    draw.rounded_rectangle(
        (840, 85, 1545, 840), radius=24, fill=SITE_FILL, outline=SITE_LINE, width=3
    )
    draw.text((407, 105), "Agence de Dakar (DKR)", font=font(26, bold=True), fill=TEXT, anchor="ma")
    draw.text((1192, 105), "Agence d'Abidjan (ABJ)", font=font(26, bold=True), fill=TEXT, anchor="ma")

    # Colonne Dakar
    device(draw, (255, 150, 560, 245), "PC1", "10.10.10.100/24 — VLAN 10", PC)
    device(draw, (255, 290, 560, 385), "SW3-ACC", "192.168.10.13", SWITCH)
    device(draw, (255, 430, 560, 525), "SW1-CORE", "192.168.10.11", SWITCH)
    device(draw, (255, 570, 560, 665), "R1-DKR", "192.168.10.1", ROUTER)
    device(draw, (225, 730, 590, 815), "VLAN 10 — DAKAR-ADMIN", "10.10.10.0/24 · GW 10.10.10.1", PC)

    # Colonne Abidjan
    device(draw, (1040, 150, 1345, 245), "PC2", "10.20.10.100/24 — VLAN 20", PC)
    device(draw, (1040, 290, 1345, 385), "SW4-ACC", "192.168.10.14", SWITCH)
    device(draw, (1040, 430, 1345, 525), "SW2-CORE", "192.168.10.12", SWITCH)
    device(draw, (1040, 570, 1345, 665), "R2-ABJ", "192.168.10.2", ROUTER)
    device(draw, (1010, 730, 1375, 815), "VLAN 20 — ABIDJAN-ADMIN", "10.20.10.0/24 · GW 10.20.10.1", PC)

    # Liens verticaux Dakar
    link(draw, (407, 245), (407, 290), "accès Gi0/1")
    link(draw, (407, 385), (407, 430), "trunk Gi1/0")
    link(draw, (407, 525), (407, 570), "trunk Gi1/0")
    link(draw, (407, 665), (407, 730), "")

    # Liens verticaux Abidjan
    link(draw, (1192, 245), (1192, 290), "accès Gi0/1")
    link(draw, (1192, 385), (1192, 430), "trunk Gi1/0")
    link(draw, (1192, 525), (1192, 570), "trunk Gi1/0")
    link(draw, (1192, 665), (1192, 730), "")

    # Lien inter-agences
    link(draw, (560, 617), (1040, 617), "192.168.20.0/24 — EIGRP AS 100")
    draw.text(
        (800, 560),
        "R1 Gi0/1  .1  ↔  .2  R2 Gi0/1",
        font=font(18),
        fill=MUTED,
        anchor="ma",
    )

    # Encart management / légende
    draw.rounded_rectangle(
        (110, 190, 230, 560), radius=16, fill=(255, 255, 255), outline=SITE_LINE, width=2
    )
    draw.text((170, 205), "Légende", font=font(20, bold=True), fill=TEXT, anchor="ma")
    legend = [
        (ROUTER, "Routeur"),
        (SWITCH, "Switch"),
        (PC, "PC / VLAN"),
    ]
    y = 250
    for color, label in legend:
        draw.rounded_rectangle((128, y, 152, y + 22), radius=5, fill=color, outline=(90, 110, 135))
        draw.text((162, y + 2), label, font=font(17), fill=TEXT)
        y += 45
    draw.text((170, 400), "Management", font=font(17, bold=True), fill=TEXT, anchor="ma")
    draw.text((170, 430), "192.168.10.0/24", font=font(16), fill=MUTED, anchor="ma")
    draw.text((170, 455), "hors périmètre", font=font(15), fill=MUTED, anchor="ma")
    draw.text((170, 500), "OSPF → EIGRP", font=font(16, bold=True), fill=TEXT, anchor="ma")
    draw.text((170, 525), "PortFast :", font=font(15), fill=MUTED, anchor="ma")
    draw.text((170, 545), "accès uniquement", font=font(15), fill=MUTED, anchor="ma")

    draw.text(
        (800, 865),
        "Sauvegarde → suppression OSPF → configuration EIGRP/STP → save_config → vérifications",
        font=font(18),
        fill=MUTED,
        anchor="ma",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(main())
