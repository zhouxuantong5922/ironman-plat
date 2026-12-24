import { Download, FileCheck2, Wrench } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  fetchEngineeringPermissionsApi,
  fetchSnapshotsApi,
  type EngineeringPermissionProfile,
  type SelectionSnapshotItem,
  type TrackFilter,
} from "../../api/engineering";
import { EngineeringTrackBar } from "./components/EngineeringTrackBar";

export default function SopItpPage() {
  const [searchParams] = useSearchParams();
  const [profile, setProfile] = useState<EngineeringPermissionProfile | null>(null);
  const [activeTrack, setActiveTrack] = useState<TrackFilter>("ALL");
  const [snapshots, setSnapshots] = useState<SelectionSnapshotItem[]>([]);
  const [activeId, setActiveId] = useState<string>(searchParams.get("snapshotId") ?? "");

  const loadSnaps = async (track: TrackFilter) => {
    const res = await fetchSnapshotsApi({ business_track: track });
    setSnapshots(res.items);
    if (!activeId && res.items.length > 0) {
      setActiveId(res.items[0].id);
    }
  };

  useEffect(() => {
    void (async () => {
      const p = await fetchEngineeringPermissionsApi();
      setProfile(p);
      setActiveTrack(p.default_track);
      await loadSnaps(p.default_track);
    })();
  }, []);

  const current = snapshots.find((s) => s.id === activeId) ?? snapshots[0] ?? null;
  const itpItems = current?.itp_sop_preview?.itp_items ?? [];
  const sopSteps = current?.itp_sop_preview?.sop_steps ?? [];
  const summary = current?.itp_sop_preview?.summary;

  const exportCsv = () => {
    if (!current || itpItems.length === 0) return;
    const header = "编号,模块,检查项,见证/停止点(W/H),验收标准\n";
    const rows = itpItems
      .map((x) => `"${x.code}","${x.module}","${x.item}","${x.point}","${x.criteria}"`)
      .join("\n");
    const blob = new Blob(["\uFEFF" + header + rows], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ITP_${current.intake_no}_${current.itp_sop_preview?.brand_code ?? "STD"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            2. 工程技术域 › 工艺交底(SOP)与调试(ITP)
          </div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <FileCheck2 className="size-6 text-teal-600" />
            工艺交底 (SOP) 与调试清单 (ITP) 积木编排
          </h1>
          <p className="text-xs text-muted-foreground">
            基于锁定选型快照自动拼装成套装配 SOP 与调试 ITP 清单（霍尼韦尔 12 项 / 西门子 11 项 + 探测器 2 项 + 手报 2 项），自动标注 W 见证点 / H 停工待检点。
          </p>
        </div>
        <Button size="sm" variant="outline" disabled={itpItems.length === 0} onClick={exportCsv}>
          <Download className="mr-1.5 size-3.5" />
          导出 ITP 清单 CSV
        </Button>
      </div>

      <EngineeringTrackBar
        profile={profile}
        activeTrack={activeTrack}
        onChangeTrack={(t) => {
          setActiveTrack(t);
          void loadSnaps(t);
        }}
      />

      <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-card p-3">
        <span className="text-xs font-medium">选择选型快照：</span>
        <select
          className="min-w-[300px] flex-1 rounded-md border bg-background px-2.5 py-1.5 text-xs"
          value={current?.id ?? ""}
          onChange={(e) => setActiveId(e.target.value)}
        >
          {snapshots.length === 0 && <option value="">暂无选型快照（请先在智能选型计算页生成）</option>}
          {snapshots.map((s) => (
            <option key={s.id} value={s.id}>
              {s.is_locked ? "🔒[已锁定]" : "[草稿]"} {s.intake_no} · {s.project_name} (v{s.snapshot_version} / {s.itp_sop_preview?.brand_code ?? "-"})
            </option>
          ))}
        </select>
      </div>

      {current && summary && (
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
          {[
            ["ITP 总条目", `${summary.total_itp_items} 项`],
            ["控制器积木", `${summary.controller_itp_count} 项`],
            ["探测器+手报", `${summary.detector_itp_count} + ${summary.manual_button_itp_count} 项`],
            ["H 停工待检点", `${summary.hold_points_h} 个`],
            ["W 见证点 / SOP", `${summary.witness_points_w} W / ${summary.total_sop_steps} 步`],
          ].map(([k, v]) => (
            <div key={k} className="rounded-lg border bg-card p-2.5">
              <div className="text-[11px] text-muted-foreground">{k}</div>
              <div className="mt-0.5 font-mono text-sm font-semibold">{v}</div>
            </div>
          ))}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border bg-card p-4">
          <h2 className="mb-2.5 flex items-center gap-1.5 text-sm font-semibold">
            <Wrench className="size-4 text-blue-600" />
            成套装配工艺交底 (SOP)
          </h2>
          <div className="space-y-2 text-xs">
            {sopSteps.length === 0 ? (
              <div className="py-6 text-center text-muted-foreground">暂无 SOP 数据</div>
            ) : (
              sopSteps.map((s) => (
                <div key={s.step} className="rounded-lg border p-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">
                      {s.step} · {s.stage}
                    </span>
                    <Badge variant={s.check_point === "H" ? "destructive" : "secondary"}>
                      {s.check_point} 点
                    </Badge>
                  </div>
                  <p className="mt-1 text-muted-foreground">{s.content}</p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-xl border bg-card p-4">
          <h2 className="mb-2.5 text-sm font-semibold">积木式调试检查清单 (ITP)</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b bg-muted/40 text-muted-foreground">
                <tr>
                  <th className="px-2 py-1.5">编号 / 模块</th>
                  <th className="px-2 py-1.5">检查项与验收标准</th>
                  <th className="px-2 py-1.5">点位</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {itpItems.length === 0 ? (
                  <tr>
                    <td colSpan={3} className="px-2 py-6 text-center text-muted-foreground">
                      暂无 ITP 数据
                    </td>
                  </tr>
                ) : (
                  itpItems.map((it) => (
                    <tr key={it.code}>
                      <td className="px-2 py-2 align-top">
                        <div className="font-mono text-[11px] font-medium">{it.code}</div>
                        <div className="text-[10px] text-muted-foreground">{it.module}</div>
                      </td>
                      <td className="px-2 py-2 align-top">
                        <div className="font-medium">{it.item}</div>
                        <div className="text-[11px] text-muted-foreground">{it.criteria}</div>
                      </td>
                      <td className="px-2 py-2 align-top">
                        <Badge variant={it.point === "H" ? "destructive" : "outline"}>{it.point}</Badge>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
