import { BarChart3, Filter, RotateCcw, Scale } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import {
  type AnalyticsDomainKey,
  useAnalyticsFilterOptionsQuery,
} from "../../api/analytics";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "#components/ui/tabs";
import { OverviewSection } from "./OverviewSection";
import { SupplierPricesSection } from "./SupplierPricesSection";

const DOMAIN_LABELS: Record<AnalyticsDomainKey, string> = {
  all: "全业务域",
  sales: "销售与毛利",
  procurement: "采购与比价",
  manufacturing: "制造与 MRP",
  finance: "财务与应收",
};

export default function AnalyticsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab =
    searchParams.get("tab") === "supplier-prices"
      ? "supplier-prices"
      : "overview";

  const [domain, setDomain] = useState<AnalyticsDomainKey>("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [salesDept, setSalesDept] = useState("");
  const [customer, setCustomer] = useState("");

  const { data: filterOptions } = useAnalyticsFilterOptionsQuery();

  const handleTabChange = (nextTab: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("tab", nextTab);
    setSearchParams(next, { replace: true });
  };

  const handleReset = () => {
    setDomain("all");
    setDateFrom("");
    setDateTo("");
    setSalesDept("");
    setCustomer("");
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">
              综合经营分析
            </h1>
            <Badge variant="secondary" data-size="sm">
              跨模块实时聚合 + 供应商比价
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground">
            融合订单毛利、采购支出、应收回款与 MRP 呆滞风险，支持供应商历史比价钻取与
            CSV 流式导出。
          </p>
        </div>
      </div>

      <Card size="sm">
        <CardContent className="flex flex-wrap items-center gap-3 pt-4">
          <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <Filter className="size-3.5" />
            <span>全局筛选</span>
          </div>

          <select
            value={domain}
            onChange={(e) => setDomain(e.target.value as AnalyticsDomainKey)}
            className="h-8 rounded-md border border-input bg-background px-2 text-xs"
            aria-label="业务域"
          >
            {(
              [
                "all",
                "sales",
                "procurement",
                "manufacturing",
                "finance",
              ] as const
            ).map((d) => (
              <option key={d} value={d}>
                {DOMAIN_LABELS[d]}
              </option>
            ))}
          </select>

          <div className="flex items-center gap-1.5 text-xs">
            <Input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="h-8 w-[140px] text-xs"
              aria-label="开始日期"
            />
            <span className="text-muted-foreground">至</span>
            <Input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="h-8 w-[140px] text-xs"
              aria-label="结束日期"
            />
          </div>

          <select
            value={salesDept}
            onChange={(e) => setSalesDept(e.target.value)}
            className="h-8 max-w-[160px] rounded-md border border-input bg-background px-2 text-xs"
            aria-label="销售部门"
          >
            <option value="">全部部门</option>
            {(filterOptions?.sales_depts ?? []).map((dept) => (
              <option key={dept} value={dept}>
                {dept}
              </option>
            ))}
          </select>

          <Input
            value={customer}
            onChange={(e) => setCustomer(e.target.value)}
            placeholder="客户关键词筛选..."
            className="h-8 w-[180px] text-xs"
          />

          <Button size="xs" variant="ghost" onClick={handleReset}>
            <RotateCcw className="size-3.5" />
            重置
          </Button>
        </CardContent>
      </Card>

      <Tabs value={activeTab} onValueChange={handleTabChange}>
        <TabsList>
          <TabsTrigger value="overview" className="gap-1.5">
            <BarChart3 className="size-3.5" />
            经营概览
          </TabsTrigger>
          <TabsTrigger value="supplier-prices" className="gap-1.5">
            <Scale className="size-3.5" />
            供应商比价分析
          </TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="mt-4">
          <OverviewSection
            params={{
              domain,
              date_from: dateFrom || undefined,
              date_to: dateTo || undefined,
              sales_dept: salesDept || undefined,
              customer: customer.trim() || undefined,
            }}
          />
        </TabsContent>

        <TabsContent value="supplier-prices" className="mt-4">
          <SupplierPricesSection
            dateFrom={dateFrom || undefined}
            dateTo={dateTo || undefined}
          />
        </TabsContent>
      </Tabs>
    </div>
  );
}
