import type { ReactElement } from 'react';
import { ModuleSkeletonPage } from '#components/module-skeleton-page';

export default function EngDrawingsPage(): ReactElement {
  return (
    <ModuleSkeletonPage
      eyebrow='L4 工程研发与项目交付'
      title='工程图纸库 (NAS 7级)'
      description='对接本地群晖 NAS 7 级标准目录与全格式图纸索引（.sldasm / .dwg / .zip / .mp4），提供安全水印与十年项目档案追溯。'
      tablePrefix='eng_*'
      securityLevel='红级（核心工艺与 CAD/SW 图纸仅限内网直连）'
      primaryAction={{
        label: '通过 Runner 研发此模块',
        to: '/digital-human/dev-tasks',
      }}
      plannedItems={[
        {
          name: 'NAS 7 级树形目录浏览',
          detail: '与群晖万兆 SMB 路径保持结构同步，快速按项目与专业维度筛选。',
        },
        {
          name: '30s 水印预览与绿盾联动',
          detail: '受控图纸预览带动态工号/时间水印，并强制落审计流水。',
        },
        {
          name: '全生命周期归档清单',
          detail: '设计方案、BOM 清单与交付档案自动核验完整度与十年可追溯包。',
        },
        {
          name: '外勤零曝光边界',
          detail:
            '仅提供受控脱敏 PDF 预览索引，原始 CAD/SW 工程包锁定内网编辑。',
        },
      ]}
    />
  );
}
