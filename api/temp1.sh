python3 - << 'EOF'
from pathlib import Path

p = Path("app/services/ai_hub_service.py")
s = p.read_text(encoding="utf-8")

old_ollama = """                async with httpx.AsyncClient(trust_env=False, timeout=stream_timeout) as client:
                    async with client.stream(
                        "POST",
                        f"{base_url}/api/chat",
                        json=payload,
                    ) as resp:
                        if resp.status_code == 400 and include_think:
                            continue
                        resp.raise_for_status()
                        async for line in resp.aiter_lines():
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                chunk = json.loads(line)
                            except ValueError:
                                continue
                            msg = chunk.get("message") or {}
                            thinking_part = str(msg.get("thinking") or "")
                            content_part = str(msg.get("content") or "")
                            if thinking_part:
                                yield ("reasoning", thinking_part)
                            if content_part:
                                yield ("delta", content_part)
                            if chunk.get("done"):
                                break"""

new_ollama = """                async with (
                    httpx.AsyncClient(trust_env=False, timeout=stream_timeout) as client,
                    client.stream(
                        "POST",
                        f"{base_url}/api/chat",
                        json=payload,
                    ) as resp,
                ):
                    if resp.status_code == 400 and include_think:
                        continue
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except ValueError:
                            continue
                        msg = chunk.get("message") or {}
                        thinking_part = str(msg.get("thinking") or "")
                        content_part = str(msg.get("content") or "")
                        if thinking_part:
                            yield ("reasoning", thinking_part)
                        if content_part:
                            yield ("delta", content_part)
                        if chunk.get("done"):
                            break"""

old_oai = """            async with httpx.AsyncClient(trust_env=False, timeout=stream_timeout) as client:
                async with client.stream(
                    "POST",
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=req_payload,
                ) as resp:
                    if resp.status_code != 200:
                        err_body = (await resp.aread()).decode("utf-8", errors="ignore")[:240]
                        yield ("error", f"（{pkey} 流式调用 HTTP {resp.status_code}：{err_body}）")
                        return
                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except ValueError:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        reasoning_part = str(delta.get("reasoning_content") or "")
                        content_part = str(delta.get("content") or "")
                        if reasoning_part:
                            yield ("reasoning", reasoning_part)
                        if content_part:
                            yield ("delta", content_part)"""

new_oai = """            async with (
                httpx.AsyncClient(trust_env=False, timeout=stream_timeout) as client,
                client.stream(
                    "POST",
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=req_payload,
                ) as resp,
            ):
                if resp.status_code != 200:
                    err_body = (await resp.aread()).decode("utf-8", errors="ignore")[:240]
                    yield ("error", f"（{pkey} 流式调用 HTTP {resp.status_code}：{err_body}）")
                    return
                async for raw_line in resp.aiter_lines():
                    line = raw_line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except ValueError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    reasoning_part = str(delta.get("reasoning_content") or "")
                    content_part = str(delta.get("content") or "")
                    if reasoning_part:
                        yield ("reasoning", reasoning_part)
                    if content_part:
                        yield ("delta", content_part)"""

assert old_ollama in s and old_oai in s, "未匹配到目标代码块"
p.write_text(s.replace(old_ollama, new_ollama, 1).replace(old_oai, new_oai, 1), encoding="utf-8")
print("OK")
EOF

uv run ruff check . && cd ../web && pnpm build && cd .. && bash scripts/dev_release_pack.sh v1.2.2
