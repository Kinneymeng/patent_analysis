# 技术交底书与润色

由当前 Agent 撰写并审校中文发明专利研发技术交底书，使用随包 Python 工具生成 Word、渲染可编辑附图和保留旧稿版式。模型沿用宿主 Agent 的配置。

## 📦 迁移

将整个 `patent-disclosure-writing` 文件夹复制到目标 Agent 的技能目录，或在对话中让 Agent 读取其中的 [SKILL.md](SKILL.md)。保留目录结构。手动调用时可在支持该语法的宿主使用 `$patent-disclosure-writing`。

## 🧰 本地依赖

- **Python 3.10+**。在干净的虚拟环境中安装 [Python 依赖](scripts/requirements.txt)。其中 python-docx 和 lxml 处理 Word，python-pptx、pdfplumber 和 pypdf 读取项目材料，latex2mathml 生成可编辑公式，Pillow 和 Playwright 负责附图渲染。
- **本地 Chromium**。建议安装 Playwright 的 Chromium。也可使用本机可由 Playwright 启动的 Chrome 或 Edge。Linux 缺浏览器系统库时，按 Playwright 的提示安装这些库。
- **中文字体**。建议安装宋体或兼容字体，用于 Word 版式。附图可使用微软雅黑、苹方或 Noto Sans CJK。Pillow 可通过环境变量 `PATENT_DISCLOSURE_FONT` 指定本地中文字体文件的完整路径。
- **公开查新所需的网络**。仅在明确要求查新时访问国知局公开站点。依赖安装完成后，已随包提供的 Draw.io 和 Mermaid 静态资源均在本地使用。

在 Skill 根目录打开终端后执行以下命令。可先激活自己的 Python 虚拟环境。

```text
python -m pip install -r scripts/requirements.txt
python -m playwright install chromium
python scripts/disclosure_tool.py --help
```

## ✍️ 使用示例

- 「用我的发明构想和项目里的详细设计资料生成技术交底书，交付 Word 和可编辑附图。」
- 「扫描这个项目目录，生成一份技术交底书，再润色生成的 DOCX。」
- 「润色这份现有交底书，保留术语和原有格式。」
- 「为这项交底书做国知局公开查新，再继续成文。」仅这个请求会启用查新。

正常流程自动采用推荐方向并继续生成。脚本可以用完整路径从任意工作目录调用，成文和润色的文件接口分别见[成文与审校](references/writing.md)与[润色工作流](references/polish.md)。

## 📄 成品与附图

交付 Word 和同名附图目录。优先由 Draw.io 生成可编辑 `.drawio` 和嵌入 Word 的 PNG。遇到渲染错误时，单张图依次尝试 Mermaid 和 Pillow。附图目录保留可编辑 `.mmd`，渲染或技术复核事项见随附的 `diagnostics.json`。同名文件自动增加编号，仍有复核事项的稿件带 `_审阅稿`。

输出目录中的 `.patent_disclosure_work` 保存本次资料、已校验阶段和本地渲染缓存，重用同一输入可续跑。迁移技能时只复制技能包本身。第三方资源的许可和版本见[许可说明](assets/licenses/NOTICE.md)。
