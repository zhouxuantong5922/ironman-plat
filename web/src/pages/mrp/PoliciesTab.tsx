import { CheckCircle2, Plus, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { fmtMoney } from "../../api/gross-margin";
import {
  deleteMrpPolicyApi,
  inferMrpPoliciesApi,
  type PolicyInferData,
  upsertMrpPolicyApi,
  useInvalidateMrp,
  useMrpPoliciesQuery,
} from "../../api/mrp";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Switch } from "#components/ui/switch";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function PoliciesTab() {
  const invalidate = useInvalidateMrp();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [materialCode, setMaterialCode] = useState("");
  const [materialName, setMaterialName] = useState("");
  const [moq, setMoq] = useState("1");
  const [mpq, setMpq] = useState("1");
  const [safetyStock, setSafetyStock] = useState("0");
  const [unitPrice, setUnitPrice] = useState("0");
  const [isDedicated, setIsDedicated] = useState(false);
  const [saving, setSaving] = useState(false);

  const [inferPreview, setInferPreview] = useState<PolicyInferData | null>(
    null,
  );
  const [inferring, setInferring] = useState(false);

  const policiesQuery = useMrpPoliciesQuery({
    page,
    page_size: 20,
    search: search || undefined,
  });

  const handleSave = async () => {
    if (!materialCode.trim()) return;
    setSaving(true);
    try {
      await upsertMrpPolicyApi({
        materialCode: materialCode.trim(),
        materialName: materialName.trim() || null,
        isDedicated,
        moq: Math.max(0, Number(moq) || 1),
        mpq: Math.max(1, Number(mpq) || 1),
        safetyStock: Math.max(0, Number(safetyStock) || 0),
        leadTimeDays: 7,
        defaultUnitPrice: Math.max(0, Number(unitPrice) || 0),
        obsolescenceRate: isDedicated ? 1 : 0.3,
      });
      setMaterialCode("");
      setMaterialName("");
      invalidate();
    } finally {
      setSaving(false);
    }
  };

  const handleInfer = async (dryRun: boolean) => {
    setInferring(true);
    try {
      const res = await inferMrpPoliciesApi(dryRun, 20);
      setInferPreview(res);
      if (!dryRun) invalidate();
    } finally {
      setInferring(false);
    }
  };

  const handleDelete = async (id: string) => {
    await deleteMrpPolicyApi(id);
    invalidate();
  };

  return (
    <div className="space-y-4">
      {/* 新增/更新策略与自动推断 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm">
            新建 / 幂等更新物料采购策略（MOQ / MPQ / 专用件呆滞）
          </CardTitle>
          <Button
            size="sm"
            variant="outline"
            disabled={inferring}
            onClick={() => void handleInfer(true)}
          >
            <Sparkles className="size-3.5" />
            {inferring ? "推断中…" : "自动推断策略（预览）"}
          </Button>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          <div className="flex flex-wrap items-end gap-2">
            <Input
              className="h-8 w-36 text-xs font-mono"
              placeholder="物料编码（必填）"
              value={materialCode}
              onChange={(e) => setMaterialCode(e.target.value)}
            />
            <Input
              className="h-8 w-40 text-xs"
              placeholder="物料名称"
              value={materialName}
              onChange={(e) => setMaterialName(e.target.value)}
            />
            <label className="space-y-1">
              <span className="text-muted-foreground">MOQ</span>
              <Input
                type="number"
                className="h-8 w-20 text-xs"
                value={moq}
                onChange={(e) => setMoq(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">MPQ</span>
              <Input
                type="number"
                className="h-8 w-20 text-xs"
                value={mpq}
                onChange={(e) => setMpq(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">安全库存</span>
              <Input
                type="number"
                className="h-8 w-20 text-xs"
                value={safetyStock}
                onChange={(e) => setSafetyStock(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">基准单价</span>
              <Input
                type="number"
                className="h-8 w-24 text-xs"
                value={unitPrice}
                onChange={(e) => setUnitPrice(e.target.value)}
              />
            </label>
            <div className="flex h-8 items-center gap-1.5 rounded-lg border px-2">
              <span>专用件</span>
              <Switch
                size="sm"
                checked={isDedicated}
                onCheckedChange={setIsDedicated}
              />
            </div>
            <Button
              size="sm"
              disabled={saving || !materialCode.trim()}
              onClick={() => void handleSave()}
            >
              <Plus className="size-3.5" />
              保存策略
            </Button>
          </div>

          {inferPreview && (
            <div className="space-y-2 rounded-xl border border-primary/25 bg-primary/5 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">
                  历史采购/出库自动推断结果：候选 {inferPreview.candidateCount}{" "}
                  项
                  {inferPreview.appliedCount > 0 &&
                    `（已落库 ${inferPreview.appliedCount} 项）`}
                </span>
                {inferPreview.dryRun && (
                  <Button
                    size="xs"
                    disabled={inferring}
                    onClick={() => void handleInfer(false)}
                  >
                    <CheckCircle2 className="size-3" />
                    确认批量应用落库
                  </Button>
                )}
              </div>
              <div className="max-h-44 overflow-auto rounded-lg border bg-card">
                <table className="w-full text-left text-xs">
                  <thead className="border-b bg-muted text-muted-foreground">
                    <tr>
                      <th className="px-2 py-1.5">物料编码 / 名称</th>
                      <th className="px-2 py-1.5 text-right">推荐单价</th>
                      <th className="px-2 py-1.5 text-right">推荐 MOQ</th>
                      <th className="px-2 py-1.5 text-right">安全库存</th>
                      <th className="px-2 py-1.5">专用件</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {inferPreview.candidates.map((c) => (
                      <tr key={c.materialCode}>
                        <td className="px-2 py-1.5 font-mono">
                          {c.materialCode} · {c.materialName || "—"}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono">
                          {fmtMoney(c.inferredUnitPrice)}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono">
                          {c.inferredMoq}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono">
                          {c.inferredSafetyStock}
                        </td>
                        <td className="px-2 py-1.5">
                          {c.inferredDedicated ? "是" : "否"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* 策略列表 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm">
            物料采购策略清单（共 {policiesQuery.data?.meta.total ?? 0} 条）
          </CardTitle>
          <Input
            className="h-8 w-52 text-xs"
            placeholder="搜物料编码或名称…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="max-h-[55vh] overflow-auto rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">物料编码 / 名称</th>
                  <th className="px-2.5 py-2">属性</th>
                  <th className="px-2.5 py-2 text-right">MOQ / MPQ</th>
                  <th className="px-2.5 py-2 text-right">安全库存</th>
                  <th className="px-2.5 py-2 text-right">基准单价</th>
                  <th className="px-2.5 py-2 text-right">交期(天)</th>
                  <th className="px-2.5 py-2 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(policiesQuery.data?.data ?? []).map((p) => (
                  <tr key={p.id} className="hover:bg-muted/30">
                    <td className="px-2.5 py-2">
                      <div className="font-mono font-medium">
                        {p.materialCode}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {p.materialName || "—"}
                      </div>
                    </td>
                    <td className="px-2.5 py-2">
                      <StatusToneBadge
                        tone={p.isDedicated ? "warning" : "neutral"}
                      >
                        {p.isDedicated ? "专用件" : "通用件"}
                      </StatusToneBadge>
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {p.moq} / {p.mpq}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {p.safetyStock}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {fmtMoney(p.defaultUnitPrice)}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {p.leadTimeDays}
                    </td>
                    <td className="px-2.5 py-2 text-right">
                      <Button
                        size="xs"
                        variant="ghost"
                        onClick={() => void handleDelete(p.id)}
                      >
                        <Trash2 className="size-3 text-destructive" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              第 {policiesQuery.data?.meta.page ?? page} /{" "}
              {policiesQuery.data?.meta.totalPages ?? 1} 页
            </span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                上一页
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={page >= (policiesQuery.data?.meta.totalPages ?? 1)}
                onClick={() => setPage((p) => p + 1)}
              >
                下一页
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
