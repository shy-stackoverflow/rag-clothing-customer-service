"""
用户问答会话与消息的持久化（与 LangChain session_id 对齐）。
"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional


def verify_session_owner(conn: sqlite3.Connection, session_id: str, user_id: int) -> bool:
    row = conn.execute(
        "SELECT 1 FROM chat_sessions WHERE session_id = ? AND user_id = ?",
        (session_id, user_id),
    ).fetchone()
    return row is not None


def list_chat_sessions(conn: sqlite3.Connection, user_id: int, limit: int = 80) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT session_id, title, updated_at FROM chat_sessions
        WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def create_chat_session(
    conn: sqlite3.Connection,
    user_id: int,
    session_id: str,
    title: str = "新会话",
) -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO chat_sessions (session_id, user_id, title, updated_at)
        VALUES (?, ?, ?, datetime('now', 'localtime'))
        """,
        (session_id, user_id, title),
    )
    conn.commit()


def delete_chat_session(conn: sqlite3.Connection, user_id: int, session_id: str) -> bool:
    conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
    cur = conn.execute(
        "DELETE FROM chat_sessions WHERE session_id = ? AND user_id = ?",
        (session_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0


def list_chat_messages(conn: sqlite3.Connection, user_id: int, session_id: str) -> list[dict[str, str]]:
    if not verify_session_owner(conn, session_id, user_id):
        return []
    rows = conn.execute(
        """
        SELECT role, content FROM chat_messages
        WHERE session_id = ? ORDER BY id ASC
        """,
        (session_id,),
    ).fetchall()
    return [{"role": r[0], "content": r[1]} for r in rows]


def append_chat_message(
    conn: sqlite3.Connection,
    user_id: int,
    session_id: str,
    role: str,
    content: str,
) -> None:
    """role: user 或 assistant（入库）；前端也可传 bot 映射为 assistant。"""
    r = role
    if r == "bot":
        r = "assistant"

    row = conn.execute(
        "SELECT title FROM chat_sessions WHERE session_id = ? AND user_id = ?",
        (session_id, user_id),
    ).fetchone()
    if not row:
        title = "新会话"
        if r == "user" and content.strip():
            title = (content.strip()[:36] + "…") if len(content.strip()) > 36 else content.strip()
        conn.execute(
            """
            INSERT INTO chat_sessions (session_id, user_id, title, updated_at)
            VALUES (?, ?, ?, datetime('now', 'localtime'))
            """,
            (session_id, user_id, title),
        )
    else:
        if r == "user" and row[0] in ("新会话", "") and content.strip():
            nt = (content.strip()[:36] + "…") if len(content.strip()) > 36 else content.strip()
            conn.execute(
                "UPDATE chat_sessions SET title = ?, updated_at = datetime('now', 'localtime') WHERE session_id = ?",
                (nt, session_id),
            )
        else:
            conn.execute(
                "UPDATE chat_sessions SET updated_at = datetime('now', 'localtime') WHERE session_id = ?",
                (session_id,),
            )

    conn.execute(
        """
        INSERT INTO chat_messages (session_id, role, content, created_at)
        VALUES (?, ?, ?, datetime('now', 'localtime'))
        """,
        (session_id, r, content),
    )
    conn.commit()
