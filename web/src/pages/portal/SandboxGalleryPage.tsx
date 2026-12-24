import { FlaskConical, Plus, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";

interface SandboxDemoItem {
  readonly id: string;
  readonly name: string;
  readonly targetDomain: string;
  readonly owner: string;
  readonly score: number;
  readonly stage: string;
}

const INITIAL_DEMOS: readonly SandboxDemoItem[] = [
  {
    id: "SB-01",
    name: "备件寿命预测小工具",
    targetDomain: "3. 采购域 / 仓储库存",
    owner: "FDE 试点组",
    score: 74,
    stage: "沙盒验证中（未满 80 分暂不入主菜单）",
  },
  {
    id: "SB-02",
    name: "投标资质自动核验助手",
    targetDomain: "1. 销售域 / 销售订单",
    owner: "营销关键用户",
    score: 86,
    stage: "双轨验收达标 · 待排期晋升",
  },
];

export default function SandboxGalleryPage() {
  const [demos, setDemos] = useState<readonly SandboxDemoItem[]>(INITIAL_DEMOS);
  const [nameInput, setNameInput] = useState("");
  const [domainInput, setDomainInput] = useState("3. 采购域");

  const handleAdd = () => {
    const trimmed = nameInput.trim();
    if (!trimmed) return;
    setDemos((prev) => [
      {
        id: `SB-0${prev.length + 1}`,
        name: trimmed,
        targetDomain: domainInput,
        owner: "FDE / 业务关键用户",
        score: 65,
        stage: "新登记沙盒试用（左侧 8 大正式业务域保持整洁）",
      },
      ...prev,
    ]);
    setNameInput("");
  };

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-bold tracking-tight">
            新 Demo 孵化沙盒画廊（菜单防乱排机制）
          </h1>
          <Badge className="bg-purple-600 text-white" data-size="sm">
            孵化沙盒 · ≥80 分准入制
          </Badge>
        </div>
        <p className="text-xs text-muted-foreground">
          治理红线：任何未经真实业务验证（≥5 人高频使用、单次省时 &gt;10 分钟、验收评分 ≥80 分）的新想法或原型，一律集中在此沙盒画廊试用，严禁直接塞入左侧 8 大正式业务域。
        </p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-purple-200 bg-purple-50/70 p-4 text-xs dark:border-purple-900 dark:bg-purple-950/25">
        <div className="flex items-center gap-2 font-semibold text-purple-900 dark:text-purple-200">
          <ShieldCheck className="size-4 shrink-0" />
          <span>登记新业务原型到沙盒（不污染左侧主业务菜单）：</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            placeholder="输入新原型/小工具名称…"
            className="h-8 w-52 bg-background text-xs"
          />
          <select
            value={domainInput}
            onChange={(e) => setDomainInput(e.target.value)}
            aria-label="拟归属业务域"
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
          >
            <option value="1. 销售域">拟归属：1. 销售域</option>
            <option value="2. 工程技术域">拟归属：2. 工程技术域</option>
            <option value="3. 采购域">拟归属：3. 采购域</option>
            <option value="4. 项目域">拟归属：4. 项目域</option>
            <option value="5. 生产制造与质量域">拟归属：5. 生产制造与质量域</option>
            <option value="6. 财务与合规风控域">拟归属：6. 财务与合规风控域</option>
            <option value="7. 工程文控与密级知识域">拟归属：7. 工程文控与密级知识域</option>
          </select>
          <Button size="sm" onClick={handleAdd}>
            <Plus className="size-3.5" />
            挂载至沙盒
          </Button>
          <Button size="sm" variant="outline" render={<Link to="/lab/fde-tasks" />}>
            前往 FDE 研发任务台
          </Button>
        </div>
      </div>

      <div className="grid gap-3.5 sm:grid-cols-2 xl:grid-cols-3">
        {demos.map((d) => (
          <Card key={d.id} size="sm">
            <CardHeader className="pb-2">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <div className="flex size-8 items-center justify-center rounded-lg bg-purple-100 text-purple-700 dark:bg-purple-950 dark:text-purple-300">
                    <FlaskConical className="size-4" />
                  </div>
                  <div>
                    <CardTitle className="text-sm">{d.name}</CardTitle>
                    <div className="font-mono text-[11px] text-muted-foreground">
                      {d.id} · {d.owner}
                    </div>
                  </div>
                </div>
                <Badge
                  variant="outline"
                  className={
                    d.score >= 80
                      ? "border-emerald-300 bg-emerald-50 text-emerald-700"
                      : "border-purple-300 bg-purple-50 text-purple-700"
                  }
                >
                  验收评分 {d.score} 分
                </Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-1 text-xs text-muted-foreground">
              <div>
                拟转正归属域：<strong className="text-foreground">{d.targetDomain}</strong>
              </div>
              <div>当前状态：{d.stage}</div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
