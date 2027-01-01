# 数据库表结构变更台账（SCHEMA_CHANGELOG）

> 本文档由 `scripts/generate_schema_changelog.py` 自动从 `api/alembic/versions/` 生成（更新时间：2027-01-01 04:45 UTC）。
> 每次运行 `scripts/dev_release_pack.sh` 时会自动刷新，作为发版审查与运维交接的唯一表结构演进清单。

## 版本演进总览

| 序号 | 版本号 (`revision`) | 上一版本 | 变更说明 | 新增表 | 新增/变更字段 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `ceafa8ed829c` | `None (Baseline)` | baseline_legacy_tables | - | - |
| 2 | `8f3c2a1b9d4e` | `ceafa8ed829c` | mrp_audit_tables | `mrp_audit_runs`, `mrp_audit_issues`, `mrp_audit_bom_snapshots`, `mrp_audit_notify_logs` | - |
| 3 | `c3a9f1b2d4e5` | `8f3c2a1b9d4e` | sync_control_enhancements | `sync_ys_rate_limit` | - |
| 4 | `d4e5f6a7b8c9` | `c3a9f1b2d4e5` | sync governance fields and reconcile audit | `sync_ys_reconcile_logs` | +`sync_ys_records.sync_status`, +`sync_ys_records.is_frozen`, +`sync_ys_records.frozen_at`, +`sync_ys_records.last_reconciled_at`, +`sync_ys_records.biz_key`, +`sync_ys_records.anchor_key`, +`sync_ys_settings.worker_heartbeat_at` |
| 5 | `e5f6a7b8c9d0` | `d4e5f6a7b8c9` | auth_dingtalk_and_local_users | `sys_departments`, `sys_users`, `sys_user_roles` | - |
| 6 | `a7b8c9d0e1f2` | `e5f6a7b8c9d0` | requirement_intake_table | `sys_requirement_intakes` | - |
| 7 | `b8c9d0e1f2a3` | `a7b8c9d0e1f2` | roadmap_eval_and_ai_hub | `sys_platform_roadmap_items`, `sys_ai_provider_configs`, `sys_ai_audit_logs` | - |
| 8 | `c9d0e1f2a3b4` | `b8c9d0e1f2a3` | Add sys_ai_chat_sessions and sys_ai_chat_messages for per-user AI history. | `sys_ai_chat_sessions`, `sys_ai_chat_messages` | - |
| 9 | `d0e1f2a3b4c5` | `c9d0e1f2a3b4` | sync v4 night window, daytime/night qps limits, and configurable freeze grace days | - | +`sync_ys_settings.freeze_grace_days` |
| 10 | `e1f2a3b4c5d6` | `d0e1f2a3b4c5` | engineering domain tables: intakes, selection snapshots, standard rules, and rbac group mappings | `eng_project_intakes`, `eng_selection_snapshots`, `eng_standard_rules`, `eng_rbac_group_mappings` | - |
| 11 | `f2a3b4c5d6e7` | `e1f2a3b4c5d6` | mirror reconcile v1.4: fix reconcile_logs action constraint and add async jobs | `sync_ys_reconcile_jobs` | ~`sync_ys_reconcile_logs.action` |
| 12 | `a3b4c5d6e7f8` | `f2a3b4c5d6e7` | ys audit layers phase2: ods_ys, dwd_ys, ads_audit base | - | - |
| 13 | `c5d6e7f8a9b0` | `b4c5d6e7f8a9` | unify 41 sync units v1.5: register 7 audit ods_ys tables into control plane | - | - |
| 14 | `b4c5d6e7f8a9` | `a3b4c5d6e7f8` | ys audit ads views phase3: 5 core IPO audit views | - | - |
| 15 | `d6e7f8a9b0c1` | `c5d6e7f8a9b0` | engineering materials mdm v1.6: catalog, governance, phase2 requests, phase3 cad batch | `eng_material_catalog`, `eng_material_governance`, `eng_material_requests`, `eng_material_cad_batch_jobs` | - |
| 16 | `e7f8a9b0c1d2` | `d6e7f8a9b0c1` | dept and user menu permissions v1.6: 12 DingTalk dept roles + configurable menu overrides | `sys_dept_menu_configs`, `sys_user_menu_overrides` | - |
| 17 | `f8a9b0c1d2e3` | `e7f8a9b0c1d2` | Phase 1: public OIDC IdP hub tables + sys_users.nas_username + NAS sync logs | `oidc_clients`, `oidc_auth_codes`, `oidc_login_audits`, `dms_nas_sync_logs` | +`sys_users.nas_username` |
| 18 | `a1b2c3d4e5f7` | `f8a9b0c1d2e3` | Phase 2: Synology DMS document control tables (documents, versions, change requests, share links, audits) | `dms_documents`, `dms_document_versions`, `dms_change_requests`, `dms_share_links`, `dms_audit_logs` | - |
| 19 | `b2c3d4e5f6a8` | `a1b2c3d4e5f7` | Phase 2.1: NAS-native zero-traffic transfer, formal-to-home draft checkouts, and to_ai workflow | `dms_draft_checkouts` | +`dms_change_requests.source_nas_path`, +`dms_change_requests.checkout_id`, +`dms_change_requests.ai_category` |
| 20 | `c3d4e5f6a7b9` | `b2c3d4e5f6a8` | DMS doc_code on change requests for explicit coding, auto-generation, and non-destructive recode copy. | - | +`dms_change_requests.doc_code` |
| 21 | `d4e5f6a7b8c0` | `c3d4e5f6a7b9` | DMS governance settings, delegation log, withdrawn status, and RBAC dms_controller/dms_manager support. | `dms_governance_settings` | +`dms_change_requests.delegation_log` |
| 22 | `e5f6a7b8c9d1` | `d4e5f6a7b8c0` | DMS project document completeness rules table with Ironman initial defaults. | `dms_project_completeness_rules` | - |
| 23 | `f6a7b8c9d0e2` | `e5f6a7b8c9d1` | DMS custom coding rules JSONB column on dms_governance_settings. | - | +`dms_governance_settings.coding_rules` |
| 24 | `a7b8c9d0e1f3` | `f6a7b8c9d0e2` | DMS directory-to-manager/controller approval routes JSONB column on dms_governance_settings. | - | +`dms_governance_settings.directory_approval_routes` |
| 25 | `b1c2d3e4f5a6` | `a7b8c9d0e1f3` | Workspace, AI digital employee runtime, PAT tokens, and FDE tool registry tables. | `ai_digital_employees`, `ai_agent_runs`, `sys_user_api_tokens`, `lab_tool_registry` | - |
| 26 | `c2d3e4f5a6b7` | `b1c2d3e4f5a6` | AI audit telemetry columns, remote compute node metrics, and global AI routing policies. | `ai_compute_node_metrics`, `ai_routing_policies` | +`sys_ai_audit_logs.prompt_tokens` |
| 27 | `d3e4f5a6b7c8` | `c2d3e4f5a6b7` | Digital employee 1-to-N plans, scheduler switches, 3-state review and DingTalk dispatch columns. | `ai_employee_plans` | +`ai_agent_runs.plan_id`, +`ai_routing_policies.ai_scheduler_enabled` |
| 28 | `e4f5a6b7c8d9` | `d3e4f5a6b7c8` | Digital employee tuning revisions, few-shot examples, golden eval cases, and shadow/eval runs. | `ai_employee_revisions`, `ai_employee_eval_cases`, `ai_employee_eval_runs` | +`ai_digital_employees.active_revision_no` |
| 29 | `f5a6b7c8d9e0` | `e4f5a6b7c8d9` | Digital employee declarative pipeline steps, revision step snapshots, and white-box debug sessions. | `ai_employee_debug_sessions` | +`ai_employee_plans.steps_json`, +`ai_employee_revisions.plan_steps_snapshot` |

## 发版前 DDL 干跑预览命令（不修改数据库）

```bash
# 1. 在生产机查看当前数据库所处版本
docker compose run --rm --no-deps api alembic current

# 2. 在开发机 api/ 目录打印从生产版本升级到最新 head 的完整 SQL（仅预览不执行）
cd api && uv run alembic upgrade <生产当前revision>:head --sql
```
