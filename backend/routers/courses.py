"""Routes API pour l'importation, la prévisualisation structurée, l'OCR et la gestion des cours."""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from backend.database import get_connection, utc_now_iso
from backend.schemas import CourseCreate, CourseUpdate, StructureParseRequest
from backend.services.extractor import ExtractionError, extract_file
from backend.services.structure import parse_structured_blocks

router = APIRouter(prefix="/api/courses", tags=["courses"])


def _serialize_course(row: Any, include_content: bool = True) -> dict[str, Any]:
    content = row["content"] or ""
    data = {
        "id": row["id"],
        "folder_id": row["folder_id"],
        "folder_name": row["folder_name"] if "folder_name" in row.keys() else None,
        "folder_color": row["folder_color"] if "folder_color" in row.keys() else None,
        "title": row["title"],
        "source_files": json.loads(row["source_files_json"] or "[]"),
        "char_count": len(content),
        "word_count": len(re.findall(r"\S+", content)),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if include_content:
        data["content"] = content
        blocks, summary = parse_structured_blocks(content)
        data["structure"] = blocks
        data["structure_summary"] = summary
    else:
        preview = content.strip().replace("\n", " ")
        data["preview"] = preview[:180] + ("..." if len(preview) > 180 else "")
    if "deck_count" in row.keys():
        data["deck_count"] = row["deck_count"] or 0
    if "total_cards" in row.keys():
        data["total_cards"] = row["total_cards"] or 0
    if "mastered_cards" in row.keys():
        data["mastered_cards"] = row["mastered_cards"] or 0
    return data


@router.post("/parse-structure")
def parse_course_structure(payload: StructureParseRequest):
    """Analyse un texte Markdown en blocs typés (titres, paragraphes, listes, tableaux) pour l'aperçu."""
    blocks, summary = parse_structured_blocks(payload.content)
    return {
        "structure": blocks,
        "structure_summary": summary,
        "blocks": blocks,
        "summary": summary,
    }


@router.post("/extract")
async def extract_uploaded_files(files: list[UploadFile] = File(...)):
    """Extrait localement le contenu structuré de un ou plusieurs fichiers (PDF, images OCR, TXT, DOCX)."""
    if not files:
        raise HTTPException(status_code=400, detail="Aucun fichier fourni.")

    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'ocr_engine'"
        ).fetchone()
        ocr_engine = row["value"] if row else "auto"

    extracted_files: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for upload in files:
        filename = upload.filename or "document"
        try:
            raw_bytes = await upload.read()
            res = extract_file(filename=filename, raw_bytes=raw_bytes, ocr_engine=ocr_engine)
            extracted_files.append(
                {
                    "filename": res["filename"],
                    "file_type": res["file_type"],
                    "char_count": res["char_count"],
                    "word_count": res["word_count"],
                    "pages": res.get("pages", 1),
                    "ocr_used": res.get("ocr_used", False),
                    "ocr_engine": res.get("ocr_engine"),
                    "text": res["text"],
                    "structure": res.get("structure", []),
                    "structure_summary": res.get("structure_summary", {}),
                }
            )
        except ExtractionError as exc:
            errors.append({"filename": filename, "error": str(exc)})
        except Exception as exc:
            errors.append({"filename": filename, "error": f"Erreur inattendue : {exc}"})
        finally:
            await upload.close()

    if not extracted_files and errors:
        joined = " ; ".join(f"{e['filename']} : {e['error']}" for e in errors)
        raise HTTPException(status_code=400, detail=joined)

    if len(extracted_files) > 1:
        combined_text = "\n\n".join(
            f"# {item['filename']}\n\n{item['text']}" for item in extracted_files
        )
    else:
        combined_text = extracted_files[0]["text"]
    combined_blocks, combined_summary = parse_structured_blocks(combined_text)

    return {
        "files": extracted_files,
        "errors": errors,
        "combined_text": combined_text,
        "structure": combined_blocks,
        "structure_summary": combined_summary,
        "combined_structure": combined_blocks,
        "combined_summary": combined_summary,
    }


@router.get("")
def list_courses(folder_id: int | None = Query(default=None)):
    with get_connection() as conn:
        query = """
            SELECT
                c.*,
                f.name AS folder_name,
                f.color AS folder_color,
                COUNT(DISTINCT d.id) AS deck_count,
                COUNT(ca.id) AS total_cards,
                SUM(CASE WHEN ca.status = 'mastered' THEN 1 ELSE 0 END) AS mastered_cards
            FROM courses c
            LEFT JOIN folders f ON f.id = c.folder_id
            LEFT JOIN decks d ON d.course_id = c.id
            LEFT JOIN cards ca ON ca.deck_id = d.id
        """
        params: list[Any] = []
        if folder_id is not None:
            query += " WHERE c.folder_id = ?"
            params.append(folder_id)
        query += " GROUP BY c.id ORDER BY c.updated_at DESC, c.id DESC"
        rows = conn.execute(query, params).fetchall()
        return {"courses": [_serialize_course(r, include_content=False) for r in rows]}


@router.get("/{course_id}")
def get_course(course_id: int):
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT c.*, f.name AS folder_name, f.color AS folder_color
            FROM courses c
            LEFT JOIN folders f ON f.id = c.folder_id
            WHERE c.id = ?
            """,
            (course_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Cours introuvable.")

        deck_rows = conn.execute(
            """
            SELECT
                d.*,
                COUNT(ca.id) AS total_cards,
                SUM(CASE WHEN ca.status = 'mastered' THEN 1 ELSE 0 END) AS mastered_cards,
                SUM(CASE WHEN ca.status = 'to_review' THEN 1 ELSE 0 END) AS to_review_cards,
                SUM(CASE WHEN ca.status = 'unseen' THEN 1 ELSE 0 END) AS unseen_cards,
                SUM(CASE WHEN ca.error_count > 0 THEN 1 ELSE 0 END) AS error_history_cards,
                (
                    SELECT s.id FROM study_sessions s
                    WHERE s.deck_id = d.id AND s.status = 'in_progress'
                    ORDER BY s.updated_at DESC, s.id DESC LIMIT 1
                ) AS active_session_id,
                (
                    SELECT s.round_number FROM study_sessions s
                    WHERE s.deck_id = d.id AND s.status = 'in_progress'
                    ORDER BY s.updated_at DESC, s.id DESC LIMIT 1
                ) AS active_session_round
            FROM decks d
            LEFT JOIN cards ca ON ca.deck_id = d.id
            WHERE d.course_id = ?
            GROUP BY d.id
            ORDER BY d.created_at DESC, d.id DESC
            """,
            (course_id,),
        ).fetchall()

        decks = []
        for d in deck_rows:
            total = d["total_cards"] or 0
            mastered = d["mastered_cards"] or 0
            decks.append(
                {
                    "id": d["id"],
                    "course_id": d["course_id"],
                    "title": d["title"],
                    "exercise_types": json.loads(d["exercise_types_json"] or "[]"),
                    "difficulty": d["difficulty"],
                    "model_used": d["model_used"],
                    "coverage_info": json.loads(d["coverage_info_json"] or "{}"),
                    "total_cards": total,
                    "mastered_cards": mastered,
                    "to_review_cards": d["to_review_cards"] or 0,
                    "unseen_cards": d["unseen_cards"] or 0,
                    "error_history_cards": d["error_history_cards"] or 0,
                    "progress_percent": round((mastered / total) * 100, 1) if total else 0.0,
                    "active_session_id": d["active_session_id"],
                    "active_session_round": d["active_session_round"],
                    "created_at": d["created_at"],
                }
            )

        course_data = _serialize_course(row, include_content=True)
        course_data["decks"] = decks
        return course_data


@router.post("", status_code=201)
def create_course(payload: CourseCreate):
    title = payload.title.strip()
    content = payload.content.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Le titre du cours est requis.")
    if not content:
        raise HTTPException(status_code=400, detail="Le contenu du cours ne peut pas être vide.")

    now = utc_now_iso()
    with get_connection() as conn:
        if payload.folder_id is not None:
            folder = conn.execute(
                "SELECT id FROM folders WHERE id = ?", (payload.folder_id,)
            ).fetchone()
            if not folder:
                raise HTTPException(status_code=404, detail="Dossier sélectionné introuvable.")

        cur = conn.execute(
            """
            INSERT INTO courses (folder_id, title, content, source_files_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload.folder_id,
                title,
                content,
                json.dumps(payload.source_files),
                now,
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT c.*, f.name AS folder_name, f.color AS folder_color
            FROM courses c
            LEFT JOIN folders f ON f.id = c.folder_id
            WHERE c.id = ?
            """,
            (cur.lastrowid,),
        ).fetchone()
        return _serialize_course(row, include_content=True)


@router.patch("/{course_id}")
def update_course(course_id: int, payload: CourseUpdate):
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM courses WHERE id = ?", (course_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Cours introuvable.")

        title = payload.title.strip() if payload.title is not None else existing["title"]
        if not title:
            raise HTTPException(status_code=400, detail="Le titre ne peut pas être vide.")

        content = (
            payload.content.strip() if payload.content is not None else existing["content"]
        )
        if not content:
            raise HTTPException(
                status_code=400, detail="Le texte du cours ne peut pas être vide."
            )

        folder_id = existing["folder_id"]
        if payload.clear_folder:
            folder_id = None
        elif payload.folder_id is not None:
            folder = conn.execute(
                "SELECT id FROM folders WHERE id = ?", (payload.folder_id,)
            ).fetchone()
            if not folder:
                raise HTTPException(status_code=404, detail="Dossier introuvable.")
            folder_id = payload.folder_id

        now = utc_now_iso()
        conn.execute(
            """
            UPDATE courses
            SET title = ?, content = ?, folder_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (title, content, folder_id, now, course_id),
        )
        row = conn.execute(
            """
            SELECT c.*, f.name AS folder_name, f.color AS folder_color
            FROM courses c
            LEFT JOIN folders f ON f.id = c.folder_id
            WHERE c.id = ?
            """,
            (course_id,),
        ).fetchone()
        return _serialize_course(row, include_content=True)


@router.delete("/{course_id}")
def delete_course(course_id: int):
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM courses WHERE id = ?", (course_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Cours introuvable.")
        conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        return {"deleted": True, "id": course_id}
