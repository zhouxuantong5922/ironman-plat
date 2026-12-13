import type { ReactElement } from 'react';
import { ModuleSkeletonPage } from '#components/module-skeleton-page';

export default function DhHubPage(): ReactElement {
  return (
    <ModuleSkeletonPage
      eyebrow='L3 AI 中枢 · 四大数字员工与奇点 FDE'
      title='内部 AI 与储能方案库'
      description='统一编排销售、采购、工程与交付四大数字员工，结合物理隔离密级策略（WeKnora + 内网 Ollama / 公开模型隔离）与 FDE 痛点研发闭环。'
      tablePrefix='dh_* / fde_*'
      securityLevel='红 / 黄 / 绿双域物理隔离'
      primaryAction={{
        label: '打开 Runner 研发工单台',
        to: '/digital-human/dev-tasks',
      }}
      plannedItems={[
        {
          name: '四大业务数字员工工作站',
          detail:
            '工程方案/BOM 辅助、采购比价草稿、销售催款跟单、公开合规对话独立隔离。',
        },
        {
          name: '储能方案模板库（20 → 100）',
          detail: '结合 WeKnora 历史工程规范库检索复用成熟报价与消防结构方案。',
        },
        {
          name: 'FDE 痛点申报与省时基线',
          detail: '全员提报真实痛点，跟踪 14 天 Demo 验证与节省工时核算。',
        },
        {
          name: 'Runner 网页研发工单（已可用）',
          detail:
            '已在子菜单上线！可从网页派发 Git 分支任务直接由 Antigravity CLI 开发交付。',
        },
      ]}
    />
  );
}
