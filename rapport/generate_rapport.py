"""Génère le rapport technique (DOCX) puis le PDF via LibreOffice.

Usage :
    python rapport/generate_rapport.py
    python rapport/generate_rapport.py --no-pdf
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "rapport"
DOCX_PATH = OUTPUT_DIR / "rapport_projet.docx"
PDF_PATH = OUTPUT_DIR / "rapport_projet.pdf"
TOPOLOGY = ROOT / "docs" / "topologie.png"

ACCENT = RGBColor(0x1F, 0x4E, 0x79)
MUTED = RGBColor(0x55, 0x64, 0x78)
DARK = RGBColor(0x1A, 0x23, 0x30)


# --------------------------------------------------------------------------- #
# Helpers de mise en forme
# --------------------------------------------------------------------------- #
def set_cell(cell, text: str, bold: bool = False, size: float = 8.5, color=None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Calibri"
    if color is not None:
        run.font.color.rgb = color
    paragraph.paragraph_format.space_after = Pt(0)


def add_table(document: Document, headers: list[str], rows: list[list[str]], widths=None):
    table = document.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for index, header in enumerate(headers):
        set_cell(table.rows[0].cells[index], header, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
        shade(table.rows[0].cells[index], "1F4E79")
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            set_cell(cells[index], value)
    if widths:
        for row in table.rows:
            for index, width in enumerate(widths):
                row.cells[index].width = Cm(width)
    document.add_paragraph()
    return table


def shade(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def code_block(document: Document, code: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Cm(0.3)
    paragraph.paragraph_format.space_before = Pt(2)
    paragraph.paragraph_format.space_after = Pt(6)
    run = paragraph.add_run(code)
    run.font.name = "Consolas"
    run.font.size = Pt(8)
    run.font.color.rgb = DARK
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "F2F5F9")
    p_pr.append(shd)


def bullet(document: Document, text: str, bold_prefix: str | None = None) -> None:
    paragraph = document.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_after = Pt(2)
    if bold_prefix:
        run = paragraph.add_run(bold_prefix)
        run.bold = True
    paragraph.add_run(text)


def add_page_number_footer(section) -> None:
    paragraph = section.footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("Projet DevNet Campus — Groupe-ISI  ·  page ")
    run.font.size = Pt(8)
    run.font.color.rgb = MUTED
    field_begin = OxmlElement("w:fldChar")
    field_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    field_end = OxmlElement("w:fldChar")
    field_end.set(qn("w:fldCharType"), "end")
    run2 = paragraph.add_run()
    run2.font.size = Pt(8)
    run2._r.append(field_begin)
    run2._r.append(instr)
    run2._r.append(field_end)


def configure_styles(document: Document) -> None:
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = DARK
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.12

    for level, size in ((1, 16), (2, 12.5)):
        style = document.styles[f"Heading {level}"]
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = ACCENT
        style.paragraph_format.space_before = Pt(10 if level == 1 else 8)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.keep_with_next = True


# --------------------------------------------------------------------------- #
# Contenu
# --------------------------------------------------------------------------- #
def title_page(document: Document) -> None:
    for _ in range(4):
        document.add_paragraph()

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("Automatisation d'un réseau campus multi-sites\navec Python et Netmiko")
    run.bold = True
    run.font.size = Pt(24)
    run.font.color.rgb = ACCENT

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run(
        "Migration OSPF → EIGRP, durcissement Spanning Tree\n"
        "et vérification automatisée"
    )
    run.font.size = Pt(13)
    run.font.color.rgb = MUTED

    document.add_paragraph()
    line = document.add_paragraph()
    line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = line.add_run("Groupe-ISI — agences de Dakar et Abidjan")
    run.font.size = Pt(12)
    run.bold = True

    for _ in range(6):
        document.add_paragraph()

    info = [
        ("Projet", "Projet de fin de cours Cisco DevNet"),
        ("Auteur", "Étudiant du cours DevNet"),
        ("Date", "1er décembre 2026"),
        ("Dépôt", "projet-devnet-campus"),
    ]
    table = document.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for key, value in info:
        cells = table.add_row().cells
        set_cell(cells[0], key, bold=True, size=10.5)
        set_cell(cells[1], value, size=10.5)

    document.add_page_break()


def table_of_contents(document: Document) -> None:
    document.add_heading("Sommaire", level=1)
    entries = [
        "1. Contexte et objectifs",
        "2. Topologie et plan d'adressage",
        "3. Architecture logicielle",
        "4. Choix techniques et points clés",
        "5. Tests, résultats et robustesse",
        "6. Difficultés, limites et perspectives",
        "7. Conclusion",
        "Annexe — Commandes et organisation du dépôt",
    ]
    for entry in entries:
        paragraph = document.add_paragraph(entry)
        paragraph.paragraph_format.space_after = Pt(2)


def section_context(document: Document) -> None:
    document.add_heading("1. Contexte et objectifs", level=1)
    document.add_paragraph(
        "Le campus Groupe-ISI réunit deux agences distantes, Dakar et Abidjan. "
        "Chaque agence dispose d'un routeur de bordure, d'un switch de cœur et "
        "d'un switch d'accès desservant les postes utilisateurs. Le réseau "
        "initial repose sur OSPF et une configuration manuelle, ce qui rend les "
        "changements longs, hétérogènes et difficiles à auditer."
    )
    document.add_paragraph(
        "L'objectif du projet est de fournir un outil unique, reproductible et "
        "testé, capable de préparer un équipement, de sauvegarder son état, de "
        "migrer le routage vers EIGRP, d'appliquer les règles Spanning Tree puis "
        "de vérifier l'état final sans intervention manuelle. Le cahier des "
        "charges impose notamment un inventaire externalisé, l'autodétection du "
        "type d'équipement, la déduction du rôle depuis le hostname réel, un "
        "fichier de configuration par équipement et l'isolation des erreurs."
    )
    document.add_paragraph("Le périmètre fonctionnel retenu est le suivant :")
    bullet(document, "chargement et validation de inventory.yaml, sans input() ni getpass() ;", "Inventaire : ")
    bullet(document, "SSHDetect détermine device_type, puis ConnectHandler ouvre la session ;", "Connexion : ")
    bullet(document, "find_prompt() fournit le hostname réel, dont découle le rôle (jamais l'IP) ;", "Rôle : ")
    bullet(document, "running-config horodaté avant toute modification ;", "Sauvegarde : ")
    bullet(document, "suppression dynamique d'OSPF puis application d'EIGRP AS 100 ;", "Migration : ")
    bullet(document, "PortFast et BPDU Guard uniquement sur les ports d'accès, save_config() à la fin ;", "Commutation : ")
    bullet(document, "rapports JSON/Markdown, logs console et fichier, 51 tests automatisés.", "Traçabilité : ")
    document.add_paragraph(
        "Le management 192.168.10.0/24, les comptes locaux et SSH sont déjà en "
        "place dans le lab : ils sont volontairement exclus des configurations "
        "poussées afin de ne pas couper l'accès d'exploitation."
    )


def section_topology(document: Document) -> None:
    document.add_heading("2. Topologie et plan d'adressage", level=1)
    document.add_paragraph(
        "La topologie retenue reproduit un campus à deux sites avec un lien routé "
        "inter-agences. Chaque site possède un VLAN utilisateur véhiculé par un "
        "trunk 802.1Q entre le routeur, le switch de cœur et le switch d'accès."
    )
    if TOPOLOGY.is_file():
        document.add_picture(str(TOPOLOGY), width=Cm(16.4))
        caption = document.add_paragraph(
            "Figure 1 — Topologie logique du campus et flux de déploiement."
        )
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.runs[0].font.size = Pt(8.5)
        caption.runs[0].font.color.rgb = MUTED

    document.add_heading("Plan d'adressage", level=2)
    add_table(
        document,
        ["Équipement", "Rôle", "Management", "Interfaces de données"],
        [
            ["R1-DKR", "Routeur", "192.168.10.1", "Gi0/1 192.168.20.1 ; Gi0/2.10 10.10.10.1"],
            ["R2-ABJ", "Routeur", "192.168.10.2", "Gi0/1 192.168.20.2 ; Gi0/2.20 10.20.10.1"],
            ["SW1-CORE", "Switch cœur", "192.168.10.11", "Gi1/0 et Gi1/1 trunks VLAN 10"],
            ["SW2-CORE", "Switch cœur", "192.168.10.12", "Gi1/0 et Gi1/1 trunks VLAN 20"],
            ["SW3-ACC", "Switch accès", "192.168.10.13", "Gi1/0 trunk ; Gi0/1 accès PC1"],
            ["SW4-ACC", "Switch accès", "192.168.10.14", "Gi1/0 trunk ; Gi0/1 accès PC2"],
        ],
        widths=[2.6, 2.4, 3.0, 8.6],
    )
    document.add_paragraph(
        "VLAN 10 DAKAR-ADMIN : 10.10.10.0/24, passerelle 10.10.10.1. "
        "VLAN 20 ABIDJAN-ADMIN : 10.20.10.0/24, passerelle 10.20.10.1. "
        "Lien inter-agences : 192.168.20.0/24. EIGRP AS 100, no auto-summary, "
        "interfaces LAN en passive-interface. Les postes de test sont "
        "10.10.10.100 (PC1) et 10.20.10.100 (PC2)."
    )


def section_architecture(document: Document) -> None:
    document.add_heading("3. Architecture logicielle", level=1)
    document.add_paragraph(
        "Le code est découpé en modules courts à responsabilité unique. Les "
        "fonctions de calcul (hostname, parsing, nettoyage de configuration) sont "
        "pures et testables sans réseau ; les effets de bord (SSH, fichiers, "
        "logs) sont concentrés dans net.py, deploy.py et main.py."
    )
    add_table(
        document,
        ["Module", "Responsabilité", "Points testés"],
        [
            ["inventory.py", "Chargement YAML, validation, credentials via environnement", "doublons, secrets, rôles, filtres"],
            ["utils.py", "Hostname, rôle, nettoyage des commandes, .env, horodatage", "détection de rôle, parsing"],
            ["net.py", "SSHDetect, session, backup, push, détection d'erreurs IOS", "OSPF, restauration"],
            ["deploy.py", "Orchestration isolée, dry-run, rapport de déploiement", "pipeline, panne, identité"],
            ["verify.py", "Parseurs IOS et contrôles post-déploiement", "VLAN, trunks, EIGRP, ping"],
            ["simulate.py", "Lab jumeau hors-ligne, mêmes interfaces que Netmiko", "intégration, robustesse"],
            ["main.py", "CLI run/deploy/backup/verify/restore et codes de sortie", "dry-run, simulation"],
        ],
        widths=[3.0, 9.0, 4.6],
    )
    document.add_heading("Pipeline de déploiement", level=2)
    steps = [
        "Chargement de l'inventaire, résolution des identifiants depuis l'environnement et sélection éventuelle (--only).",
        "Connexion SSH : SSHDetect renvoie le device_type, ConnectHandler ouvre la session, enable si nécessaire.",
        "Lecture du hostname réel (find_prompt), déduction du rôle et comparaison avec expected_role.",
        "Sauvegarde du running-config dans backups/<run>/<HOSTNAME>.cfg.",
        "Découverte des processus OSPF et envoi de no router ospf <id>.",
        "Application de configs/<HOSTNAME>.txt, contrôle des motifs d'erreur IOS.",
        "save_config(), puis vérifications et écriture des rapports JSON/Markdown.",
    ]
    for index, step in enumerate(steps, 1):
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.4)
        paragraph.paragraph_format.space_after = Pt(2)
        run = paragraph.add_run(f"{index}. ")
        run.bold = True
        run.font.color.rgb = ACCENT
        paragraph.add_run(step)

    document.add_heading("Extrait — rôle déduit du hostname réel", level=2)
    code_block(
        document,
        'def parse_hostname(hostname: str) -> HostnameInfo:\n'
        '    cleaned = clean_prompt(hostname) if hostname.endswith(("#", ">")) \\\n'
        '        else hostname.strip().split(".")[0].upper()\n'
        '    match = _HOSTNAME_RE.match(cleaned)\n'
        '    if not match:\n'
        '        raise HostnameError(f"Hostname {hostname!r} hors convention")\n'
        '    ...\n'
        '    role = "switch_core" if part1 == "CORE" else ...\n'
        '    return HostnameInfo(hostname=cleaned, site=site, role=role, ...)\n'
        '\n'
        '# deploy.py — la décision vient de l\'équipement, pas de l\'IP\n'
        'hostname = get_device_hostname(conn, device.name)   # find_prompt()\n'
        'role = parse_hostname(hostname).role\n'
        'if hostname != device.name or role != device.expected_role:\n'
        '    raise DeviceConnectionError("Identité incohérente — équipement ignoré")',
    )


def section_choices(document: Document) -> None:
    document.add_heading("4. Choix techniques et points clés", level=1)

    document.add_heading("4.1 Autodétection et inventaire", level=2)
    document.add_paragraph(
        "Aucun device_type n'est stocké dans l'inventaire : SSHDetect interroge "
        "l'équipement et propose un type, réutilisé ensuite par ConnectHandler. "
        "L'inventaire ne contient que les noms des variables d'environnement "
        "(NET_USERNAME, NET_PASSWORD, NET_SECRET). Le validateur refuse un "
        "identifiant en clair, les doublons de nom ou d'IP et les rôles inconnus. "
        "Le filtre --only accepte un nom, un site ou un rôle, ce qui permet de "
        "rejouer un incident sur un seul équipement."
    )

    document.add_heading("4.2 Migration OSPF vers EIGRP", level=2)
    document.add_paragraph(
        "La suppression d'OSPF n'est pas codée en dur sur le processus 1 : "
        "l'outil lit le running-config, extrait tous les router ospf <id> puis "
        "envoie les no router ospf correspondants avant d'appliquer la "
        "configuration EIGRP fournie dans configs/. La migration reste donc "
        "correcte si le lab utilise un autre identifiant de processus."
    )
    code_block(
        document,
        "router eigrp 100\n"
        " eigrp router-id 192.168.10.1\n"
        " network 10.10.10.0 0.0.0.255\n"
        " network 192.168.20.0 0.0.0.255\n"
        " passive-interface GigabitEthernet0/2.10\n"
        " no auto-summary",
    )

    document.add_heading("4.3 Spanning Tree : PortFast maîtrisé", level=2)
    document.add_paragraph(
        "Les switches passent en rapid-pvst. PortFast et BPDU Guard sont activés "
        "uniquement sur les ports d'accès reliés à un poste, jamais sur les trunks "
        "ou uplinks. Le vérificateur relit les stanzas du running-config : si un "
        "trunk porte spanning-tree portfast, le contrôle échoue, même si la "
        "configuration a été modifiée à la main après le déploiement."
    )
    code_block(
        document,
        "interface GigabitEthernet1/0\n"
        " description Trunk vers R1-DKR (VLAN 10)\n"
        " switchport mode trunk\n"
        " switchport trunk allowed vlan 10\n"
        " no spanning-tree portfast\n"
        "!\n"
        "interface GigabitEthernet0/1\n"
        " switchport mode access\n"
        " switchport access vlan 10\n"
        " spanning-tree portfast\n"
        " spanning-tree bpduguard enable",
    )

    document.add_heading("4.4 Sauvegarde, isolation et sécurité", level=2)
    bullet(
        document,
        "le running-config est lu puis écrit dans backups/<run>/<HOSTNAME>.cfg "
        "avant toute commande, et save_config() est appelé après application ;",
        "Sauvegarde : ",
    )
    bullet(
        document,
        "chaque équipement est traité dans un try/except ; une panne de connexion, "
        "un hostname incohérent ou un fichier absent n'interrompt pas le lot. "
        "L'étape en échec est enregistrée dans le rapport ;",
        "Isolation : ",
    )
    bullet(
        document,
        "les secrets viennent de l'environnement ou d'un .env ignoré par Git ; "
        "les backups (qui peuvent contenir des secrets IOS) et les logs sont "
        "également exclus du versionnement ;",
        "Sécurité : ",
    )
    bullet(
        document,
        "le mode --simulate est un backend explicite, jamais un repli silencieux. "
        "Il rejoue les commandes sur un lab en mémoire pour la démonstration et "
        "les tests d'intégration.",
        "Simulation : ",
    )


def section_tests(document: Document) -> None:
    document.add_heading("5. Tests, résultats et robustesse", level=1)
    document.add_paragraph(
        "La suite compte 51 tests exécutés avec pytest. Les tests unitaires "
        "couvrent les fonctions pures et les parseurs ; les tests d'intégration "
        "utilisent le lab jumeau et vérifient le pipeline complet, y compris les "
        "scénarios de panne."
    )
    add_table(
        document,
        ["Fichier de test", "Couverture", "Exemples"],
        [
            ["test_role_detection.py", "Convention de nommage", "R1-DKR, SW1-CORE, prompts bruts, cas invalides"],
            ["test_inventory.py", "Validation YAML", "secret en clair, doublons, rôles, filtre --only"],
            ["test_utils.py", "Fonctions pures", "nettoyage de config, .env, OSPF, restauration"],
            ["test_verify.py", "Parseurs IOS", "interfaces, VLAN, voisins EIGRP, ping, stanzas"],
            ["test_deploy.py", "Intégration", "backup, migration, identité, panne, PortFast sur trunk"],
            ["test_cli.py", "CLI", "dry-run, simulation, filtre, codes de sortie"],
        ],
        widths=[3.6, 4.2, 8.8],
    )
    document.add_paragraph(
        "Résultat de référence sur le lab jumeau : 6/6 équipements déployés, "
        "50/50 contrôles au vert, et migration confirmée (aucun processus OSPF, "
        "EIGRP AS 100 convergé, routes croisées apprises, pings PC1 ↔ PC2 à "
        "100 %)."
    )
    add_table(
        document,
        ["Contrôle représentatif", "Attendu", "Obtenu"],
        [
            ["R1-DKR — OSPF", "aucun processus", "aucun"],
            ["R1-DKR — voisin EIGRP", "192.168.20.2", "1 voisin"],
            ["R1-DKR — route distante", "10.20.10.0/24", "présente"],
            ["R2-ABJ — route distante", "10.10.10.0/24", "présente"],
            ["SW1-CORE — trunk Gi1/0", "trunk sans PortFast", "conforme"],
            ["SW1-CORE — accès Gi0/1", "VLAN 10 + PortFast", "conforme"],
            ["Ping PC1 → PC2", "100 %", "100 %"],
            ["Ping PC2 → PC1", "100 %", "100 %"],
        ],
        widths=[6.2, 5.2, 5.2],
    )
    document.add_paragraph(
        "Le test de robustesse lance le pipeline avec SW3-ACC injoignable : le "
        "déploiement rapporte 5/6 OK, les cinq autres équipements sont vérifiés, "
        "le code de sortie vaut 1 et aucun processus n'est interrompu. Un second "
        "test simule un mauvais câblage (SW3-ACC répond SW1-CORE) : seul cet "
        "équipement est abandonné, avec un message explicite."
    )


def section_limits(document: Document) -> None:
    document.add_heading("6. Difficultés, limites et perspectives", level=1)
    document.add_heading("Difficultés rencontrées", level=2)
    bullet(
        document,
        "le document d'atelier détaillé n'était pas disponible ; la topologie et "
        "le plan d'adressage ont été reconstruits à partir du recueil de TP et "
        "documentés explicitement (docs/topologie.md) ;",
        "Topologie : ",
    )
    bullet(
        document,
        "aucun équipement physique n'était accessible pendant le développement. "
        "Le chemin Netmiko est couvert par des tests unitaires et un lab jumeau ; "
        "la recette sur matériel réel reste à exécuter selon la procédure fournie ;",
        "Matériel : ",
    )
    bullet(
        document,
        "les sorties IOS diffèrent selon les plates-formes (colonnes, versions). "
        "Les parseurs ont été volontairement tolérants et testés sur des sorties "
        "représentatives ;",
        "Hétérogénéité : ",
    )
    bullet(
        document,
        "la restauration d'un running-config complet est fragile (secrets "
        "chiffrés, lignes générées, boot). L'outil filtre ces lignes et documente "
        "la limite ; la restauration reste best-effort et exige --yes.",
        "Restauration : ",
    )
    document.add_heading("Limites assumées", level=2)
    document.add_paragraph(
        "Le management, les comptes et SSH sont hors périmètre. La convention de "
        "nommage est stricte : un hostname hors format est refusé pour cet "
        "équipement plutôt que deviné. La simulation ne remplace pas une recette "
        "réelle et ne reproduit pas toutes les subtilités d'IOS."
    )
    document.add_heading("Perspectives", level=2)
    document.add_paragraph(
        "Les évolutions naturelles sont l'intégration d'un inventaire dynamique "
        "(NetBox), la génération des configurations par gabarits Jinja2, "
        "l'exécution en CI avec un lab virtualisé (EVE-NG, containerlab), des "
        "tests de non-régression sur équipements réels et une journalisation "
        "centralisée. Le découpage actuel permet ces ajouts sans remettre en "
        "cause le pipeline."
    )


def section_conclusion(document: Document) -> None:
    document.add_heading("7. Conclusion", level=1)
    document.add_paragraph(
        "L'outil livré répond aux exigences fonctionnelles du cahier des charges : "
        "inventaire externalisé et validé, autodétection SSHDetect, rôle déduit du "
        "hostname réel, sauvegarde horodatée, migration OSPF vers EIGRP pilotée "
        "par des fichiers externes, PortFast limité aux ports d'accès, "
        "save_config(), isolation des erreurs, logs et rapports. La qualité "
        "logicielle est appuyée par 51 tests, une simulation hors-ligne et une "
        "documentation d'exploitation."
    )
    document.add_paragraph(
        "La démonstration hors-ligne reproduit le critère de succès minimal : "
        "après exécution, PC1 et PC2 communiquent à 100 % et l'ensemble des "
        "contrôles est au vert. La transposition au lab physique est décrite pas "
        "à pas dans docs/topologie.md ; elle constitue la prochaine étape de "
        "validation."
    )


def annex(document: Document) -> None:
    document.add_heading("Annexe — Commandes et organisation du dépôt", level=1)
    code_block(
        document,
        "python -m pip install -r requirements.txt\n"
        "Copy-Item .env.example .env      # renseigner les identifiants\n"
        "python -m pytest -q              # 51 tests\n"
        "python -m src.main deploy --dry-run\n"
        "python -m src.main run           # lab réel\n"
        "python -m src.main run --simulate\n"
        "python -m src.main verify\n"
        "python -m src.main restore --from backups/<run> --yes",
    )
    add_table(
        document,
        ["Élément", "Contenu"],
        [
            ["configs/", "une configuration par hostname réel (R1-DKR, SW1-CORE, ...)"],
            ["inventory.yaml", "équipements, sites, attentes de vérification, noms des variables d'environnement"],
            ["src/", "modules inventory, utils, net, deploy, verify, simulate, main"],
            ["tests/", "51 tests pytest (unitaires, intégration, CLI)"],
            ["docs/", "topologie, plan d'adressage, résultats de simulation"],
            ["examples/", "extension à un troisième site (Thiès)"],
            ["rapport/", "ce document, source DOCX et PDF"],
        ],
        widths=[4.0, 12.6],
    )
    document.add_paragraph(
        "Les artefacts d'exécution (backups/, logs/, reports/, .env) sont ignorés "
        "par Git. Le dépôt ne contient donc aucun secret ni état de lab."
    )


def build_document() -> Document:
    document = Document()
    section = document.sections[0]
    section.page_height = Cm(29.7)
    section.page_width = Cm(21.0)
    section.top_margin = Cm(1.9)
    section.bottom_margin = Cm(1.8)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    add_page_number_footer(section)
    configure_styles(document)

    title_page(document)
    table_of_contents(document)
    section_context(document)
    section_topology(document)
    section_architecture(document)
    section_choices(document)
    section_tests(document)
    section_limits(document)
    section_conclusion(document)
    annex(document)

    core = document.core_properties
    core.title = "Automatisation d'un réseau campus multi-sites avec Python et Netmiko"
    core.subject = "Projet de fin de cours Cisco DevNet — Groupe-ISI"
    core.author = "Étudiant du cours DevNet"
    core.keywords = "Netmiko, SSHDetect, EIGRP, OSPF, STP, Python, DevNet"
    return document


def convert_to_pdf(docx_path: Path) -> Path:
    soffice = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
    if not soffice.is_file():
        raise FileNotFoundError(f"LibreOffice introuvable : {soffice}")
    subprocess.run(
        [
            str(soffice),
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(docx_path.parent),
            str(docx_path),
        ],
        check=True,
        timeout=180,
    )
    return docx_path.with_suffix(".pdf")


def main() -> int:
    parser = argparse.ArgumentParser(description="Génère le rapport technique.")
    parser.add_argument("--no-pdf", action="store_true", help="ne pas convertir en PDF")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    document = build_document()
    document.save(DOCX_PATH)
    print(f"DOCX : {DOCX_PATH}")

    if not args.no_pdf:
        pdf = convert_to_pdf(DOCX_PATH)
        print(f"PDF  : {pdf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
