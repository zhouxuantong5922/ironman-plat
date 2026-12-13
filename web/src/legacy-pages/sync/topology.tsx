import { DatabaseIcon, RefreshCwIcon } from 'lucide-react';
import type { ReactElement } from 'react';
import { Outlet, useNavigate } from 'react-router';
import { PageContainer } from '#components/page-container';
import { PageHeader } from '#components/page-header';
import { RouteChildPage } from '#components/route-child-page';
import { Button } from '#components/ui/button';
import { useListData } from '#hooks/use-list-data';
import {
  type TopologyUnitSummary,
  YsEngineeringTopologyView,
} from './topology-view.js';

interface CatalogUnitsEnvelope {
  readonly data: {
    readonly units: readonly TopologyUnitSummary[];
  };
}

export default function SyncTopologyPage(): ReactElement {
  const navigate = useNavigate();
  const catalog = useListData<CatalogUnitsEnvelope>('/sync/catalog', {
    keepPreviousData: true,
  });
  const units = catalog.data?.data.units ?? [];

  return (
    <>
      <RouteChildPage>
        <PageContainer className='space-y-4'>
          <PageHeader
            eyebrow='YS 数据同步 › 全链路业财拓扑与工程治理'
            title='业财工程拓扑'
            description='串联 6 大领域 × 31 个 YonSuite 业务节点的操作联络，明确上下游关联字段、标注未明确/易断链依赖与制单录入红线，并给出工程毛利/母子件/DataEase 语义建模视角。'
            actions={
              <div className='flex flex-wrap items-center gap-2'>
                <Button
                  variant='outline'
                  onClick={() => void navigate('/sync')}
                >
                  <DatabaseIcon className='size-4' aria-hidden />
                  返回 YS 数据同步中枢
                </Button>
                <Button variant='outline' onClick={catalog.reload}>
                  <RefreshCwIcon className='size-4' aria-hidden />
                  刷新实时条数
                </Button>
              </div>
            }
          />

          <YsEngineeringTopologyView
            units={units}
            selectedGroup='all'
            onOpenUnitRecords={(unitKey) => {
              const target = units.find((u) => u.unitKey === unitKey);
              const params = new URLSearchParams({
                tab: 'records',
                unit: unitKey,
              });
              if (target?.domainGroup) {
                params.set('group', target.domainGroup);
              }
              void navigate(`/sync?${params.toString()}`);
            }}
            onOpenUnitAnomalies={(unitKey) => {
              const params = new URLSearchParams({
                tab: 'anomalies',
                anomalyUnit: unitKey,
                anomalyStatus: 'open',
              });
              void navigate(`/sync?${params.toString()}`);
            }}
          />
        </PageContainer>
      </RouteChildPage>
      <Outlet />
    </>
  );
}
