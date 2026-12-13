import type { ReactElement } from 'react';
import { ModuleSkeletonPage } from '#components/module-skeleton-page';

export default function FlowTrackingPage(): ReactElement {
  return (
    <ModuleSkeletonPage
      eyebrow='L4 跨系统自动流 · 人审与四段式防环链'
      title='销采跟单与交付进度表'
      description='围绕 YS 销售回款、采购交期与 BOM 集中生单建立自动异常催办和人工点卡确认机制，所有反向写回 YS 均经过四段式状态机保护。'
      tablePrefix='flow_* / proc_* / sales_*'
      securityLevel='红级（涉及对外财务单据与采购写回）'
      primaryAction={{ label: '查看上游 YS 镜像单据', to: '/sync' }}
      plannedItems={[
        {
          name: '销售回款 / 采购交期自动跟单',
          detail:
            '基于 YS 镜像自动识别临期/逾期节点并生成催办邮件草稿等待人审。',
        },
        {
          name: 'BOM 集中议价与超均价标红',
          detail: '对比历史采购均价与预算限额，超均价物料自动标红提醒。',
        },
        {
          name: '四段式写回 YS 防环链',
          detail:
            '本地写 PG → 人员审核（禁自审）→ 二次确认弹窗 → 幂等键 Adapter 正式提交。',
        },
        {
          name: '开发态 Mock 回执验证',
          detail:
            '支持在本地 WSL 离线验证正常/校验异常/超时等所有失败重试分支。',
        },
      ]}
    />
  );
}
