"""标准化只读数据模型与 Provider 协议。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(slots=True)
class SalesOrderLine:
    doc_no: str
    line_no: str
    material_code: str
    material_name: str
    qty: float
    plan_date: str
    project_code: str
    owner_name: str
    department: str
    customer: str
    creator: str
    wbs_code: str = ""
    category: str = ""
    doc_type: str = "SALES_ORDER"


@dataclass(slots=True)
class PlannedDemandLine:
    doc_no: str
    line_no: str
    material_code: str
    material_name: str
    qty: float
    requirement_date: str
    project_code: str
    owner_name: str
    department: str
    creator: str
    wbs_code: str = ""
    category: str = ""
    doc_type: str = "PLANNED_INDEPENDENT_DEMAND"


@dataclass(slots=True)
class BomComponent:
    child_code: str
    child_name: str
    dosage: float
    scrap_rate: float
    is_virtual: bool
    line_no: float = 0.0

    def normalized(self) -> dict[str, Any]:
        return {
            "child_code": self.child_code,
            "dosage": round(float(self.dosage), 6),
            "scrap_rate": round(float(self.scrap_rate), 6),
            "is_virtual": bool(self.is_virtual),
        }

    def to_storage(self) -> dict[str, Any]:
        return {
            **self.normalized(),
            "child_name": self.child_name,
            "line_no": self.line_no,
        }


@dataclass(slots=True)
class BomRecord:
    bom_id: str
    parent_code: str
    parent_name: str
    version: str
    status: str
    verifystate: str
    use_type: str
    effective_date: datetime | None
    expiry_date: datetime | None
    modified_at: datetime | None
    components: list[BomComponent] = field(default_factory=list)

    @property
    def is_approved(self) -> bool:
        return str(self.verifystate).strip() == "2"

    def is_active(self, now: datetime) -> bool:
        """已审核且处于有效期内（生效日已到、未过期、未停用）。"""
        if not self.is_approved:
            return False
        if str(self.status).strip() not in ("1", ""):
            return False
        if self.effective_date is not None and self.effective_date > now:
            return False
        return not (self.expiry_date is not None and self.expiry_date < now)

    @property
    def has_components(self) -> bool:
        return len(self.components) > 0

    def normalized_components(self) -> list[dict[str, Any]]:
        ordered = sorted(self.components, key=lambda c: (c.child_code, c.line_no))
        return [c.normalized() for c in ordered]

    def storage_components(self) -> list[dict[str, Any]]:
        ordered = sorted(self.components, key=lambda c: (c.child_code, c.line_no))
        return [c.to_storage() for c in ordered]

    def content_hash(self) -> str:
        payload = json.dumps(
            self.normalized_components(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class DownstreamDoc:
    doc_type: str
    doc_no: str
    line_no: str
    material_code: str
    material_name: str
    project_code: str
    qty: float
    status: str
    date: str
    owner_name: str = ""
    wbs_code: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "doc_type": self.doc_type,
            "doc_no": self.doc_no,
            "line_no": self.line_no,
            "material_code": self.material_code,
            "material_name": self.material_name,
            "project_code": self.project_code,
            "qty": self.qty,
            "status": self.status,
            "date": self.date,
            "owner_name": self.owner_name,
            "wbs_code": self.wbs_code,
        }


@dataclass(slots=True)
class SourceDataset:
    sales_lines: list[SalesOrderLine] = field(default_factory=list)
    planned_demands: list[PlannedDemandLine] = field(default_factory=list)
    boms: list[BomRecord] = field(default_factory=list)
    downstream_docs: list[DownstreamDoc] = field(default_factory=list)
    material_categories: dict[str, str] = field(default_factory=dict)
    # 所有出现过 BOM 的母件编码（含草稿/停用/过期版本），用于 Rule 1 区分 WARNING 与 CRITICAL
    bom_parent_codes: set[str] = field(default_factory=set)
    source: str = "mirror"


class AuditDataProvider(Protocol):
    async def load_dataset(self, db: AsyncSession) -> SourceDataset: ...
