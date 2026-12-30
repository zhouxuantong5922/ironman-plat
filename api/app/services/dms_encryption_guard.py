"""提交移交前 512B 透明加密文件头（天锐/新锐绿盾等）零流量快检守卫。

设计目标：
1. 零流量原则：仅读取群晖文件前 512 字节（< 1KB），不下载大文件正文；
2. 高准确率 + 防误杀：
   - 先匹配已知透明加密软件私有头及管理员通过环境变量追加的自定义特征头；
   - 再按文件扩展名比对国际标准明文魔数（PDF / OOXML / OLE2 / DWG / 图片 / STEP / 压缩包 / 纯文本）；
   - 兼容常见 ERP 导出的 HTML/XML 伪装 .xls/.doc，避免误杀；
3. 清晰排障：返回前 12 字节十六进制摘要，方便 IT 快速确认企业绿盾版本号特征头。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

# 常见透明加密软件（天锐/新锐绿盾、亿赛通、IP-Guard 等）在文件起始 64 字节内可能写入的私有标识片段
_KNOWN_ENCRYPT_MARKERS: tuple[tuple[bytes, str], ...] = (
    (b"TIPRAY", "天锐绿盾(TIPRAY)私有加密头"),
    (b"TRLD", "天锐绿盾(TRLD)私有加密头"),
    (b"LDENC", "绿盾(LDENC)私有加密头"),
    (b"GREENSHIELD", "绿盾(GreenShield)私有加密头"),
    (b"GreenShield", "绿盾(GreenShield)私有加密头"),
    (b"ESAFE", "亿赛通(ESAFE)私有加密头"),
    (b"EST_", "亿赛通(EST)私有加密头"),
    (b"CDG\x00", "透明加密(CDG)私有加密头"),
)

_ZIP_MAGICS: tuple[bytes, ...] = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_TEXT_EXTS: frozenset[str] = frozenset(
    {".txt", ".csv", ".md", ".json", ".xml", ".dxf", ".yaml", ".yml", ".ini", ".log"}
)


def _parse_extra_hex_signatures(raw: str) -> list[tuple[bytes, str]]:
    out: list[tuple[bytes, str]] = []
    for token in (raw or "").split(","):
        cleaned = token.strip().replace(" ", "").replace("0x", "").replace("0X", "")
        if not cleaned or len(cleaned) % 2 != 0:
            continue
        try:
            sig = bytes.fromhex(cleaned)
        except ValueError:
            continue
        if sig:
            out.append((sig, f"自定义绿盾加密头(0x{cleaned.upper()[:16]})"))
    return out


def _is_probable_plaintext(data: bytes) -> bool:
    """判断纯文本文件（TXT/CSV/DXF/JSON/IGES 等）前 512 字节是否为明文。"""
    if not data:
        return True
    # UTF-16 BOM 直接视为明文编码
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return True
    # 明文文本不应出现 NUL 字节
    if b"\x00" in data:
        return False
    # 若可合法按 UTF-8 或 GB18030 解码（忽略尾部截断字节），检查控制字符比例
    sample = data[:256]
    ctrl_count = sum(1 for b in sample if b < 32 and b not in (9, 10, 12, 13))
    if ctrl_count / max(1, len(sample)) > 0.10:
        return False
    for enc in ("utf-8", "gb18030"):
        try:
            sample[:-3].decode(enc, errors="strict")
            return True
        except UnicodeDecodeError:
            continue
    # 二进制高熵数据往往既非合法 UTF-8 也非 GB18030
    return False


def _is_legacy_office_plaintext(header: bytes) -> bool:
    if header.startswith(_OLE2_MAGIC) or header.startswith(_ZIP_MAGICS):
        return True
    stripped = header.lstrip(b"\xef\xbb\xbf \t\r\n")
    lower = stripped[:32].lower()
    # 兼容 ERP/财务软件直接导出的 RTF、HTML、XML、CSV 伪装 .xls / .doc
    return lower.startswith(
        (b"{\\rtf", b"<html", b"<!doctype", b"<?xml", b"<table", b"<workbook")
    )


def inspect_file_header(
    *,
    path: str,
    file_name: str,
    header: bytes | None,
    extra_signatures_hex: str = "",
) -> dict[str, Any]:
    """根据文件前 512 字节魔数与特征头检测是否仍处于绿盾等透明加密状态。"""
    ext = Path(file_name or path).suffix.lower()

    if header is None:
        return {
            "path": path,
            "file_name": file_name,
            "checked": False,
            "encrypted": False,
            "status": "unverified",
            "detected_signature": None,
            "expected_magic": None,
            "actual_hex_prefix": None,
            "message": "未能读取文件头部字节（可能文件不存在或群晖流读取受限），请人工复核是否为明文",
        }

    if len(header) == 0:
        return {
            "path": path,
            "file_name": file_name,
            "checked": True,
            "encrypted": False,
            "status": "unverified",
            "detected_signature": None,
            "expected_magic": None,
            "actual_hex_prefix": "",
            "message": "文件长度为 0 字节，请确认内容完整后再提交",
        }

    hex_prefix = header[:12].hex().upper()
    head64 = header[:64]

    # 1. 优先匹配管理员配置的自定义绿盾头与已知加密软件特征头
    for sig, label in _parse_extra_hex_signatures(extra_signatures_hex):
        if head64.startswith(sig) or sig in head64:
            return _encrypted_result(
                path=path,
                file_name=file_name,
                detected_signature=label,
                expected_magic=None,
                hex_prefix=hex_prefix,
            )

    for marker, label in _KNOWN_ENCRYPT_MARKERS:
        if marker in head64:
            return _encrypted_result(
                path=path,
                file_name=file_name,
                detected_signature=label,
                expected_magic=None,
                hex_prefix=hex_prefix,
            )

    # 2. 按扩展名校验标准明文魔数
    if ext == ".pdf":
        if b"%PDF-" in header[:32]:
            return _plain_result(path, file_name, "%PDF-", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 PDF 明文标准（缺少 %PDF- 标识）",
            expected_magic="%PDF-",
            hex_prefix=hex_prefix,
        )

    if ext in (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".zip"):
        if header.startswith(_ZIP_MAGICS):
            return _plain_result(path, file_name, "PK\\x03\\x04 (OOXML/ZIP)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature=f"文件头不符合 {ext.upper()} 明文 ZIP/OOXML 标准",
            expected_magic="504B0304 (PK..)",
            hex_prefix=hex_prefix,
        )

    if ext in (".wps", ".et", ".dps"):
        if header.startswith(_ZIP_MAGICS) or header.startswith(_OLE2_MAGIC):
            return _plain_result(path, file_name, "OOXML/OLE2 (WPS)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature=f"文件头不符合 WPS {ext.upper()} 明文标准",
            expected_magic="504B0304 / D0CF11E0",
            hex_prefix=hex_prefix,
        )

    if ext in (".doc", ".xls", ".ppt"):
        if _is_legacy_office_plaintext(header):
            return _plain_result(path, file_name, "D0CF11E0 (OLE2/Office)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature=f"文件头不符合旧版 Office {ext.upper()} 明文标准",
            expected_magic="D0CF11E0A1B11AE1",
            hex_prefix=hex_prefix,
        )

    if ext == ".dwg":
        if header.startswith(b"AC10"):
            return _plain_result(path, file_name, "AC10xx (DWG)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 CAD DWG 明文标准（缺少 AC10xx 标识）",
            expected_magic="AC10xx",
            hex_prefix=hex_prefix,
        )

    if ext == ".png":
        if header.startswith(b"\x89PNG\r\n\x1a\n"):
            return _plain_result(path, file_name, "89504E47 (PNG)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 PNG 明文标准",
            expected_magic="89504E470D0A1A0A",
            hex_prefix=hex_prefix,
        )

    if ext in (".jpg", ".jpeg"):
        if header.startswith(b"\xff\xd8\xff"):
            return _plain_result(path, file_name, "FFD8FF (JPEG)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 JPEG 明文标准",
            expected_magic="FFD8FF",
            hex_prefix=hex_prefix,
        )

    if ext == ".gif":
        if header.startswith((b"GIF87a", b"GIF89a")):
            return _plain_result(path, file_name, "GIF87a/GIF89a", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 GIF 明文标准",
            expected_magic="GIF87a / GIF89a",
            hex_prefix=hex_prefix,
        )

    if ext == ".bmp":
        if header.startswith(b"BM"):
            return _plain_result(path, file_name, "BM (BMP)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 BMP 明文标准",
            expected_magic="424D (BM)",
            hex_prefix=hex_prefix,
        )

    if ext in (".tif", ".tiff"):
        if header.startswith((b"II*\x00", b"MM\x00*")):
            return _plain_result(path, file_name, "TIFF", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 TIFF 明文标准",
            expected_magic="49492A00 / 4D4D002A",
            hex_prefix=hex_prefix,
        )

    if ext == ".rar":
        if header.startswith(b"Rar!\x1a\x07"):
            return _plain_result(path, file_name, "Rar!", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 RAR 明文标准",
            expected_magic="526172211A07",
            hex_prefix=hex_prefix,
        )

    if ext == ".7z":
        if header.startswith(b"7z\xbc\xaf\x27\x1c"):
            return _plain_result(path, file_name, "7z", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 7Z 明文标准",
            expected_magic="377ABCAF271C",
            hex_prefix=hex_prefix,
        )

    if ext in (".step", ".stp"):
        if b"ISO-10303-21" in head64:
            return _plain_result(path, file_name, "ISO-10303-21 (STEP)", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature="文件头不符合 STEP 3D 明文标准（缺少 ISO-10303-21）",
            expected_magic="ISO-10303-21",
            hex_prefix=hex_prefix,
        )

    if ext in (".igs", ".iges") or ext in _TEXT_EXTS:
        if _is_probable_plaintext(header):
            return _plain_result(path, file_name, "UTF-8/GB18030 明文文本", hex_prefix)
        return _encrypted_result(
            path=path,
            file_name=file_name,
            detected_signature=f"文本文件 {ext.upper()} 头部呈现二进制密文特征",
            expected_magic="可读明文文本",
            hex_prefix=hex_prefix,
        )

    # 其他未列入强校验列表的格式：未命中已知加密软件头则放行
    return {
        "path": path,
        "file_name": file_name,
        "checked": True,
        "encrypted": False,
        "status": "skipped",
        "detected_signature": None,
        "expected_magic": None,
        "actual_hex_prefix": hex_prefix,
        "message": f"未检测到已知绿盾私有头（{ext or '无后缀'} 暂未配置专属魔数规则，放行）",
    }


def _plain_result(
    path: str, file_name: str, expected_magic: str, hex_prefix: str
) -> dict[str, Any]:
    return {
        "path": path,
        "file_name": file_name,
        "checked": True,
        "encrypted": False,
        "status": "plaintext",
        "detected_signature": None,
        "expected_magic": expected_magic,
        "actual_hex_prefix": hex_prefix,
        "message": f"明文校验通过（符合 {expected_magic}）",
    }


def _encrypted_result(
    *,
    path: str,
    file_name: str,
    detected_signature: str,
    expected_magic: str | None,
    hex_prefix: str,
) -> dict[str, Any]:
    return {
        "path": path,
        "file_name": file_name,
        "checked": True,
        "encrypted": True,
        "status": "encrypted",
        "detected_signature": detected_signature,
        "expected_magic": expected_magic,
        "actual_hex_prefix": hex_prefix,
        "message": (
            f"检测到「{file_name}」疑似仍为天锐/新锐绿盾加密状态（{detected_signature}，头部 0x{hex_prefix[:16]}）。"
            "请先在本地绿盾客户端右键解密后重新放入群晖 home，再发起移交；否则正式区在线预览、跨终端查阅与 AI 语料解析将全部失败。"
        ),
    }


def build_mock_file_head(path: str) -> bytes:
    """Mock 模式下根据路径/文件名生成逼真的 512B 头部，支持端到端单测与本地演示。"""
    fname = Path(path).name
    lower_name = fname.lower()
    if any(k in lower_name for k in ("绿盾", "加密", "encrypted", "greenshield", "tipray")):
        return b"TRLD\x01\x00\xfe\xffTIPRAY_ENC" + bytes(range(256))[:128]

    ext = Path(fname).suffix.lower()
    if ext == ".pdf":
        return b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
    if ext in (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".zip", ".wps", ".et", ".dps"):
        return b"PK\x03\x04\x14\x00\x06\x00\x08\x00\x00\x00!\x00[Content_Types].xml"
    if ext in (".doc", ".xls", ".ppt"):
        return _OLE2_MAGIC + b"\x00" * 48
    if ext == ".dwg":
        return b"AC1032\x00\x00\x00\x00\x00\x05\x00\x00\x00"
    if ext == ".png":
        return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    if ext in (".jpg", ".jpeg"):
        return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01"
    if ext in (".step", ".stp"):
        return b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ironman'),'2;1');\n"
    if ext in _TEXT_EXTS or ext in (".igs", ".iges"):
        return "铁人消防受控文档明文头示例\n".encode()
    return b"IRONMAN_GENERIC_HEADER_OK\n"
