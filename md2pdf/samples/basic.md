# md2pdf 示例文档

这是一个**基础示例**，展示 md2pdf 支持的常用 Markdown 语法。

## 文本格式

支持 **加粗**、*斜体*、~~删除线~~、`行内代码` 等。

> 这是一段引用文字。
> 
> —— 鲁迅没说过这话

## 列表

无序列表：
- 苹果
- 香蕉
- 樱桃

有序列表：
1. 第一步
2. 第二步
3. 第三步

## 代码块

```python
def fibonacci(n: int) -> int:
    if n < 2:
        return n
    return fibonacci(n - 1) + fibonacci(n - 2)

print(fibonacci(10))
```

```javascript
const greet = (name) => {
    console.log(`Hello, ${name}!`);
};
greet('md2pdf');
```

## 表格

| 功能 | 支持 | 说明 |
|---|---|---|
| Markdown → PDF | ✅ | 通过 WeasyPrint 渲染 |
| Word → PDF | ✅ | 通过 XeLaTeX 渲染 |
| 自定义样式 | ✅ | 字体、边距、颜色 |
| 批量处理 | ✅ | ZIP 或文件夹 |

## 链接

- [md2pdf GitHub](https://github.com)
- [Pandoc 文档](https://pandoc.org)

---

**提示**：点击页面上方"应用样式并预览"按钮，可以实时看到不同样式的效果。
