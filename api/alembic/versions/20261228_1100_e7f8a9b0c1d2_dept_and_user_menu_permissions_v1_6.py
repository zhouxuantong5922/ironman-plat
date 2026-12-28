"""dept and user menu permissions v1.6: 12 DingTalk dept roles + configurable menu overrides

Revision ID: e7f8a9b0c1d2
Revises: d6e7f8a9b0c1
Create Date: 2026-12-28 11:00:00
"""

from __future__ import annotations

from alembic import op

revision: str = "e7f8a9b0c1d2"
down_revision: str | None = "d6e7f8a9b0c1"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_dept_menu_configs (
            scope_key       VARCHAR(128) PRIMARY KEY,
            scope_type      VARCHAR(16) NOT NULL,
            scope_label     VARCHAR(256) NOT NULL DEFAULT '',
            menu_ids        JSONB NOT NULL DEFAULT '[]'::jsonb,
            updated_by      VARCHAR(128),
            updated_at      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_sys_dept_menu_configs_scope_type
                CHECK (scope_type IN ('role', 'dept'))
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sys_dept_menu_configs_type ON sys_dept_menu_configs (scope_type);"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_user_menu_overrides (
            user_id         VARCHAR(64) PRIMARY KEY,
            grant_menu_ids  JSONB NOT NULL DEFAULT '[]'::jsonb,
            revoke_menu_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            remark          VARCHAR(500) NOT NULL DEFAULT '',
            updated_by      VARCHAR(128),
            updated_at      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        );
        """
    )

    # 1) 平滑拆分历史混绑角色编码（rd_eng -> rd_center / eng_tech；mfg_qa -> qa / mfg）
    op.execute(
        """
        UPDATE sys_user_roles ur
        SET role_code = CASE
            WHEN COALESCE(d.dept_path, '') LIKE '%研发中心%'
              OR COALESCE(d.dept_path, '') LIKE '%产品研发%'
              OR COALESCE(d.dept_path, '') LIKE '%系统研发%'
              OR COALESCE(d.dept_path, '') LIKE '%研究院%'
            THEN 'rd_center'
            ELSE 'eng_tech'
        END
        FROM sys_users u
        LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
        WHERE ur.user_id = u.id
          AND ur.role_code = 'rd_eng';
        """
    )
    op.execute(
        """
        UPDATE sys_user_roles ur
        SET role_code = CASE
            WHEN COALESCE(d.dept_path, '') LIKE '%质量%'
              OR COALESCE(d.dept_path, '') LIKE '%QA%'
              OR COALESCE(d.dept_path, '') LIKE '%QC%'
            THEN 'qa'
            ELSE 'mfg'
        END
        FROM sys_users u
        LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
        WHERE ur.user_id = u.id
          AND ur.role_code = 'mfg_qa';
        """
    )

    # 2) 对尚未手工分配业务角色（仅持有初始 member）的在职钉钉员工，按钉钉实际部门路径自动对齐 12+1 部门角色
    op.execute(
        """
        WITH inferred AS (
            SELECT u.id AS user_id,
                   CASE
                       WHEN COALESCE(d.dept_path, '') LIKE '%董事办%'
                         OR COALESCE(d.dept_path, '') LIKE '%总经办%'
                       THEN 'exec'
                       WHEN COALESCE(d.dept_path, '') LIKE '%数字化%'
                       THEN 'it_admin'
                       WHEN COALESCE(d.dept_path, '') LIKE '%财务%'
                         OR COALESCE(u.title, '') LIKE '%会计%'
                         OR COALESCE(u.title, '') LIKE '%出纳%'
                       THEN 'finance'
                       WHEN COALESCE(d.dept_path, '') LIKE '%仓储%'
                         OR COALESCE(d.dept_path, '') LIKE '%仓库%'
                         OR COALESCE(u.title, '') LIKE '%仓库%'
                       THEN 'warehouse'
                       WHEN COALESCE(d.dept_path, '') LIKE '%采购%'
                         OR COALESCE(u.title, '') LIKE '%采购%'
                       THEN 'purchase'
                       WHEN COALESCE(d.dept_path, '') LIKE '%现场项目%'
                         OR COALESCE(d.dept_path, '') LIKE '%项目部%'
                       THEN 'project'
                       WHEN COALESCE(d.dept_path, '') LIKE '%客服%'
                       THEN 'cs'
                       WHEN COALESCE(d.dept_path, '') LIKE '%质量%'
                         OR COALESCE(d.dept_path, '') LIKE '%QA%'
                         OR COALESCE(d.dept_path, '') LIKE '%QC%'
                       THEN 'qa'
                       WHEN COALESCE(d.dept_path, '') LIKE '%生产%'
                         OR COALESCE(d.dept_path, '') LIKE '%车间%'
                       THEN 'mfg'
                       WHEN COALESCE(d.dept_path, '') LIKE '%研发中心%'
                         OR COALESCE(d.dept_path, '') LIKE '%产品研发%'
                         OR COALESCE(d.dept_path, '') LIKE '%系统研发%'
                         OR COALESCE(d.dept_path, '') LIKE '%研究院%'
                       THEN 'rd_center'
                       WHEN COALESCE(d.dept_path, '') LIKE '%工程技术%'
                         OR COALESCE(d.dept_path, '') LIKE '%储能%'
                         OR COALESCE(d.dept_path, '') LIKE '%EPC%'
                         OR COALESCE(d.dept_path, '') LIKE '%工艺%'
                         OR COALESCE(d.dept_path, '') LIKE '%调试%'
                         OR COALESCE(d.dept_path, '') LIKE '%规范组%'
                       THEN 'eng_tech'
                       WHEN COALESCE(d.dept_path, '') LIKE '%营销%'
                         OR COALESCE(d.dept_path, '') LIKE '%销售%'
                         OR COALESCE(d.dept_path, '') LIKE '%外贸%'
                       THEN 'sales'
                       WHEN COALESCE(d.dept_path, '') LIKE '%行政%'
                         OR COALESCE(d.dept_path, '') LIKE '%人事%'
                         OR COALESCE(d.dept_path, '') LIKE '%新媒体%'
                       THEN 'hr_admin'
                       ELSE NULL
                   END AS role_code
            FROM sys_users u
            LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
            WHERE u.auth_type = 'dingtalk'
              AND u.is_active = true
              AND NOT EXISTS (
                  SELECT 1 FROM sys_user_roles ur2
                  WHERE ur2.user_id = u.id AND ur2.role_code <> 'member'
              )
        )
        INSERT INTO sys_user_roles (user_id, role_code)
        SELECT user_id, role_code
        FROM inferred
        WHERE role_code IS NOT NULL
        ON CONFLICT (user_id, role_code) DO NOTHING;
        """
    )
    op.execute(
        """
        DELETE FROM sys_user_roles ur
        WHERE ur.role_code = 'member'
          AND EXISTS (
              SELECT 1 FROM sys_user_roles ur2
              WHERE ur2.user_id = ur.user_id AND ur2.role_code <> 'member'
          );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sys_user_menu_overrides;")
    op.execute("DROP TABLE IF EXISTS sys_dept_menu_configs;")
