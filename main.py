from datetime import datetime, timezone
import sqlite3
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DB_PATH = Path("board.db")

app = FastAPI(title="Board CRUD MVP")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@app.on_event("startup")
def startup() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT 'anonymous',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_title ON posts(title)")


class PostCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=1)
    author: Optional[str] = Field(default="anonymous", max_length=60)


class PostUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    content: Optional[str] = Field(default=None, min_length=1)
    author: Optional[str] = Field(default=None, max_length=60)


class PostOut(BaseModel):
    id: int
    title: str
    content: str
    author: str
    created_at: str
    updated_at: str


class DeleteResponse(BaseModel):
    success: bool
    deleted_id: int


def row_to_post(row: sqlite3.Row) -> PostOut:
    return PostOut(**dict(row))


@app.post("/posts", response_model=PostOut)
def create_post(payload: PostCreate) -> PostOut:
    now = datetime.now(timezone.utc).isoformat()
    author = (payload.author or "anonymous").strip() or "anonymous"
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO posts (title, content, author, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (payload.title.strip(), payload.content.strip(), author, now, now),
        )
        post_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    return row_to_post(row)


@app.get("/posts", response_model=list[PostOut])
def list_posts(
    q: Optional[str] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[PostOut]:
    with get_conn() as conn:
        if q:
            rows = conn.execute(
                """
                SELECT * FROM posts
                WHERE title LIKE ?
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (f"%{q}%", limit, skip),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM posts
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (limit, skip),
            ).fetchall()
    return [row_to_post(row) for row in rows]


@app.get("/posts/{post_id}", response_model=PostOut)
def get_post(post_id: int) -> PostOut:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Post not found")
    return row_to_post(row)


@app.put("/posts/{post_id}", response_model=PostOut)
def update_post(post_id: int, payload: PostUpdate) -> PostOut:
    updates = payload.model_dump(exclude_unset=True)

    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Post not found")

        next_title = updates.get("title", existing["title"])
        next_content = updates.get("content", existing["content"])
        next_author = updates.get("author", existing["author"])
        next_author = (next_author or "anonymous").strip() or "anonymous"
        now = datetime.now(timezone.utc).isoformat()

        conn.execute(
            """
            UPDATE posts
            SET title = ?, content = ?, author = ?, updated_at = ?
            WHERE id = ?
            """,
            (next_title.strip(), next_content.strip(), next_author, now, post_id),
        )
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()

    return row_to_post(row)


@app.delete("/posts/{post_id}", response_model=DeleteResponse)
def delete_post(post_id: int) -> DeleteResponse:
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM posts WHERE id = ?", (post_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Post not found")
        conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    return DeleteResponse(success=True, deleted_id=post_id)
