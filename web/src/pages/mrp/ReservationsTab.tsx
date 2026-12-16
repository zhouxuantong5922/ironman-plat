import { Lock, Plus, Trash2, Unlock } from "lucide-react";
import { useState } from "react";
import {
  createMrpReservationApi,
  deleteMrpReservationApi,
  updateMrpReservationApi,
  useInvalidateMrp,
  useMrpReservationsQuery,
} from "../../api/mrp";
import { fmtDateTime } from "../../api/sync";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function ReservationsTab() {
  const invalidate = useInvalidateMrp();
  const [statusFilter, setStatusFilter] = useState("all");
  const [projectCode, setProjectCode] = useState("");
  const [materialCode, setMaterialCode] = useState("");
  const [reservedQty, setReservedQty] = useState("10");
  const [priority, setPriority] = useState("100");
  const [notes, setNotes] = useState("");
  const [creating, setCreating] = useState(false);

  const resQuery = useMrpReservationsQuery({ status: statusFilter });
  const rows = resQuery.data ?? [];

  const handleCreate = async () => {
    if (!materialCode.trim()) return;
    setCreating(true);
    try {
      await createMrpReservationApi({
        projectCode: projectCode.trim() || null,
        materialCode: materialCode.trim(),
        reservedQty: Math.max(0.01, Number(reservedQty) || 1),
        priority: Math.max(1, Number(priority) || 100),
        notes: notes.trim() || null,
      });
      setMaterialCode("");
      setNotes("");
      invalidate();
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card size="sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-1.5 text-sm">
            <Lock className="size-4 text-primary" />
            新建物料库存软预留（防高优先级项目库存被挪用）
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap items-end gap-2 text-xs">
          <Input
            className="h-8 w-40 text-xs font-mono"
            placeholder="项目编码"
            value={projectCode}
            onChange={(e) => setProjectCode(e.target.value)}
          />
          <Input
            className="h-8 w-40 text-xs font-mono"
            placeholder="物料编码（必填）"
            value={materialCode}
            onChange={(e) => setMaterialCode(e.target.value)}
          />
          <label className="space-y-1">
            <span className="text-muted-foreground">预留数量</span>
            <Input
              type="number"
              className="h-8 w-24 text-xs"
              value={reservedQty}
              onChange={(e) => setReservedQty(e.target.value)}
            />
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">优先级</span>
            <Input
              type="number"
              className="h-8 w-20 text-xs"
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
            />
          </label>
          <Input
            className="h-8 w-52 text-xs"
            placeholder="预留备注"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          <Button
            size="sm"
            disabled={creating || !materialCode.trim()}
            onClick={() => void handleCreate()}
          >
            <Plus className="size-3.5" />
            创建软预留
          </Button>
        </CardContent>
      </Card>

      <Card size="sm">
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-sm">
            软预留台账（mrp_soft_reservations · 共 {rows.length} 条）
          </CardTitle>
          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">全部状态</option>
            <option value="active">生效中 (active)</option>
            <option value="released">已释放 (released)</option>
            <option value="consumed">已消耗 (consumed)</option>
          </select>
        </CardHeader>
        <CardContent>
          {rows.length === 0 ? (
            <div className="rounded-lg border border-dashed py-8 text-center text-xs text-muted-foreground">
              暂无物料软预留记录
            </div>
          ) : (
            <div className="overflow-auto rounded-lg border">
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-2">预留单号</th>
                    <th className="px-2.5 py-2">项目编码</th>
                    <th className="px-2.5 py-2">物料编码</th>
                    <th className="px-2.5 py-2 text-right">预留数量</th>
                    <th className="px-2.5 py-2 text-right">优先级</th>
                    <th className="px-2.5 py-2">状态</th>
                    <th className="px-2.5 py-2">创建时间</th>
                    <th className="px-2.5 py-2 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td className="px-2.5 py-2 font-mono">
                        {r.reservationCode}
                      </td>
                      <td className="px-2.5 py-2 font-mono">
                        {r.projectCode || "—"}
                      </td>
                      <td className="px-2.5 py-2 font-mono font-medium">
                        {r.materialCode}
                      </td>
                      <td className="px-2.5 py-2 text-right font-mono">
                        {r.reservedQty}
                      </td>
                      <td className="px-2.5 py-2 text-right font-mono">
                        {r.priority}
                      </td>
                      <td className="px-2.5 py-2">
                        <StatusToneBadge
                          tone={r.status === "active" ? "success" : "neutral"}
                        >
                          {r.status}
                        </StatusToneBadge>
                      </td>
                      <td className="px-2.5 py-2 text-muted-foreground">
                        {fmtDateTime(r.createdAt)}
                      </td>
                      <td className="px-2.5 py-2 text-right">
                        <div className="inline-flex gap-1">
                          {r.status === "active" && (
                            <Button
                              size="xs"
                              variant="outline"
                              onClick={async () => {
                                await updateMrpReservationApi(r.id, {
                                  status: "released",
                                });
                                invalidate();
                              }}
                            >
                              <Unlock className="size-3" />
                              释放
                            </Button>
                          )}
                          <Button
                            size="xs"
                            variant="ghost"
                            onClick={async () => {
                              await deleteMrpReservationApi(r.id);
                              invalidate();
                            }}
                          >
                            <Trash2 className="size-3 text-destructive" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
