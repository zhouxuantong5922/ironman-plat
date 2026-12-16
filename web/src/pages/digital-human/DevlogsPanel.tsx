import { AlertCircle, BookOpen, Search } from "lucide-react";
import { useState } from "react";
import { useFdeDevlogsQuery } from "../../api/fde";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";

export function DevlogsPanel() {
  const [searchInput, setSearchInput] = useState("");
  const [query, setQuery] = useState("");
  const [expandedFile, setExpandedFile] = useState<string | null>(null);

  const { data, isLoading, isError, error, refetch } =
    useFdeDevlogsQuery(query);

  const handleSearch = () => {
    setQuery(searchInput.trim());
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Input
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") handleSearch();
          }}
          placeholder="搜索研发日志关键词（如 MRP、应收、同步、毛利）..."
          className="h-8 max-w-sm text-xs"
        />
        <Button size="sm" variant="secondary" onClick={handleSearch}>
          <Search className="size-3.5" />
          检索日志
        </Button>
        {data && (
          <Badge variant="outline" data-size="sm">
            共 {data.total} 篇按日研发日志
          </Badge>
        )}
      </div>

      {isLoading && !data ? (
        <div className="flex flex-col gap-3">
          <Skeleton className="h-24 w-full rounded-xl" />
          <Skeleton className="h-24 w-full rounded-xl" />
        </div>
      ) : isError ? (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertTitle>开发日志加载失败</AlertTitle>
          <AlertDescription className="flex items-center justify-between">
            <span>{error instanceof Error ? error.message : "未知错误"}</span>
            <Button size="xs" variant="outline" onClick={() => void refetch()}>
              重试
            </Button>
          </AlertDescription>
        </Alert>
      ) : !data || data.data.length === 0 ? (
        <Card size="sm">
          <CardContent className="py-10 text-center text-xs text-muted-foreground">
            未找到匹配的研发日志记录。
          </CardContent>
        </Card>
      ) : (
        <div className="flex flex-col gap-3">
          {data.data.map((log) => {
            const isExpanded = expandedFile === log.file_name;
            return (
              <Card key={log.file_name} size="sm">
                <CardHeader className="flex-row items-start justify-between gap-2">
                  <div className="flex flex-col gap-1">
                    <CardTitle className="flex flex-wrap items-center gap-2 text-sm">
                      <BookOpen className="size-4 text-primary" />
                      <span>{log.title}</span>
                      <Badge variant="secondary" data-size="sm" className="font-mono">
                        {log.date}
                      </Badge>
                      <Badge variant="outline" data-size="sm">
                        {log.requirement_count} 项记录
                      </Badge>
                    </CardTitle>
                    <CardDescription className="text-xs">
                      {log.summary || log.relative_path}
                    </CardDescription>
                  </div>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      setExpandedFile(isExpanded ? null : log.file_name)
                    }
                  >
                    {isExpanded ? "收起全文" : "展开全文"}
                  </Button>
                </CardHeader>
                {isExpanded && (
                  <CardContent>
                    <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-lg border bg-muted/30 p-3 font-mono text-xs leading-relaxed">
                      {log.content}
                    </pre>
                  </CardContent>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
