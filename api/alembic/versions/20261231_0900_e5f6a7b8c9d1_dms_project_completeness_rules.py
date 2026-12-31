"""DMS project document completeness rules table with Ironman initial defaults.

Revision ID: e5f6a7b8c9d1
Revises: d4e5f6a7b8c0
Create Date: 2026-12-31 09:00:00
"""

from __future__ import annotations

from alembic import op

revision: str = "e5f6a7b8c9d1"
down_revision: str | None = "d4e5f6a7b8c0"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_project_completeness_rules (
            id                  VARCHAR(64) PRIMARY KEY,
            rule_code           VARCHAR(64) NOT NULL UNIQUE,
            name                VARCHAR(128) NOT NULL,
            business_line       VARCHAR(64) NOT NULL DEFAULT 'ALL',
            project_subdir      VARCHAR(64) NOT NULL,
            keyword_patterns    JSONB NOT NULL DEFAULT '[]'::jsonb,
            file_exts           JSONB NOT NULL DEFAULT '[]'::jsonb,
            min_count           INTEGER NOT NULL DEFAULT 1,
            is_required         BOOLEAN NOT NULL DEFAULT true,
            sort_order          INTEGER NOT NULL DEFAULT 10,
            is_active           BOOLEAN NOT NULL DEFAULT true,
            description         VARCHAR(500),
            updated_by          VARCHAR(128),
            updated_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_dms_completeness_rules_active_sort
        ON dms_project_completeness_rules (is_active, sort_order, rule_code)
        """
    )
    # 预置上海铁人消防成套设备项目交付 8 项初始完备性清单（管理员可在界面随时增删改）
    op.execute(
        """
        INSERT INTO dms_project_completeness_rules (
            id, rule_code, name, business_line, project_subdir,
            keyword_patterns, file_exts, min_count, is_required, sort_order,
            is_active, description, updated_by
        ) VALUES
        (
            'dmscr-contract', 'COMP_CONTRACT', '项目合同与技术协议', 'ALL', '商务与合同',
            '["合同","协议","标书","技术规范","技术要求"]'::jsonb, '[]'::jsonb, 1, true, 10,
            true, '项目立项与技术边界基准文件（合同/技术协议/澄清纪要）', 'system-init'
        ),
        (
            'dmscr-cad-src', 'COMP_CAD_SRC', '工程原图归档（CAD / SolidWorks）', 'ALL', '工程源图_CAD与SW',
            '[]'::jsonb, '[".dwg",".dxf",".sldprt",".sldasm",".slddrw"]'::jsonb, 1, true, 20,
            true, '经评审移交归档的原生三维/二维工程源文件（严禁直接对外转发）', 'system-init'
        ),
        (
            'dmscr-pdf-pub', 'COMP_PDF_PUB', '正式发布图纸（PDF 交付版）', 'ALL', '正式发布图纸_PDF',
            '[]'::jsonb, '[".pdf"]'::jsonb, 1, true, 30,
            true, '供车间生产、采购及对外转发使用的标准 PDF 交付图纸', 'system-init'
        ),
        (
            'dmscr-bom', 'COMP_BOM', '项目 BOM 与采购清单', 'ALL', 'BOM与采购清单',
            '["BOM","清单","明细","采购"]'::jsonb, '[]'::jsonb, 1, true, 40,
            true, '项目成套物料清单与关键外购件规格明细', 'system-init'
        ),
        (
            'dmscr-elec-pid', 'COMP_ELEC_PID', '系统原理图 / 电气控制图（PDF）', 'ALL', '正式发布图纸_PDF',
            '["原理","电气","管路","接线","P&ID"]'::jsonb, '[".pdf"]'::jsonb, 1, false, 50,
            true, '建议齐套：消防系统管路原理图或电控柜接线原理图 PDF', 'system-init'
        ),
        (
            'dmscr-qa-fat', 'COMP_QA_FAT', '出厂检验报告 / 合格证（FAT）', 'ALL', '质量与现场交付',
            '["检验","检测","FAT","合格证","质检","试压"]'::jsonb, '[]'::jsonb, 1, true, 60,
            true, '设备出厂前耐压、联动及质检合格证明文件', 'system-init'
        ),
        (
            'dmscr-manual', 'COMP_MANUAL', '使用维护说明书 / 装箱清单', 'ALL', '质量与现场交付',
            '["说明","手册","装箱","维护","操作"]'::jsonb, '[]'::jsonb, 1, false, 70,
            true, '建议齐套：随货发运的装箱清单及客户运维手册', 'system-init'
        ),
        (
            'dmscr-accept', 'COMP_ACCEPTANCE', '现场安装调试与终验收单（SAT）', 'ALL', '质量与现场交付',
            '["验收","调试","SAT","交付","签收"]'::jsonb, '[]'::jsonb, 1, true, 80,
            true, '项目现场安装调试记录与客户签字盖章的终验收单', 'system-init'
        )
        ON CONFLICT (rule_code) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dms_project_completeness_rules")
