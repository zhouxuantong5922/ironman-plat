import type { ReactElement } from 'react';
import { Outlet } from 'react-router';
import { ModuleSkeletonPage } from '#components/module-skeleton-page';
import { Card, CardContent, CardHeader, CardTitle } from '#components/ui/card';
import { useListData } from '#hooks/use-list-data';

interface SyncSummaryResponse {
  readonly data: {
    readonly env: { readonly effectiveMode: string };
    readonly summary: {
      readonly contracts: number;
      readonly purchaseOrders: number;
      readonly costLedgers: number;
    };
  };
}

export default function CockpitPage(): ReactElement {
  const statusQuery = useListData<SyncSummaryResponse>('/sync/status');
  const summary = statusQuery.data?.data.summary;

  return (
    <>
      <ModuleSkeletonPage
        eyebrow='L4 经营驾驶舱 · 董事长 / 团队分角色视窗'
        title='经营可视化驾驶舱'
        description='聚合用友 YS 镜像数据（销售合同/采购/报销/工时）计算动态现金流推演、单合同全口径毛利及红黄绿三级风险预警。'
        tablePrefix='cockpit_*'
        securityLevel='红级（核心经营财税数据）'
        primaryAction={{ label: '进入 YS 数据同步底座', to: '/sync' }}
        plannedItems={[
          {
            name: '现金流动态推演',
            detail:
              '按合同回款节点与采购付款计划推演未来 90 天现金流缺口（红/黄/绿分级）。',
          },
          {
            name: '单合同全口径毛利',
            detail:
              '实时合流 YS 合同额、采购成本、费用报销与研发工时台账（零手工导表）。',
          },
          {
            name: '红灯预警与钉钉催办卡',
            detail:
              '超预算采购、逾期回款自动上浮卡片，点击直接下钻对应单据或推送确认。',
          },
          {
            name: '多团队数据隔离',
            detail:
              '董事长看全局；各团队领导仅看管辖工程/采购/商务域（服务端强约束）。',
          },
        ]}
        extra={
          <div className='grid gap-4 sm:grid-cols-4'>
            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='text-sm text-muted-foreground'>
                  已同步销售合同
                </CardTitle>
              </CardHeader>
              <CardContent className='text-2xl font-semibold'>
                {summary?.contracts ?? 0} 笔
              </CardContent>
            </Card>
            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='text-sm text-muted-foreground'>
                  已同步采购订单
                </CardTitle>
              </CardHeader>
              <CardContent className='text-2xl font-semibold'>
                {summary?.purchaseOrders ?? 0} 单
              </CardContent>
            </Card>
            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='text-sm text-muted-foreground'>
                  费用与工时核算条数
                </CardTitle>
              </CardHeader>
              <CardContent className='text-2xl font-semibold'>
                {summary?.costLedgers ?? 0} 条
              </CardContent>
            </Card>
            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='text-sm text-muted-foreground'>
                  底层同步模式
                </CardTitle>
              </CardHeader>
              <CardContent className='text-2xl font-semibold uppercase'>
                {statusQuery.data?.data.env.effectiveMode ?? 'mock'}
              </CardContent>
            </Card>
          </div>
        }
      />
      <Outlet />
    </>
  );
}
