# 高级示例：长文档 + 复杂排版

## 第一章：引言

这是一份**模拟的长文档**，用于演示 md2pdf 在处理真实使用场景时的表现。

### 1.1 背景

Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat.

### 1.2 目标

Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id est laborum.

## 第二章：技术方案

### 2.1 架构图（文字描述）

```
[客户端] --HTTP--> [Flask] --spawn--> [转换线程]
                       |
                       +--> [Pandoc] --HTML--> [WeasyPrint] --PDF
                       |
                       +--> [XeLaTeX] --PDF (for Word)
```

### 2.2 性能指标

| 指标 | 数值 | 说明 |
|---|---|---|
| 单文件转换 | < 2s | 10KB Markdown |
| 批量 50 文件 | < 60s | 包含图片 |
| 内存峰值 | ~500MB | WeasyPrint 单次 |
| 任务保留 | 24h | 自动清理 |

## 第三章：代码示例

### Python

```python
import asyncio
from typing import List

async def process_files(files: List[str]) -> None:
    """并发处理文件列表。"""
    tasks = [convert_one(f) for f in files]
    await asyncio.gather(*tasks)

async def convert_one(path: str) -> None:
    # 实际转换逻辑
    print(f"Converting {path}")
    await asyncio.sleep(0.1)
```

### SQL

```sql
SELECT u.name, COUNT(c.id) AS post_count
FROM users u
LEFT JOIN posts c ON c.author_id = u.id
WHERE u.created_at > '2024-01-01'
GROUP BY u.id
ORDER BY post_count DESC
LIMIT 10;
```

### Bash

```bash
# 一键启动 md2pdf
docker-compose up -d
sleep 3
open http://localhost:8000
```

## 第四章：常见问题

> **Q: 支持哪些 Markdown 扩展？**
> 
> A: 支持 GFM（GitHub Flavored Markdown），包括表格、任务列表、删除线等。

> **Q: 转换速度慢怎么办？**
> 
> A: 1) 拆分大文件 2) 减少高分辨率图片 3) 升级服务器配置

> **Q: 支持自定义 CSS 吗？**
> 
> A: 当前版本通过预设选项配置，未来会支持上传自定义 CSS。

## 第五章：结语

Sed ut perspiciatis unde omnis iste natus error sit voluptatem accusantium doloremque laudantium, totam rem aperiam, eaque ipsa quae ab illo inventore veritatis et quasi architecto beatae vitae dicta sunt explicabo.

---

*文档结束。共演示了：标题层级、列表、引用、表格、多种代码块、链接、强调。*
