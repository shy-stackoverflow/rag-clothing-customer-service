"""
敏感字段加解密：使用 Fernet（AES-128 CBC + HMAC），密钥来自环境变量 FIELD_ENCRYPTION_KEY。
"""

from __future__ import annotations

from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app import settings


class FieldCrypto:
    """对用户表 phone、address 等字段进行透明加解密。"""

    def __init__(self, key: Optional[str] = None) -> None:
        raw = key or settings.FIELD_ENCRYPTION_KEY
        if not raw:
            raise ValueError(
                "未配置 FIELD_ENCRYPTION_KEY，请在 .env 中设置（例如运行 "
                "`python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"`)"
            )
        self._fernet = Fernet(raw.encode() if isinstance(raw, str) else raw)

    def encrypt(self, plain: str | None) -> str | None:
        """明文 -> 密文（可安全存储为 TEXT）。"""
        if plain is None or plain == "":
            return None
        return self._fernet.encrypt(plain.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str | None) -> str | None:
        """密文 -> 明文；若解密失败则返回占位符，避免泄露原始字节。"""
        if ciphertext is None or ciphertext == "":
            return None
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken:
            return "[解密失败]"
