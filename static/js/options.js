/* options.js：字体 / 字号 / 边距等选项数据，以及默认样式。 */
window.OPTIONS = {
    font_family: [
        { value: '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC", sans-serif', label: '微软雅黑 / 苹方（黑体）', probe: '思源黑体 / Source Han Sans' },
        { value: '"Times New Roman", "SimSun", "Noto Serif CJK SC", "Source Han Serif SC", serif', label: '宋体 / Times（衬线）', probe: '思源宋体 / Source Han Serif' },
        { value: '"KaiTi", "STKaiti", "Kaiti SC", serif', label: '楷体 KaiTi', probe: '楷体 / KaiTi' },
        { value: '"FangSong", "STFangsong", serif', label: '仿宋 FangSong', probe: '仿宋 / FangSong' },
        { value: '"PingFang SC", "Helvetica Neue", "Helvetica", "Arial", sans-serif', label: 'PingFang / Helvetica' },
        { value: '"Georgia", "Noto Serif CJK SC", serif', label: 'Georgia' },
        { value: '"LiSu", "STLiSu", serif', label: '隶书 LiSu', probe: '隶书 / LiSu' },
        { value: '"Cascadia Mono", "Consolas", monospace', label: '等宽字体' }
    ],
    font_size: [
        { value: '9pt', label: '9 pt' }, { value: '10pt', label: '10 pt' },
        { value: '10.5pt', label: '10.5 pt（论文常用）' }, { value: '11pt', label: '11 pt' },
        { value: '11.5pt', label: '11.5 pt' }, { value: '12pt', label: '12 pt（默认）' },
        { value: '13pt', label: '13 pt' }, { value: '14pt', label: '14 pt' }
    ],
    page_margin: [
        { value: '3.0cm', label: '3.0 cm（宽松）' }, { value: '2.54cm', label: '2.54 cm（标准）' },
        { value: '2.2cm', label: '2.2 cm' }, { value: '2.0cm', label: '2.0 cm' },
        { value: '1.8cm', label: '1.8 cm' }, { value: '1.5cm', label: '1.5 cm（紧凑）' }
    ],
    text_align: [
        { value: 'justify', label: '两端对齐' }, { value: 'left', label: '左对齐' },
        { value: 'center', label: '居中' }, { value: 'right', label: '右对齐' }
    ],
    line_height: [
        { value: '1.3', label: '1.3（紧凑）' }, { value: '1.5', label: '1.5' },
        { value: '1.6', label: '1.6' }, { value: '1.75', label: '1.75（默认）' },
        { value: '1.8', label: '1.8' }, { value: '2.0', label: '2.0（双倍）' }
    ]
};

// 提交后端的样式字段（与 md2pdf/config.py DEFAULT_STYLE 对应）
window.STYLE_FIELDS = {
    select: ['font_family', 'font_size', 'page_margin', 'line_height', 'text_align', 'code_theme', 'page_number_format'],
    text: ['header_text', 'footer_text', 'watermark_text'],
    range: ['watermark_opacity', 'watermark_angle'],
    check: ['auto_toc', 'h1_page_break', 'code_line_numbers', 'code_wrap', 'show_page_number', 'merge_into_single'],
    color: ['text_color', 'heading_color', 'link_color']
};

window.DEFAULT_STYLE = {
    theme: 'classic',
    font_family: '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC", sans-serif',
    font_size: '12pt', page_margin: '2.54cm', line_height: '1.75',
    text_align: 'justify', code_theme: 'github',
    text_color: '#1f2328', heading_color: '#11161c', link_color: '#1d4ed8',
    auto_toc: false, h1_page_break: false, code_line_numbers: false, code_wrap: true,
    show_page_number: true, merge_into_single: false,
    watermark_text: '', watermark_opacity: 0.08, watermark_angle: -30,
    page_number_format: '{page} / {total}', header_text: '', footer_text: ''
};
