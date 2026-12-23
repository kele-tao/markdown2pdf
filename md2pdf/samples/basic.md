# md2pdf 示例文档

这是一个**基础示例**，展示 md2pdf 支持的常用 Markdown 语法。

## 文本格式

支持 **加粗**、*斜体*、~~删除线~~、`行内代码` 等。

> 这是一段引用文字。
>
> —— 用来测试引用块的排版效果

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

## 公式

行内公式：质能方程 $E = mc^2$，勾股定理 $a^2 + b^2 = c^2$。

块级公式：

$$
\int_{0}^{\infty} e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}
$$

## 表格

| 功能 | 支持 | 说明 |
|---|---|---|
| Markdown → PDF | ✅ | 无头 Chromium 打印，公式与代码高亮矢量渲染 |
| Word → PDF | ✅ | LibreOffice 无头转换，保留版式 |
| 排版模板 | ✅ | 5 套内置模板，可微调字体、边距、页眉页脚 |
| 批量处理 | ✅ | ZIP、文件夹或直接多选文件 |

## 链接

- [md2pdf GitHub](https://github.com)
- [KaTeX 文档](https://katex.org)

---

**提示**：点击页面上方"应用样式并预览"按钮，可以实时看到不同样式的效果。
