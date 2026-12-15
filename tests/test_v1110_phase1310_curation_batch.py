"""Testes unitários do pipeline genérico de curadoria em lote (Fase 13.10)."""
import admin_bibliographic_service as absrv
from database import get_db


def test_curation_batch_dry_run_locks_and_revert(client):
    # Cria dois livros sintéticos diretamente no banco de teste
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO books (id, source_id, title, author, filename, rel_path, filesize, format, manual_lock_fields)
            VALUES
                ('cur-b1', 1, 'titulo-contaminado-vol-1', 'Adobe InDesign', 'b1.pdf', 'b1.pdf', 1000, 'pdf', '[]'),
                ('cur-b2', 1, 'Titulo Travado', 'Autor Manual', 'b2.pdf', 'b2.pdf', 1000, 'pdf', '["title","author"]')
            """
        )

    proposals = [
        {
            "book_id": "cur-b1",
            "changes": {"title": "Título Limpo — Vol. 1", "author": "Autor Real", "series_name": "Série Exemplo"},
            "provenance": {"title": "pdf_title_page", "author": "pdf_cip"},
            "confidence": 0.98,
        },
        {
            "book_id": "cur-b2",
            "changes": {"title": "Tentativa Sobrescrita", "author": "Outro Autor", "publisher": "Editora Nova"},
            "provenance": {"publisher": "pdf_cip"},
            "confidence": 0.95,
        },
    ]

    # 1. Dry-run não altera o banco e respeita manual_lock_fields
    dry = absrv.apply_curation_batch_proposals(proposals, admin_user_id=1, batch_id="batch_test_01", dry_run=True)
    assert dry["dry_run"] is True
    assert dry["affected_count"] == 2
    assert dry["history_ids"] == []
    b2_prev = next(p for p in dry["preview"] if p["book_id"] == "cur-b2")
    assert set(b2_prev["skipped_locked_fields"]) == {"title", "author"}
    assert list(b2_prev["changes"].keys()) == ["publisher"]

    with get_db() as conn:
        row1 = conn.execute("SELECT title, author FROM books WHERE id = 'cur-b1'").fetchone()
        assert row1["title"] == "titulo-contaminado-vol-1"

    # 2. Aplicação real preserva campos travados e registra histórico reversível
    applied = absrv.apply_curation_batch_proposals(proposals, admin_user_id=1, batch_id="batch_test_01", dry_run=False)
    assert applied["dry_run"] is False
    assert applied["affected_count"] == 2
    assert len(applied["history_ids"]) == 2

    with get_db() as conn:
        row1 = conn.execute("SELECT title, author, manual_lock_fields FROM books WHERE id = 'cur-b1'").fetchone()
        row2 = conn.execute("SELECT title, author, publisher FROM books WHERE id = 'cur-b2'").fetchone()
        assert row1["title"] == "Título Limpo — Vol. 1"
        assert row1["author"] == "Autor Real"
        assert row2["title"] == "Titulo Travado"
        assert row2["author"] == "Autor Manual"
        assert row2["publisher"] == "Editora Nova"

    # 3. Reversão restaura o estado anterior sem afetar o restante
    rev = absrv.revert_bibliographic_change(applied["history_ids"][0], admin_user_id=1)
    assert rev is not None
    with get_db() as conn:
        row1_after = conn.execute("SELECT title, author FROM books WHERE id = 'cur-b1'").fetchone()
        assert row1_after["title"] == "titulo-contaminado-vol-1"
        assert row1_after["author"] == "Adobe InDesign"
