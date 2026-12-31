"""Tests de l'extraction locale multi-formats et de l'OCR."""

from __future__ import annotations

import io
from pathlib import Path
import pymupdf as fitz
import pytest
from docx import Document
from PIL import Image, ImageDraw, ImageFont

from backend.services.extractor import ExtractionError, extract_file


def _render_text_png_bytes(lines: list[str]) -> bytes:
    img = Image.new("RGB", (1300, 320), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 34)
    except Exception:
        font = ImageFont.load_default()
    y = 40
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += 65
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_extract_txt_utf8_and_cp1252():
    utf8_bytes = "Les équations différentielles du premier ordre.\nChapitre 2.".encode("utf-8")
    res = extract_file("cours.txt", utf8_bytes)
    assert "équations différentielles" in res["text"]
    assert res["ocr_used"] is False
    assert res["file_type"] == "txt"

    cp1252_bytes = "Théorème de Thalès et géométrie.".encode("cp1252")
    res2 = extract_file("notes.txt", cp1252_bytes)
    assert "Théorème de Thalès" in res2["text"]


def test_extract_docx_paragraphs_and_tables():
    doc = Document()
    doc.add_heading("Biologie cellulaire", level=1)
    doc.add_paragraph("La mitochondrie produit l'ATP par respiration cellulaire.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Organite"
    table.cell(0, 1).text = "Rôle"
    table.cell(1, 0).text = "Ribosome"
    table.cell(1, 1).text = "Synthèse des protéines"
    buf = io.BytesIO()
    doc.save(buf)

    res = extract_file("biologie.docx", buf.getvalue())
    assert "# Biologie cellulaire" in res["text"]
    assert "| Organite | Rôle |" in res["text"]
    assert "| Ribosome | Synthèse des protéines |" in res["text"]
    assert res["structure_summary"]["headings"] == 1
    assert res["structure_summary"]["tables"] == 1
    assert res["ocr_used"] is False


def test_extract_multicolumn_table_and_headers_pdf():
    doc = fitz.open()
    for page_idx, title_txt in enumerate(
        ["Chapitre 1 : Les grandes crises économiques", "Chapitre 2 : La reconstruction"],
        start=1,
    ):
        p = doc.new_page(width=595, height=842)
        p.insert_text((50, 35), "Cours d Histoire Contemporaine", fontsize=9)
        p.insert_text((280, 815), f"Page {page_idx} / 2", fontsize=9)
        p.insert_text((50, 75), title_txt, fontsize=18)

        if page_idx == 1:
            for i, line in enumerate(
                [
                    "En octobre 1929, la bourse de Wall Street",
                    "connaît un effondrement historique qui",
                    "déclenche la Grande Dépression.",
                ]
            ):
                p.insert_text((50, 120 + i * 16), line, fontsize=10.5)
            for i, line in enumerate(
                [
                    "Face au chômage de masse, Roosevelt",
                    "lance le New Deal en 1933 pour",
                    "soutenir les banques et les travaux.",
                ]
            ):
                p.insert_text((315, 120 + i * 16), line, fontsize=10.5)

            shape = p.new_shape()
            x0, y0, w, h = 50, 210, 480, 90
            for r in range(4):
                shape.draw_line((x0, y0 + r * 30), (x0 + w, y0 + r * 30))
            for c in range(4):
                shape.draw_line((x0 + c * 160, y0), (x0 + c * 160, y0 + h))
            shape.finish(color=(0, 0, 0), width=1)
            shape.commit()
            rows = [
                ["Année", "Événement", "Pays"],
                ["1929", "Krach boursier", "États-Unis"],
                ["1936", "Accords de Matignon", "France"],
            ]
            for ri, row in enumerate(rows):
                for ci, val in enumerate(row):
                    p.insert_text((x0 + ci * 160 + 8, y0 + ri * 30 + 20), val, fontsize=10.5)

            p.insert_text((62, 340), "- Chute du commerce mondial.", fontsize=10.5)
            p.insert_text((62, 360), "- Montée des tensions en Europe.", fontsize=10.5)
        else:
            p.insert_text((50, 120), "Le plan Marshall finance la reconstruction européenne en 1947.", fontsize=10.5)

    pdf_bytes = doc.tobytes()
    doc.close()

    res = extract_file("histoire_complexe.pdf", pdf_bytes)
    txt = res["text"]
    assert "Cours d Histoire Contemporaine" not in txt
    assert "Page 1 / 2" not in txt
    assert "# Chapitre 1 : Les grandes crises économiques" in txt
    # La colonne gauche doit précéder intégralement la colonne droite
    idx_krach = txt.index("En octobre 1929, la bourse de Wall Street connaît un effondrement historique qui déclenche la Grande Dépression.")
    idx_roosevelt = txt.index("Face au chômage de masse, Roosevelt lance le New Deal en 1933 pour soutenir les banques et les travaux.")
    assert idx_krach < idx_roosevelt
    assert "| Année | Événement | Pays |" in txt
    assert "| 1929 | Krach boursier | États-Unis |" in txt
    assert "- Chute du commerce mondial." in txt
    assert res["structure_summary"]["tables"] == 1
    assert res["structure_summary"]["lists"] == 1


    # Vérification qu'un tableau avec colonne vide intercalée est nettoyé automatiquement
    from backend.services.layout_parser import format_markdown_table
    cleaned_md = format_markdown_table([
        ["Savant", "", "Année"],
        ["Copernic", "", "1543"],
    ])
    assert cleaned_md == "| Savant | Année |\n| --- | --- |\n| Copernic | 1543 |"


def test_extract_scanned_pdf_table_triggers_ocr():
    img_doc = fitz.open()
    sp = img_doc.new_page(width=595, height=400)
    sp.insert_text((50, 45), "Tableau comparatif des régimes", fontsize=16)
    shape = sp.new_shape()
    x0, y0, w, h = 50, 90, 490, 90
    for r in range(4):
        shape.draw_line((x0, y0 + r * 30), (x0 + w, y0 + r * 30))
    for c in range(4):
        shape.draw_line((x0 + c * 163, y0), (x0 + c * 163, y0 + h))
    shape.finish(color=(0, 0, 0), width=1)
    shape.commit()
    rows = [
        ["Régime", "Principe", "Exemple"],
        ["Démocratie", "Pouvoir du peuple", "Athènes"],
        ["Oligarchie", "Petit groupe", "Sparte"],
    ]
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            sp.insert_text((x0 + ci * 163 + 8, y0 + ri * 30 + 20), val, fontsize=11)
    pix = sp.get_pixmap(matrix=fitz.Matrix(2.2, 2.2), alpha=False)
    img_doc.close()

    scan_doc = fitz.open()
    p = scan_doc.new_page(width=595, height=400)
    p.insert_image(fitz.Rect(0, 0, 595, 400), stream=pix.tobytes("png"))
    pdf_bytes = scan_doc.tobytes()
    scan_doc.close()

    res = extract_file("tableau_scanne.pdf", pdf_bytes)
    assert res["ocr_used"] is True
    assert res["structure_summary"]["tables"] == 1
    assert "| Démocratie | Pouvoir du peuple | Athènes |" in res["text"]


def test_extract_text_pdf_multipage():
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((50, 80), "Page 1 : La Révolution française commence en 1789 avec la prise de la Bastille.", fontsize=12)
    p2 = doc.new_page()
    p2.insert_text((50, 80), "Page 2 : La Déclaration des droits de l'homme et du citoyen est adoptée en août 1789.", fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()

    res = extract_file("histoire.pdf", pdf_bytes)
    assert res["pages"] == 2
    assert res["ocr_used"] is False
    assert "Bastille" in res["text"]
    assert "citoyen" in res["text"]


def test_extract_image_webp_png_ocr():
    png_bytes = _render_text_png_bytes(["La photosynthèse transforme la lumière en énergie."])
    res_png = extract_file("schema.png", png_bytes)
    assert res_png["ocr_used"] is True
    assert "photosynth" in res_png["text"].lower()

    img = Image.open(io.BytesIO(png_bytes))
    webp_buf = io.BytesIO()
    img.save(webp_buf, format="WEBP")
    res_webp = extract_file("photo.webp", webp_buf.getvalue())
    assert res_webp["ocr_used"] is True
    assert "lumiere" in res_webp["text"].lower() or "lumière" in res_webp["text"].lower()


def test_extract_scanned_pdf_triggers_ocr():
    png_bytes = _render_text_png_bytes(["Loi d'Ohm : la tension U égale R fois I."])
    doc = fitz.open()
    page = doc.new_page(width=800, height=400)
    page.insert_image(fitz.Rect(20, 20, 780, 280), stream=png_bytes)
    pdf_bytes = doc.tobytes()
    doc.close()

    res = extract_file("scan_physique.pdf", pdf_bytes)
    assert res["ocr_used"] is True
    assert res["ocr_pages"] == 1
    assert "tension" in res["text"].lower()


def test_extraction_error_handling():
    with pytest.raises(ExtractionError, match="Format non supporté"):
        extract_file("archive.zip", b"1234")

    with pytest.raises(ExtractionError, match="vide"):
        extract_file("vide.txt", b"")

    with pytest.raises(ExtractionError):
        extract_file("corrompu.pdf", b"not-a-pdf-at-all")

    # PDF chiffré par mot de passe
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((50, 50), "Texte secret")
    enc_bytes = doc.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner123",
        user_pw="user123",
    )
    doc.close()
    with pytest.raises(ExtractionError, match="mot de passe"):
        extract_file("protege.pdf", enc_bytes)
