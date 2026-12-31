"""Routes API pour la gestion des dossiers et matières."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.database import get_connection, utc_now_iso
from backend.schemas import FolderCreate, FolderUpdate

router = APIRouter(prefix="/api/folders", tags=["folders"])


@router.get("")
def list_folders():
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT f.*, COUNT(c.id) AS course_count
            FROM folders f
            LEFT JOIN courses c ON c.folder_id = f.id
            GROUP BY f.id
            ORDER BY f.name COLLATE NOCASE ASC
            """
        ).fetchall()
        return {"folders": [dict(r) for r in rows]}


@router.post("", status_code=201)
def create_folder(payload: FolderCreate):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Le nom du dossier est requis.")
    now = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO folders (name, color, icon, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (name, payload.color.strip() or "#60a5fa", payload.icon.strip() or "folder", now),
        )
        row = conn.execute(
            "SELECT *, 0 AS course_count FROM folders WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return dict(row)


@router.patch("/{folder_id}")
def update_folder(folder_id: int, payload: FolderUpdate):
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM folders WHERE id = ?", (folder_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Dossier introuvable.")

        name = payload.name.strip() if payload.name is not None else existing["name"]
        if not name:
            raise HTTPException(status_code=400, detail="Le nom du dossier ne peut pas être vide.")
        color = payload.color.strip() if payload.color is not None else existing["color"]
        icon = payload.icon.strip() if payload.icon is not None else existing["icon"]

        conn.execute(
            "UPDATE folders SET name = ?, color = ?, icon = ? WHERE id = ?",
            (name, color, icon, folder_id),
        )
        row = conn.execute(
            """
            SELECT f.*, COUNT(c.id) AS course_count
            FROM folders f
            LEFT JOIN courses c ON c.folder_id = f.id
            WHERE f.id = ?
            GROUP BY f.id
            """,
            (folder_id,),
        ).fetchone()
        return dict(row)


@router.delete("/{folder_id}")
def delete_folder(folder_id: int):
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM folders WHERE id = ?", (folder_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Dossier introuvable.")
        conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
        return {"deleted": True, "id": folder_id}
