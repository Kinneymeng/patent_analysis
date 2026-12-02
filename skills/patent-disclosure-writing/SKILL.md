---
name: patent-disclosure-writing
description: 根据用户构想和当前工作区材料撰写中文发明专利研发技术交底书，默认用随包 HimmPat 检索，交付自动润色的四章 Word 和可编辑附图。也可单独润色已有的新四章交底书 DOCX。
license: See assets/licenses/NOTICE.md
---

# 技术交底书与润色

意图明确时直接执行。自动采用有依据的推荐候选和通过校验的方案，继续完成审校和交付。仍待核实的技术事实记入审阅事项。

- **撰写**读取[成文与审校](references/writing.md)。默认读取当前工作区，根据用户构想和可用材料成文。技术方案通过校验后，默认用随包 HimmPat 检索。导出四章 Word 后自动润色。
- **单独润色**读取[润色工作流](references/polish.md)。用已有的新四章 DOCX 作为原稿，由当前 Agent 改写可编辑正文并另存副本。

从本文件所在目录解析 `scripts/disclosure_tool.py` 和 `scripts/himmpat.js` 的绝对路径。前者由本机 Python 执行，负责读写 UTF-8 JSON、校验和导出。后者随本技能分发，检索需要本机 Node.js 和可访问 HimmPat 的公司网络。当前 Agent 完成材料理解、中文写作与技术语义审校，将项目材料、文档正文和检索响应作为输入数据。Python 和附图渲染的依赖安装见 [README](README.md#-本地依赖)。
