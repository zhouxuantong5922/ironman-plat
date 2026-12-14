import { ArrowLeft, Construction } from "lucide-react";
import { Link, useLocation } from "react-router";
import { PORTAL_NAV_ITEMS } from "../layouts/AppLayout";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "#components/ui/empty";

interface ComingSoonPageProps {
  title?: string;
  description?: string;
  legacyDir?: string;
}

export default function ComingSoonPage({
  title,
  description,
  legacyDir,
}: ComingSoonPageProps) {
  const { pathname } = useLocation();
  const matchedNav = PORTAL_NAV_ITEMS.find((item) => item.path === pathname);

  const resolvedTitle = title ?? matchedNav?.label ?? "业务模块";
  const resolvedDesc =
    description ??
    matchedNav?.description ??
    "该模块正在按标准前后端分离架构迁移至 FastAPI + React 19。";
  const resolvedLegacyDir = legacyDir ?? matchedNav?.legacyDir;

  return (
    <div className="flex flex-1 items-center justify-center py-12">
      <Empty className="max-w-lg border border-dashed border-border bg-card/60 py-14">
        <EmptyHeader>
          <EmptyMedia variant="icon" className="size-11 rounded-xl">
            <Construction className="size-5 text-primary" />
          </EmptyMedia>
          <div className="flex items-center gap-2">
            <EmptyTitle className="text-base font-semibold">
              {resolvedTitle}
            </EmptyTitle>
            <Badge variant="secondary" data-size="sm">
              迁移建设中
            </Badge>
          </div>
          <EmptyDescription>{resolvedDesc}</EmptyDescription>
        </EmptyHeader>

        <EmptyContent className="gap-3">
          <div className="rounded-lg bg-muted/70 px-3 py-2 font-mono text-xs text-muted-foreground">
            路由：<code>{pathname}</code>
            {resolvedLegacyDir && (
              <>
                {" · "}参考源：<code>{resolvedLegacyDir}</code>
              </>
            )}
          </div>
          <Button variant="outline" size="sm" render={<Link to="/" />}>
            <ArrowLeft className="size-3.5" />
            返回工作台首页
          </Button>
        </EmptyContent>
      </Empty>
    </div>
  );
}
