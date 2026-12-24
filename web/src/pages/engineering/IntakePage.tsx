import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  createIntakeApi,
  fetchEngineeringPermissionsApi,
  fetchIntakesApi,
  reviewIntakeApi,
  type BusinessTrack,
  type EngineeringPermissionProfile,
  type IntakeInputPayload,
  type IntakeItem,
  type TrackFilter,
} from "../../api/engineering";
import { EngineeringTrackBar, trackLabel } from "./components/EngineeringTrackBar";

const EMPTY_PAYLOAD: IntakeInputPayload = {
  geometry: {
    container_size: "",
    zone_count: 1,
    zone_volume_m3: 0,
    ambient_temp_range: "",
    ambient_humidity: "≤95%RH",
    altitude_m: null,
    vent_condition: "",
  },
  compliance: {
    country_region: "",
    fire_standard: "",
    cert_requirements: [],
    agent_type: "HFC-227ea",
  },
  owner: {
    owner_shortlist: [],
    redundancy_level: "",
    comm_protocol: "",
    delivery_language: "",
  },
  material: {
    brand_modules: [],
    prefer_existing_stock: true,
    ip_rating_required: "IP54",
  },
  quality: {
    fat_sat_level: "",
    assembly_notes: "",
  },
};

const DEMO_40FT_PAYLOAD: IntakeInputPayload = {
  geometry: {
    container_size: "40尺高柜 (40HQ)",
    zone_count: 2,
    zone_volume_m3: 36.5,
    ambient_temp_range: "-20~55℃",
    ambient_humidity: "≤95%RH 无凝露",
    altitude_m: 1500,
    vent_condition: "顶部重力自动泄压口",
  },
  compliance: {
    country_region: "中国 / 欧洲出口通用",
    fire_standard: "NFPA 2001",
    cert_requirements: ["3C", "UL", "CE"],
    agent_type: "HFC-227ea",
  },
  owner: {
    owner_shortlist: ["HONEYWELL", "SIEMENS", "JADEBIRD"],
    redundancy_level: "N+1 主备电双回路",
    comm_protocol: "Modbus",
    delivery_language: "中英文双语",
  },
  material: {
    brand_modules: ["控制器", "探测器", "瓶组", "阀门", "手动按钮"],
    prefer_existing_stock: true,
    ip_rating_required: "IP54",
  },
  quality: {
    fat_sat_level: "厂内全项 FAT + 现场联动 SAT",
    assembly_notes: "管网预制模块化快装，出厂前完成气密性与假负载测试",
  },
};

const STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  DRAFT: { label: "草稿", cls: "bg-slate-100 text-slate-700" },
  BLOCKED_MISSING: { label: "缺项拦截", cls: "bg-red-100 text-red-700 border-red-300" },
  REVIEWING: { label: "技术评审中", cls: "bg-amber-100 text-amber-800" },
  APPROVED: { label: "已准入立项", cls: "bg-emerald-100 text-emerald-700" },
  RETURNED: { label: "已退回补料", cls: "bg-rose-100 text-rose-700" },
};

export default function IntakePage() {
  const [profile, setProfile] = useState<EngineeringPermissionProfile | null>(null);
  const [activeTrack, setActiveTrack] = useState<TrackFilter>("ALL");
  const [items, setItems] = useState<IntakeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [lastBlocked, setLastBlocked] = useState<IntakeItem | null>(null);

  const [projectName, setProjectName] = useState("");
  const [salesOppRef, setSalesOppRef] = useState("");
  const [formTrack, setFormTrack] = useState<BusinessTrack>("EPC");
  const [payload, setPayload] = useState<IntakeInputPayload>(EMPTY_PAYLOAD);

  const loadData = async (track: TrackFilter) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchIntakesApi({ business_track: track });
      setItems(res.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void (async () => {
      try {
        const p = await fetchEngineeringPermissionsApi();
        setProfile(p);
        setActiveTrack(p.default_track);
        if (p.default_track !== "ALL") {
          setFormTrack(p.default_track);
        }
        await loadData(p.default_track);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
        setLoading(false);
      }
    })();
  }, []);

  const handleTrackChange = (t: TrackFilter) => {
    setActiveTrack(t);
    if (t !== "ALL") setFormTrack(t);
    void loadData(t);
  };

  const toggleCsvItem = (list: string[], val: string): string[] =>
    list.includes(val) ? list.filter((x) => x !== val) : [...list, val];

  const handleCreate = async (submitForReview: boolean) => {
    if (!projectName.trim()) {
      setError("请填写项目名称");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const created = await createIntakeApi({
        project_name: projectName.trim(),
        sales_opp_ref: salesOppRef.trim(),
        business_track: formTrack,
        input_payload: payload,
        submit_for_review: submitForReview,
      });
      if (created.status === "BLOCKED_MISSING") {
        setLastBlocked(created);
      } else {
        setLastBlocked(null);
        setShowForm(false);
        setProjectName("");
        setSalesOppRef("");
        setPayload(EMPTY_PAYLOAD);
      }
      await loadData(activeTrack);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSubmitting(false);
    }
  };

  const handleReview = async (id: string, action: "APPROVE" | "RETURN" | "SUBMIT") => {
    setError(null);
    try {
      await reviewIntakeApi(id, { action });
      await loadData(activeTrack);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            2. 工程技术域 › 商机技术评审与立项单
          </div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <ClipboardCheck className="size-6 text-blue-600" />
            商机技术评审与立项单
          </h1>
          <p className="text-xs text-muted-foreground">
            结构化收口五大类工程技术输入（几何环境、合规认证、业主短名单、物料约束、质量交付），缺项自动拦截置为 BLOCKED_MISSING，审核通过后直通智能选型计算。
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadData(activeTrack)}>
            <RefreshCw className="mr-1.5 size-3.5" />
            刷新
          </Button>
          <Button size="sm" onClick={() => setShowForm((v) => !v)}>
            <Plus className="mr-1.5 size-3.5" />
            {showForm ? "收起立项表单" : "新建技术立项单"}
          </Button>
        </div>
      </div>

      <EngineeringTrackBar
        profile={profile}
        activeTrack={activeTrack}
        onChangeTrack={handleTrackChange}
      />

      {error && (
        <div className="rounded-lg border border-red-300 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
          {error}
        </div>
      )}

      {lastBlocked && lastBlocked.missing_fields.length > 0 && (
        <div className="rounded-xl border-2 border-red-400 bg-red-50/90 p-3.5 text-xs text-red-900">
          <div className="mb-2 flex items-center gap-2 font-semibold text-red-700">
            <AlertTriangle className="size-4" />
            前置防呆拦截：单号 {lastBlocked.intake_no} 缺失 {lastBlocked.missing_fields.length} 项必填参数，已置为 BLOCKED_MISSING 并阻断下游选型！
          </div>
          <ul className="grid gap-1 sm:grid-cols-2">
            {lastBlocked.missing_fields.map((mf) => (
              <li key={mf.field} className="rounded bg-white/80 px-2 py-1">
                <strong>[{mf.category}] {mf.label}</strong>：{mf.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {showForm && (
        <div className="space-y-4 rounded-xl border bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2.5">
            <span className="text-sm font-semibold">五大类结构化技术输入表单</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setProjectName("40尺储能集装箱洁净气体消防示范项目");
                setSalesOppRef("OPP-2026-40FT-001");
                setPayload(DEMO_40FT_PAYLOAD);
              }}
            >
              <Sparkles className="mr-1.5 size-3.5 text-amber-500" />
              一键填入 40 尺集装箱标准示例
            </Button>
          </div>

          <div className="grid gap-3 md:grid-cols-3">
            <label className="space-y-1 text-xs">
              <span className="font-medium">项目名称 *</span>
              <input
                className="w-full rounded-md border px-2.5 py-1.5 text-xs"
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                placeholder="例如：XX 储能站 40尺集装箱消防成套"
              />
            </label>
            <label className="space-y-1 text-xs">
              <span className="font-medium">销售商机号</span>
              <input
                className="w-full rounded-md border px-2.5 py-1.5 text-xs"
                value={salesOppRef}
                onChange={(e) => setSalesOppRef(e.target.value)}
                placeholder="OPP-2026-XXXX"
              />
            </label>
            <label className="space-y-1 text-xs">
              <span className="font-medium">业务赛道 *</span>
              <select
                className="w-full rounded-md border bg-background px-2.5 py-1.5 text-xs"
                disabled={Boolean(profile?.track_locked)}
                value={formTrack}
                onChange={(e) => setFormTrack(e.target.value as BusinessTrack)}
              >
                <option value="EPC">EPC消防</option>
                <option value="STORAGE_CATL">储能-宁德</option>
                <option value="STORAGE_NON_CATL">储能-非宁德</option>
              </select>
            </label>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            {/* 1. 几何与环境 */}
            <div className="space-y-2 rounded-lg border p-3">
              <div className="text-xs font-semibold text-blue-700">1. 项目基础与几何参数</div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <input
                  className="rounded border px-2 py-1"
                  placeholder="集装箱尺寸（如 40尺高柜）*"
                  value={payload.geometry.container_size}
                  onChange={(e) =>
                    setPayload({ ...payload, geometry: { ...payload.geometry, container_size: e.target.value } })
                  }
                />
                <input
                  type="number"
                  className="rounded border px-2 py-1"
                  placeholder="防护区数量 *"
                  value={payload.geometry.zone_count}
                  onChange={(e) =>
                    setPayload({ ...payload, geometry: { ...payload.geometry, zone_count: Number(e.target.value) } })
                  }
                />
                <input
                  type="number"
                  step="0.1"
                  className="rounded border px-2 py-1"
                  placeholder="单区净容积 m³ *"
                  value={payload.geometry.zone_volume_m3 || ""}
                  onChange={(e) =>
                    setPayload({
                      ...payload,
                      geometry: { ...payload.geometry, zone_volume_m3: Number(e.target.value) },
                    })
                  }
                />
                <input
                  type="number"
                  className="rounded border px-2 py-1"
                  placeholder="海拔高度 m *"
                  value={payload.geometry.altitude_m ?? ""}
                  onChange={(e) =>
                    setPayload({
                      ...payload,
                      geometry: {
                        ...payload.geometry,
                        altitude_m: e.target.value === "" ? null : Number(e.target.value),
                      },
                    })
                  }
                />
                <input
                  className="rounded border px-2 py-1"
                  placeholder="环境温度（如 -20~55℃）*"
                  value={payload.geometry.ambient_temp_range}
                  onChange={(e) =>
                    setPayload({
                      ...payload,
                      geometry: { ...payload.geometry, ambient_temp_range: e.target.value },
                    })
                  }
                />
                <input
                  className="rounded border px-2 py-1"
                  placeholder="泄压口条件 *"
                  value={payload.geometry.vent_condition}
                  onChange={(e) =>
                    setPayload({ ...payload, geometry: { ...payload.geometry, vent_condition: e.target.value } })
                  }
                />
              </div>
            </div>

            {/* 2. 地域与合规 */}
            <div className="space-y-2 rounded-lg border p-3">
              <div className="text-xs font-semibold text-blue-700">2. 地域与合规要求</div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <input
                  className="rounded border px-2 py-1"
                  placeholder="落地国家/地区 *"
                  value={payload.compliance.country_region}
                  onChange={(e) =>
                    setPayload({
                      ...payload,
                      compliance: { ...payload.compliance, country_region: e.target.value },
                    })
                  }
                />
                <select
                  className="rounded border bg-background px-2 py-1"
                  value={payload.compliance.fire_standard}
                  onChange={(e) =>
                    setPayload({
                      ...payload,
                      compliance: { ...payload.compliance, fire_standard: e.target.value },
                    })
                  }
                >
                  <option value="">选择强制消防规范 *</option>
                  <option value="GB 50370">GB 50370</option>
                  <option value="NFPA 2001">NFPA 2001</option>
                  <option value="NFPA 855">NFPA 855</option>
                  <option value="EN 15004">EN 15004</option>
                </select>
              </div>
              <div className="flex flex-wrap gap-1.5 text-xs">
                <span className="text-muted-foreground">认证要求 *：</span>
                {["3C", "UL", "FM", "CE", "LPCB"].map((cert) => (
                  <button
                    key={cert}
                    type="button"
                    onClick={() =>
                      setPayload({
                        ...payload,
                        compliance: {
                          ...payload.compliance,
                          cert_requirements: toggleCsvItem(payload.compliance.cert_requirements, cert),
                        },
                      })
                    }
                    className={`rounded border px-2 py-0.5 ${
                      payload.compliance.cert_requirements.includes(cert)
                        ? "border-blue-600 bg-blue-50 text-blue-700"
                        : "bg-background"
                    }`}
                  >
                    {cert}
                  </button>
                ))}
              </div>
            </div>

            {/* 3. 业主与甲方要求 */}
            <div className="space-y-2 rounded-lg border p-3">
              <div className="text-xs font-semibold text-blue-700">3. 业主与甲方要求</div>
              <div className="flex flex-wrap gap-1.5 text-xs">
                <span className="text-muted-foreground">品牌短名单 *：</span>
                {["HONEYWELL", "SIEMENS", "JADEBIRD", "GST", "不限"].map((b) => (
                  <button
                    key={b}
                    type="button"
                    onClick={() =>
                      setPayload({
                        ...payload,
                        owner: {
                          ...payload.owner,
                          owner_shortlist: toggleCsvItem(payload.owner.owner_shortlist, b),
                        },
                      })
                    }
                    className={`rounded border px-2 py-0.5 ${
                      payload.owner.owner_shortlist.includes(b)
                        ? "border-blue-600 bg-blue-50 text-blue-700"
                        : "bg-background"
                    }`}
                  >
                    {b}
                  </button>
                ))}
              </div>
              <div className="grid grid-cols-3 gap-2 text-xs">
                <input
                  className="rounded border px-2 py-1"
                  placeholder="冗余等级 *"
                  value={payload.owner.redundancy_level}
                  onChange={(e) =>
                    setPayload({ ...payload, owner: { ...payload.owner, redundancy_level: e.target.value } })
                  }
                />
                <input
                  className="rounded border px-2 py-1"
                  placeholder="通讯协议 *"
                  value={payload.owner.comm_protocol}
                  onChange={(e) =>
                    setPayload({ ...payload, owner: { ...payload.owner, comm_protocol: e.target.value } })
                  }
                />
                <input
                  className="rounded border px-2 py-1"
                  placeholder="交付语言 *"
                  value={payload.owner.delivery_language}
                  onChange={(e) =>
                    setPayload({ ...payload, owner: { ...payload.owner, delivery_language: e.target.value } })
                  }
                />
              </div>
            </div>

            {/* 4 & 5. 物料与质量 */}
            <div className="space-y-2 rounded-lg border p-3">
              <div className="text-xs font-semibold text-blue-700">4. 品牌模块约束 & 5. 质量交付要求</div>
              <div className="flex flex-wrap gap-1.5 text-xs">
                <span className="text-muted-foreground">核心模块 *：</span>
                {["控制器", "探测器", "瓶组", "阀门", "手动按钮"].map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() =>
                      setPayload({
                        ...payload,
                        material: {
                          ...payload.material,
                          brand_modules: toggleCsvItem(payload.material.brand_modules, m),
                        },
                      })
                    }
                    className={`rounded border px-2 py-0.5 ${
                      payload.material.brand_modules.includes(m)
                        ? "border-blue-600 bg-blue-50 text-blue-700"
                        : "bg-background"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <input
                  className="rounded border px-2 py-1"
                  placeholder="FAT/SAT 验收深度 *"
                  value={payload.quality.fat_sat_level}
                  onChange={(e) =>
                    setPayload({ ...payload, quality: { ...payload.quality, fat_sat_level: e.target.value } })
                  }
                />
                <label className="flex items-center gap-1.5 rounded border px-2 py-1">
                  <input
                    type="checkbox"
                    checked={payload.material.prefer_existing_stock}
                    onChange={(e) =>
                      setPayload({
                        ...payload,
                        material: { ...payload.material, prefer_existing_stock: e.target.checked },
                      })
                    }
                  />
                  <span>优先消耗 PG16 现有库存</span>
                </label>
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-2">
            <Button variant="outline" size="sm" disabled={submitting} onClick={() => void handleCreate(false)}>
              保存并执行缺项校验
            </Button>
            <Button size="sm" disabled={submitting} onClick={() => void handleCreate(true)}>
              <Send className="mr-1.5 size-3.5" />
              保存并提交技术评审
            </Button>
          </div>
        </div>
      )}

      <div className="overflow-hidden rounded-xl border bg-card">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b bg-muted/40 text-muted-foreground">
              <tr>
                <th className="px-3 py-2">立项单号 / 项目</th>
                <th className="px-3 py-2">赛道 / 承接组</th>
                <th className="px-3 py-2">关键参数</th>
                <th className="px-3 py-2">状态</th>
                <th className="px-3 py-2">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {loading ? (
                <tr>
                  <td colSpan={5} className="px-3 py-6 text-center text-muted-foreground">
                    加载立项单中...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-3 py-6 text-center text-muted-foreground">
                    暂无当前赛道的商机技术立项单，可点击右上角「新建技术立项单」体验缺项拦截与 40 尺集装箱示例。
                  </td>
                </tr>
              ) : (
                items.map((it) => {
                  const st = STATUS_BADGE[it.status] ?? { label: it.status, cls: "bg-muted" };
                  return (
                    <tr key={it.id} className="hover:bg-muted/20">
                      <td className="px-3 py-2.5">
                        <div className="font-mono text-[11px] text-muted-foreground">{it.intake_no}</div>
                        <div className="font-medium text-foreground">{it.project_name}</div>
                        {it.sales_opp_ref && (
                          <div className="text-[11px] text-muted-foreground">商机：{it.sales_opp_ref}</div>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge variant="outline">{trackLabel(it.business_track)}</Badge>
                        <div className="mt-1 text-[11px] text-muted-foreground">{it.owner_group}</div>
                      </td>
                      <td className="px-3 py-2.5 text-[11px]">
                        <div>
                          {it.container_size || "未填"} · {it.zone_count}区 × {it.zone_volume_m3}m³ · 海拔 {it.altitude_m}m
                        </div>
                        <div className="text-muted-foreground">
                          {it.fire_standard || "未选标准"} · 认证：{it.cert_requirements.join("/") || "无"} · 协议：{it.comm_protocol || "未填"}
                        </div>
                        {it.missing_fields.length > 0 && (
                          <div className="mt-1 font-medium text-red-600">
                            缺失 {it.missing_fields.length} 项：{it.missing_fields.slice(0, 3).map((x) => x.label).join("、")}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <span className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium ${st.cls}`}>
                          {st.label}
                        </span>
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="flex flex-wrap gap-1.5">
                          {it.status === "DRAFT" && (
                            <Button size="sm" variant="outline" onClick={() => void handleReview(it.id, "SUBMIT")}>
                              提交评审
                            </Button>
                          )}
                          {(it.status === "REVIEWING" || it.status === "DRAFT") && (
                            <Button size="sm" variant="outline" onClick={() => void handleReview(it.id, "APPROVE")}>
                              <CheckCircle2 className="mr-1 size-3 text-emerald-600" />
                              通过
                            </Button>
                          )}
                          {it.status === "REVIEWING" && (
                            <Button size="sm" variant="outline" onClick={() => void handleReview(it.id, "RETURN")}>
                              <XCircle className="mr-1 size-3 text-rose-600" />
                              退回
                            </Button>
                          )}
                          {it.status === "APPROVED" && (
                            <Link to={`/engineering/selection-poc?intakeId=${it.id}`}>
                              <Button size="sm">去选型计算 →</Button>
                            </Link>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
