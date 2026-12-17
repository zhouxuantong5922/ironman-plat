"""巡检告警通知框架：BaseNotifier + EmailNotifier（默认关闭，可一键开启）。"""

from __future__ import annotations

import asyncio
import html
import logging
import smtplib
import uuid
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.mrp_audit.config import (
    RULE_GROUP_RECIPIENTS,
    get_recipient_groups,
    split_csv,
)

logger = logging.getLogger("ironman.mrp_audit.notifier")
CST = ZoneInfo("Asia/Shanghai")

RULE_TITLES = {
    "MISSING_BOM": "规则 1 · 无有效 BOM 巡检",
    "CODE_MISMATCH": "规则 2 · 销售订单号与成品料号编码错位",
    "BOM_DIFF": "规则 3 · 已关联在制单据的 BOM 变更 Diff",
}
DOC_TYPE_LABELS = {
    "SALES_ORDER": "销售订单",
    "PLANNED_INDEPENDENT_DEMAND": "计划独立需求",
    "BOM": "生产 BOM",
    "PURCHASE_REQUISITION": "请购单",
    "PURCHASE_ORDER": "采购订单",
    "PRODUCTION_ORDER": "生产订单",
    "SUBCONTRACT_ORDER": "委外订单",
}
SEVERITY_LABELS = {"CRITICAL": "高危", "WARNING": "警告", "INFO": "提示"}
SEVERITY_COLORS = {
    "CRITICAL": ("#fee2e2", "#b91c1c"),
    "WARNING": ("#fef3c7", "#b45309"),
    "INFO": ("#e0f2fe", "#0369a1"),
}


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _fmt_dt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.astimezone(CST).strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else "—"))


def select_alert_issues(issues: list[Any]) -> list[Any]:
    """邮件强告警集合：仅 OPEN 且 CRITICAL/WARNING（INFO 仅留痕，不强告警）。"""
    alerts: list[Any] = []
    for issue in issues:
        ack_status = str(_get(issue, "ack_status", _get(issue, "ackStatus", "OPEN")))
        severity = str(_get(issue, "severity", ""))
        if ack_status != "OPEN":
            continue
        if severity not in ("CRITICAL", "WARNING"):
            continue
        alerts.append(issue)
    return alerts


def resolve_recipients(alert_issues: list[Any]) -> tuple[list[str], dict[str, list[str]]]:
    groups = get_recipient_groups()
    used_groups: set[str] = set()
    if not alert_issues:
        used_groups = set(groups.keys())
    for issue in alert_issues:
        rule_code = str(_get(issue, "rule_code", _get(issue, "ruleCode", "")))
        severity = str(_get(issue, "severity", ""))
        if rule_code == "BOM_DIFF":
            key = "BOM_DIFF_CRITICAL" if severity == "CRITICAL" else "BOM_DIFF_INFO"
        else:
            key = rule_code
        for group in RULE_GROUP_RECIPIENTS.get(key, ()):
            if groups.get(group):
                used_groups.add(group)

    recipients: list[str] = []
    seen: set[str] = set()
    for group in ("engineering", "planning", "purchasing"):
        if group not in used_groups:
            continue
        for addr in groups.get(group, []):
            if addr.lower() not in seen:
                seen.add(addr.lower())
                recipients.append(addr)
    return recipients, groups


def build_subject(run: Any, alert_issues: list[Any]) -> str:
    started = _get(run, "started_at", _get(run, "startedAt"))
    date_label = _fmt_dt(started)[:10] if started else datetime.now(CST).strftime("%Y-%m-%d")
    if not alert_issues:
        return f"【MRP数据门禁巡检】{date_label} 未发现高危待处理异常"
    critical = sum(1 for i in alert_issues if _get(i, "severity") == "CRITICAL")
    return (
        f"【MRP数据门禁巡检告警】{date_label} 共 {len(alert_issues)} 项待处理异常"
        f"（高危 {critical} 项）"
    )


def _severity_badge(severity: str) -> str:
    bg, fg = SEVERITY_COLORS.get(severity, ("#f1f5f9", "#334155"))
    label = SEVERITY_LABELS.get(severity, severity)
    return (
        f'<span style="display:inline-block;padding:1px 8px;border-radius:999px;'
        f'background:{bg};color:{fg};font-size:12px;font-weight:600;">{_esc(label)}</span>'
    )


def _render_issue_section(rule_code: str, issues: list[Any], anchor_id: str) -> str:
    if not issues:
        return ""
    title = RULE_TITLES.get(rule_code, rule_code)
    rows: list[str] = []
    for issue in issues[:80]:
        detail = _get(issue, "detail_json", _get(issue, "detail", {})) or {}
        severity = str(_get(issue, "severity", ""))
        if rule_code == "MISSING_BOM":
            rows.append(
                "<tr>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>"
                f"{_esc(detail.get('source_label') or DOC_TYPE_LABELS.get(str(_get(issue, 'doc_type')), ''))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;font-family:monospace;'>"
                f"{_esc(_get(issue, 'doc_no'))}<br><span style='color:#64748b;'>行 {_esc(detail.get('line_no') or '—')}</span></td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;font-family:monospace;'>"
                f"{_esc(_get(issue, 'material_code'))}<br><span style='color:#64748b;'>{_esc(_get(issue, 'material_name'))}</span></td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;text-align:right;'>"
                f"{_esc(detail.get('qty'))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(detail.get('plan_date') or '—')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(_get(issue, 'project_code') or '—')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(_get(issue, 'owner_name') or '—')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(detail.get('severity_reason') or '')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_severity_badge(severity)}</td>"
                "</tr>"
            )
            header = (
                "<tr style='background:#f8fafc;color:#475569;text-align:left;'>"
                "<th style='padding:6px 8px;'>来源</th><th style='padding:6px 8px;'>单据号/行号</th>"
                "<th style='padding:6px 8px;'>成品料号</th><th style='padding:6px 8px;text-align:right;'>数量</th>"
                "<th style='padding:6px 8px;'>计划日期</th><th style='padding:6px 8px;'>项目号</th>"
                "<th style='padding:6px 8px;'>业务员</th><th style='padding:6px 8px;'>判定原因</th>"
                "<th style='padding:6px 8px;'>等级</th></tr>"
            )
        elif rule_code == "CODE_MISMATCH":
            rows.append(
                "<tr>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;font-family:monospace;'>{_esc(detail.get('so_code') or _get(issue, 'doc_no'))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;font-family:monospace;'>{_esc(detail.get('material_code') or _get(issue, 'material_code'))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;text-align:center;'>{_esc(detail.get('edit_distance'))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(detail.get('customer') or '—')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(detail.get('creator') or '—')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(detail.get('project_code') or '—')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_severity_badge(severity)}</td>"
                "</tr>"
            )
            header = (
                "<tr style='background:#f8fafc;color:#475569;text-align:left;'>"
                "<th style='padding:6px 8px;'>销售订单号</th><th style='padding:6px 8px;'>商品编码</th>"
                "<th style='padding:6px 8px;text-align:center;'>编辑距离</th>"
                "<th style='padding:6px 8px;'>客户</th><th style='padding:6px 8px;'>制单人</th>"
                "<th style='padding:6px 8px;'>项目号</th><th style='padding:6px 8px;'>等级</th></tr>"
            )
        else:
            downstream = detail.get("downstream_docs") or []
            doc_brief = "、".join(
                f"{d.get('doc_type_label') or d.get('doc_type')} {d.get('doc_no')}"
                for d in downstream[:6]
            )
            if len(downstream) > 6:
                doc_brief += f" 等 {len(downstream)} 条"
            counts = detail.get("counts") or {}
            change_brief = (
                f"新增 {counts.get('added', 0)} / 删除 {counts.get('removed', 0)} / "
                f"用量 {counts.get('dosage_changed', 0)} / 属性 {counts.get('attr_changed', 0)}"
            )
            rows.append(
                "<tr>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;font-family:monospace;'>{_esc(_get(issue, 'material_code'))}<br><span style='color:#64748b;'>{_esc(_get(issue, 'material_name') or '')}</span></td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(detail.get('old_version'))} → {_esc(detail.get('new_version'))}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(change_brief)}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_esc(doc_brief or '无')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e5e7eb;'>{_severity_badge(severity)}</td>"
                "</tr>"
            )
            header = (
                "<tr style='background:#f8fafc;color:#475569;text-align:left;'>"
                "<th style='padding:6px 8px;'>母件</th><th style='padding:6px 8px;'>版本变化</th>"
                "<th style='padding:6px 8px;'>子件变更</th><th style='padding:6px 8px;'>受影响下游在制单据</th>"
                "<th style='padding:6px 8px;'>等级</th></tr>"
            )
    more = ""
    if len(issues) > 80:
        more = (
            f"<div style='padding:6px 8px;color:#64748b;font-size:12px;'>"
            f"其余 {len(issues) - 80} 条请在「MRP 数据门禁巡检」页面查看。</div>"
        )
    return (
        f"<div id='{_esc(anchor_id)}' style='margin:18px 0;'>"
        f"<h3 style='margin:0 0 8px;font-size:15px;color:#0f172a;'>{_esc(title)}"
        f"<span style='color:#64748b;font-weight:400;'>（{len(issues)} 项）</span></h3>"
        f"<table style='width:100%;border-collapse:collapse;font-size:12px;color:#1e293b;border:1px solid #e5e7eb;'>"
        f"<thead>{header}</thead><tbody>{''.join(rows)}</tbody></table>{more}</div>"
    )


def render_email_html(run: Any, issues: list[Any]) -> tuple[str, str, list[Any]]:
    """渲染中文 HTML 巡检摘要邮件，返回 (subject, html, alert_issues)。"""
    alert_issues = select_alert_issues(issues)
    subject = build_subject(run, alert_issues)
    summary = _get(run, "summary_json", _get(run, "summary", {})) or {}

    missing = [i for i in alert_issues if _get(i, "rule_code") == "MISSING_BOM"]
    mismatch = [i for i in alert_issues if _get(i, "rule_code") == "CODE_MISMATCH"]
    bom_diff = [i for i in alert_issues if _get(i, "rule_code") == "BOM_DIFF"]
    critical_count = sum(1 for i in alert_issues if _get(i, "severity") == "CRITICAL")

    missing_summary = summary.get("missing_bom") or {}
    missing_doc_count = missing_summary.get("doc_count", len({_get(i, "doc_no") for i in missing}))
    missing_qty = float(missing_summary.get("total_qty", sum(float(_get(i, "detail_json", {}).get("qty") or 0) for i in missing)))

    def card(label: str, value: str, sub: str, color: str) -> str:
        return (
            "<td style='width:25%;padding:4px;'>"
            "<div style='border:1px solid #e5e7eb;border-radius:10px;padding:12px;background:#ffffff;'>"
            f"<div style='font-size:12px;color:#64748b;'>{_esc(label)}</div>"
            f"<div style='font-size:24px;font-weight:700;color:{color};margin:4px 0;'>{_esc(value)}</div>"
            f"<div style='font-size:11px;color:#64748b;'>{_esc(sub)}</div>"
            "</div></td>"
        )

    cards = (
        "<table style='width:100%;border-collapse:collapse;margin:12px 0;'><tr>"
        + card(
            "无 BOM 异常",
            str(len(missing)),
            f"涉及 {missing_doc_count} 单 / {missing_qty:g} 套",
            "#b91c1c" if missing else "#047857",
        )
        + card(
            "编码错位",
            str(len(mismatch)),
            f"高危 {sum(1 for i in mismatch if _get(i, 'severity') == 'CRITICAL')} / 警告 {sum(1 for i in mismatch if _get(i, 'severity') == 'WARNING')}",
            "#b45309" if mismatch else "#047857",
        )
        + card(
            "BOM 变更命中在制单",
            str(sum(1 for i in bom_diff if _get(i, "severity") == "CRITICAL")),
            f"共 {len(bom_diff)} 项待关注",
            "#b91c1c" if any(_get(i, "severity") == "CRITICAL" for i in bom_diff) else "#0369a1",
        )
        + card(
            "待处理告警总数",
            str(len(alert_issues)),
            f"其中高危 {critical_count} 项",
            "#b91c1c" if critical_count else "#047857",
        )
        + "</tr></table>"
    )

    sections = (
        _render_issue_section("MISSING_BOM", missing, "missing-bom")
        + _render_issue_section("CODE_MISMATCH", mismatch, "code-mismatch")
        + _render_issue_section("BOM_DIFF", bom_diff, "bom-diff")
    )
    if not sections:
        sections = (
            "<div style='margin:18px 0;padding:16px;border-radius:10px;background:#ecfdf5;"
            "color:#047857;font-size:14px;'>本次巡检未发现待处理的高危/警告异常，系统运行正常。</div>"
        )

    run_no = _get(run, "run_no", _get(run, "runNo", "—"))
    started = _fmt_dt(_get(run, "started_at", _get(run, "startedAt")))
    finished = _fmt_dt(_get(run, "finished_at", _get(run, "finishedAt")))
    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{_esc(subject)}</title></head>
<body style="margin:0;padding:20px;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;">
  <div style="max-width:960px;margin:0 auto;background:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #e2e8f0;">
    <div style="padding:20px 24px;background:linear-gradient(135deg,#0f172a,#1e3a8a);color:#ffffff;">
      <div style="font-size:12px;opacity:.8;letter-spacing:.08em;">IRONMAN PLATFORM · MRP DATA GATE</div>
      <h1 style="margin:6px 0 4px;font-size:20px;">MRP 数据门禁只读巡检日报</h1>
      <div style="font-size:12px;opacity:.85;">批次 {_esc(run_no)} ｜ 开始 {_esc(started)} ｜ 完成 {_esc(finished)} ｜ 只读模式 · 未发生任何用友写回</div>
    </div>
    <div style="padding:20px 24px;color:#0f172a;">
      {cards}
      {sections}
      <div style="margin-top:20px;padding-top:12px;border-top:1px solid #e2e8f0;font-size:11px;color:#64748b;line-height:1.7;">
        说明：本邮件由「MRP 数据门禁只读巡检」自动生成。规则 3 中未命中下游在制单据的 BOM 变更标记为 INFO，仅系统留痕、不在告警邮件中列出。<br>
        请登录平台「MRP 数据门禁巡检」页面查看完整 Diff 明细、受影响单据并完成确认/白名单处置。
      </div>
    </div>
  </div>
</body></html>"""
    return subject, html_doc, alert_issues


def _send_smtp_sync(
    *, host: str, port: int, user: str, password: str, sender: str, recipients: list[str],
    subject: str, html_body: str,
) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.set_content("请使用支持 HTML 的邮件客户端查看 MRP 数据门禁巡检日报。")
    msg.add_alternative(html_body, subtype="html")
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            if user:
                server.login(user, password)
            server.send_message(msg)
        return
    with smtplib.SMTP(host, port, timeout=20) as server:
        server.ehlo()
        if port != 25:
            try:
                server.starttls()
                server.ehlo()
            except smtplib.SMTPException:
                logger.warning("SMTP STARTTLS unavailable, continue plain connection")
        if user:
            server.login(user, password)
        server.send_message(msg)


class BaseNotifier(ABC):
    channel: str = ""

    @abstractmethod
    async def send(self, db: AsyncSession, run: Any, issues: list[Any]) -> dict[str, Any]:
        """发送通知并写入 mrp_audit_notify_logs（幂等 upsert）。"""


class EmailNotifier(BaseNotifier):
    channel = "EMAIL"

    def _subject_and_html(self, run: Any, issues: list[Any]) -> tuple[str, str, list[Any]]:
        return render_email_html(run, issues)

    def build_preview(self, run: Any, issues: list[Any]) -> dict[str, Any]:
        subject, html_doc, alert_issues = self._subject_and_html(run, issues)
        recipients, groups = resolve_recipients(alert_issues)
        return {
            "runId": str(_get(run, "id", "")),
            "runNo": str(_get(run, "run_no", _get(run, "runNo", ""))),
            "subject": subject,
            "html": html_doc,
            "recipients": recipients,
            "recipientGroups": groups,
            "issueCount": len(alert_issues),
            "emailEnabled": bool(settings.MRP_AUDIT_EMAIL_ENABLED),
        }

    async def _upsert_log(
        self,
        db: AsyncSession,
        *,
        run_id: str,
        recipients: list[str],
        subject: str,
        issue_count: int,
        status: str,
        error_message: str | None,
        sent_at: datetime | None,
    ) -> dict[str, Any]:
        log_id = f"mrpnotif-{uuid.uuid4().hex[:24]}"
        await db.execute(
            text(
                """
                INSERT INTO mrp_audit_notify_logs (
                    id, run_id, channel, recipients, subject, issue_count,
                    status, error_message, sent_at, created_at
                ) VALUES (
                    :id, :run_id, :channel, :recipients, :subject, :issue_count,
                    :status, :error_message, :sent_at, :now
                )
                ON CONFLICT (run_id, channel) DO UPDATE SET
                    recipients = EXCLUDED.recipients,
                    subject = EXCLUDED.subject,
                    issue_count = EXCLUDED.issue_count,
                    status = EXCLUDED.status,
                    error_message = EXCLUDED.error_message,
                    sent_at = EXCLUDED.sent_at
                """
            ),
            {
                "id": log_id,
                "run_id": run_id,
                "channel": self.channel,
                "recipients": ", ".join(recipients),
                "subject": subject,
                "issue_count": issue_count,
                "status": status,
                "error_message": error_message,
                "sent_at": sent_at,
                "now": datetime.now(UTC),
            },
        )
        return {
            "run_id": run_id,
            "channel": self.channel,
            "recipients": recipients,
            "subject": subject,
            "issue_count": issue_count,
            "status": status,
            "error_message": error_message,
            "sent_at": sent_at,
        }

    async def send(self, db: AsyncSession, run: Any, issues: list[Any]) -> dict[str, Any]:
        run_id = str(_get(run, "id"))
        subject, html_doc, alert_issues = self._subject_and_html(run, issues)
        recipients, _groups = resolve_recipients(alert_issues)

        if not settings.MRP_AUDIT_EMAIL_ENABLED:
            return await self._upsert_log(
                db,
                run_id=run_id,
                recipients=recipients,
                subject=subject,
                issue_count=len(alert_issues),
                status="SKIPPED_DISABLED",
                error_message=None,
                sent_at=None,
            )

        host = settings.MRP_AUDIT_SMTP_HOST.strip()
        sender = settings.MRP_AUDIT_SMTP_FROM.strip() or settings.MRP_AUDIT_SMTP_USER.strip()
        if not host or not sender or not recipients:
            missing_parts: list[str] = []
            if not host:
                missing_parts.append("MRP_AUDIT_SMTP_HOST")
            if not sender:
                missing_parts.append("MRP_AUDIT_SMTP_FROM")
            if not recipients:
                missing_parts.append("MRP_AUDIT_RECIPIENTS_*")
            err = "邮件配置不完整，缺少：" + ", ".join(missing_parts)
            return await self._upsert_log(
                db,
                run_id=run_id,
                recipients=recipients,
                subject=subject,
                issue_count=len(alert_issues),
                status="FAILED",
                error_message=err,
                sent_at=None,
            )

        try:
            await asyncio.to_thread(
                _send_smtp_sync,
                host=host,
                port=int(settings.MRP_AUDIT_SMTP_PORT or 465),
                user=settings.MRP_AUDIT_SMTP_USER.strip(),
                password=settings.MRP_AUDIT_SMTP_PASSWORD,
                sender=sender,
                recipients=recipients,
                subject=subject,
                html_body=html_doc,
            )
        except Exception as exc:
            logger.warning("send mrp audit email failed", exc_info=True)
            return await self._upsert_log(
                db,
                run_id=run_id,
                recipients=recipients,
                subject=subject,
                issue_count=len(alert_issues),
                status="FAILED",
                error_message=str(exc)[:1000],
                sent_at=None,
            )
        return await self._upsert_log(
            db,
            run_id=run_id,
            recipients=recipients,
            subject=subject,
            issue_count=len(alert_issues),
            status="SENT",
            error_message=None,
            sent_at=datetime.now(UTC),
        )


def split_recipients(raw: str) -> list[str]:
    return split_csv(raw)
