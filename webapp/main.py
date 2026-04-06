"""
FastAPI：用户/管理员 API、SSE 流式问答、管理员 WebSocket 推送。
运行：uvicorn webapp.main:app --reload --host 0.0.0.0 --port 8080
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any, Iterator, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, Field

from app import settings as app_settings
from app.agent.router import strip_footers_for_history
from app.observability.request_trace import RequestTrace, new_trace_id
from app.rag_runtime import get_customer_router
from app.services.knowledge_singleton import get_knowledge_base_service
from app.bootstrap import ensure_app_ready, ensure_cwd
from app.db.database import get_connection
from app.db.field_crypto import FieldCrypto
from app.db import repos
from app.db import repos_extended as rex
from app.db import chat_store
from app.agent.classifier import classify_router_intent
from app.llm import trace_model_label_for_role
from file_history_store import append_turn, build_classifier_context

load_dotenv()
ensure_cwd()

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-in-production")
JWT_ALG = "HS256"
security = HTTPBearer(auto_error=False)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _loop
    _loop = asyncio.get_running_loop()
    ensure_app_ready()
    try:
        yield
    finally:
        _loop = None


app = FastAPI(title="服装客服 Web API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConnectionManager:
    """管理员 WebSocket 连接池，支持广播。"""

    def __init__(self) -> None:
        self._connections: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self._connections:
            self._connections.remove(ws)

    async def broadcast(self, message: str) -> None:
        dead: list[WebSocket] = []
        for c in self._connections:
            try:
                await c.send_text(message)
            except Exception:
                dead.append(c)
        for c in dead:
            self.disconnect(c)


manager = ConnectionManager()
_loop: asyncio.AbstractEventLoop | None = None


def _notify_admin(payload: dict[str, Any]) -> None:
    if _loop is None:
        return
    try:
        asyncio.run_coroutine_threadsafe(
            manager.broadcast(json.dumps(payload, ensure_ascii=False)), _loop
        )
    except RuntimeError:
        pass


def _sse_token_payload(ch: str) -> str:
    return f"data: {json.dumps({'type': 'token', 'content': ch}, ensure_ascii=False)}\n\n"


def _stream_chunks_as_chars(chunks) -> Iterator[str]:
    """将链路的流式块拆成单字 SSE，实现前端逐字显示。"""
    for chunk in chunks:
        if chunk is None:
            continue
        if isinstance(chunk, str):
            text = chunk
        else:
            text = getattr(chunk, "content", None)
            if text is None and isinstance(chunk, dict):
                text = chunk.get("content", "")
            if text is None:
                text = str(chunk)
        if not isinstance(text, str):
            text = str(text)
        for ch in text:
            yield _sse_token_payload(ch)


def _encode_token(sub: str, role: str = "user") -> str:
    return jwt.encode({"sub": sub, "role": role}, JWT_SECRET, algorithm=JWT_ALG)


def _decode_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])


def get_uid(creds: HTTPAuthorizationCredentials | None = Depends(security)) -> int:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(401, "需要登录")
    try:
        p = _decode_token(creds.credentials)
        if p.get("role") != "user":
            raise HTTPException(403, "无效用户令牌")
        return int(p["sub"])
    except (JWTError, ValueError, KeyError):
        raise HTTPException(401, "令牌无效")


def get_admin(creds: HTTPAuthorizationCredentials | None = Depends(security)) -> bool:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(401, "需要管理员登录")
    try:
        p = _decode_token(creds.credentials)
        if p.get("role") != "admin":
            raise HTTPException(403, "需要管理员权限")
        return True
    except (JWTError, KeyError):
        raise HTTPException(401, "令牌无效")


# ---------- Auth ----------
class LoginBody(BaseModel):
    username: str
    password: str


class RegisterBody(BaseModel):
    username: str
    password: str
    phone: Optional[str] = None
    address: Optional[str] = None


@app.post("/api/auth/login")
def api_login(body: LoginBody) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = repos.get_user_by_username(conn, body.username)
        if not row or not repos.verify_password(body.password, row[1]):
            raise HTTPException(400, "用户名或密码错误")
        uid = row[0]
        return {"token": _encode_token(str(uid), "user"), "user_id": uid}
    finally:
        conn.close()


@app.post("/api/auth/register")
def api_register(body: RegisterBody) -> dict[str, Any]:
    try:
        crypto = FieldCrypto()
    except ValueError as e:
        raise HTTPException(400, str(e))
    conn = get_connection()
    try:
        if repos.get_user_by_username(conn, body.username):
            raise HTTPException(400, "用户名已存在")
        uid = repos.create_user(
            conn,
            crypto,
            username=body.username,
            password=body.password,
            phone=body.phone,
            address=body.address,
        )
        return {"token": _encode_token(str(uid), "user"), "user_id": uid}
    finally:
        conn.close()


class AdminLoginBody(BaseModel):
    username: str
    password: str


@app.post("/api/auth/admin/login")
def api_admin_login(body: AdminLoginBody) -> dict[str, Any]:
    if body.username != app_settings.ADMIN_USERNAME or body.password != app_settings.ADMIN_PASSWORD:
        raise HTTPException(400, "管理员账号或密码错误")
    return {"token": _encode_token("admin", "admin")}


# ---------- User ----------
@app.get("/api/user/profile")
def api_profile(uid: int = Depends(get_uid)) -> dict[str, Any]:
    try:
        crypto = FieldCrypto()
    except ValueError:
        raise HTTPException(500, "FIELD_ENCRYPTION_KEY 未配置")
    conn = get_connection()
    try:
        row = repos.get_user_profile(conn, crypto, uid)
        if not row:
            raise HTTPException(404, "用户不存在")
        return {
            "user_id": row.user_id,
            "username": row.username,
            "phone_masked": rex.mask_phone(row.phone),
            "created_at": row.created_at,
        }
    finally:
        conn.close()


@app.get("/api/user/orders")
def api_orders(uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        return {"orders": rex.list_user_orders(conn, uid)}
    finally:
        conn.close()


@app.get("/api/user/wallet")
def api_wallet(uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        return {"balance": rex.get_wallet_balance(conn, uid)}
    finally:
        conn.close()


class RechargeBody(BaseModel):
    amount: float = Field(gt=0)


@app.post("/api/user/wallet/recharge")
def api_recharge(body: RechargeBody, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        ok, msg = rex.wallet_recharge(conn, uid, body.amount)
        if not ok:
            raise HTTPException(400, msg)
        return {"ok": True, "message": msg}
    finally:
        conn.close()


@app.get("/api/user/addresses")
def api_addr_get(uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        return {"addresses": rex.list_addresses(conn, uid)}
    finally:
        conn.close()


class AddressBody(BaseModel):
    receiver_name: str
    phone: str
    province: str = ""
    city: str = ""
    district: str = ""
    detail: str
    is_default: int = 0


@app.post("/api/user/addresses")
def api_addr_post(body: AddressBody, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        aid = rex.insert_address(
            conn,
            uid,
            receiver_name=body.receiver_name,
            phone=body.phone,
            province=body.province,
            city=body.city,
            district=body.district,
            detail=body.detail,
            is_default=body.is_default,
        )
        return {"address_id": aid}
    finally:
        conn.close()


@app.put("/api/user/addresses/{address_id}")
def api_addr_put(address_id: int, body: AddressBody, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        ok = rex.update_address(
            conn,
            uid,
            address_id,
            receiver_name=body.receiver_name,
            phone=body.phone,
            province=body.province,
            city=body.city,
            district=body.district,
            detail=body.detail,
            is_default=body.is_default,
        )
        if not ok:
            raise HTTPException(404, "地址不存在")
        return {"ok": True}
    finally:
        conn.close()


@app.delete("/api/user/addresses/{address_id}")
def api_addr_del(address_id: int, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        ok = rex.delete_address(conn, uid, address_id)
        return {"ok": ok}
    finally:
        conn.close()


# ---------- Products ----------
@app.get("/api/products")
def api_products(
    page: int = 1,
    page_size: int = 12,
    category: Optional[str] = None,
) -> dict[str, Any]:
    conn = get_connection()
    try:
        items, total = rex.list_products_page(conn, page=page, page_size=page_size, category=category)
        return {"items": items, "total": total, "page": page, "page_size": page_size}
    finally:
        conn.close()


@app.get("/api/products/{product_id}")
def api_product_detail(product_id: int) -> dict[str, Any]:
    conn = get_connection()
    try:
        d = rex.get_product_detail(conn, product_id)
        if not d:
            raise HTTPException(404, "商品不存在")
        return d
    finally:
        conn.close()


# ---------- Order preview & confirm ----------
@app.get("/api/order/preview")
def api_order_preview(
    product_id: int,
    quantity: int = 1,
    uid: int = Depends(get_uid),
) -> dict[str, Any]:
    """店铺页立即购买：预览金额、余额、地址列表（不落库）。"""
    conn = get_connection()
    try:
        return rex.build_purchase_preview(conn, uid, product_id, quantity)
    finally:
        conn.close()


class OrderConfirmBody(BaseModel):
    product_id: int
    quantity: int
    address_id: Optional[int] = None


@app.post("/api/order/confirm")
def api_order_confirm(body: OrderConfirmBody, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        ok, msg = repos.place_order_tx(
            conn,
            user_id=uid,
            product_id=body.product_id,
            quantity=body.quantity,
            address_id=body.address_id,
            on_notify=_notify_admin,
        )
        if not ok:
            raise HTTPException(400, msg)
        return {"ok": True, "message": msg}
    finally:
        conn.close()


class ReturnConfirmBody(BaseModel):
    order_id: int


@app.post("/api/return/confirm")
def api_return_confirm(body: ReturnConfirmBody, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        ok, msg = repos.return_order_tx(
            conn, user_id=uid, order_id=body.order_id, on_notify=_notify_admin
        )
        if not ok:
            raise HTTPException(400, msg)
        return {"ok": True, "message": msg}
    finally:
        conn.close()


# ---------- Admin messages ----------
@app.get("/api/admin/messages")
def api_admin_msgs(_ok: bool = Depends(get_admin)) -> dict[str, Any]:
    conn = get_connection()
    try:
        return {
            "messages": rex.list_admin_messages(conn, limit=200),
            "unread": rex.count_unread_admin_messages(conn),
        }
    finally:
        conn.close()


class MarkReadBody(BaseModel):
    message_ids: Optional[list[int]] = None


@app.post("/api/admin/messages/read")
def api_admin_read(body: MarkReadBody, _ok: bool = Depends(get_admin)) -> dict[str, Any]:
    conn = get_connection()
    try:
        rex.mark_admin_messages_read(conn, body.message_ids)
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/admin/knowledge/upload")
async def api_admin_knowledge_upload(
    file: UploadFile = File(...),
    _ok: bool = Depends(get_admin),
) -> dict[str, Any]:
    """替代原 Streamlit 管理端：上传 pdf / docx / txt 写入向量库。"""
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "空文件")
    suffix = (Path(file.filename or "").suffix or "").lower()
    kbs = get_knowledge_base_service()
    if suffix == ".txt":
        text = raw.decode("utf-8", errors="replace")
        msg = kbs.upload_by_str(text, file.filename or "upload.txt")
        return {"ok": True, "message": msg}
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        Path(path).write_bytes(raw)
        if suffix == ".pdf":
            msg = kbs.upload_by_pdf(path)
        elif suffix in (".docx", ".doc"):
            msg = kbs.upload_by_word(path)
        else:
            raise HTTPException(400, "仅支持 .pdf、.doc、.docx、.txt")
        return {"ok": True, "message": msg}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


class AdminProductBody(BaseModel):
    name: str = Field(min_length=1)
    category: str = ""
    price: float = Field(gt=0)
    description: str = ""
    stock: int = Field(ge=0)
    image: Optional[str] = None


_PRODUCT_UPLOAD_DIR = Path(__file__).resolve().parent / "static" / "uploads" / "products"
_PRODUCT_IMAGE_EXT = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif"})


@app.post("/api/admin/products/upload-image")
async def api_admin_product_image_upload(
    file: UploadFile = File(...),
    _ok: bool = Depends(get_admin),
) -> dict[str, Any]:
    """上传商品主图，返回可供写入 products.image 的站内 URL（/static/...）。"""
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "空文件")
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(400, "图片超过 8MB")
    suffix = (Path(file.filename or "").suffix or "").lower()
    if suffix not in _PRODUCT_IMAGE_EXT:
        raise HTTPException(400, "仅支持 jpg、jpeg、png、webp、gif")
    _PRODUCT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"{uuid.uuid4().hex}{suffix}"
    dest = _PRODUCT_UPLOAD_DIR / fname
    dest.write_bytes(raw)
    return {"url": f"/static/uploads/products/{fname}"}


@app.get("/api/admin/products")
def api_admin_products_list(_ok: bool = Depends(get_admin)) -> dict[str, Any]:
    conn = get_connection()
    try:
        return {"items": repos.list_products(conn)}
    finally:
        conn.close()


@app.post("/api/admin/products")
def api_admin_products_create(body: AdminProductBody, _ok: bool = Depends(get_admin)) -> dict[str, Any]:
    conn = get_connection()
    try:
        pid = repos.upsert_product(
            conn,
            product_id=None,
            name=body.name,
            category=body.category,
            price=body.price,
            description=body.description,
            stock=body.stock,
            image=body.image,
        )
        return {"ok": True, "product_id": pid}
    finally:
        conn.close()


@app.put("/api/admin/products/{product_id}")
def api_admin_products_update(
    product_id: int,
    body: AdminProductBody,
    _ok: bool = Depends(get_admin),
) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT product_id FROM products WHERE product_id = ?",
            (product_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "商品不存在")
        repos.upsert_product(
            conn,
            product_id=product_id,
            name=body.name,
            category=body.category,
            price=body.price,
            description=body.description,
            stock=body.stock,
            image=body.image,
        )
        return {"ok": True}
    finally:
        conn.close()


# ---------- 问答历史会话 ----------
class CreateSessionBody(BaseModel):
    session_id: str
    title: Optional[str] = "新会话"


class AppendChatMessageBody(BaseModel):
    role: str
    content: str


@app.get("/api/chat/sessions")
def api_chat_sessions_list(uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        return {"sessions": chat_store.list_chat_sessions(conn, uid)}
    finally:
        conn.close()


@app.post("/api/chat/sessions")
def api_chat_sessions_create(body: CreateSessionBody, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        chat_store.create_chat_session(conn, uid, body.session_id, body.title or "新会话")
        return {"ok": True, "session_id": body.session_id}
    finally:
        conn.close()


@app.delete("/api/chat/sessions/{session_id}")
def api_chat_sessions_delete(session_id: str, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        ok = chat_store.delete_chat_session(conn, uid, session_id)
        return {"ok": ok}
    finally:
        conn.close()


@app.get("/api/chat/sessions/{session_id}/messages")
def api_chat_messages_get(session_id: str, uid: int = Depends(get_uid)) -> dict[str, Any]:
    conn = get_connection()
    try:
        return {"messages": chat_store.list_chat_messages(conn, uid, session_id)}
    finally:
        conn.close()


@app.post("/api/chat/sessions/{session_id}/messages")
def api_chat_messages_append(
    session_id: str, body: AppendChatMessageBody, uid: int = Depends(get_uid)
) -> dict[str, Any]:
    conn = get_connection()
    try:
        chat_store.append_chat_message(conn, uid, session_id, body.role, body.content)
        return {"ok": True}
    finally:
        conn.close()


# ---------- Chat SSE ----------
class ChatBody(BaseModel):
    message: str
    session_id: str = "default"


@app.post("/api/chat/stream")
def api_chat_stream(body: ChatBody, uid: int = Depends(get_uid)) -> StreamingResponse:
    sid = body.session_id
    text = body.message

    def gen():
        import time as _time

        t_pipeline_start = _time.perf_counter()
        trace = RequestTrace(new_trace_id(), uid, sid, text)
        router = get_customer_router()
        ctx = ""
        combined = None
        try:
            ctx = build_classifier_context(sid)
            trace.record("request_received", (_time.perf_counter() - t_pipeline_start) * 1000)
            t_ic0 = _time.perf_counter()
            combined = classify_router_intent(text, conversation_context=ctx)
            trace.record(
                "intent_classification",
                (_time.perf_counter() - t_ic0) * 1000,
                result=combined.category,
                order_sub=combined.order_sub,
                model=trace_model_label_for_role("intent"),
            )
        except Exception:
            trace.status = "error"
            combined = None
        if combined and combined.category == "knowledge":
            try:
                stream_iter = router._rag.stream_knowledge_answer(
                    text, sid, t_pipeline_start=t_pipeline_start, trace=trace
                )
                for line in _stream_chunks_as_chars(stream_iter):
                    yield line
            except Exception as e:
                trace.status = "error"
                yield f"data: {json.dumps({'type': 'error', 'content': str(e)}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'answer': '', 'modal': None, 'suggested_replies': [], 'trace': trace.to_dict()}, ensure_ascii=False)}\n\n"
        else:
            res = router.chat(
                uid,
                sid,
                text,
                conversation_context=ctx,
                trace=trace,
                prefetched_combined=combined,
            )
            append_turn(sid, text, strip_footers_for_history(res.answer))
            payload = {
                "type": "done",
                "answer": res.answer,
                "modal": res.modal,
                "suggested_replies": res.suggested_replies,
                "main_category": res.main_category,
                "order_sub": res.order_sub,
                "trace": res.trace,
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


# ---------- WebSocket admin ----------
@app.websocket("/ws/admin")
async def ws_admin(ws: WebSocket, token: str = Query("")) -> None:
    try:
        p = _decode_token(token)
        if p.get("role") != "admin":
            await ws.close(code=4403)
            return
    except JWTError:
        await ws.close(code=4401)
        return
    await manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(ws)


# ---------- Static SPA（前端资源在 /static，入口 /）----------
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def spa_index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))
