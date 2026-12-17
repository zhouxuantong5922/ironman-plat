from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class MrpAuditBase(DeclarativeBase):
    pass


class MrpAuditRun(MrpAuditBase):
    __tablename__ = "mrp_audit_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_mrp_audit_runs_started_at", "started_at"),
        Index("ix_mrp_audit_runs_status", "status"),
    )


class MrpAuditIssue(MrpAuditBase):
    __tablename__ = "mrp_audit_issues"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("mrp_audit_runs.id", ondelete="CASCADE"), nullable=False
    )
    rule_code: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(160), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(64), nullable=False)
    doc_no: Mapped[str | None] = mapped_column(String(160))
    material_code: Mapped[str | None] = mapped_column(String(128))
    material_name: Mapped[str | None] = mapped_column(String(255))
    project_code: Mapped[str | None] = mapped_column(String(128))
    owner_name: Mapped[str | None] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    detail_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    ack_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    ack_by: Mapped[str | None] = mapped_column(String(100))
    ack_note: Mapped[str | None] = mapped_column(Text)
    ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("run_id", "fingerprint", name="uq_mrp_audit_issues_run_fingerprint"),
        Index("ix_mrp_audit_issues_fingerprint", "fingerprint"),
        Index("ix_mrp_audit_issues_rule_severity", "rule_code", "severity"),
        Index("ix_mrp_audit_issues_ack_status", "ack_status"),
        Index("ix_mrp_audit_issues_doc_no", "doc_no"),
        Index("ix_mrp_audit_issues_material_code", "material_code"),
        Index("ix_mrp_audit_issues_project_code", "project_code"),
    )


class MrpAuditBomSnapshot(MrpAuditBase):
    __tablename__ = "mrp_audit_bom_snapshots"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent_material_code: Mapped[str] = mapped_column(String(128), nullable=False)
    bom_version: Mapped[str | None] = mapped_column(String(64))
    ys_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    components_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    captured_run_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("mrp_audit_runs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_mrp_audit_bom_snapshots_parent", "parent_material_code"),
        Index("ix_mrp_audit_bom_snapshots_latest", "is_latest"),
        Index("ix_mrp_audit_bom_snapshots_run", "captured_run_id"),
    )


class MrpAuditNotifyLog(MrpAuditBase):
    __tablename__ = "mrp_audit_notify_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("mrp_audit_runs.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    recipients: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(String(500))
    issue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("run_id", "channel", name="uq_mrp_audit_notify_run_channel"),
        Index("ix_mrp_audit_notify_logs_status", "status"),
    )
