/* 选项数据：字体/字号/边距 + 预设主题 */
window.OPTIONS = {
    font_family: [
        { value: '"Times New Roman", "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", serif', label: 'Times New Roman / 宋体', probe: '思源宋体 / Source Han Serif' },
        { value: '"Helvetica", "Arial", "Noto Sans CJK SC", "Source Han Sans SC", "Heiti SC", sans-serif', label: 'Helvetica / 黑体', probe: '思源黑体 / Source Han Sans' },
        { value: '"KaiTi", "STKaiti", serif', label: 'KaiTi / 楷体', probe: '楷体 / KaiTi' },
        { value: '"FangSong", "STFangsong", serif', label: 'FangSong / 仿宋', probe: '仿宋 / FangSong' },
        { value: '"LiSu", "STLiSu", serif', label: 'LiSu / 隶书', probe: '隶书 / LiSu' },
        { value: '"Microsoft YaHei", "微软雅黑", sans-serif', label: 'Microsoft YaHei / 微软雅黑', probe: '微软雅黑 / Microsoft YaHei' },
        { value: '"Georgia", serif', label: 'Georgia' },
        { value: '"Garamond", serif', label: 'Garamond' },
        { value: '"Courier New", monospace', label: 'Courier New (monospace)' },
    ],
    font_size: [
        { value: '9pt',  label: '9 pt' },
        { value: '10pt', label: '10 pt' },
        { value: '10.5pt', label: '10.5 pt' },
        { value: '11pt', label: '11 pt' },
        { value: '12pt', label: '12 pt (default)' },
        { value: '13pt', label: '13 pt' },
        { value: '14pt', label: '14 pt' },
    ],
    page_margin: [
        { value: '3.0cm', label: '3.0 cm (wide)' },
        { value: '2.54cm', label: '2.54 cm (standard)' },
        { value: '2.2cm', label: '2.2 cm' },
        { value: '2.0cm', label: '2.0 cm' },
        { value: '1.8cm', label: '1.8 cm' },
        { value: '1.5cm', label: '1.5 cm (narrow)' },
        { value: '1.2cm', label: '1.2 cm' },
    ],
    text_align: [
        { value: 'justify', label: 'Justify' },
        { value: 'left',    label: 'Left' },
        { value: 'center',  label: 'Center' },
        { value: 'right',   label: 'Right' },
    ],
    line_height: [
        { value: '1.3',  label: '1.3' },
        { value: '1.5',  label: '1.5' },
        { value: '1.6',  label: '1.6' },
        { value: '1.75', label: '1.75 (default)' },
        { value: '1.8',  label: '1.8' },
        { value: '2.0',  label: '2.0' },
        { value: '2.2',  label: '2.2' },
    ],
    code_theme: [
        { value: 'kate',       label: 'Kate' },
        { value: 'pygments',   label: 'Pygments' },
        { value: 'tango',      label: 'Tango' },
        { value: 'espresso',   label: 'Espresso' },
        { value: 'zenburn',    label: 'Zenburn' },
        { value: 'monochrome', label: 'Monochrome' },
        { value: 'breezedark', label: 'Breeze Dark' },
        { value: 'haddock',    label: 'Haddock' },
    ],
};

// ===== 预设主题：一键应用专业排版 =====
window.PRESETS = {
    default: {
        name: 'default', label_zh: '默认', label_en: 'Default',
        font_family: '"Times New Roman", "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", serif',
        font_size: '12pt', page_margin: '2.54cm', text_align: 'justify',
        line_height: '1.75', text_color: '#333333', heading_color: '#000000',
        link_color: '#0d6efd', code_theme: 'kate',
    },
    academic: {
        name: 'academic', label_zh: '学术论文', label_en: 'Academic',
        font_family: '"Times New Roman", "Noto Serif CJK SC", "Source Han Serif SC", serif',
        font_size: '10.5pt', page_margin: '2.5cm', text_align: 'justify',
        line_height: '1.5', text_color: '#000000', heading_color: '#1a1a1a',
        link_color: '#1e40af', code_theme: 'pygments',
    },
    modern: {
        name: 'modern', label_zh: '现代简洁', label_en: 'Modern',
        font_family: '"Helvetica", "Arial", "Noto Sans CJK SC", "Source Han Sans SC", sans-serif',
        font_size: '11pt', page_margin: '2.0cm', text_align: 'left',
        line_height: '1.6', text_color: '#1f2937', heading_color: '#111827',
        link_color: '#2563eb', code_theme: 'tango',
    },
    elegant: {
        name: 'elegant', label_zh: '优雅书卷', label_en: 'Elegant',
        font_family: '"Garamond", "Noto Serif CJK SC", "Source Han Serif SC", serif',
        font_size: '12pt', page_margin: '2.5cm', text_align: 'justify',
        line_height: '1.7', text_color: '#2c2c2c', heading_color: '#1e3a8a',
        link_color: '#7c2d12', code_theme: 'monochrome',
    },
};

// 默认值
window.DEFAULTS = {
    font_family: '"Times New Roman", "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", serif',
    font_size: '12pt',
    page_margin: '2.54cm',
    text_align: 'justify',
    line_height: '1.75',
    code_theme: 'kate',
    text_color: '#333333',
    heading_color: '#000000',
    link_color: '#0d6efd',
};
