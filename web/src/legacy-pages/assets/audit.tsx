import type { ReactElement } from 'react';
import { ModuleSkeletonPage } from '#components/module-skeleton-page';

export default function AssetsAuditPage(): ReactElement {
  return (
    <ModuleSkeletonPage
      eyebrow='L1 / L4 运维盘点与合规审计'
      title='IT 资产盘点与审计日志'
      description='集中管理办公电脑、车间终端与仓库 PDA 盘点台账，并统一检索企业 IM 组织同步流水、图纸水印访问与 YS 写回全链路审计日志。'
      tablePrefix='core_* / sync_*'
      securityLevel='红级（仅限运维与安全审计管理员）'
      primaryAction={{ label: '查看系统同步与状态', to: '/sync' }}
      plannedItems={[
        {
          name: 'IT 资产与 PDA 盘点台账',
          detail: '跟踪设备归属人、内网绑定方式、入离职回收状态。',
        },
        {
          name: '企业 IM 入离职同步流水',
          detail: '记录企微/钉钉部门变动与离职账号会话自动吊销凭证。',
        },
        {
          name: '图纸解密与水印访问日志',
          detail: '可追溯每一份受控 PDF/图纸何时被谁查看与下载。',
        },
        {
          name: 'YS 写回与管理员审计',
          detail: '集成 @nocobase/audit 全量操作流水，确保所有写操作可回溯。',
        },
      ]}
    />
  );
}
