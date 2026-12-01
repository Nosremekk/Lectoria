"""
Módulo de banco de dados SQLite para o Lectoria.
Gerencia conexão, modo WAL, chaves estrangeiras e controle de migrações de schema.
"""

import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Generator, Optional
import config

SCHEMA_VERSION = 15


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Cria e configura uma conexão com o SQLite."""
    conn = sqlite3.connect(
        str(db_path or config.DB_PATH),
        timeout=30.0,
    )
    # Permite acessar colunas como dicionário: row['title']
    conn.row_factory = sqlite3.Row
    # Otimizações de desempenho e concorrência para leitura/escrita
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def get_db(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    """Context manager para operações de banco de dados com commit/rollback seguro."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    """
    Inicializa as tabelas do banco de dados e executa migrações necessárias.
    Quando há migrações pendentes em um banco preexistente, gera automaticamente
    uma cópia de segurança pré-migração e valida a integridade antes e depois.
    """
    target_db = Path(db_path or config.DB_PATH).resolve()
    target_db.parent.mkdir(parents=True, exist_ok=True)

    with get_db(target_db) as conn:
        cursor = conn.cursor()

        # Tabela de controle de versão de migrações
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )

        cursor.execute("SELECT MAX(version) FROM schema_migrations;")
        current_version = cursor.fetchone()[0] or 0
        conn.commit()

        # Se o banco já possui dados (current_version > 0) e precisa migrar para versão superior,
        # cria um backup automático pré-migração e verifica integridade
        pre_migration_bak: Optional[Path] = None
        if 0 < current_version < SCHEMA_VERSION and target_db.exists():
            cursor.execute("PRAGMA integrity_check;")
            chk = cursor.fetchone()
            if not chk or chk[0] != "ok":
                raise sqlite3.DatabaseError(
                    f"Banco de dados '{target_db}' falhou na verificação de integridade antes da migração."
                )

            base_bak_name = f"lectoria_pre_migration_v{current_version}_to_v{SCHEMA_VERSION}"
            pre_migration_bak = target_db.with_name(f"{base_bak_name}.db.bak")
            if pre_migration_bak.exists():
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                counter = 1
                while True:
                    suffix = f"_{ts}" if counter == 1 else f"_{ts}_{counter}"
                    candidate = target_db.with_name(f"{base_bak_name}{suffix}.db.bak")
                    if not candidate.exists():
                        pre_migration_bak = candidate
                        break
                    counter += 1

            bak_conn = sqlite3.connect(str(pre_migration_bak))
            try:
                conn.backup(bak_conn)
            finally:
                bak_conn.close()

        if current_version < SCHEMA_VERSION:
            # Desativa temporariamente PRAGMA foreign_keys fora de transação durante
            # reconstruções de tabelas (ex: books -> books_v4) para evitar que DROP TABLE books
            # dispare ON DELETE CASCADE nas tabelas filhas (reading_progress, highlights, notes, etc.)
            conn.commit()
            conn.execute("PRAGMA foreign_keys=OFF;")
            conn.execute("BEGIN;")

        try:
            if current_version < 1:
                _apply_migration_v1(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (1);")

            if current_version < 2:
                _apply_migration_v2(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (2);")

            if current_version < 3:
                _apply_migration_v3(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (3);")

            if current_version < 4:
                _apply_migration_v4(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (4);")

            if current_version < 5:
                _apply_migration_v5(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (5);")

            if current_version < 6:
                _apply_migration_v6(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (6);")

            if current_version < 7:
                _apply_migration_v7(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (7);")

            if current_version < 8:
                _apply_migration_v8(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (8);")

            if current_version < 9:
                _apply_migration_v9(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (9);")

            if current_version < 10:
                _apply_migration_v10(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (10);")

            if current_version < 11:
                _apply_migration_v11(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (11);")

            if current_version < 12:
                _apply_migration_v12(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (12);")

            if current_version < 13:
                _apply_migration_v13(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (13);")

            if current_version < 14 <= SCHEMA_VERSION:
                _apply_migration_v14(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (14);")

            if current_version < 15 <= SCHEMA_VERSION:
                _apply_migration_v15(cursor)
                cursor.execute("INSERT INTO schema_migrations (version) VALUES (15);")

            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys=ON;")

        # Reconcilia o caminho da fonte padrão #1 ('Biblioteca Principal') caso o projeto
        # tenha sido transferido para outro diretório ou computador (ex: deploy no Positivo C1260)
        _reconcile_default_library_source(cursor)

        if pre_migration_bak is not None:
            cursor.execute("PRAGMA integrity_check;")
            post_chk = cursor.fetchone()
            if not post_chk or post_chk[0] != "ok":
                raise sqlite3.DatabaseError(
                    "Falha de integridade detectada após aplicar migração de schema."
                )
            cursor.execute("PRAGMA foreign_key_check;")
            fk_issues = cursor.fetchall()
            if fk_issues:
                raise sqlite3.DatabaseError(
                    f"Falha de integridade referencial detectada após migração ({len(fk_issues)} violações)."
                )


def _reconcile_default_library_source(cursor: sqlite3.Cursor) -> None:
    """
    Se a fonte inicial #1 ('Biblioteca Principal') apontar para uma pasta 'books'
    de outro computador/caminho que não existe no host atual, atualiza-a para config.LIBRARY_DIR.
    """
    try:
        cursor.execute(
            "SELECT id, name, path FROM library_sources WHERE id = 1;"
        )
        row = cursor.fetchone()
        if not row:
            return
        stored_path = Path(row["path"])
        current_lib_dir = config.LIBRARY_DIR.resolve()
        if (
            row["name"] == "Biblioteca Principal"
            and not stored_path.exists()
            and stored_path.name == "books"
            and current_lib_dir.exists()
        ):
            cursor.execute(
                "SELECT id FROM library_sources WHERE path = ? AND id != 1;",
                (str(current_lib_dir),),
            )
            if not cursor.fetchone():
                cursor.execute(
                    "UPDATE library_sources SET path = ?, last_error = NULL WHERE id = 1;",
                    (str(current_lib_dir),),
                )
    except sqlite3.Error:
        pass


def _apply_migration_v1(cursor: sqlite3.Cursor) -> None:
    """
    Schema V1:
    - users: preparado para futuros perfis de leitura
    - books: metadados, identificador UUID estável, caminho relativo e integridade
    - reading_progress: última página lida por usuário e livro
    """
    # Tabela de usuários (futura expansão para múltiplos leitores na família)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            display_name TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    # Usuário padrão
    cursor.execute(
        """
        INSERT OR IGNORE INTO users (id, username, display_name)
        VALUES (1, 'default', 'Leitor');
        """
    )

    # Tabela de livros
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS books (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            author TEXT,
            filename TEXT NOT NULL,
            rel_path TEXT NOT NULL UNIQUE,
            filesize INTEGER NOT NULL,
            page_count INTEGER DEFAULT 0,
            file_hash TEXT,
            is_missing INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_books_title ON books(title COLLATE NOCASE);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_books_rel_path ON books(rel_path);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_books_is_missing ON books(is_missing);"
    )

    # Tabela de progresso de leitura
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reading_progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL DEFAULT 1,
            book_id TEXT NOT NULL,
            current_page INTEGER NOT NULL DEFAULT 1,
            total_pages INTEGER NOT NULL DEFAULT 1,
            percentage REAL NOT NULL DEFAULT 0.0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
            UNIQUE (user_id, book_id)
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_progress_user_book ON reading_progress(user_id, book_id);"
    )


def _apply_migration_v2(cursor: sqlite3.Cursor) -> None:
    """
    Schema V2:
    - collections: suporte a coleções/categorias personalizadas
    - collection_books: relacionamento muitos-para-muitos entre coleções e livros
    """
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_collections_name ON collections(name COLLATE NOCASE);"
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collection_books (
            collection_id INTEGER NOT NULL,
            book_id TEXT NOT NULL,
            added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (collection_id, book_id),
            FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_books_coll ON collection_books(collection_id);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_books_book ON collection_books(book_id);"
    )


def _apply_migration_v3(cursor: sqlite3.Cursor) -> None:
    """
    Schema V3:
    - highlights: marcações de texto coloridas com retângulos normalizados
    - notes: anotações e comentários vinculados a destaques ou a páginas
    - page_drawings: traços vetoriais de desenho livre por página
    """
    # Destaques / Marca-texto
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS highlights (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL,
            page INTEGER NOT NULL,
            color TEXT NOT NULL DEFAULT '#fef08a',
            rects_json TEXT NOT NULL,
            selected_text TEXT NOT NULL,
            text_context TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_highlights_book ON highlights(book_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_highlights_page ON highlights(book_id, page);")

    # Anotações textuais
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL,
            page INTEGER NOT NULL,
            highlight_id TEXT,
            content TEXT NOT NULL,
            color TEXT DEFAULT '#fef08a',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
            FOREIGN KEY (highlight_id) REFERENCES highlights(id) ON DELETE SET NULL
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_notes_book ON notes(book_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_notes_page ON notes(book_id, page);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_notes_highlight ON notes(highlight_id);")

    # Desenho livre vetorial por página
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS page_drawings (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL,
            page INTEGER NOT NULL,
            strokes_json TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
            UNIQUE(book_id, page)
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_drawings_book_page ON page_drawings(book_id, page);")


def _apply_migration_v4(cursor: sqlite3.Cursor) -> None:
    """
    Schema V4:
    - library_sources: múltiplas fontes de diretórios locais configuráveis
    - books.source_id: vínculo entre livros e sua fonte de origem
    - users: suporte a perfis de leitura com roles ('admin', 'reader') e senhas com hash seguro
    - sessions: tokens de sessão criptográficos para autenticação de usuários
    - isolamento de dados por usuário em collections, highlights, notes e page_drawings
    """
    # 1. Tabela de Fontes de Biblioteca
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS library_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            path TEXT NOT NULL UNIQUE,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_scanned_at TIMESTAMP,
            last_error TEXT
        );
        """
    )
    # Cadastra a biblioteca padrão como fonte inicial (#1)
    canonical_lib = str(config.LIBRARY_DIR.resolve())
    cursor.execute(
        """
        INSERT OR IGNORE INTO library_sources (id, name, path, is_active)
        VALUES (1, 'Biblioteca Principal', ?, 1);
        """,
        (canonical_lib,),
    )

    # 2. Atualização de books para incluir source_id e unicidade por (source_id, rel_path)
    cursor.execute("PRAGMA table_info(books);")
    book_cols = [r["name"] for r in cursor.fetchall()]
    if "source_id" not in book_cols:
        cursor.execute(
            """
            CREATE TABLE books_v4 (
                id TEXT PRIMARY KEY,
                source_id INTEGER NOT NULL DEFAULT 1 REFERENCES library_sources(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                author TEXT,
                filename TEXT NOT NULL,
                rel_path TEXT NOT NULL,
                filesize INTEGER NOT NULL,
                page_count INTEGER DEFAULT 0,
                file_hash TEXT,
                is_missing INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (source_id, rel_path)
            );
            """
        )
        cursor.execute(
            """
            INSERT INTO books_v4 (id, source_id, title, author, filename, rel_path, filesize, page_count, file_hash, is_missing, created_at, updated_at)
            SELECT id, 1, title, author, filename, rel_path, filesize, page_count, file_hash, is_missing, created_at, updated_at FROM books;
            """
        )
        cursor.execute("DROP TABLE books;")
        cursor.execute("ALTER TABLE books_v4 RENAME TO books;")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_title ON books(title COLLATE NOCASE);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_source ON books(source_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_source_rel ON books(source_id, rel_path);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_is_missing ON books(is_missing);")

    # 3. Atualização de users para suportar autenticação e papéis
    cursor.execute("PRAGMA table_info(users);")
    user_cols = [r["name"] for r in cursor.fetchall()]
    if "password_hash" not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN password_hash TEXT;")
    if "role" not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'reader';")
    if "is_active" not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1;")

    cursor.execute(
        """
        INSERT OR IGNORE INTO users (id, username, display_name, role, is_active)
        VALUES (1, 'default', 'Leitor Padrão', 'reader', 1);
        """
    )

    # 4. Tabela de Sessões Autenticadas
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NOT NULL
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);")

    # 5. Adiciona user_id às coleções
    cursor.execute("PRAGMA table_info(collections);")
    col_cols = [r["name"] for r in cursor.fetchall()]
    if "user_id" not in col_cols:
        cursor.execute("ALTER TABLE collections ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_collections_user ON collections(user_id);")

    # 6. Adiciona user_id aos destaques (highlights)
    cursor.execute("PRAGMA table_info(highlights);")
    hl_cols = [r["name"] for r in cursor.fetchall()]
    if "user_id" not in hl_cols:
        cursor.execute("ALTER TABLE highlights ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_highlights_user ON highlights(user_id);")

    # 7. Adiciona user_id às notas
    cursor.execute("PRAGMA table_info(notes);")
    note_cols = [r["name"] for r in cursor.fetchall()]
    if "user_id" not in note_cols:
        cursor.execute("ALTER TABLE notes ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_id);")

    # 8. Atualiza page_drawings para garantir chave única por (book_id, page, user_id)
    cursor.execute("PRAGMA table_info(page_drawings);")
    draw_cols = [r["name"] for r in cursor.fetchall()]
    if "user_id" not in draw_cols:
        cursor.execute(
            """
            CREATE TABLE page_drawings_v4 (
                id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                page INTEGER NOT NULL,
                strokes_json TEXT NOT NULL,
                user_id INTEGER NOT NULL DEFAULT 1,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(book_id, page, user_id)
            );
            """
        )
        cursor.execute(
            """
            INSERT INTO page_drawings_v4 (id, book_id, page, strokes_json, user_id, updated_at)
            SELECT id, book_id, page, strokes_json, 1, updated_at FROM page_drawings;
            """
        )
        cursor.execute("DROP TABLE page_drawings;")
        cursor.execute("ALTER TABLE page_drawings_v4 RENAME TO page_drawings;")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_drawings_book_page_user ON page_drawings(book_id, page, user_id);")


def _apply_migration_v5(cursor: sqlite3.Cursor) -> None:
    """
    Schema V5:
    - Suporte a capas reais (extraídas do PDF), capas personalizadas e cache inteligente na tabela books.
    """
    cursor.execute("PRAGMA table_info(books);")
    book_cols = [r["name"] for r in cursor.fetchall()]

    if "cover_type" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN cover_type TEXT NOT NULL DEFAULT 'none';")
    if "cover_path" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN cover_path TEXT;")
    if "cover_source_hash" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN cover_source_hash TEXT;")
    if "cover_updated_at" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN cover_updated_at TIMESTAMP;")


def _apply_migration_v6(cursor: sqlite3.Cursor) -> None:
    """
    Schema V6:
    - Suporte a formato de arquivo ('pdf' ou 'epub') na tabela books.
    - Suporte a localizador de progresso (CFI / locator) na tabela reading_progress.
    """
    cursor.execute("PRAGMA table_info(books);")
    book_cols = [r["name"] for r in cursor.fetchall()]
    if "format" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN format TEXT NOT NULL DEFAULT 'pdf';")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_format ON books(format);")

    cursor.execute("PRAGMA table_info(reading_progress);")
    prog_cols = [r["name"] for r in cursor.fetchall()]
    if "progress_locator" not in prog_cols:
        cursor.execute("ALTER TABLE reading_progress ADD COLUMN progress_locator TEXT;")


def _apply_migration_v7(cursor: sqlite3.Cursor) -> None:
    """
    Schema V7 — Intelligent Library & Metadata Discovery:
    - Metadados bibliográficos estruturados na tabela books:
      isbn10, isbn13, publisher, publish_year, language, description,
      original_title, work_id, edition, identification_status, identification_score,
      metadata_source, metadata_updated_at, manual_lock_fields.
    - Taxonomia e classificação bibliográfica:
      tabela 'subjects' (id, name, category, subcategory, genre, origin, period)
      tabela 'book_subjects' (book_id, subject_id, is_manual)
    - Tabela 'metadata_candidates' para candidatos e auditoria de correspondência externa.
    - Tabela 'metadata_api_cache' para cache com TTL de requisições Open Library e Google Books.
    - Tabela virtual 'books_fts' (FTS5) para busca textual instantânea de título, autor, descrição, editora e assuntos.
    """
    cursor.execute("PRAGMA table_info(books);")
    book_cols = [r["name"] for r in cursor.fetchall()]

    new_book_cols = [
        ("isbn10", "TEXT"),
        ("isbn13", "TEXT"),
        ("publisher", "TEXT"),
        ("publish_year", "INTEGER"),
        ("language", "TEXT"),
        ("description", "TEXT"),
        ("original_title", "TEXT"),
        ("work_id", "TEXT"),
        ("edition", "TEXT"),
        ("identification_status", "TEXT NOT NULL DEFAULT 'pending'"),
        ("identification_score", "REAL DEFAULT 0.0"),
        ("metadata_source", "TEXT"),
        ("metadata_updated_at", "TIMESTAMP"),
        ("manual_lock_fields", "TEXT DEFAULT '[]'"),
    ]

    for col_name, col_type in new_book_cols:
        if col_name not in book_cols:
            cursor.execute(f"ALTER TABLE books ADD COLUMN {col_name} {col_type};")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_isbn13 ON books(isbn13);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_isbn10 ON books(isbn10);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_work_id ON books(work_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_id_status ON books(identification_status);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_publish_year ON books(publish_year);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_language ON books(language);")

    # 2. Taxonomia e Classificação
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            category TEXT NOT NULL,
            subcategory TEXT,
            genre TEXT,
            origin TEXT,
            period TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_subjects_cat ON subjects(category, subcategory);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_subjects_genre ON subjects(genre);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_subjects_origin ON subjects(origin);")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS book_subjects (
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            is_manual INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (book_id, subject_id)
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_book_subjects_subject ON book_subjects(subject_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_book_subjects_book ON book_subjects(book_id);")

    # 3. Candidatos de Correspondência
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS metadata_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            external_id TEXT NOT NULL,
            title TEXT NOT NULL,
            author TEXT,
            publisher TEXT,
            publish_year INTEGER,
            isbn10 TEXT,
            isbn13 TEXT,
            cover_url TEXT,
            raw_json TEXT NOT NULL,
            score REAL NOT NULL,
            confidence_level TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_candidates_book ON metadata_candidates(book_id);")

    # 4. Cache de APIs bibliográficas
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS metadata_api_cache (
            cache_key TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            response_json TEXT NOT NULL,
            status_code INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NOT NULL
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_cache_expires ON metadata_api_cache(expires_at);")

    # 5. Tabela Virtual FTS5 (com suporte a fallback se FTS5 não estiver compilado)
    try:
        cursor.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS books_fts USING fts5(
                book_id UNINDEXED,
                title,
                author,
                description,
                publisher,
                subjects
            );
            """
        )
        cursor.execute(
            """
            INSERT OR REPLACE INTO books_fts (book_id, title, author, description, publisher, subjects)
            SELECT id, title, COALESCE(author, ''), COALESCE(description, ''), COALESCE(publisher, ''), ''
            FROM books;
            """
        )
    except sqlite3.OperationalError:
        pass


def _apply_migration_v8(cursor: sqlite3.Cursor) -> None:
    """
    Schema V8 — Lectoria v1.5.0 (Biblioteca Viva):
    - Novos atributos na tabela books: subtitle, volume, reviewed_at, reviewed_by, last_error_reason.
    - Proveniência e diagnóstico de metadados:
      * metadata_provenance (origem e confiança por campo)
      * metadata_provider_stats (métricas de chamadas, sucessos, falhas, rate limits por provedor)
    - Automação e fila persistente de tarefas:
      * scheduled_jobs (agendamento configurável sobrevivendo a reinicializações)
      * background_jobs (fila e histórico de tarefas com recuperação de interrupção)
    - Multiusuário, privacidade por padrão e recursos sociais ('Nossa Biblioteca'):
      * user_profiles (avatar, bio, preferências de leitura)
      * user_privacy_settings (controles explícitos, tudo privado=0 por padrão)
      * book_reviews (avaliações 1-5 estrelas, resenhas, favoritos e lista 'quero ler')
      * book_recommendations (recomendações diretas entre usuários)
      * shared_annotations (anotações, destaques, citações e desenhos compartilhados)
      * annotation_comments (comentários e respostas em anotações compartilhadas)
      * reading_activity (feed de atividades consentidas)
    - Administração e auditoria:
      * admin_audit_log (registro de ações administrativas)
      * system_settings (configurações persistentes da instância)
    """
    # 1. Colunas adicionais na tabela books
    cursor.execute("PRAGMA table_info(books);")
    book_cols = [r["name"] for r in cursor.fetchall()]

    v8_book_cols = [
        ("subtitle", "TEXT"),
        ("volume", "TEXT"),
        ("reviewed_at", "TIMESTAMP"),
        ("reviewed_by", "INTEGER"),
        ("last_error_reason", "TEXT"),
    ]
    for col_name, col_type in v8_book_cols:
        if col_name not in book_cols:
            cursor.execute(f"ALTER TABLE books ADD COLUMN {col_name} {col_type};")

    # 2. Proveniência de metadados e estatísticas de provedores
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS metadata_provenance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            field_name TEXT NOT NULL,
            field_value TEXT,
            source TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 100.0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(book_id, field_name)
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_provenance_book ON metadata_provenance(book_id);")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS metadata_provider_stats (
            provider TEXT PRIMARY KEY,
            total_requests INTEGER NOT NULL DEFAULT 0,
            success_count INTEGER NOT NULL DEFAULT 0,
            not_found_count INTEGER NOT NULL DEFAULT 0,
            error_count INTEGER NOT NULL DEFAULT 0,
            rate_limit_count INTEGER NOT NULL DEFAULT 0,
            parse_error_count INTEGER NOT NULL DEFAULT 0,
            last_status TEXT NOT NULL DEFAULT 'healthy',
            last_error TEXT,
            cooldown_until TIMESTAMP,
            last_call_at TIMESTAMP
        );
        """
    )
    for prov in ("openlibrary", "googlebooks", "crossref"):
        cursor.execute(
            """
            INSERT OR IGNORE INTO metadata_provider_stats (provider, last_status)
            VALUES (?, 'healthy');
            """,
            (prov,),
        )

    # 3. Agendamento e fila persistente de tarefas (Automação)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS scheduled_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_type TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL DEFAULT '',
            schedule_mode TEXT NOT NULL DEFAULT 'manual',
            interval_minutes INTEGER NOT NULL DEFAULT 360,
            days_of_week TEXT NOT NULL DEFAULT '[0,1,2,3,4,5,6]',
            run_time TEXT NOT NULL DEFAULT '03:00',
            timezone TEXT NOT NULL DEFAULT 'America/Sao_Paulo',
            is_enabled INTEGER NOT NULL DEFAULT 0,
            config_json TEXT NOT NULL DEFAULT '{}',
            last_run_at TIMESTAMP,
            last_status TEXT,
            next_run_at TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    default_schedules = [
        ("scan_library", "Varredura de novos livros", "interval", 60, "[0,1,2,3,4,5,6]", "02:00", 0),
        ("enrich_metadata", "Enriquecimento bibliográfico", "daily", 1440, "[0,1,2,3,4,5,6]", "03:00", 0),
        ("update_missing_covers", "Atualização de capas ausentes", "daily", 1440, "[0,1,2,3,4,5,6]", "03:30", 0),
        ("rebuild_search_index", "Reconstrução de índices de busca", "weekly", 10080, "[6]", "04:00", 0),
        ("db_maintenance", "Manutenção do banco SQLite", "weekly", 10080, "[6]", "04:30", 0),
        ("auto_backup", "Backups automáticos", "daily", 1440, "[0,1,2,3,4,5,6]", "05:00", 0),
    ]
    for j_type, j_name, s_mode, int_min, days, r_time, enabled in default_schedules:
        cursor.execute(
            """
            INSERT OR IGNORE INTO scheduled_jobs (
                job_type, name, schedule_mode, interval_minutes, days_of_week, run_time, is_enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (j_type, j_name, s_mode, int_min, days, r_time, enabled),
        )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS background_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            trigger_source TEXT NOT NULL DEFAULT 'manual',
            triggered_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            total_items INTEGER NOT NULL DEFAULT 0,
            processed_items INTEGER NOT NULL DEFAULT 0,
            success_items INTEGER NOT NULL DEFAULT 0,
            review_items INTEGER NOT NULL DEFAULT 0,
            not_found_items INTEGER NOT NULL DEFAULT 0,
            failed_items INTEGER NOT NULL DEFAULT 0,
            progress_pct REAL NOT NULL DEFAULT 0.0,
            details_json TEXT NOT NULL DEFAULT '{}',
            error_message TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            started_at TIMESTAMP,
            finished_at TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_bg_jobs_status ON background_jobs(status);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_bg_jobs_type_status ON background_jobs(job_type, status);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_bg_jobs_created ON background_jobs(created_at DESC);")

    # 4. Perfis de usuário e configurações de privacidade (Privado por padrão)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profiles (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            display_name TEXT,
            avatar_color TEXT NOT NULL DEFAULT '#d4a853',
            avatar_url TEXT,
            bio TEXT NOT NULL DEFAULT '',
            reading_prefs_json TEXT NOT NULL DEFAULT '{}',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_privacy_settings (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            share_current_reading INTEGER NOT NULL DEFAULT 0,
            share_reading_history INTEGER NOT NULL DEFAULT 0,
            share_reviews INTEGER NOT NULL DEFAULT 0,
            share_lists INTEGER NOT NULL DEFAULT 0,
            share_annotations_default INTEGER NOT NULL DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # Inicializa perfil e privacidade (100% privada por padrão) para todos os usuários existentes
    try:
        cursor.execute("SELECT id, username FROM users;")
        for u_row in cursor.fetchall():
            uid = u_row["id"]
            uname = u_row["username"]
            cursor.execute(
                "INSERT OR IGNORE INTO user_profiles (user_id, display_name) VALUES (?, ?);",
                (uid, uname),
            )
            cursor.execute("INSERT OR IGNORE INTO user_privacy_settings (user_id) VALUES (?);", (uid,))
    except sqlite3.OperationalError:
        pass

    # 5. Avaliações, resenhas, favoritos, lista 'Quero Ler' e recomendações
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS book_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            rating INTEGER CHECK (rating IS NULL OR (rating >= 1 AND rating <= 5)),
            review_text TEXT,
            is_favorite INTEGER NOT NULL DEFAULT 0,
            want_to_read INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(book_id, user_id)
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reviews_book ON book_reviews(book_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reviews_user ON book_reviews(user_id);")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS book_recommendations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            to_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            message TEXT NOT NULL DEFAULT '',
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_rec_recipient ON book_recommendations(to_user_id, is_read);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_rec_book ON book_recommendations(book_id);")

    # 6. Anotações compartilhadas, comentários e feed de atividades ('Nossa Biblioteca')
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS shared_annotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            note_id TEXT,
            page_number INTEGER,
            chapter_name TEXT,
            progress_locator TEXT,
            quote_text TEXT,
            comment_text TEXT,
            color TEXT NOT NULL DEFAULT 'yellow',
            visibility TEXT NOT NULL DEFAULT 'public',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shared_ann_book ON shared_annotations(book_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shared_ann_user ON shared_annotations(user_id);")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS annotation_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shared_annotation_id INTEGER NOT NULL REFERENCES shared_annotations(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            parent_id INTEGER REFERENCES annotation_comments(id) ON DELETE CASCADE,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ann_comments_shared ON annotation_comments(shared_annotation_id);")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reading_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            book_id TEXT REFERENCES books(id) ON DELETE CASCADE,
            activity_type TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_activity_created ON reading_activity(created_at DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_activity_user ON reading_activity(user_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_activity_book ON reading_activity(book_id);")

    # 7. Auditoria administrativa e configurações do sistema
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS admin_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            target_type TEXT,
            target_id TEXT,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_created ON admin_audit_log(created_at DESC);")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS system_settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    default_settings = [
        ("max_concurrent_jobs", "1"),
        ("backup_retention_count", "10"),
        ("allow_social_sharing", "true"),
        ("auto_scan_on_startup", "true"),
    ]
    for s_key, s_val in default_settings:
        cursor.execute(
            "INSERT OR IGNORE INTO system_settings (key, value_json) VALUES (?, ?);",
            (s_key, s_val),
        )


def _apply_migration_v9(cursor: sqlite3.Cursor) -> None:
    """
    Schema V9 — Lectoria v1.5.2 (Refinamento da Biblioteca & Categorias Personalizáveis):
    - Tabela `categories` para gerenciamento de categorias principais e personalizadas
      (ordenação, descrição, renomeação, mesclagem e exclusão segura sem apagar livros).
    - Tabela `book_categories` para associação entre livros e categorias gerenciadas,
      separada dos assuntos bibliográficos importados (`subjects`/`book_subjects`),
      com controle de prioridade manual (`is_manual`), confiança e justificativa.
    - Migração automática de categorias existentes em `subjects`/`book_subjects` para `categories`/`book_categories`.
    - Coluna `is_completed_manual` em `reading_progress` para suportar marcação explícita de conclusão.
    - Registro do provedor bibliográfico `brasilapi` em `metadata_provider_stats`.
    """
    # 1. Tabela de Categorias Gerenciáveis (padrão + personalizadas)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            description TEXT NOT NULL DEFAULT '',
            display_order INTEGER NOT NULL DEFAULT 0,
            is_custom INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_categories_order ON categories(display_order ASC, name COLLATE NOCASE ASC);"
    )

    default_categories = [
        ("Filosofia", "Obras de filosofia antiga, medieval, moderna, contemporânea, ética, lógica e política.", 10, 0),
        ("Literatura", "Romances, contos, poesia, teatro, ensaios literários e clássicos da literatura mundial.", 20, 0),
        ("Ciências humanas", "História, sociologia, antropologia, psicologia, educação, direito e economia.", 30, 0),
        ("Ciência e tecnologia", "Computação, matemática, física, engenharia, ciências naturais e tecnologia.", 40, 0),
        ("Artes e cultura", "Música, cinema, artes visuais, arquitetura, design e estudos culturais.", 50, 0),
    ]
    for c_name, c_desc, c_order, c_custom in default_categories:
        cursor.execute(
            """
            INSERT OR IGNORE INTO categories (name, description, display_order, is_custom)
            VALUES (?, ?, ?, ?);
            """,
            (c_name, c_desc, c_order, c_custom),
        )

    # 2. Tabela de Vínculo Livro <-> Categoria (separada de subjects bibliográficos)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS book_categories (
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            subcategory TEXT,
            is_manual INTEGER NOT NULL DEFAULT 0,
            confidence REAL NOT NULL DEFAULT 100.0,
            classification_reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (book_id, category_id)
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_book_categories_book ON book_categories(book_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_book_categories_cat ON book_categories(category_id);")

    # 3. Migra categorias já presentes em subjects / book_subjects
    try:
        cursor.execute(
            """
            SELECT DISTINCT TRIM(category) AS cat_name
            FROM subjects
            WHERE category IS NOT NULL AND TRIM(category) != '' AND LOWER(TRIM(category)) != 'geral';
            """
        )
        existing_cats = [r["cat_name"] for r in cursor.fetchall()]
        next_order = 60
        for cat_name in existing_cats:
            cursor.execute("SELECT id FROM categories WHERE name = ? COLLATE NOCASE;", (cat_name,))
            if not cursor.fetchone():
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO categories (name, description, display_order, is_custom)
                    VALUES (?, '', ?, 1);
                    """,
                    (cat_name, next_order),
                )
                next_order += 10

        cursor.execute(
            """
            SELECT bs.book_id, c.id AS category_id, MAX(s.subcategory) AS subcategory, MAX(bs.is_manual) AS is_manual
            FROM book_subjects bs
            JOIN subjects s ON bs.subject_id = s.id
            JOIN categories c ON c.name = s.category COLLATE NOCASE
            GROUP BY bs.book_id, c.id;
            """
        )
        for row in cursor.fetchall():
            cursor.execute(
                """
                INSERT OR IGNORE INTO book_categories (book_id, category_id, subcategory, is_manual, confidence, classification_reason)
                VALUES (?, ?, ?, ?, 100.0, 'migrated_from_v8');
                """,
                (row["book_id"], row["category_id"], row["subcategory"], row["is_manual"] or 0),
            )
    except sqlite3.OperationalError:
        pass

    # 4. Coluna is_completed_manual em reading_progress (se a tabela existir)
    try:
        cursor.execute("PRAGMA table_info(reading_progress);")
        prog_cols = [r["name"] for r in cursor.fetchall()]
        if prog_cols and "is_completed_manual" not in prog_cols:
            cursor.execute("ALTER TABLE reading_progress ADD COLUMN is_completed_manual INTEGER NOT NULL DEFAULT 0;")
    except sqlite3.OperationalError:
        pass

    # 5. Provedor BrasilAPI ISBN em metadata_provider_stats
    try:
        cursor.execute(
            """
            INSERT OR IGNORE INTO metadata_provider_stats (provider, last_status)
            VALUES ('brasilapi', 'healthy');
            """
        )
    except sqlite3.OperationalError:
        pass


def _apply_migration_v10(cursor: sqlite3.Cursor) -> None:
    """
    Migração v10 — Clubes de Leitura e Leitura Coletiva (v1.6.0).
    Cria as tabelas de grupos permanentes de leitura, membros com papéis,
    convites para clubes privados, leituras coletivas associadas a livros
    e participantes de leituras coletivas com integridade referencial estrita.
    """
    # 1. Tabela de Clubes de Leitura
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reading_clubs (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            visibility TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'private')),
            is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_clubs_owner ON reading_clubs(owner_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_clubs_visibility ON reading_clubs(visibility);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_clubs_archived ON reading_clubs(is_archived);")

    # 2. Tabela de Membros do Clube com Papéis
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reading_club_members (
            club_id TEXT NOT NULL REFERENCES reading_clubs(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'moderator', 'member')),
            joined_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (club_id, user_id)
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_club_members_user ON reading_club_members(user_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_club_members_club_role ON reading_club_members(club_id, role);")

    # 3. Tabela de Convites para Clubes Privados
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reading_club_invites (
            id TEXT PRIMARY KEY,
            club_id TEXT NOT NULL REFERENCES reading_clubs(id) ON DELETE CASCADE,
            inviter_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            invitee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected', 'cancelled')),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_club_invites_club ON reading_club_invites(club_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_club_invites_invitee ON reading_club_invites(invitee_id, status);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reading_club_invites_inviter ON reading_club_invites(inviter_id);")

    # 4. Tabela de Leituras Coletivas
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collective_reads (
            id TEXT PRIMARY KEY,
            club_id TEXT NOT NULL REFERENCES reading_clubs(id) ON DELETE CASCADE,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            title TEXT NULL,
            description TEXT NOT NULL DEFAULT '',
            start_date TEXT NULL,
            end_date TEXT NULL,
            status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'in_progress', 'completed', 'cancelled')),
            created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_collective_reads_club ON collective_reads(club_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_collective_reads_book ON collective_reads(book_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_collective_reads_status ON collective_reads(status);")

    # 5. Tabela de Participantes da Leitura Coletiva
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collective_read_members (
            read_id TEXT NOT NULL REFERENCES collective_reads(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            joined_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (read_id, user_id)
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_collective_read_members_user ON collective_read_members(user_id);")


def _apply_migration_v11(cursor: sqlite3.Cursor) -> None:
    """
    Migração v11 — Leitura Compartilhada (v1.7.0).
    Cria as tabelas de discussões de leitura coletiva (tópicos e respostas encadeadas),
    metas e cronogramas do clube com progresso voluntário estrito,
    e compartilhamento de citações com integridade referencial e preservação de histórico.
    """
    # 0. Garante índice único composto em collective_reads(id, book_id) para integridade referencial de citações
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_collective_reads_id_book ON collective_reads(id, book_id);"
    )

    # 1. Tabela de Tópicos de Discussão da Leitura Coletiva
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collective_discussion_topics (
            id TEXT PRIMARY KEY,
            read_id TEXT NOT NULL REFERENCES collective_reads(id) ON DELETE CASCADE,
            user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            chapter_ref TEXT NULL,
            page_start INTEGER NULL CHECK (page_start IS NULL OR page_start >= 1),
            page_end INTEGER NULL CHECK (page_end IS NULL OR (page_start IS NOT NULL AND page_end >= page_start)),
            epub_cfi TEXT NULL,
            is_spoiler INTEGER NOT NULL DEFAULT 0 CHECK (is_spoiler IN (0, 1)),
            is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
            is_locked INTEGER NOT NULL DEFAULT 0 CHECK (is_locked IN (0, 1)),
            is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_disc_topics_read ON collective_discussion_topics(read_id, is_pinned DESC, updated_at DESC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_disc_topics_user ON collective_discussion_topics(user_id);"
    )

    # 2. Tabela de Respostas Encadeadas aos Tópicos
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collective_discussion_posts (
            id TEXT PRIMARY KEY,
            topic_id TEXT NOT NULL REFERENCES collective_discussion_topics(id) ON DELETE CASCADE,
            user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            parent_post_id TEXT NULL REFERENCES collective_discussion_posts(id) ON DELETE SET NULL,
            content TEXT NOT NULL,
            is_spoiler INTEGER NOT NULL DEFAULT 0 CHECK (is_spoiler IN (0, 1)),
            is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (parent_post_id IS NULL OR parent_post_id != id)
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_disc_posts_topic ON collective_discussion_posts(topic_id, created_at ASC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_disc_posts_parent ON collective_discussion_posts(parent_post_id);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_disc_posts_user ON collective_discussion_posts(user_id);"
    )

    # Triggers para garantir integridade relacional entre parent_post e topic_id
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_col_disc_posts_parent_same_topic_ins
        BEFORE INSERT ON collective_discussion_posts
        FOR EACH ROW
        WHEN NEW.parent_post_id IS NOT NULL
        BEGIN
            SELECT CASE
                WHEN (SELECT topic_id FROM collective_discussion_posts WHERE id = NEW.parent_post_id) != NEW.topic_id
                THEN RAISE(ABORT, 'O post pai deve pertencer ao mesmo tópico de discussão.')
            END;
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_col_disc_posts_parent_same_topic_upd
        BEFORE UPDATE OF parent_post_id, topic_id ON collective_discussion_posts
        FOR EACH ROW
        WHEN NEW.parent_post_id IS NOT NULL
        BEGIN
            SELECT CASE
                WHEN (SELECT topic_id FROM collective_discussion_posts WHERE id = NEW.parent_post_id) != NEW.topic_id
                THEN RAISE(ABORT, 'O post pai deve pertencer ao mesmo tópico de discussão.')
            END;
        END;
        """
    )

    # 3. Tabela de Metas e Cronogramas da Leitura Coletiva
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collective_reading_goals (
            id TEXT PRIMARY KEY,
            read_id TEXT NOT NULL REFERENCES collective_reads(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            target_date TEXT NULL,
            chapter_ref TEXT NULL,
            target_page INTEGER NULL CHECK (target_page IS NULL OR target_page >= 1),
            display_order INTEGER NOT NULL DEFAULT 0,
            is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
            created_by INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_goals_read ON collective_reading_goals(read_id, display_order ASC, target_date ASC);"
    )

    # 4. Tabela de Progresso Voluntário Individual nas Metas
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collective_goal_progress (
            goal_id TEXT NOT NULL REFERENCES collective_reading_goals(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_progress', 'completed')),
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (goal_id, user_id)
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_goal_prog_user ON collective_goal_progress(user_id, status);"
    )

    # 5. Tabela de Citações Compartilhadas no Contexto da Leitura Coletiva
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS collective_shared_quotes (
            id TEXT PRIMARY KEY,
            read_id TEXT NOT NULL,
            book_id TEXT NOT NULL,
            user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            quote_text TEXT NOT NULL,
            comment_text TEXT NULL,
            chapter_name TEXT NULL,
            page_number INTEGER NULL CHECK (page_number IS NULL OR page_number >= 1),
            epub_cfi TEXT NULL,
            is_spoiler INTEGER NOT NULL DEFAULT 0 CHECK (is_spoiler IN (0, 1)),
            is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (read_id, book_id) REFERENCES collective_reads(id, book_id) ON DELETE CASCADE
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_quotes_read ON collective_shared_quotes(read_id, created_at DESC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_col_quotes_book ON collective_shared_quotes(book_id);"
    )


def _apply_migration_v12(cursor: sqlite3.Cursor) -> None:
    """
    Migração v12 — Anotações Colaborativas nos Leitores PDF/EPUB e Marcadores Pessoais (v1.8.0).
    - Evolui `highlights`, `notes` e `page_drawings` com visibilidade explícita ('private' | 'public',
      estritamente 'private' por padrão para todos os registros existentes e novos).
    - Adiciona suporte a `epub_cfi` e `chapter_label` em `highlights` e `notes`.
    - Cria a tabela `bookmarks` para marcadores pessoais de leitura (PDF e EPUB).
    - Cria índices compostos para consultas eficientes por livro, visibilidade, usuário, página e CFI.
    """
    # 1. Evolução da tabela highlights (garante existência caso banco sintético de teste não tenha rodado v3/v4)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS highlights (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            page INTEGER NOT NULL,
            color TEXT NOT NULL DEFAULT '#fef08a',
            rects_json TEXT NOT NULL,
            selected_text TEXT NOT NULL,
            text_context TEXT,
            user_id INTEGER NOT NULL DEFAULT 1,
            visibility TEXT NOT NULL DEFAULT 'private' CHECK (visibility IN ('private', 'public')),
            epub_cfi TEXT,
            chapter_label TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("PRAGMA table_info(highlights);")
    hl_cols = {r["name"] for r in cursor.fetchall()}
    if "user_id" not in hl_cols:
        cursor.execute("ALTER TABLE highlights ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;")
    if "visibility" not in hl_cols:
        cursor.execute(
            """
            ALTER TABLE highlights
            ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'
            CHECK (visibility IN ('private', 'public'));
            """
        )
    if "epub_cfi" not in hl_cols:
        cursor.execute("ALTER TABLE highlights ADD COLUMN epub_cfi TEXT;")
    if "chapter_label" not in hl_cols:
        cursor.execute("ALTER TABLE highlights ADD COLUMN chapter_label TEXT;")
    if "updated_at" not in hl_cols:
        cursor.execute("ALTER TABLE highlights ADD COLUMN updated_at TIMESTAMP;")
        cursor.execute(
            "UPDATE highlights SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL;"
        )

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_highlights_book_vis_page ON highlights(book_id, visibility, page);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_highlights_book_user_page ON highlights(book_id, user_id, page);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_highlights_book_cfi ON highlights(book_id, epub_cfi);"
    )

    # 2. Evolução da tabela notes
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            page INTEGER NOT NULL,
            highlight_id TEXT REFERENCES highlights(id) ON DELETE SET NULL,
            content TEXT NOT NULL,
            color TEXT DEFAULT '#fef08a',
            user_id INTEGER NOT NULL DEFAULT 1,
            visibility TEXT NOT NULL DEFAULT 'private' CHECK (visibility IN ('private', 'public')),
            epub_cfi TEXT,
            chapter_label TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute("PRAGMA table_info(notes);")
    note_cols = {r["name"] for r in cursor.fetchall()}
    if "user_id" not in note_cols:
        cursor.execute("ALTER TABLE notes ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;")
    if "visibility" not in note_cols:
        cursor.execute(
            """
            ALTER TABLE notes
            ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'
            CHECK (visibility IN ('private', 'public'));
            """
        )
    if "epub_cfi" not in note_cols:
        cursor.execute("ALTER TABLE notes ADD COLUMN epub_cfi TEXT;")
    if "chapter_label" not in note_cols:
        cursor.execute("ALTER TABLE notes ADD COLUMN chapter_label TEXT;")

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_notes_book_vis_page ON notes(book_id, visibility, page);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_notes_book_user_page ON notes(book_id, user_id, page);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_notes_book_cfi ON notes(book_id, epub_cfi);"
    )

    # 3. Evolução da tabela page_drawings
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS page_drawings (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            page INTEGER NOT NULL,
            strokes_json TEXT NOT NULL,
            user_id INTEGER NOT NULL DEFAULT 1 REFERENCES users(id) ON DELETE CASCADE,
            visibility TEXT NOT NULL DEFAULT 'private' CHECK (visibility IN ('private', 'public')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(book_id, page, user_id)
        );
        """
    )
    cursor.execute("PRAGMA table_info(page_drawings);")
    draw_cols = {r["name"] for r in cursor.fetchall()}
    if "user_id" not in draw_cols:
        cursor.execute("ALTER TABLE page_drawings ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;")
    if "visibility" not in draw_cols:
        cursor.execute(
            """
            ALTER TABLE page_drawings
            ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'
            CHECK (visibility IN ('private', 'public'));
            """
        )
    if "created_at" not in draw_cols:
        cursor.execute("ALTER TABLE page_drawings ADD COLUMN created_at TIMESTAMP;")
        cursor.execute(
            "UPDATE page_drawings SET created_at = COALESCE(updated_at, CURRENT_TIMESTAMP) WHERE created_at IS NULL;"
        )

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_drawings_book_vis_page ON page_drawings(book_id, visibility, page);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_drawings_book_user_page ON page_drawings(book_id, user_id, page);"
    )

    # 4. Tabela de Marcadores Pessoais de Leitura (Bookmarks)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS bookmarks (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            page INTEGER NOT NULL DEFAULT 1 CHECK (page >= 1),
            epub_cfi TEXT NULL,
            chapter_label TEXT NULL,
            label TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_bookmarks_book_user_page ON bookmarks(book_id, user_id, page);"
    )
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_bookmarks_book_user_pos ON bookmarks(book_id, user_id, page, COALESCE(epub_cfi, ''));"
    )


def _apply_migration_v13(cursor: sqlite3.Cursor) -> None:
    """
    Migração v13 (v1.9.0 — Conhecimento Conectado / Seção Atlas):
    1. Cria a tabela `concepts` (conceitos autorais privados isolados por `user_id`).
    2. Cria a tabela `reflections` (reflexões autorais em Markdown isoladas por `user_id`).
    3. Cria a tabela `knowledge_links` (conexões semânticas tipadas e referências internas por UUID).
    4. Cria índices compostos iniciados por `user_id` para consultas O(log N) sem full scan.
    5. Cria a tabela virtual `knowledge_fts` (SQLite FTS5 com `tokenize='unicode61 remove_diacritics 2'`)
       para pesquisa integrada insensível a acentos e caixa em língua portuguesa.
    6. Cria triggers SQLite de integridade referencial polimórfica e sincronização automática com `knowledge_fts`,
       preservando vínculos e justificativas autorais de terceiros quando uma anotação pública deixa de estar disponível.
    7. Popula inicialmente `knowledge_fts` com destaques, notas, conceitos, reflexões e justificativas já existentes.
    """
    # 1. Tabela de Conceitos Pessoais (KD-002)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS concepts (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL CHECK (length(trim(name)) >= 1 AND length(name) <= 160),
            normalized_name TEXT NOT NULL CHECK (length(trim(normalized_name)) >= 1 AND length(normalized_name) <= 160),
            description TEXT NOT NULL DEFAULT '' CHECK (length(description) <= 10000),
            tags_json TEXT NOT NULL DEFAULT '[]',
            color TEXT NOT NULL DEFAULT '#d4a853',
            is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_concepts_user_norm_name ON concepts(user_id, normalized_name);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_concepts_user_updated ON concepts(user_id, is_archived, updated_at DESC, id ASC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_concepts_user_created ON concepts(user_id, created_at DESC, id ASC);"
    )

    # 2. Tabela de Reflexões Autorais (KD-005)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS reflections (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL CHECK (length(trim(title)) >= 1 AND length(title) <= 300),
            body_markdown TEXT NOT NULL DEFAULT '' CHECK (length(body_markdown) <= 50000),
            primary_book_id TEXT NULL REFERENCES books(id) ON DELETE SET NULL,
            tags_json TEXT NOT NULL DEFAULT '[]',
            is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
            is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_reflections_user_updated ON reflections(user_id, is_archived, is_pinned DESC, updated_at DESC, id ASC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_reflections_user_created ON reflections(user_id, created_at DESC, id ASC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_reflections_user_book ON reflections(user_id, primary_book_id);"
    )

    # 3. Tabela de Conexões Semânticas e Referências Internas (KD-003 e KD-004)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS knowledge_links (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            source_type TEXT NOT NULL CHECK (source_type IN ('concept', 'reflection', 'highlight', 'note', 'book')),
            source_id TEXT NOT NULL CHECK (length(trim(source_id)) >= 1),
            target_type TEXT NOT NULL CHECK (target_type IN ('concept', 'reflection', 'highlight', 'note', 'book')),
            target_id TEXT NOT NULL CHECK (length(trim(target_id)) >= 1),
            relation_type TEXT NOT NULL DEFAULT 'relates_to' CHECK (
                relation_type IN (
                    'complements', 'contradicts', 'exemplifies', 'grounds',
                    'develops', 'references', 'questions', 'relates_to'
                )
            ),
            rationale TEXT NOT NULL DEFAULT '' CHECK (length(rationale) <= 2000),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (NOT (source_type = target_type AND source_id = target_id))
        );
        """
    )
    cursor.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_knowledge_links_tuple
        ON knowledge_links(user_id, source_type, source_id, target_type, target_id, relation_type);
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_klinks_user_source ON knowledge_links(user_id, source_type, source_id, created_at DESC, id ASC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_klinks_user_target ON knowledge_links(user_id, target_type, target_id, created_at DESC, id ASC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_klinks_user_rel ON knowledge_links(user_id, relation_type, updated_at DESC, id ASC);"
    )

    # 4. Tabela Virtual SQLite FTS5 para Pesquisa Integrada (KD-008)
    cursor.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
            entity_type UNINDEXED,
            entity_id UNINDEXED,
            user_id UNINDEXED,
            book_id UNINDEXED,
            title,
            body,
            tags,
            tokenize='unicode61 remove_diacritics 2'
        );
        """
    )

    # 5. Triggers de Sincronização FTS5 e Integridade Referencial Polimórfica
    # 5.1. Conceitos -> FTS e limpeza de knowledge_links do próprio usuário
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_concepts_ai_fts
        AFTER INSERT ON concepts
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'concept' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES ('concept', NEW.id, CAST(NEW.user_id AS TEXT), '', NEW.name, NEW.description, NEW.tags_json);
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_concepts_au_fts
        AFTER UPDATE ON concepts
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'concept' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES ('concept', NEW.id, CAST(NEW.user_id AS TEXT), '', NEW.name, NEW.description, NEW.tags_json);
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_concepts_ad_cleanup
        AFTER DELETE ON concepts
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'concept' AND entity_id = OLD.id;
            DELETE FROM knowledge_links
            WHERE user_id = OLD.user_id
              AND ((source_type = 'concept' AND source_id = OLD.id)
                   OR (target_type = 'concept' AND target_id = OLD.id));
        END;
        """
    )

    # 5.2. Reflexões -> FTS e limpeza de knowledge_links do próprio usuário
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_reflections_ai_fts
        AFTER INSERT ON reflections
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'reflection' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES ('reflection', NEW.id, CAST(NEW.user_id AS TEXT), COALESCE(NEW.primary_book_id, ''), NEW.title, NEW.body_markdown, NEW.tags_json);
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_reflections_au_fts
        AFTER UPDATE ON reflections
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'reflection' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES ('reflection', NEW.id, CAST(NEW.user_id AS TEXT), COALESCE(NEW.primary_book_id, ''), NEW.title, NEW.body_markdown, NEW.tags_json);
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_reflections_ad_cleanup
        AFTER DELETE ON reflections
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'reflection' AND entity_id = OLD.id;
            DELETE FROM knowledge_links
            WHERE user_id = OLD.user_id
              AND ((source_type = 'reflection' AND source_id = OLD.id)
                   OR (target_type = 'reflection' AND target_id = OLD.id));
        END;
        """
    )

    # 5.3. Destaques (highlights) -> FTS e limpeza segura (preservando links de terceiros e links com justificativa)
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_highlights_ai_fts
        AFTER INSERT ON highlights
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'highlight' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES (
                'highlight',
                NEW.id,
                CAST(NEW.user_id AS TEXT),
                NEW.book_id,
                COALESCE(NEW.chapter_label, ''),
                COALESCE(NEW.selected_text, '') || ' ' || COALESCE(NEW.text_context, ''),
                ''
            );
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_highlights_au_fts
        AFTER UPDATE ON highlights
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'highlight' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES (
                'highlight',
                NEW.id,
                CAST(NEW.user_id AS TEXT),
                NEW.book_id,
                COALESCE(NEW.chapter_label, ''),
                COALESCE(NEW.selected_text, '') || ' ' || COALESCE(NEW.text_context, ''),
                ''
            );
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_highlights_ad_cleanup
        AFTER DELETE ON highlights
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'highlight' AND entity_id = OLD.id;
            DELETE FROM knowledge_links
            WHERE user_id = OLD.user_id
              AND trim(COALESCE(rationale, '')) = ''
              AND ((source_type = 'highlight' AND source_id = OLD.id)
                   OR (target_type = 'highlight' AND target_id = OLD.id));
        END;
        """
    )

    # 5.4. Notas (notes) -> FTS e limpeza segura (preservando links de terceiros e links com justificativa)
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_notes_ai_fts
        AFTER INSERT ON notes
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'note' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES (
                'note',
                NEW.id,
                CAST(NEW.user_id AS TEXT),
                NEW.book_id,
                COALESCE(NEW.chapter_label, ''),
                COALESCE(NEW.content, ''),
                ''
            );
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_notes_au_fts
        AFTER UPDATE ON notes
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'note' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES (
                'note',
                NEW.id,
                CAST(NEW.user_id AS TEXT),
                NEW.book_id,
                COALESCE(NEW.chapter_label, ''),
                COALESCE(NEW.content, ''),
                ''
            );
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_notes_ad_cleanup
        AFTER DELETE ON notes
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'note' AND entity_id = OLD.id;
            DELETE FROM knowledge_links
            WHERE user_id = OLD.user_id
              AND trim(COALESCE(rationale, '')) = ''
              AND ((source_type = 'note' AND source_id = OLD.id)
                   OR (target_type = 'note' AND target_id = OLD.id));
        END;
        """
    )

    # 5.5. Conexões (knowledge_links) -> FTS para indexar justificativas autorais (rationale)
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_klinks_ai_fts
        AFTER INSERT ON knowledge_links
        WHEN length(trim(COALESCE(NEW.rationale, ''))) > 0
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'link' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            VALUES ('link', NEW.id, CAST(NEW.user_id AS TEXT), '', NEW.relation_type, NEW.rationale, '');
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_klinks_au_fts
        AFTER UPDATE ON knowledge_links
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'link' AND entity_id = NEW.id;
            INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
            SELECT 'link', NEW.id, CAST(NEW.user_id AS TEXT), '', NEW.relation_type, NEW.rationale, ''
            WHERE length(trim(COALESCE(NEW.rationale, ''))) > 0;
        END;
        """
    )
    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_klinks_ad_fts
        AFTER DELETE ON knowledge_links
        BEGIN
            DELETE FROM knowledge_fts WHERE entity_type = 'link' AND entity_id = OLD.id;
        END;
        """
    )

    # 5.6. Limpeza de FTS e dados órfãos quando um usuário é excluído
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users';")
    if cursor.fetchone():
        cursor.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_users_ad_knowledge_fts
            AFTER DELETE ON users
            BEGIN
                DELETE FROM knowledge_fts WHERE user_id = CAST(OLD.id AS TEXT);
                DELETE FROM highlights WHERE user_id = OLD.id;
                DELETE FROM notes WHERE user_id = OLD.id;
            END;
            """
        )

    # 6. População inicial do índice knowledge_fts com registros já existentes (idempotente)
    cursor.execute("DELETE FROM knowledge_fts;")
    cursor.execute(
        """
        INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
        SELECT 'concept', id, CAST(user_id AS TEXT), '', name, description, tags_json
        FROM concepts;
        """
    )
    cursor.execute(
        """
        INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
        SELECT 'reflection', id, CAST(user_id AS TEXT), COALESCE(primary_book_id, ''), title, body_markdown, tags_json
        FROM reflections;
        """
    )
    cursor.execute(
        """
        INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
        SELECT
            'highlight',
            id,
            CAST(user_id AS TEXT),
            book_id,
            COALESCE(chapter_label, ''),
            COALESCE(selected_text, '') || ' ' || COALESCE(text_context, ''),
            ''
        FROM highlights;
        """
    )
    cursor.execute(
        """
        INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
        SELECT
            'note',
            id,
            CAST(user_id AS TEXT),
            book_id,
            COALESCE(chapter_label, ''),
            COALESCE(content, ''),
            ''
        FROM notes;
        """
    )
    cursor.execute(
        """
        INSERT INTO knowledge_fts (entity_type, entity_id, user_id, book_id, title, body, tags)
        SELECT 'link', id, CAST(user_id AS TEXT), '', relation_type, rationale, ''
        FROM knowledge_links
        WHERE length(trim(COALESCE(rationale, ''))) > 0;
        """
    )


def _apply_migration_v14(cursor: sqlite3.Cursor) -> None:
    """
    Migração v14 (Fase 13.4 — Modelo Bibliográfico e Organização Inteligente):
    1. Separa explicitamente Bibliotecas, Obras (`works`), Edições (`editions`),
       Arquivos físicos (`books` — UUIDs preservados), Autores (`authors`, `work_authors`),
       Séries (`series`), Editoras (`publishers`), Subcategorias (`subcategories`, `work_categories`),
       Tags transversais (`tags`, `work_tags`), Permissões por fonte (`user_source_permissions`)
       e Revisão de duplicatas/associações reversíveis (`bibliographic_review_items`).
    2. Adiciona em `books` apenas colunas aditivas (`bib_work_id`, `edition_id`, `document_kind`,
       `content_sha256_head`), preservando integralmente `books.id`, `books.work_id` legado,
       caminhos, capas, campos manuais, progresso, anotações, desenhos, coleções, Atlas e clubes.
    3. Executa backfill transacional, offline e conservador (DEC-03 Alternativa A).
    """
    # 1. Séries e Editoras
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS series (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL CHECK (length(trim(name)) >= 1),
            sort_name TEXT NOT NULL,
            normalized_key TEXT NOT NULL UNIQUE,
            description TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS publishers (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL CHECK (length(trim(name)) >= 1),
            normalized_key TEXT NOT NULL UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # 2. Obras (works)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS works (
            id TEXT PRIMARY KEY,
            canonical_title TEXT NOT NULL CHECK (length(trim(canonical_title)) >= 1),
            sort_title TEXT NOT NULL,
            original_title TEXT NULL,
            original_language TEXT NULL,
            synopsis TEXT NULL,
            series_id TEXT NULL REFERENCES series(id) ON DELETE SET NULL,
            series_index REAL NULL,
            volume_label TEXT NULL,
            document_kind TEXT NOT NULL DEFAULT 'book' CHECK (
                document_kind IN ('book', 'academic_paper', 'handout', 'technical_doc', 'scanned', 'anthology', 'other')
            ),
            primary_edition_id TEXT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # 3. Edições / Traduções (editions)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS editions (
            id TEXT PRIMARY KEY,
            work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
            title TEXT NOT NULL CHECK (length(trim(title)) >= 1),
            subtitle TEXT NULL,
            publisher_id TEXT NULL REFERENCES publishers(id) ON DELETE SET NULL,
            publisher_name TEXT NULL,
            publish_year INTEGER NULL,
            language TEXT NULL,
            isbn10 TEXT NULL,
            isbn13 TEXT NULL,
            edition_label TEXT NULL,
            volume_label TEXT NULL,
            page_count INTEGER DEFAULT 0,
            translator_names TEXT NULL,
            is_translation INTEGER NOT NULL DEFAULT 0 CHECK (is_translation IN (0, 1)),
            cover_path TEXT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # 4. Autores e papéis (authors, work_authors)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS authors (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL CHECK (length(trim(name)) >= 1),
            sort_name TEXT NOT NULL,
            normalized_key TEXT NOT NULL UNIQUE,
            is_verified INTEGER NOT NULL DEFAULT 0 CHECK (is_verified IN (0, 1)),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS work_authors (
            work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
            author_id TEXT NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'author' CHECK (
                role IN ('author', 'coauthor', 'translator', 'editor', 'organizer', 'illustrator', 'contributor')
            ),
            display_order INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (work_id, author_id, role)
        );
        """
    )

    # 5. Hierarquia de Subcategorias e Tags transversais
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS subcategories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            name TEXT NOT NULL CHECK (length(trim(name)) >= 1),
            normalized_key TEXT NOT NULL,
            display_order INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(category_id, normalized_key)
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS work_categories (
            work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
            category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            subcategory_id INTEGER NULL REFERENCES subcategories(id) ON DELETE SET NULL,
            is_manual INTEGER NOT NULL DEFAULT 0 CHECK (is_manual IN (0, 1)),
            PRIMARY KEY (work_id, category_id)
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS tags (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL CHECK (length(trim(name)) >= 1),
            normalized_key TEXT NOT NULL UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS work_tags (
            work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
            tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (work_id, tag_id)
        );
        """
    )

    # 6. Bibliotecas estruturais (físicas e virtuais) e permissões por fonte
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS libraries (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL CHECK (length(trim(name)) >= 1),
            description TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL CHECK (kind IN ('physical', 'virtual')),
            icon TEXT NOT NULL DEFAULT 'library',
            display_order INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS library_source_links (
            library_id TEXT NOT NULL REFERENCES libraries(id) ON DELETE CASCADE,
            source_id INTEGER NOT NULL REFERENCES library_sources(id) ON DELETE CASCADE,
            PRIMARY KEY (library_id, source_id)
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS library_rules (
            id TEXT PRIMARY KEY,
            library_id TEXT NOT NULL REFERENCES libraries(id) ON DELETE CASCADE,
            rule_type TEXT NOT NULL CHECK (
                rule_type IN ('source', 'category', 'subcategory', 'tag', 'format', 'language', 'document_kind', 'path_prefix')
            ),
            rule_value TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS library_works (
            library_id TEXT NOT NULL REFERENCES libraries(id) ON DELETE CASCADE,
            work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
            added_by_user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (library_id, work_id)
        );
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_source_permissions (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            source_id INTEGER NOT NULL REFERENCES library_sources(id) ON DELETE CASCADE,
            can_read INTEGER NOT NULL DEFAULT 1 CHECK (can_read IN (0, 1)),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, source_id)
        );
        """
    )

    # 7. Revisão de duplicatas e associações reversíveis
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS bibliographic_review_items (
            id TEXT PRIMARY KEY,
            review_type TEXT NOT NULL CHECK (
                review_type IN (
                    'identical_file',
                    'same_edition_different_file',
                    'possible_same_work',
                    'possible_translation',
                    'volume_separation',
                    'ambiguous_association',
                    'unclassified_document'
                )
            ),
            status TEXT NOT NULL DEFAULT 'pending' CHECK (
                status IN ('pending', 'approved', 'rejected', 'reverted')
            ),
            primary_book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            secondary_book_id TEXT NULL REFERENCES books(id) ON DELETE CASCADE,
            suggested_work_id TEXT NULL REFERENCES works(id) ON DELETE SET NULL,
            suggested_edition_id TEXT NULL REFERENCES editions(id) ON DELETE SET NULL,
            reason TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '{}',
            confidence REAL NOT NULL DEFAULT 0.0,
            previous_state_json TEXT NULL,
            resolved_by INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            resolved_at TIMESTAMP NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # 8. Colunas aditivas em `books` (preservando books.id e books.work_id legado intactos)
    cursor.execute("PRAGMA table_info(books);")
    book_cols = {r["name"] for r in cursor.fetchall()}
    if "bib_work_id" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN bib_work_id TEXT NULL REFERENCES works(id) ON DELETE SET NULL;")
    if "edition_id" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN edition_id TEXT NULL REFERENCES editions(id) ON DELETE SET NULL;")
    if "document_kind" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN document_kind TEXT NOT NULL DEFAULT 'book';")
    if "content_sha256_head" not in book_cols:
        cursor.execute("ALTER TABLE books ADD COLUMN content_sha256_head TEXT NULL;")

    # 9. Índices de desempenho para evitar N+1 e full table scans
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_bib_work_id ON books(bib_work_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_edition_id ON books(edition_id);")
    if "source_id" in book_cols and "is_missing" in book_cols:
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_source_missing ON books(source_id, is_missing);")
    if "file_hash" in book_cols:
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_file_hash ON books(file_hash);")
    if "isbn13" in book_cols:
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_isbn13 ON books(isbn13);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_editions_work_id ON editions(work_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_editions_isbn13 ON editions(isbn13);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_works_series_id ON works(series_id, series_index);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_works_sort_title ON works(sort_title);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_works_doc_kind ON works(document_kind);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_work_authors_author ON work_authors(author_id, work_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_work_categories_cat_sub ON work_categories(category_id, subcategory_id, work_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_work_tags_tag ON work_tags(tag_id, work_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_library_works_work ON library_works(work_id, library_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_bib_review_status_type ON bibliographic_review_items(status, review_type);")

    # 10. Backfill conservador, offline e transacional (DEC-03 Alternativa A)
    from bibliographic_service import backfill_bibliographic_model_in_cursor

    backfill_bibliographic_model_in_cursor(cursor)


def _apply_migration_v15(cursor: sqlite3.Cursor) -> None:
    """
    Migração v14 -> v15 (Fase 13.8):
    - Distinção explícita entre fontes externas somente-leitura (`readonly_external`)
      e destinos gerenciados graváveis (`managed_writable`) em `library_sources`.
    - Permissão granular de upload (`can_upload`) em `user_source_permissions`.
    - Tabela `import_jobs` para processamento assíncrono persistente de uploads web.
    - Tabela `bibliographic_change_history` para auditoria e reversão segura de edições
      bibliográficas individuais e em lote.
    - Tabela `cover_history` para restauração da capa anterior sem alterar originais.
    """
    # 1. Colunas de política de escrita em library_sources (todas existentes permanecem somente-leitura)
    src_cols = {row["name"] for row in cursor.execute("PRAGMA table_info(library_sources);").fetchall()}
    if src_cols:
        if "source_mode" not in src_cols:
            cursor.execute(
                "ALTER TABLE library_sources ADD COLUMN source_mode TEXT NOT NULL DEFAULT 'readonly_external';"
            )
        if "allow_upload" not in src_cols:
            cursor.execute(
                "ALTER TABLE library_sources ADD COLUMN allow_upload INTEGER NOT NULL DEFAULT 0;"
            )

    # 2. Permissão granular de upload em user_source_permissions
    usp_cols = {row["name"] for row in cursor.execute("PRAGMA table_info(user_source_permissions);").fetchall()}
    if usp_cols and "can_upload" not in usp_cols:
        cursor.execute(
            "ALTER TABLE user_source_permissions ADD COLUMN can_upload INTEGER NOT NULL DEFAULT 0;"
        )

    # 3. Tabela persistente de jobs de importação / upload web (Subfases 13.8.6 e 13.8.7)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS import_jobs (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            source_id INTEGER NOT NULL REFERENCES library_sources(id) ON DELETE CASCADE,
            library_id TEXT NULL,
            subdir TEXT NOT NULL DEFAULT '',
            original_filename TEXT NOT NULL,
            stored_rel_path TEXT NULL,
            format TEXT NOT NULL DEFAULT '',
            filesize INTEGER NOT NULL DEFAULT 0,
            sha256 TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued', 'validating', 'processing', 'completed', 'duplicate', 'failed', 'cancelled')),
            progress_percent INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            book_id TEXT NULL REFERENCES books(id) ON DELETE SET NULL,
            work_id TEXT NULL,
            error_message TEXT NOT NULL DEFAULT '',
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP NULL
        );
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_import_jobs_status ON import_jobs(status, created_at DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_import_jobs_user ON import_jobs(user_id, created_at DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_import_jobs_sha256 ON import_jobs(sha256);")

    # 4. Histórico reversível de alterações bibliográficas (Subfase 13.8.3)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS bibliographic_change_history (
            id TEXT PRIMARY KEY,
            admin_user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            target_type TEXT NOT NULL DEFAULT 'book',
            target_id TEXT NOT NULL,
            book_id TEXT NULL REFERENCES books(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            before_json TEXT NOT NULL DEFAULT '{}',
            after_json TEXT NOT NULL DEFAULT '{}',
            is_reverted INTEGER NOT NULL DEFAULT 0 CHECK (is_reverted IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_bib_change_hist_created ON bibliographic_change_history(created_at DESC);"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_bib_change_hist_book ON bibliographic_change_history(book_id, created_at DESC);"
    )

    # 5. Histórico de capas para restauração segura da capa anterior (Subfase 13.8.4)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS cover_history (
            id TEXT PRIMARY KEY,
            book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            previous_cover_type TEXT NOT NULL DEFAULT 'none',
            backup_filename TEXT NULL,
            admin_user_id INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_cover_history_book ON cover_history(book_id, created_at DESC);"
    )

    # 6. Sanitização defensiva de referências órfãs ON DELETE SET NULL em admin_audit_log
    #    (caso algum registro legado tenha perdido o usuário fora de PRAGMA foreign_keys=ON)
    audit_cols = {row["name"] for row in cursor.execute("PRAGMA table_info(admin_audit_log);").fetchall()}
    user_cols = {row["name"] for row in cursor.execute("PRAGMA table_info(users);").fetchall()}
    if "admin_user_id" in audit_cols and "id" in user_cols:
        cursor.execute(
            """
            UPDATE admin_audit_log
            SET admin_user_id = NULL
            WHERE admin_user_id IS NOT NULL
              AND admin_user_id NOT IN (SELECT id FROM users);
            """
        )











