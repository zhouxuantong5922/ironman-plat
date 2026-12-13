import { useQuery } from "@tanstack/react-query";

export default function App() {
  const { data, isLoading } = useQuery({
    queryKey: ["health"],
    queryFn: async () => (await fetch("/api/health")).json(),
  });

  return (
    <main style={{ padding: "2rem", fontFamily: "system-ui, sans-serif" }}>
      <h1>企业统一数智平台（标准前后端分离骨架）</h1>
      <p>后端健康状态：{isLoading ? "检测中..." : JSON.stringify(data)}</p>
      <p>待迁移业务页面已归档至 <code>web/src/legacy-pages/</code>。</p>
    </main>
  );
}
