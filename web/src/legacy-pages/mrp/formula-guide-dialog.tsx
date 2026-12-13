import {
  BookOpenIcon,
  CalculatorIcon,
  DownloadIcon,
  ExternalLinkIcon,
  LayersIcon,
  ShieldAlertIcon,
  UsersIcon,
} from 'lucide-react';
import { type ReactElement, useMemo, useState } from 'react';
import { useNavigate } from 'react-router';
import { StatusBadge } from '#components/status-badge';
import { Button } from '#components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '#components/ui/dialog';
import { useListData } from '#hooks/use-list-data';
import { type FormulaAuditTarget, ROLE_PERSPECTIVES } from './perspectives.js';

interface DrilldownData {
  readonly targetKey: string;
  readonly projectCode: string | null;
  readonly salesOrderCode: string | null;
  readonly customerName: string;
  readonly marginRedlinePct: number;
  readonly laborOverheadPct: number;
  readonly reconciliation: {
    readonly salesOrderCount: number;
    readonly materialOutCount: number;
    readonly subcontractCount: number;
    readonly bomLineCount: number;
    readonly totalOriSum: number;
    readonly revenueExTax: number;
    readonly overheadCost: number;
    readonly stage1MaterialCost: number;
    readonly stage1EstCost: number;
    readonly stage1MarginPct: number | null;
    readonly stage1Source: string;
    readonly stage2MaterialCost: number;
    readonly stage2BookCost: number;
    readonly stage2BookMarginPct: number | null;
    readonly stage2ObsolescenceCost: number;
    readonly stage2RiskCost: number;
    readonly stage2RiskMarginPct: number | null;
    readonly stage3ActualMaterialCost: number;
    readonly stage3SubcontractCost: number;
    readonly stage3TotalCost: number;
    readonly stage3ActualMarginPct: number | null;
  };
  readonly salesOrders: readonly {
    readonly docCode: string;
    readonly docDate: string | null;
    readonly customerName: string;
    readonly materialCode: string;
    readonly materialName: string;
    readonly qty: number;
    readonly sendQty: number;
    readonly oriSum: number;
    readonly taxRate: number;
    readonly revenueExTax: number;
    readonly costAmt: number;
  }[];
  readonly materialOuts: readonly {
    readonly docCode: string;
    readonly docDate: string | null;
    readonly materialCode: string;
    readonly materialName: string;
    readonly qty: number;
    readonly unitPrice: number;
    readonly natMoney: number;
    readonly warehouseName: string;
  }[];
  readonly subcontracts: readonly {
    readonly docCode: string;
    readonly docDate: string | null;
    readonly vendorName: string;
    readonly materialCode: string;
    readonly materialName: string;
    readonly qty: number;
    readonly netMoneyFC: number;
  }[];
  readonly bomDetails: readonly {
    readonly salesOrderCode: string;
    readonly parentCode: string;
    readonly componentCode: string;
    readonly componentName: string;
    readonly grossQty: number;
    readonly availableQty: number;
    readonly lockedQty: number;
    readonly buyQty: number;
    readonly stockUnitPrice: number;
    readonly purchaseUnitPrice: number;
    readonly stage1LineCost: number;
    readonly stage2BookLineCost: number;
    readonly moqExcessQty: number;
    readonly obsolescenceRiskCost: number;
    readonly isDedicated: boolean;
  }[];
}

function fmtMoney(n: number): string {
  return `¥${n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`;
}

export function MrpFormulaGuideDialog({
  open,
  onOpenChange,
  redlinePct,
  overheadPct,
}: {
  readonly open: boolean;
  readonly onOpenChange: (open: boolean) => void;
  readonly redlinePct: string;
  readonly overheadPct: string;
}): ReactElement {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className='max-h-[85vh] max-w-4xl overflow-y-auto'>
        <DialogHeader>
          <DialogTitle className='flex items-center gap-2'>
            <BookOpenIcon className='size-4 text-primary' aria-hidden />
            MRP 净需求与三阶段毛利率 · 计算公式与业务原理说明书
          </DialogTitle>
          <DialogDescription>
            所有数据均来自本平台已同步的 YonSuite 真实业财底座（34 张表 × 47.7
            万+
            条记录），点击表格任意行的「算式」按钮还可查看该项目的逐项数值代入过程。
          </DialogDescription>
        </DialogHeader>

        <div className='space-y-4 text-xs'>
          {/* 1. 三阶段毛利率核心公式 */}
          <div className='space-y-2 rounded-md border p-3'>
            <div className='flex items-center gap-1.5 text-sm font-semibold'>
              <CalculatorIcon className='size-4 text-primary' aria-hidden />
              一、三阶段毛利率核心公式（统一口径）
            </div>
            <div className='rounded bg-muted/50 p-2.5 font-mono text-[11px] leading-relaxed'>
              <div>
                不含税收入 = Σ [ 销售订单含税金额(oriSum) ÷ (1 + 税率 taxRate) ]
              </div>
              <div>
                工费分摊 = 不含税收入 × 工费分摊比例（当前 {overheadPct}%）
              </div>
              <div className='mt-1 font-semibold text-primary'>
                订单/项目毛利率 = ( 不含税收入 - 总成本 ) ÷ 不含税收入 × 100%
              </div>
            </div>
            <div className='grid gap-2 md:grid-cols-3'>
              <div className='rounded border bg-card p-2.5'>
                <div className='font-semibold'>1. 报价/接单预估毛利</div>
                <p className='mt-1 text-muted-foreground'>
                  <strong>成本取值</strong>：优先按 BOM 展开 ×
                  最新不含税采购价（无 BOM 时回退订单参考成本{' '}
                  <code>costAmt</code> 或历史采购价）+ 工费分摊。
                </p>
                <p className='mt-1 text-muted-foreground'>
                  <strong>管理目的</strong>：接单前防低价亏损；低于{' '}
                  <strong>{redlinePct}%</strong> 红线即标红预警。
                </p>
              </div>
              <div className='rounded border bg-card p-2.5'>
                <div className='font-semibold'>
                  2. MRP 锁库动态毛利（账面 vs 风险调整）
                </div>
                <p className='mt-1 text-muted-foreground'>
                  <strong>账面动态成本</strong>：锁定可用库存 × 存货移动加权价 (
                  <code>fin_inventory_cost.price</code>) + 净采购量 ×
                  最新采购不含税价 + 工费。
                </p>
                <p className='mt-1 text-destructive'>
                  <strong>风险调整成本</strong>：账面动态成本 +{' '}
                  <strong>专用件 MOQ 超采呆滞风险成本</strong>
                  ，还原真实利润侵蚀。
                </p>
              </div>
              <div className='rounded border bg-card p-2.5'>
                <div className='font-semibold'>3. 完工/交付实际毛利</div>
                <p className='mt-1 text-muted-foreground'>
                  <strong>成本取值</strong>：材料出库单实际金额 (
                  <code>scm_material_out.natMoney</code>) + 委外加工不含税费 (
                  <code>mfg_subcontract_order.netMoneyFC</code>) + 工费分摊。
                </p>
                <p className='mt-1 text-muted-foreground'>
                  <strong>管理目的</strong>：事后复盘量差/价差，反哺更新标准 BOM
                  基准价。
                </p>
              </div>
            </div>
          </div>

          {/* 2. MRP 净需求与防呆滞公式 */}
          <div className='space-y-2 rounded-md border p-3'>
            <div className='flex items-center gap-1.5 text-sm font-semibold'>
              <LayersIcon className='size-4 text-primary' aria-hidden />
              二、多级 MRP 净需求与 MOQ 呆滞折算原理
            </div>
            <div className='space-y-1 rounded bg-muted/50 p-2.5 font-mono text-[11px]'>
              <div>
                1) 毛需求 = 订单/备货数量 × (BOM 分子 ÷ 分母) × (1 + 损耗率) +
                固定损耗（半成品先冲减半成品库存，不足再展开下级）
              </div>
              <div>
                2) 净可用库存 = max(0, 现存可用量 availableqty -
                他单软预留锁库量)
              </div>
              <div>
                3) 净需求 = max(0, 毛需求 - 净可用库存 - 在途采购 - 在制生产 +
                安全库存)
              </div>
              <div>
                4) 建议采购量 = max(MOQ, ceil(净需求 ÷ MPQ) × MPQ)；超采余量 =
                建议采购量 - 净需求
              </div>
              <div className='text-destructive'>
                5) 专用件呆滞风险成本 = (若为专用件) 超采余量 × 最新采购不含税价
                × 呆滞折算系数
              </div>
            </div>
          </div>

          {/* 3. 项目状态自动判定与预警规则 */}
          <div className='space-y-2 rounded-md border p-3'>
            <div className='flex items-center gap-1.5 text-sm font-semibold'>
              <ShieldAlertIcon className='size-4 text-primary' aria-hidden />
              三、项目状态判定口径与预警触发条件
            </div>
            <div className='grid gap-2 md:grid-cols-2'>
              <ul className='list-disc space-y-1 pl-4 text-muted-foreground'>
                <li>
                  <strong>报价/待排产</strong>
                  ：已挂项目号，尚无实际领料出库且发货进度为 0%。
                </li>
                <li>
                  <strong>在制/履约中</strong>
                  ：已发生领料出库、委外加工或部分发货（发货进度 &lt; 95%）。
                </li>
                <li>
                  <strong>已完工/已交付</strong>：发货进度 ≥ 95%
                  且已有实际领料/委外成本。
                </li>
                <li>
                  <strong>未挂项目号</strong>：销售订单未填{' '}
                  <code>project_code</code>
                  ，系统按销售订单号兜底归集。
                </li>
              </ul>
              <ul className='list-disc space-y-1 pl-4 text-muted-foreground'>
                <li>
                  <strong>低于红线预警</strong>
                  ：任一阶段毛利率低于当前设定红线（
                  {redlinePct}%）。
                </li>
                <li>
                  <strong>MOQ 呆滞侵蚀</strong>
                  ：专用件因最小起订量超采产生的滞留金额 &gt; 0。
                </li>
                <li>
                  <strong>毛利下滑预警</strong>：阶段 3 实际毛利率较阶段 1
                  预估下滑 ≥ 5 个百分点。
                </li>
                <li>
                  <strong>防重下单提示</strong>：需采购物料在 YonSuite
                  已有未关闭计划订单 (<code>mfg_plan_order</code>)。
                </li>
              </ul>
            </div>
          </div>

          {/* 4. 不同岗位视角对照 */}
          <div className='space-y-2 rounded-md border p-3'>
            <div className='flex items-center gap-1.5 text-sm font-semibold'>
              <UsersIcon className='size-4 text-primary' aria-hidden />
              四、不同角色视角关注清单
            </div>
            <div className='grid gap-2 md:grid-cols-5'>
              {ROLE_PERSPECTIVES.map((r) => (
                <div key={r.key} className='rounded border bg-muted/20 p-2'>
                  <div className='font-semibold'>{r.label}</div>
                  <p className='mt-1 text-[11px] text-muted-foreground'>
                    {r.focusSummary}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function ProjectFormulaAuditDialog({
  target,
  redlinePct,
  overheadPct,
  onMaintainBom,
  onClose,
}: {
  readonly target: FormulaAuditTarget | null;
  readonly redlinePct: string;
  readonly overheadPct: string;
  readonly onMaintainBom?: (target: FormulaAuditTarget) => void;
  readonly onClose: () => void;
}): ReactElement {
  return (
    <Dialog
      open={Boolean(target)}
      // 钻取窗口为「锁定」模式：点击遮罩 / 按 Esc 均不关闭，必须点击底部「确认并返回」。
      disablePointerDismissal
      onOpenChange={(open, details) => {
        if (!open && details.reason === 'escape-key') return;
        if (!open) onClose();
      }}
    >
      {target && (
        <ProjectFormulaAuditDialogBody
          key={target.targetKey}
          target={target}
          redlinePct={redlinePct}
          overheadPct={overheadPct}
          onMaintainBom={onMaintainBom}
          onClose={onClose}
        />
      )}
    </Dialog>
  );
}

function ProjectFormulaAuditDialogBody({
  target,
  redlinePct,
  overheadPct,
  onMaintainBom,
  onClose,
}: {
  readonly target: FormulaAuditTarget;
  readonly redlinePct: string;
  readonly overheadPct: string;
  readonly onMaintainBom?: (target: FormulaAuditTarget) => void;
  readonly onClose: () => void;
}): ReactElement {
  const navigate = useNavigate();
  const [innerTab, setInnerTab] = useState<
    'summary' | 'sales' | 'actual' | 'bom'
  >('summary');
  // 钻取视图历史栈：每次切换子视图都入栈，「返回上一视图」逐级回退。
  const [tabHistory, setTabHistory] = useState<
    readonly ('summary' | 'sales' | 'actual' | 'bom')[]
  >([]);
  const goTab = (next: 'summary' | 'sales' | 'actual' | 'bom') => {
    if (next === innerTab) return;
    setTabHistory((h) => [...h, innerTab]);
    setInnerTab(next);
  };
  const goBackView = () => {
    const prev = tabHistory[tabHistory.length - 1];
    if (!prev) return;
    setTabHistory((h) => h.slice(0, -1));
    setInnerTab(prev);
  };

  const drilldownPath = useMemo(() => {
    const params = new URLSearchParams({
      targetKey: target.targetKey,
      marginRedlinePct: redlinePct || '18',
      laborOverheadPct: overheadPct || '8',
    });
    return `/mrp/drilldown?${params.toString()}`;
  }, [overheadPct, redlinePct, target]);

  const drilldownQuery = useListData<{ readonly data: DrilldownData }>(
    drilldownPath,
    { keepPreviousData: false },
  );
  const loading = drilldownQuery.loading;
  const drilldown = drilldownQuery.data?.data ?? null;
  const rec = drilldown?.reconciliation;

  return (
    <DialogContent
      showCloseButton={false}
      className='flex h-[92vh] w-[96vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[min(96vw,1500px)]'
    >
      <DialogHeader>
        <div className='flex flex-wrap items-center justify-between gap-2 pr-6'>
          <div>
            <DialogTitle>
              原始数据钻取与界面指标验算：
              {target.projectCode || '未挂项目号'} · {target.customerName}
            </DialogTitle>
            <DialogDescription>
              状态：{target.projectStatusLabel} ｜ 关联单号：
              {target.salesOrderCodes.join('、')}
            </DialogDescription>
          </div>
          <div className='flex flex-wrap items-center gap-1.5'>
            {onMaintainBom && (
              <Button
                size='sm'
                variant='outline'
                onClick={() => {
                  onClose();
                  onMaintainBom(target);
                }}
              >
                <LayersIcon className='size-3.5' aria-hidden />
                维护母子件 (BOM)
              </Button>
            )}
            <Button
              size='sm'
              variant='outline'
              onClick={() => {
                const params = new URLSearchParams({
                  tab: 'records',
                  unit: 'sales_order',
                });
                if (target.projectCode) {
                  params.set('project', target.projectCode);
                }
                onClose();
                void navigate(`/sync?${params.toString()}`);
              }}
            >
              <ExternalLinkIcon className='size-3.5' aria-hidden />
              前往 YS 台账查原始 JSON
            </Button>
          </div>
        </div>
      </DialogHeader>

      <div className='min-h-0 flex-1 space-y-3 overflow-auto pr-1 text-xs'>
        {/* 4 个钻取子页签 */}
        <div className='flex flex-wrap gap-1.5 border-b pb-2'>
          {(
            [
              { key: 'summary', label: '① 界面汇总验算与公式' },
              {
                key: 'sales',
                label: `② 销售订单原始明细 (${rec?.salesOrderCount ?? '…'})`,
              },
              {
                key: 'actual',
                label: `③ 实际领料与委外明细 (${(rec?.materialOutCount ?? 0) + (rec?.subcontractCount ?? 0)})`,
              },
              {
                key: 'bom',
                label: `④ BOM 展开与单价明细 (${rec?.bomLineCount ?? 0})`,
              },
            ] as const
          ).map((t) => (
            <Button
              key={t.key}
              size='sm'
              variant={innerTab === t.key ? 'default' : 'ghost'}
              onClick={() => goTab(t.key)}
            >
              {t.label}
            </Button>
          ))}
        </div>

        {loading && (
          <div className='py-6 text-center text-muted-foreground'>
            正在钻取并实时验算原始业财明细…
          </div>
        )}

        {/* 子页签 1：汇总验算 */}
        {!loading && innerTab === 'summary' && (
          <div className='space-y-3'>
            <div className='rounded-md border bg-muted/30 p-2.5'>
              <div className='font-semibold'>
                收入折算（来自 {rec?.salesOrderCount ?? 0} 条销售订单原始行）
              </div>
              <div className='mt-1 font-mono text-[11px]'>
                Σ 含税订单总额{' '}
                {fmtMoney(
                  rec?.totalOriSum ?? target.formulaTrace.revenueWithTax,
                )}{' '}
                ÷ (1 + 税率) = 界面展示不含税收入{' '}
                <strong>
                  {fmtMoney(
                    rec?.revenueExTax ?? target.formulaTrace.revenueExTax,
                  )}
                </strong>
              </div>
            </div>

            <div className='rounded-md border p-2.5'>
              <div className='flex items-center justify-between'>
                <span className='font-semibold'>1. 报价/接单预估毛利</span>
                <StatusBadge tone='info'>
                  {target.stage1Source === 'bom'
                    ? `BOM 展开 (${rec?.bomLineCount ?? 0} 子件行)`
                    : target.stage1Source === 'order_cost'
                      ? '销售订单参考成本'
                      : '历史采购/存货价兜底'}
                </StatusBadge>
              </div>
              <div className='mt-1 font-mono text-[11px] text-muted-foreground'>
                材料基准 {fmtMoney(target.formulaTrace.stage1MaterialCost)} +
                工费分摊 {fmtMoney(target.formulaTrace.overheadCost)}
              </div>
              <div className='mt-1 rounded bg-muted/40 p-1.5 font-mono text-[11px]'>
                {target.formulaTrace.stage1Equation}
              </div>
            </div>

            <div className='rounded-md border p-2.5'>
              <div className='font-semibold'>
                2. MRP 锁库动态毛利（账面 vs 风险调整）
              </div>
              <div className='mt-1 font-mono text-[11px] text-muted-foreground'>
                锁库+净采购材料{' '}
                {fmtMoney(target.formulaTrace.stage2MaterialCost)} ｜ MOQ
                专用件呆滞风险{' '}
                <span className='text-destructive'>
                  {fmtMoney(target.formulaTrace.stage2ObsolescenceCost)}
                </span>
              </div>
              <div className='mt-1 space-y-1 rounded bg-muted/40 p-1.5 font-mono text-[11px]'>
                <div>账面：{target.formulaTrace.stage2BookEquation}</div>
                <div className='text-destructive'>
                  风险调整：{target.formulaTrace.stage2RiskEquation}
                </div>
              </div>
            </div>

            <div className='rounded-md border p-2.5'>
              <div className='font-semibold'>
                3. 完工/交付实际毛利（来自 {rec?.materialOutCount ?? 0} 条领料单
                + {rec?.subcontractCount ?? 0} 条委外单）
              </div>
              <div className='mt-1 font-mono text-[11px] text-muted-foreground'>
                Σ 实际领料{' '}
                {fmtMoney(target.formulaTrace.stage3ActualMaterialCost)} + Σ
                委外加工 {fmtMoney(target.formulaTrace.stage3SubcontractCost)} +
                工费分摊 {fmtMoney(target.formulaTrace.overheadCost)}
              </div>
              <div className='mt-1 rounded bg-muted/40 p-1.5 font-mono text-[11px]'>
                {target.formulaTrace.stage3Equation}
              </div>
            </div>
          </div>
        )}

        {/* 子页签 2：销售订单原始明细 */}
        {!loading && innerTab === 'sales' && (
          <div className='overflow-x-auto rounded-md border'>
            <table className='w-full min-w-[1000px] text-left text-xs [&_td]:whitespace-nowrap [&_td]:align-top'>
              <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                <tr>
                  <th className='px-2 py-1.5'>订单号 / 日期</th>
                  <th className='px-2 py-1.5'>物料编码 / 名称</th>
                  <th className='px-2 py-1.5 text-right'>订购 / 已发</th>
                  <th className='px-2 py-1.5 text-right'>含税额 (oriSum)</th>
                  <th className='px-2 py-1.5 text-right'>税率</th>
                  <th className='px-2 py-1.5 text-right'>折算不含税收入</th>
                  <th className='px-2 py-1.5 text-right'>订单参考成本</th>
                </tr>
              </thead>
              <tbody className='divide-y'>
                {(drilldown?.salesOrders ?? []).map((so) => (
                  <tr
                    key={`${so.docCode}-${so.materialCode}-${so.qty}-${so.oriSum}`}
                  >
                    <td className='px-2 py-1.5'>
                      <div className='font-medium'>{so.docCode}</div>
                      <div className='text-[11px] text-muted-foreground'>
                        {so.docDate || '—'}
                      </div>
                    </td>
                    <td className='min-w-48 !whitespace-normal px-2 py-1.5'>
                      {so.materialCode} · {so.materialName}
                    </td>
                    <td className='px-2 py-1.5 text-right'>
                      {so.qty} / {so.sendQty}
                    </td>
                    <td className='px-2 py-1.5 text-right'>
                      {fmtMoney(so.oriSum)}
                    </td>
                    <td className='px-2 py-1.5 text-right'>{so.taxRate}%</td>
                    <td className='px-2 py-1.5 text-right font-medium'>
                      {fmtMoney(so.revenueExTax)}
                    </td>
                    <td className='px-2 py-1.5 text-right'>
                      {fmtMoney(so.costAmt)}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot className='border-t bg-muted/30 font-semibold'>
                <tr>
                  <td colSpan={3} className='px-2 py-1.5'>
                    Σ 原始明细合计（与主表 100% 一致）
                  </td>
                  <td className='px-2 py-1.5 text-right'>
                    {fmtMoney(rec?.totalOriSum ?? 0)}
                  </td>
                  <td className='px-2 py-1.5 text-right'>—</td>
                  <td className='px-2 py-1.5 text-right text-primary'>
                    {fmtMoney(rec?.revenueExTax ?? 0)}
                  </td>
                  <td className='px-2 py-1.5 text-right'>
                    {fmtMoney(
                      (drilldown?.salesOrders ?? []).reduce(
                        (s, r) => s + r.costAmt,
                        0,
                      ),
                    )}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}

        {/* 子页签 3：材料出库与委外原始明细 */}
        {!loading && innerTab === 'actual' && (
          <div className='space-y-3'>
            <div className='overflow-x-auto rounded-md border'>
              <div className='border-b bg-muted/30 px-2.5 py-1.5 font-medium'>
                材料出库单原始明细 (`scm_material_out` ·{' '}
                {drilldown?.materialOuts.length ?? 0} 条)
              </div>
              <table className='w-full min-w-[1000px] text-left text-xs [&_td]:whitespace-nowrap [&_td]:align-top'>
                <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                  <tr>
                    <th className='px-2 py-1.5'>出库单号 / 日期</th>
                    <th className='px-2 py-1.5'>物料编码 / 名称</th>
                    <th className='px-2 py-1.5 text-right'>领料数量</th>
                    <th className='px-2 py-1.5 text-right'>单价</th>
                    <th className='px-2 py-1.5 text-right'>
                      实际金额 (natMoney)
                    </th>
                  </tr>
                </thead>
                <tbody className='divide-y'>
                  {(drilldown?.materialOuts ?? []).length === 0 ? (
                    <tr>
                      <td
                        colSpan={5}
                        className='px-2 py-4 text-center text-muted-foreground'
                      >
                        暂无该项目号下的材料出库记录。
                      </td>
                    </tr>
                  ) : (
                    (drilldown?.materialOuts ?? []).slice(0, 100).map((m) => (
                      <tr
                        key={`${m.docCode}-${m.materialCode}-${m.qty}-${m.natMoney}`}
                      >
                        <td className='px-2 py-1.5'>
                          <div className='font-medium'>{m.docCode}</div>
                          <div className='text-[11px] text-muted-foreground'>
                            {m.docDate || '—'}
                          </div>
                        </td>
                        <td className='min-w-48 !whitespace-normal px-2 py-1.5'>
                          {m.materialCode} · {m.materialName}
                        </td>
                        <td className='px-2 py-1.5 text-right'>{m.qty}</td>
                        <td className='px-2 py-1.5 text-right'>
                          {fmtMoney(m.unitPrice)}
                        </td>
                        <td className='px-2 py-1.5 text-right font-medium'>
                          {fmtMoney(m.natMoney)}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
                <tfoot className='border-t bg-muted/30 font-semibold'>
                  <tr>
                    <td colSpan={4} className='px-2 py-1.5'>
                      Σ 实际领料成本合计
                    </td>
                    <td className='px-2 py-1.5 text-right text-primary'>
                      {fmtMoney(rec?.stage3ActualMaterialCost ?? 0)}
                    </td>
                  </tr>
                </tfoot>
              </table>
            </div>

            {(drilldown?.subcontracts.length ?? 0) > 0 && (
              <div className='overflow-x-auto rounded-md border'>
                <div className='border-b bg-muted/30 px-2.5 py-1.5 font-medium'>
                  委外加工订单原始明细 (`mfg_subcontract_order` ·{' '}
                  {drilldown?.subcontracts.length ?? 0} 条)
                </div>
                <table className='w-full min-w-[1000px] text-left text-xs [&_td]:whitespace-nowrap [&_td]:align-top'>
                  <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                    <tr>
                      <th className='px-2 py-1.5'>委外单号 / 日期</th>
                      <th className='px-2 py-1.5'>供应商 / 物料</th>
                      <th className='px-2 py-1.5 text-right'>数量</th>
                      <th className='px-2 py-1.5 text-right'>
                        委外加工费 (netMoneyFC)
                      </th>
                    </tr>
                  </thead>
                  <tbody className='divide-y'>
                    {(drilldown?.subcontracts ?? []).map((s) => (
                      <tr
                        key={`${s.docCode}-${s.materialCode}-${s.netMoneyFC}`}
                      >
                        <td className='px-2 py-1.5'>
                          {s.docCode} ({s.docDate || '—'})
                        </td>
                        <td className='px-2 py-1.5'>
                          {s.vendorName} · {s.materialCode}
                        </td>
                        <td className='px-2 py-1.5 text-right'>{s.qty}</td>
                        <td className='px-2 py-1.5 text-right font-medium'>
                          {fmtMoney(s.netMoneyFC)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className='border-t bg-muted/30 font-semibold'>
                    <tr>
                      <td colSpan={3} className='px-2 py-1.5'>
                        Σ 委外加工费合计
                      </td>
                      <td className='px-2 py-1.5 text-right text-primary'>
                        {fmtMoney(rec?.stage3SubcontractCost ?? 0)}
                      </td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
          </div>
        )}

        {/* 子页签 4：BOM 展开与单价明细 */}
        {!loading && innerTab === 'bom' && (
          <div className='overflow-x-auto rounded-md border'>
            <table className='w-full min-w-[1000px] text-left text-xs [&_td]:whitespace-nowrap [&_td]:align-top'>
              <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                <tr>
                  <th className='px-2 py-1.5'>母件 → 子件</th>
                  <th className='px-2 py-1.5 text-right'>毛需求</th>
                  <th className='px-2 py-1.5 text-right'>锁定库存 × 加权价</th>
                  <th className='px-2 py-1.5 text-right'>净采购 × 最新价</th>
                  <th className='px-2 py-1.5 text-right'>阶段1预估</th>
                  <th className='px-2 py-1.5 text-right'>阶段2账面</th>
                  <th className='px-2 py-1.5 text-right'>MOQ呆滞成本</th>
                </tr>
              </thead>
              <tbody className='divide-y'>
                {(drilldown?.bomDetails ?? []).length === 0 ? (
                  <tr>
                    <td
                      colSpan={7}
                      className='px-2 py-4 text-center text-muted-foreground'
                    >
                      当前订单成品尚未匹配到已同步的 BOM 或工程快照（可先在「YS
                      数据同步」拉取物料清单，或在「BOM 快照」导入）。
                    </td>
                  </tr>
                ) : (
                  (drilldown?.bomDetails ?? []).map((b) => (
                    <tr
                      key={`${b.salesOrderCode}-${b.parentCode}-${b.componentCode}`}
                    >
                      <td className='px-2 py-1.5'>
                        <div className='font-medium'>
                          {b.parentCode} → {b.componentCode}
                        </div>
                        <div className='text-[11px] text-muted-foreground'>
                          {b.componentName}
                          {b.isDedicated ? ' · 专用件' : ''}
                        </div>
                      </td>
                      <td className='px-2 py-1.5 text-right'>{b.grossQty}</td>
                      <td className='px-2 py-1.5 text-right'>
                        {b.lockedQty} × {fmtMoney(b.stockUnitPrice)}
                      </td>
                      <td className='px-2 py-1.5 text-right'>
                        {b.buyQty} × {fmtMoney(b.purchaseUnitPrice)}
                      </td>
                      <td className='px-2 py-1.5 text-right'>
                        {fmtMoney(b.stage1LineCost)}
                      </td>
                      <td className='px-2 py-1.5 text-right font-medium'>
                        {fmtMoney(b.stage2BookLineCost)}
                      </td>
                      <td className='px-2 py-1.5 text-right text-destructive'>
                        {b.obsolescenceRiskCost > 0
                          ? fmtMoney(b.obsolescenceRiskCost)
                          : '—'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
              <tfoot className='border-t bg-muted/30 font-semibold'>
                <tr>
                  <td colSpan={4} className='px-2 py-1.5'>
                    Σ BOM 子件材料合计
                  </td>
                  <td className='px-2 py-1.5 text-right'>
                    {fmtMoney(rec?.stage1MaterialCost ?? 0)}
                  </td>
                  <td className='px-2 py-1.5 text-right text-primary'>
                    {fmtMoney(rec?.stage2MaterialCost ?? 0)}
                  </td>
                  <td className='px-2 py-1.5 text-right text-destructive'>
                    {fmtMoney(rec?.stage2ObsolescenceCost ?? 0)}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </div>
      <DialogFooter className='shrink-0 items-center border-t pt-3 sm:justify-between'>
        <div className='flex items-center gap-2'>
          <Button
            variant='outline'
            disabled={tabHistory.length === 0}
            onClick={goBackView}
          >
            ← 返回上一视图
          </Button>
          <span className='text-xs text-muted-foreground'>
            表格可左右 / 上下拖动；核对完毕后点击右侧按钮返回主页。
          </span>
        </div>
        <Button onClick={onClose}>确认并返回主页</Button>
      </DialogFooter>
    </DialogContent>
  );
}

// ==================== MRP 毛需求数据源钻取弹窗 ====================

export interface MrpDemandSourceEntry {
  readonly sourceType: 'sales_order' | 'forecast' | 'snapshot';
  readonly sourceUnit: string;
  readonly demandCode: string;
  readonly projectCode: string | null;
  readonly customerName: string;
  readonly rootMaterialCode: string;
  readonly rootMaterialName: string;
  readonly rootQty: number;
  readonly parentMaterialCode: string;
  readonly qty: number;
}

export interface MrpDemandSourceTarget {
  readonly materialCode: string;
  readonly materialName: string;
  readonly level: number;
  readonly grossRequirement: number;
  readonly currentStock: number;
  readonly effectiveAvailable: number;
  readonly otherReservedQty: number;
  readonly scheduledPoQty: number;
  readonly scheduledMoQty: number;
  readonly safetyStock: number;
  readonly netRequirement: number;
  readonly moq: number;
  readonly mpq: number;
  readonly suggestedPurchaseQty: number;
  readonly purchaseUnitPrice: number;
  readonly sourceParents: readonly string[];
  readonly demandSources?: readonly MrpDemandSourceEntry[];
  readonly totalDemandSourceCount?: number;
}

const SOURCE_TYPE_LABEL: Readonly<
  Record<
    MrpDemandSourceEntry['sourceType'],
    { readonly label: string; readonly tone: 'info' | 'warning' | 'neutral' }
  >
> = {
  sales_order: { label: '销售订单', tone: 'info' },
  forecast: { label: '备货独立需求', tone: 'warning' },
  snapshot: { label: '工程BOM快照', tone: 'neutral' },
};

export function MrpDemandSourceDialog({
  target,
  runId,
  runCode,
  onClose,
}: {
  readonly target: MrpDemandSourceTarget | null;
  readonly runId?: string;
  readonly runCode?: string;
  readonly onClose: () => void;
}): ReactElement {
  return (
    <Dialog
      open={Boolean(target)}
      disablePointerDismissal
      onOpenChange={(open, details) => {
        if (!open && details.reason === 'escape-key') return;
        if (!open) onClose();
      }}
    >
      {target && (
        <MrpDemandSourceDialogBody
          key={`${runCode ?? ''}-${target.materialCode}`}
          target={target}
          runId={runId}
          runCode={runCode}
          onClose={onClose}
        />
      )}
    </Dialog>
  );
}

function MrpDemandSourceDialogBody({
  target,
  runId,
  runCode,
  onClose,
}: {
  readonly target: MrpDemandSourceTarget;
  readonly runId?: string;
  readonly runCode?: string;
  readonly onClose: () => void;
}): ReactElement {
  const navigate = useNavigate();
  const [keyword, setKeyword] = useState('');

  const allSources = useMemo(
    () => target.demandSources ?? [],
    [target.demandSources],
  );
  const filteredSources = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    if (!q) return allSources;
    return allSources.filter(
      (s) =>
        s.demandCode.toLowerCase().includes(q) ||
        (s.projectCode ?? '').toLowerCase().includes(q) ||
        s.customerName.toLowerCase().includes(q) ||
        s.rootMaterialCode.toLowerCase().includes(q) ||
        s.rootMaterialName.toLowerCase().includes(q) ||
        s.parentMaterialCode.toLowerCase().includes(q),
    );
  }, [allSources, keyword]);

  const listedQtySum = useMemo(
    () => allSources.reduce((acc, s) => acc + s.qty, 0),
    [allSources],
  );
  const remainingOtherQty = Math.max(0, target.grossRequirement - listedQtySum);

  return (
    <DialogContent
      showCloseButton={false}
      className='flex h-[90vh] w-[96vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[min(96vw,1440px)]'
    >
      <DialogHeader className='shrink-0'>
        <div className='flex flex-wrap items-center justify-between gap-2'>
          <div>
            <DialogTitle>
              毛需求数据源钻取：{target.materialCode} · {target.materialName}
            </DialogTitle>
            <DialogDescription>
              {runCode ? `模拟批次：${runCode} ｜ ` : ''}
              BOM 最低展开层级：L{target.level} ｜ 总毛需求：
              {target.grossRequirement.toLocaleString('zh-CN')}
            </DialogDescription>
          </div>
          <div className='flex flex-wrap items-center gap-1.5'>
            {runId && (
              <Button
                size='sm'
                variant='outline'
                onClick={() => {
                  const link = document.createElement('a');
                  link.href = `/api/mrp/runs/${encodeURIComponent(runId)}/materials/${encodeURIComponent(target.materialCode)}/sources/export`;
                  link.download = '';
                  document.body.appendChild(link);
                  link.click();
                  document.body.removeChild(link);
                }}
              >
                <DownloadIcon className='size-3.5' aria-hidden />
                导出全部源单 CSV (100%对账)
              </Button>
            )}
            <Button
              size='sm'
              variant='outline'
              onClick={() => {
                onClose();
                void navigate('/sync?tab=records&unit=scm_stock_current');
              }}
            >
              <ExternalLinkIcon className='size-3.5' aria-hidden />
              前往 YS 台账查现存量
            </Button>
          </div>
        </div>
      </DialogHeader>

      <div className='min-h-0 flex-1 space-y-3 overflow-auto pr-1 text-xs'>
        {/* 供需平衡算式核验卡片 */}
        <div className='grid gap-2 rounded-lg border bg-muted/30 p-3 sm:grid-cols-2 lg:grid-cols-5'>
          <div>
            <div className='text-[11px] text-muted-foreground'>
              ① 毛需求（Σ 来源展开）
            </div>
            <div className='mt-0.5 text-base font-bold text-primary'>
              {target.grossRequirement.toLocaleString('zh-CN')}
            </div>
          </div>
          <div>
            <div className='text-[11px] text-muted-foreground'>
              ② 净可用库存（账面 {target.currentStock.toLocaleString('zh-CN')}）
            </div>
            <div className='mt-0.5 text-base font-semibold'>
              {target.effectiveAvailable.toLocaleString('zh-CN')}
              {target.otherReservedQty > 0 && (
                <span className='ml-1 text-[11px] font-normal text-amber-600'>
                  (扣他单锁 {target.otherReservedQty.toLocaleString('zh-CN')})
                </span>
              )}
            </div>
          </div>
          <div>
            <div className='text-[11px] text-muted-foreground'>
              ③ 在途采购 + 在制生产
            </div>
            <div className='mt-0.5 text-base font-semibold'>
              {(target.scheduledPoQty + target.scheduledMoQty).toLocaleString(
                'zh-CN',
              )}
            </div>
          </div>
          <div>
            <div className='text-[11px] text-muted-foreground'>
              ④ 净需求（含安全库存 {target.safetyStock.toLocaleString('zh-CN')}
              ）
            </div>
            <div className='mt-0.5 text-base font-bold'>
              {target.netRequirement.toLocaleString('zh-CN')}
            </div>
          </div>
          <div>
            <div className='text-[11px] text-muted-foreground'>
              ⑤ 建议采购量（MOQ {target.moq} / MPQ {target.mpq}）
            </div>
            <div className='mt-0.5 text-base font-bold text-primary'>
              {target.suggestedPurchaseQty.toLocaleString('zh-CN')}
              <span className='ml-1.5 text-[11px] font-normal text-muted-foreground'>
                约{' '}
                {fmtMoney(
                  target.suggestedPurchaseQty * target.purchaseUnitPrice,
                )}
              </span>
            </div>
          </div>
        </div>

        {/* 检索与汇总核对栏 */}
        <div className='flex flex-wrap items-center justify-between gap-2'>
          <div className='text-muted-foreground'>
            {(() => {
              const totalCnt = Math.max(
                allSources.length,
                target.totalDemandSourceCount ?? allSources.length,
              );
              const foldedCnt = Math.max(0, totalCnt - allSources.length);
              const coveragePct =
                target.grossRequirement > 0
                  ? Math.min(
                      100,
                      (listedQtySum / target.grossRequirement) * 100,
                    ).toFixed(1)
                  : '100.0';
              if (foldedCnt > 0 || remainingOtherQty > 0.001) {
                return (
                  <>
                    已展示前{' '}
                    <strong className='text-foreground'>
                      {allSources.length}
                    </strong>{' '}
                    笔（合计{' '}
                    <strong className='text-foreground'>
                      {listedQtySum.toLocaleString('zh-CN')}
                    </strong>
                    ，占总需求{' '}
                    <strong className='text-foreground'>{coveragePct}%</strong>
                    ），
                    {foldedCnt > 0
                      ? `其余 ${foldedCnt} 笔已折叠`
                      : `其余长尾合计 ${remainingOtherQty.toLocaleString('zh-CN')}`}
                    ；点击右上角「导出全部源单 CSV」可 100% 对平。
                  </>
                );
              }
              return (
                <>
                  共追溯到{' '}
                  <strong className='text-foreground'>
                    {allSources.length}
                  </strong>{' '}
                  条源单明细（合计{' '}
                  <strong className='text-foreground'>
                    {listedQtySum.toLocaleString('zh-CN')}
                  </strong>
                  ，与总毛需求 100% 吻合）
                </>
              );
            })()}
          </div>
          <input
            type='text'
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder='按源单号 / 项目号 / 客户 / 母件筛选…'
            className='h-8 w-64 rounded-md border bg-background px-2.5 text-xs outline-none focus:ring-1 focus:ring-primary'
          />
        </div>

        {/* 源单明细表 */}
        {allSources.length === 0 ? (
          <div className='space-y-2 rounded-md border bg-muted/20 p-4 text-muted-foreground'>
            <div className='font-medium text-foreground'>
              当前批次为升级前生成的历史记录，仅保存了上层来源标识：
            </div>
            <div className='font-mono text-[11px]'>
              {target.sourceParents.length > 0
                ? target.sourceParents.join('、')
                : '无'}
            </div>
            <div>
              请返回并点击一次「运行全局 MRP」或「执行 MRP
              模拟」生成新批次，即可逐单追溯每一笔销售订单 /
              备货独立需求的来源与数量。
            </div>
          </div>
        ) : (
          <div className='overflow-auto rounded-md border'>
            <table className='w-full min-w-[1040px] text-left text-xs [&_td]:whitespace-nowrap [&_td]:align-top'>
              <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                <tr>
                  <th className='px-2 py-2'>数据来源</th>
                  <th className='px-2 py-2'>源单号</th>
                  <th className='px-2 py-2'>项目编码</th>
                  <th className='px-2 py-2'>客户 / 需求方</th>
                  <th className='px-2 py-2'>顶层成品（订单未发量）</th>
                  <th className='px-2 py-2'>直接母件 / 展开入口</th>
                  <th className='px-2 py-2 text-right'>贡献毛需求</th>
                  <th className='px-2 py-2 text-right'>占比</th>
                  <th className='px-2 py-2 text-right'>溯源操作</th>
                </tr>
              </thead>
              <tbody className='divide-y'>
                {filteredSources.length === 0 ? (
                  <tr>
                    <td
                      colSpan={9}
                      className='px-3 py-6 text-center text-muted-foreground'
                    >
                      无匹配的源单明细，请清空筛选关键字重试。
                    </td>
                  </tr>
                ) : (
                  filteredSources.map((src) => {
                    const meta = SOURCE_TYPE_LABEL[src.sourceType];
                    const sharePct =
                      target.grossRequirement > 0
                        ? ((src.qty / target.grossRequirement) * 100).toFixed(1)
                        : '0.0';
                    return (
                      <tr
                        key={`${src.sourceUnit}-${src.demandCode}-${src.parentMaterialCode}`}
                        className='hover:bg-muted/30'
                      >
                        <td className='px-2 py-2'>
                          <StatusBadge tone={meta.tone}>
                            {meta.label}
                          </StatusBadge>
                          <div className='mt-0.5 font-mono text-[10px] text-muted-foreground'>
                            {src.sourceUnit}
                          </div>
                        </td>
                        <td className='px-2 py-2 font-medium'>
                          {src.demandCode}
                        </td>
                        <td className='px-2 py-2'>
                          {src.projectCode || (
                            <span className='text-muted-foreground'>
                              未挂项目号
                            </span>
                          )}
                        </td>
                        <td className='min-w-40 !whitespace-normal px-2 py-2'>
                          {src.customerName}
                        </td>
                        <td className='min-w-48 !whitespace-normal px-2 py-2'>
                          <div className='font-medium'>
                            {src.rootMaterialCode} · {src.rootMaterialName}
                          </div>
                          <div className='text-[11px] text-muted-foreground'>
                            订单未发 / 需求量：
                            {src.rootQty.toLocaleString('zh-CN')}
                          </div>
                        </td>
                        <td className='px-2 py-2 font-mono text-[11px]'>
                          {src.parentMaterialCode}
                        </td>
                        <td className='px-2 py-2 text-right font-semibold text-primary'>
                          {src.qty.toLocaleString('zh-CN')}
                        </td>
                        <td className='px-2 py-2 text-right text-muted-foreground'>
                          {sharePct}%
                        </td>
                        <td className='px-2 py-2 text-right'>
                          {src.sourceUnit !== 'mrp_bom_snapshot' ? (
                            <Button
                              size='sm'
                              variant='ghost'
                              onClick={() => {
                                const params = new URLSearchParams({
                                  tab: 'records',
                                  unit: src.sourceUnit,
                                });
                                if (src.projectCode) {
                                  params.set('project', src.projectCode);
                                }
                                onClose();
                                void navigate(`/sync?${params.toString()}`);
                              }}
                            >
                              <ExternalLinkIcon
                                className='size-3'
                                aria-hidden
                              />
                              查 YS 源单
                            </Button>
                          ) : (
                            <span className='text-[11px] text-muted-foreground'>
                              本地 BOM 快照
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <DialogFooter className='shrink-0 items-center border-t pt-3 sm:justify-between'>
        <span className='text-xs text-muted-foreground'>
          提示：点击任意行「查 YS
          源单」可直达原始同步台账核对；核对完毕后请点击右侧按钮返回。
        </span>
        <Button onClick={onClose}>确认并返回</Button>
      </DialogFooter>
    </DialogContent>
  );
}
