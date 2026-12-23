# 高级示例：长文档 + 复杂排版

## 第一章：引言

这是一份**模拟的长文档**，用于演示 md2pdf 在处理真实使用场景时的表现。

### 1.1 背景

学术论文、技术文档与合同方案对排版有同样的要求：公式要清晰、代码要可读、宽表格不能溢出页面、跨页时表头要重复。md2pdf 把这些当作可验收的质量判据。

### 1.2 目标

Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat.

## 第二章：技术方案

### 2.1 渲染链路

```
[浏览器] --上传/粘贴--> [Flask] --> [任务队列（并发上限）]
                                        |
                                        +--> [Chromium 无头打印] --PDF--> ZIP / 合并 / 水印
                                        |
                                        +--> [LibreOffice] --PDF (Word 文档)
```

### 2.2 质量判据

| 判据 | 验收方式 | 说明 |
|---|---|---|
| 公式矢量渲染 | PDF 文本不含 `$` / `\frac` 残留 | 离线 KaTeX，公式区不跨页截断 |
| 代码高亮 | 多色文本 + 行号可选 | Pygments 12 套主题，浅色 6 / 深色 6 |
| 宽表格 | A4 宽度内不溢出 | 跨页自动重复表头 |
| 分页控制 | 标题不孤立页尾 | 图片、代码块不被切断，H1 分页可选 |
| 页眉页脚 | 页码逐页正确 | 文字 + 当前页 / 总页数 |

## 第三章：公式与代码

### 3.1 数学公式

行内公式：当 $x \to 0$ 时 $\sin x \sim x$。

块级公式（矩阵）：

$$
A = \begin{pmatrix}
a_{11} & a_{12} & a_{13} \\
a_{21} & a_{22} & a_{23} \\
a_{31} & a_{32} & a_{33}
\end{pmatrix}, \qquad
\det(A) = \sum_{\sigma \in S_3} \operatorname{sgn}(\sigma)
\prod_{i=1}^{3} a_{i,\sigma(i)}
$$

### 3.2 Python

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

### 3.3 SQL

```sql
SELECT u.name, COUNT(c.id) AS post_count
FROM users u
LEFT JOIN posts c ON c.author_id = u.id
WHERE u.created_at > '2024-01-01'
GROUP BY u.id
ORDER BY post_count DESC
LIMIT 10;
```

### 3.4 Bash

```bash
# 一键启动 md2pdf
docker-compose up -d
sleep 3
open http://localhost:8000
```

## 第四章：常见问题

> **Q: 支持哪些 Markdown 扩展？**
>
> A: 支持 GFM（GitHub Flavored Markdown），包括表格、任务列表、删除线等；数学公式使用 KaTeX。

> **Q: 转换速度慢怎么办？**
>
> A: 1) 拆分超大文件 2) 减少高分辨率图片 3) 适当调高并发上限（MD2PDF_MAX_CONCURRENT）。

> **Q: 支持自定义模板吗？**
>
> A: 支持。5 套内置模板可微调字体、字号、边距与颜色；模板配置以 JSON 落盘到 `user_templates/` 复用。

## 第五章：结语

Sed ut perspiciatis unde omnis iste natus error sit voluptatem accusantium doloremque laudantium, totam rem aperiam, eaque ipsa quae ab illo inventore veritatis et quasi architecto beatae vitae dicta sunt explicabo.

---

*文档结束。共演示了：标题层级、列表、引用、表格、数学公式、多种代码块、链接、强调。*
