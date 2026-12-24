import {
  Calculator,
  CheckCircle2,
  Lock,
  Play,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  fetchEngineeringPermissionsApi,
  fetchIntakesApi,
  fetchSnapshotsApi,
  lockSnapshotApi,
  runSelectionApi,
  type EngineeringPermissionProfile,
  type IntakeItem,
  type SelectionSnapshotItem,
  type TrackFilter,
} from "../../api/engineering";
import { EngineeringTrackBar } from "./components/EngineeringTrackBar";

export default function SelectionPocPage() {
  const [searchParams] = useSearchParams();
  const [profile, setProfile] = useState<EngineeringPermissionProfile | null>(null);
  const [activeTrack, setActiveTrack] = useState<TrackFilter>("ALL");
  const [intakes, setIntakes] = useState<IntakeItem[]>([]);
  const [selectedIntakeId, setSelectedIntakeId] = useState<string>(searchParams.get("intakeId") ?? "");
  const [snapshot, setSnapshot] = useState<SelectionSnapshotItem | null>(null);
  const [chosenBrand, setChosenBrand] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [locking, setLocking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadIntakes = async (track: TrackFilter) => {
    const res = await fetchIntakesApi({ business_track: track });
    const eligible = res.items.filter((x) => x.status !== "BLOCKED_MISSING");
    setIntakes(eligible);
    if (!selectedIntakeId && eligible.length > 0) {
      setSelectedIntakeId(eligible[0].id);
    }
  };

  useEffect(() => {
    void (async () => {
      try {
        const p = await fetchEngineeringPermissionsApi();
        setProfile(p);
        setActiveTrack(p.default_track);
        await loadIntakes(p.default_track);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    })();
  }, []);

  useEffect(() => {
    if (!selectedIntakeId) return;
    void (async () => {
      try {
        const snaps = await fetchSnapshotsApi({ intake_id: selectedIntakeId });
        if (snaps.items.length > 0) {
          setSnapshot(snaps.items[0]);
          const selCode = String(
            (snaps.items[0].selected_option as { brand_code?: string } | null)?.brand_code ??
              snaps.items[0].scoring_matrix[0]?.brand_code ??
              "",
          );
          setChosenBrand(selCode);
        } else {
          setSnapshot(null);
        }
      } catch {
        setSnapshot(null);
      }
    })();
  }, [selectedIntakeId]);

  const handleRunSelection = async () => {
    if (!selectedIntakeId) return;
    setRunning(true);
    setError(null);
    try {
      const snap = await runSelectionApi(selectedIntakeId);
      setSnapshot(snap);
      const selCode = String(
        (snap.selected_option as { brand_code?: string } | null)?.brand_code ??
          snap.scoring_matrix[0]?.brand_code ??
          "",
      );
      setChosenBrand(selCode);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(false);
    }
  };

  const handleLock = async () => {
    if (!snapshot || !chosenBrand) return;
    setLocking(true);
    setError(null);
    try {
      const locked = await lockSnapshotApi(snapshot.id, chosenBrand);
      setSnapshot(locked);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLocking(false);
    }
  };

  const calc = snapshot?.calc_result ?? {};

  return (
    <div className="flex flex-col gap-4">
      <div className="space-y-1">
        <div className="text-xs font-medium text-muted-foreground">
          2. 工程技术域 › 技术方案与智能选型计算
        </div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
          <Calculator className="size-6 text-indigo-600" />
          技术方案与智能选型计算（零幻觉双层引擎）
        </h1>
        <p className="text-xs text-muted-foreground">
          纯 Python 确定性灭火剂/海拔/泄压口计算 ➔ 第一层 0/1 合规一票否决 ➔ 第二层 100 分五维加权打分（联动 PG16 用友只读库存）➔ HITL 工程师人工锁定快照。
        </p>
      </div>

      <EngineeringTrackBar
        profile={profile}
        activeTrack={activeTrack}
        onChangeTrack={(t) => {
          setActiveTrack(t);
          void loadIntakes(t);
        }}
      />

      {error && (
        <div className="rounded-lg border border-red-300 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
          {error}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3.5">
        <span className="text-xs font-medium">选择已校验立项单：</span>
        <select
          className="min-w-[280px] flex-1 rounded-md border bg-background px-2.5 py-1.5 text-xs"
          value={selectedIntakeId}
          onChange={(e) => setSelectedIntakeId(e.target.value)}
        >
          <option value="">-- 请选择立项单 --</option>
          {intakes.map((it) => (
            <option key={it.id} value={it.id}>
              [{it.status}] {it.intake_no} · {it.project_name}
            </option>
          ))}
        </select>
        <Button size="sm" disabled={!selectedIntakeId || running} onClick={() => void handleRunSelection()}>
          <Play className="mr-1.5 size-3.5" />
          {running ? "确定性测算中..." : "一键执行计算与双层选型"}
        </Button>
      </div>

      {snapshot && (
        <div className="space-y-4">
          {/* 1. 确定性工程计算书 */}
          <div className="rounded-xl border bg-card p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">1. 确定性工程计算书（快照 v{snapshot.snapshot_version}）</h2>
              <div className="flex items-center gap-2">
                <Badge variant="outline">{String(calc.formula_standard ?? "")}</Badge>
                <Badge variant="secondary">{String(calc.agent_type ?? "")}</Badge>
                {snapshot.is_locked && (
                  <Badge className="bg-emerald-600 text-white">
                    <Lock className="mr-1 size-3" />
                    已人工锁定 ({snapshot.locked_by})
                  </Badge>
                )}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-6">
              {[
                ["总容积", `${String(calc.total_volume_m3 ?? 0)} m³`],
                ["海拔修正系数 Ka", String(calc.altitude_correction_factor ?? 1)],
                ["设计浓度", `${String(calc.design_concentration_pct ?? 0)}%`],
                ["总灭火剂用量", `${String(calc.total_agent_kg ?? 0)} kg`],
                ["建议钢瓶数", `${String(calc.cylinder_count ?? 0)} 瓶`],
                ["喷头 / 单区泄压口", `${String(calc.total_nozzles ?? 0)} 只 / ${String(calc.vent_area_m2_per_zone ?? 0)} m²`],
              ].map(([k, v]) => (
                <div key={k} className="rounded-lg border bg-muted/20 p-2.5">
                  <div className="text-[11px] text-muted-foreground">{k}</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold">{v}</div>
                </div>
              ))}
            </div>
          </div>

          {/* 2. 第一层 0/1 一票否决门禁 */}
          <div className="rounded-xl border bg-card p-4">
            <h2 className="mb-3 text-sm font-semibold">2. 第一层：0/1 硬性合规一票否决门禁</h2>
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              {snapshot.veto_gate_results.map((v) => (
                <div
                  key={v.brand_code}
                  className={`rounded-lg border p-3 text-xs ${
                    v.passed ? "border-emerald-200 bg-emerald-50/40" : "border-red-200 bg-red-50/50"
                  }`}
                >
                  <div className="flex items-center justify-between font-semibold">
                    <span>{v.brand_name}</span>
                    {v.passed ? (
                      <ShieldCheck className="size-4 text-emerald-600" />
                    ) : (
                      <XCircle className="size-4 text-red-600" />
                    )}
                  </div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    认证：{v.certs.join("/")} · {v.ip_rating} · {v.temp_range}
                  </div>
                  {v.passed ? (
                    <div className="mt-2 font-medium text-emerald-700">通过 0/1 门禁，进入五维打分</div>
                  ) : (
                    <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-red-700">
                      {v.eliminated_reasons.map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* 3. 第二层 100 分五维加权打分 + HITL 锁定 */}
          <div className="rounded-xl border bg-card p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold">3. 第二层：100 分五维加权量化选型对比</h2>
                <p className="text-[11px] text-muted-foreground">
                  PG16 镜像状态：{snapshot.stock_snapshot.note ?? "只读探针就绪"}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button size="sm" disabled={!chosenBrand || locking} onClick={() => void handleLock()}>
                  <CheckCircle2 className="mr-1.5 size-3.5" />
                  {locking ? "锁定中..." : `确认并锁定选型 (${chosenBrand || "未选"})`}
                </Button>
                {snapshot.is_locked && (
                  <Link to={`/engineering/sop-itp?snapshotId=${snapshot.id}`}>
                    <Button size="sm" variant="outline">查看积木式 SOP/ITP →</Button>
                  </Link>
                )}
              </div>
            </div>

            {snapshot.scoring_matrix.length === 0 ? (
              <div className="flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-800">
                <ShieldAlert className="size-4" />
                所有候选品牌均未通过第一层 0/1 门禁，请返回立项单核对认证或短名单要求。
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">选用</th>
                      <th className="px-3 py-2">排名 / 品牌</th>
                      <th className="px-3 py-2">综合得分</th>
                      <th className="px-3 py-2">PG16 库存状态</th>
                      <th className="px-3 py-2">货期</th>
                      <th className="px-3 py-2">成本档位</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {snapshot.scoring_matrix.map((row) => (
                      <tr
                        key={row.brand_code}
                        className={chosenBrand === row.brand_code ? "bg-blue-50/50" : ""}
                      >
                        <td className="px-3 py-2">
                          <input
                            type="radio"
                            name="chosenBrand"
                            checked={chosenBrand === row.brand_code}
                            onChange={() => setChosenBrand(row.brand_code)}
                          />
                        </td>
                        <td className="px-3 py-2 font-medium">
                          <Badge variant={row.rank === 1 ? "default" : "outline"} className="mr-1.5">
                            Top {row.rank}
                          </Badge>
                          {row.brand_name}
                        </td>
                        <td className="px-3 py-2 font-mono text-sm font-bold text-blue-700">
                          {row.total_score}
                        </td>
                        <td className="px-3 py-2">
                          <Badge variant="secondary">{row.stock_badge}</Badge>
                          <span className="ml-1.5 font-mono text-[11px] text-muted-foreground">
                            ({row.stock_readiness_pct}%)
                          </span>
                        </td>
                        <td className="px-3 py-2 font-mono">{row.lead_time_days} 天</td>
                        <td className="px-3 py-2">
                          {row.cost_tier}
                          {row.reference_unit_cost_cny !== undefined && (
                            <span className="ml-1.5 font-mono text-[11px] text-muted-foreground">
                              ¥{row.reference_unit_cost_cny.toLocaleString()}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* 4. 带库存状态 BOM 预览 */}
          {snapshot.bom_preview.length > 0 && (
            <div className="rounded-xl border bg-card p-4">
              <h2 className="mb-2.5 text-sm font-semibold">4. 联动选型 BOM 预览（带 PG16 库存状态）</h2>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="px-3 py-1.5">物料编码</th>
                      <th className="px-3 py-1.5">名称 / 规格</th>
                      <th className="px-3 py-1.5">需求数量</th>
                      <th className="px-3 py-1.5">PG16 可用库存</th>
                      <th className="px-3 py-1.5">齐套状态</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {snapshot.bom_preview.map((b) => (
                      <tr key={b.material_code}>
                        <td className="px-3 py-1.5 font-mono">{b.material_code}</td>
                        <td className="px-3 py-1.5">
                          {b.material_name} <span className="text-muted-foreground">({b.spec})</span>
                        </td>
                        <td className="px-3 py-1.5 font-mono">{b.required_qty}</td>
                        <td className="px-3 py-1.5 font-mono">{b.available_stock_qty}</td>
                        <td className="px-3 py-1.5">
                          <Badge variant={b.stock_status === "IN_STOCK" ? "default" : "outline"}>
                            {b.stock_status}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
