# 技术交底书与润色

由当前 Agent 撰写、审校和润色中文发明专利研发技术交底书，使用随包工具检索 HimmPat、生成四章 Word 和可编辑附图。模型沿用宿主 Agent 的配置。

## 📦 迁移

将整个 `patent-disclosure-writing` 文件夹复制到目标 Agent 的技能目录，或在对话中让 Agent 读取其中的 [SKILL.md](SKILL.md)。保留目录结构。手动调用时可在支持该语法的宿主使用 `$patent-disclosure-writing`。

## 🧰 Windows 本地依赖

- **Python 3.10+**。在干净的虚拟环境中安装 [Python 依赖](scripts/requirements.txt)。其中 python-docx 和 lxml 处理 Word，python-pptx、pdfplumber 和 pypdf 读取项目材料，latex2mathml 生成可编辑公式，Pillow 和 Playwright 负责附图渲染。
- **本地 Chromium**。可使用 Playwright 的 Chromium，或本机可由 Playwright 启动的 Chrome 或 Edge。
- **中文字体**。建议安装宋体或兼容字体，用于 Word 版式。附图可使用微软雅黑、苹方或 Noto Sans CJK。Pillow 可通过环境变量 `PATENT_DISCLOSURE_FONT` 指定本地中文字体文件的完整路径。
- **Node.js 与公司网络**。默认检索需要本机 Node.js 和可访问 HimmPat 的公司网络。客户端在技能包内。Draw.io 和 Mermaid 静态资源在本地使用。

在技能目录打开 Windows PowerShell 后执行以下命令。如果使用虚拟环境，将第一行的 `python.exe` 换成虚拟环境解释器的完整路径。

```powershell
$pythonExe = 'python.exe'
& $pythonExe -m pip install -r '.\scripts\requirements.txt'
& $pythonExe -m playwright install chromium
& $pythonExe '.\scripts\disclosure_tool.py' --help
```

## ✍️ 使用示例

- 「用我的发明构想和项目里的详细设计资料生成技术交底书，交付 Word 和可编辑附图。」
- 「扫描当前项目目录，生成一份技术交底书。」
- 「润色这份现有的四章交底书，保留术语和原有格式。」
- 「根据这项构想生成技术交底书，跳过 HimmPat 检索。」

成文默认使用 HimmPat 检索，并在导出后执行完整的润色流程。使用 [技能入口](SKILL.md#windows-powershell)中的 PowerShell 初始化，再按[成文与审校](references/writing.md)和[润色工作流](references/polish.md)操作。

## 📄 成品与附图

交付润色版 Word 和导出回执中的附图目录。优先由 Draw.io 生成可编辑 `.drawio` 和嵌入 Word 的 PNG。遇到渲染错误时，单张图依次尝试 Mermaid 和 Pillow。附图目录保留可编辑 `.mmd`，渲染或技术复核事项见随附的 `diagnostics.json`。同名文件自动增加编号，仍有复核事项的稿件带 `_审阅稿`。

输出目录中的 `.patent_disclosure_work` 保存本次资料、已校验阶段和本地渲染缓存，重用同一输入可续跑。迁移技能时只复制技能包本身。第三方资源的许可和版本见[许可说明](assets/licenses/NOTICE.md)。
