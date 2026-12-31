"""Tests d'intégration FastAPI bout-en-bout."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.database import get_connection, utc_now_iso
from backend.main import app


def test_full_api_workflow(temp_db):
    client = TestClient(app)

    # Healthcheck & System bootstrap
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["app"] == "Revia"

    boot = client.get("/api/system/bootstrap")
    assert boot.status_code == 200
    assert boot.json()["components"]["database"]["ok"] is True
    assert boot.json()["components"]["extractors"]["ok"] is True

    # Dossiers CRUD
    f_res = client.post("/api/folders", json={"name": "Physique", "color": "#38bdf8"})
    assert f_res.status_code == 201
    folder_id = f_res.json()["id"]

    assert client.patch(f"/api/folders/{folder_id}", json={"name": "Physique-Chimie"}).status_code == 200

    # Extraction multi-fichiers (1 TXT valide + 1 extension refusée -> tolérance partielle)
    extract_res = client.post(
        "/api/courses/extract",
        files=[
            ("files", ("chap1.txt", "# Mécanique\n\nL'énergie cinétique vaut Ec = 1/2 m v².".encode("utf-8"), "text/plain")),
            ("files", ("bad.exe", b"binary", "application/octet-stream")),
        ],
    )
    assert extract_res.status_code == 200
    body = extract_res.json()
    assert len(body["files"]) == 1
    assert len(body["errors"]) == 1
    assert "cinétique" in body["combined_text"]
    assert body["structure_summary"]["headings"] == 1

    # Vérification endpoint parse-structure
    ps_res = client.post(
        "/api/courses/parse-structure",
        json={"content": "# Titre\n\n| A | B |\n| --- | --- |\n| 1 | 2 |"},
    )
    assert ps_res.status_code == 200
    assert ps_res.json()["structure_summary"]["tables"] == 1

    # Création + modification cours
    c_res = client.post(
        "/api/courses",
        json={
            "title": "Mécanique classique",
            "content": body["combined_text"],
            "folder_id": folder_id,
            "source_files": [{"filename": "chap1.txt", "file_type": "txt"}],
        },
    )
    assert c_res.status_code == 201
    course_id = c_res.json()["id"]

    assert client.patch(
        f"/api/courses/{course_id}",
        json={"content": body["combined_text"] + "\nL'énergie potentielle dépend de la hauteur."},
    ).status_code == 200

    # Seed d'un deck pour tester révisions, édition de carte, stats et export
    now = utc_now_iso()
    with get_connection() as conn:
        d_id = conn.execute(
            "INSERT INTO decks (course_id, title, exercise_types_json, difficulty, model_used, created_at) VALUES (?, ?, '[\"flashcard\"]', 'moyen', 'qwen2.5:3b', ?)",
            (course_id, "Deck Énergie", now),
        ).lastrowid
        conn.execute(
            "INSERT INTO cards (deck_id, position, card_type, difficulty, question, answer) VALUES (?, 1, 'flashcard', 'facile', 'Formule de Ec ?', '1/2 m v²')",
            (d_id,),
        )
        c2_id = conn.execute(
            "INSERT INTO cards (deck_id, position, card_type, difficulty, question, answer) VALUES (?, 2, 'flashcard', 'moyen', 'De quoi dépend Ep ?', 'De la hauteur')",
            (d_id,),
        ).lastrowid

    # Édition d'une carte et renommage du deck
    assert client.patch(f"/api/decks/cards/{c2_id}", json={"answer": "De la masse et de la hauteur"}).status_code == 200
    assert client.patch(f"/api/decks/{d_id}", json={"title": "Deck Énergie v2"}).status_code == 200

    # Session de révision via API
    s_res = client.post("/api/study/sessions", json={"deck_id": d_id, "mode": "full"})
    assert s_res.status_code == 200
    sess = s_res.json()
    sid = sess["session_id"]

    ans1 = client.post(
        f"/api/study/sessions/{sid}/answer",
        json={"card_id": sess["current_card"]["id"], "knew_it": True, "elapsed_seconds": 6},
    ).json()
    ans2 = client.post(
        f"/api/study/sessions/{sid}/answer",
        json={"card_id": ans1["current_card"]["id"], "knew_it": True, "elapsed_seconds": 11},
    ).json()
    assert ans2["status"] == "completed"
    assert ans2["progress_percent"] == 100.0

    # Stats & Settings & Export
    stats = client.get("/api/stats").json()
    assert stats["summary"]["mastered_cards"] == 2
    assert stats["summary"]["completed_sessions"] == 1

    set_res = client.patch(
        "/api/settings",
        json={"default_card_count": 15, "strict_source_mode": True},
    )
    assert set_res.status_code == 200
    assert set_res.json()["settings"]["default_card_count"] == 15

    exp_res = client.get("/api/settings/export")
    assert exp_res.status_code == 200
    assert len(exp_res.json()["courses"]) == 1

    # Reset stats puis suppression cours
    assert client.post("/api/settings/reset-stats").status_code == 200
    assert client.get("/api/stats").json()["summary"]["mastered_cards"] == 0
    assert client.delete(f"/api/courses/{course_id}").status_code == 200
    assert client.delete(f"/api/folders/{folder_id}").status_code == 200
