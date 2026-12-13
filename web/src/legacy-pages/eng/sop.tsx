import type { ReactElement } from 'react';
import { ModuleSkeletonPage } from '#components/module-skeleton-page';

export default function EngSopPage(): ReactElement {
  return (
    <ModuleSkeletonPage
      eyebrow='L4 工程与车间交付标准化'
      title='3D 音视频 SOP / 过关考'
      description='面向一线装配工位与调试团队，支持扫码直达 3D 装配指导视频、3 题必考伴生过关考与在线电子签名解锁开工。'
      tablePrefix='eng_*'
      securityLevel='黄级（内部车间标准与考核留痕）'
      primaryAction={{
        label: '通过 Runner 研发此模块',
        to: '/digital-human/dev-tasks',
      }}
      plannedItems={[
        {
          name: 'Top5 易错工序 3D 音视频库',
          detail: '支持工位 PDA 与手机钉钉扫码直达对应工序装配指导。',
        },
        {
          name: '3 题伴生过关考',
          detail: '观看后触发必考要点核验，全部答对后留存学习记录。',
        },
        {
          name: '电子签名过关解锁',
          detail: '确认标准操作与安全注意事项并签名后解锁对应工单工序。',
        },
        {
          name: '带教提效与留痕统计',
          detail: '量化统计新人上岗带教周期缩短比例与历史质量返工对比。',
        },
      ]}
    />
  );
}
