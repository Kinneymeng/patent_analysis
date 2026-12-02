# 成文与审校

由具有本专业背景但不了解项目的研发工程师能否理解并复现方案来判断正文是否完整。使用实际模块、信号、数据和接口名称，交代输入、输出、计算、判断、边界和异常。既有事实附材料定位，建议实现说明依据、适用条件及验证方法，示例值保留示例属性。缺少试验结果时写验证方法或预期的因果机制。正文采用工程设计表达，省略权利要求、保护范围和联系人信息。

## 读取来源与锁定方案

1. 默认以当前工作区为项目目录，用户明确指定工作目录时采用该目录。按[扫描器的范围](../scripts/engine/disclosure/scanner.py)递归判断目录是否有项目材料，略过元数据、缓存、凭据和既有交付物。根据来源选择 `start` 参数。
   - 无项目材料时，提取用户首条输入中的技术描述作为发明构想，用 `--idea` 或 `--idea-file`。
   - 有项目材料且用户提供了技术构想时，用 `--idea` 或 `--idea-file` 加 `--material-dir 项目目录`，同时纳入构想与目录材料。
   - 只有项目材料时，用 `--project-dir 项目目录`，将用户的自然语言要求用于确定撰写方向。
   - 局部材料不可读时，继续使用其余材料及已有构想。两类来源都无法提供技术依据时，说明缺口并请用户补充。
2. `start` 省略 `--prior-art`。`--output-dir` 优先使用用户指定目录，缺省为工作目录下的「技术交底书」。读取 `start` 返回的 `source.json` 与 `templates`。构想用 `I1`，扫描证据用 `M1` 等编号定位，引用保留文件名和章节、页码、幻灯片号或代码行。根据清单报告相关的读取失败或截断。扫描按文字提取，图片、扫描型 PDF、CAD、Simulink 等材料只记录可用信息。
3. 按 `assets/stages.json` 的对应对象编写阶段 JSON。通过 `save --work WORK --stage STAGE --input FILE.json` 保存。命令返回下一阶段。续跑时用 `status --work WORK` 查看进度，已通过校验的文件位于 WORK，正文读取其中的 `data`。修改前置阶段会使其下游重新校验。
4. 在 `candidates` 给出 1 至 5 个有实质机制差异的构思。根据材料充分度、可实施性和技术闭环推荐一项，用户已指定方向时优先采用。信息只支持一个方向时就写一个。直接用选定标题撰写 `plan`，给出至少两个具体模块、三个有编号步骤、主要数据流和正常及异常条件。参数只在有计算、标定或复现需要时列出。把实质性的事实缺口写入 `待确认问题`，把建议实现与参数的假设、依据和验证方法写清。

从 [技能入口](../SKILL.md#windows-powershell) 初始化 PowerShell。将终端工作目录设为项目工作区，按上述来源选择一组 `$sourceArgs`。需要传入构想时，先将实际构想写入 UTF-8 文本，填入文件绝对路径。在 `start` 后保留 `$start.work`、`$start.source` 和 `$start.templates`，然后按返回的阶段逐次提交实际编写的 JSON。

```powershell
$projectDir = (Get-Location).ProviderPath
$outputDir = Join-Path $projectDir '技术交底书'
$sourceArgs = @('--project-dir', $projectDir)
# 含构想时，将 $ideaFile 设为保存用户构想的 UTF-8 文本的绝对路径。
# 仅有构想时，改用 @('--idea-file', $ideaFile)
# 同时有构想和材料时，改用 @('--idea-file', $ideaFile, '--material-dir', $projectDir)
$start = Invoke-Disclosure -CliArgs (@('start', '--output-dir', $outputDir) + $sourceArgs)
$workDir = $start.work
$start | ConvertTo-Json -Depth 10
Get-Content -Raw -LiteralPath $start.source -Encoding UTF8
Get-Content -Raw -LiteralPath $start.templates -Encoding UTF8
```

```powershell
$stage = 'candidates'
$stageJson = Join-Path $workDir 'candidates-input.json'
# 将该阶段实际编写的 JSON 保存到 $stageJson 后执行，其他阶段替换两个变量。
$stageResult = Invoke-Disclosure -CliArgs @('save', '--work', $workDir, '--stage', $stage, '--input', $stageJson)
$stageResult | ConvertTo-Json -Depth 10
```

## HimmPat 检索

1. 保存 `plan` 后、分章撰写前检索。用户明确要求跳过时直接成文。使用技能入口解析出的 `$himmPatTool`，从选定方案中提取最多两条可提交给 HimmPat 的具体机制短语，每条作为单个参数传入，使用默认第一页。按题名和摘要判断相关性，按公开号去重。入选记录缺少必要著录项或需要核对公开版本时，用 `brief` 补充。
2. 解析 stdout 的 JSON 并检查业务响应。`code: 200` 且 `data.totalNumber` 为零、`data.list` 为空数组，或 `code: 40017` 且消息明确表示零命中，均记为本次检索零命中。`code: 200`、总数大于零且列表非空时，按实际返回的条目筛查。用 `pubNumber`、`title`、`abs`、`pubDate`、`ipc` 读取列表字段。`brief` 成功时直接返回记录，必要时按该公开号在 `publications` 中匹配公开日。
3. 连接、登录、超时、非零退出、JSON 或响应结构无效、其他业务错误或正命中但列表缺失或为空时，同一命令首次失败后最多再试两次。每次调用最多 25 秒，整个检索阶段最多 90 秒，含重试及 `brief`。已确定缺少 Node.js 或随包脚本时直接记录原因，进入成文。
4. 用可用记录支持第二章背景技术，保留 HimmPat 来源、题名、公开号、对应文献版本的公开日和可用 IPC。稳定链接可用时一并引用，否则用“HimmPat＋公开号”定位。技术对比以摘要披露的信息为依据，报告覆盖范围时以实际检索短语和已筛查页为准。部分失败时使用已有记录。没有可引用记录时依据构想和项目材料继续成文。检索故障、实际尝试次数及对检索结果的影响只写入最终聊天回复。

以下 PowerShell 示例使用 Python 限制 Node.js 进程的实际运行时长。首次检索前设置截止时间，同一阶段的后续调用沿用该时间，跨会话时也要恢复原截止时间。将示例短语替换为本次方案的关键词。

```powershell
$himmPatDeadline = (Get-Date).AddSeconds(90)
$nodeExe = (Get-Command node.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
function Invoke-HimmPat {
    param([string[]]$CliArgs)
    $remaining = [Math]::Floor(($himmPatDeadline - (Get-Date)).TotalSeconds)
    if ($remaining -lt 1) { throw 'HimmPat 检索已达到总时限' }
    $seconds = [int][Math]::Min(25, $remaining)
    $runner = @'
import subprocess
import sys

try:
    result = subprocess.run(sys.argv[2:], timeout=int(sys.argv[1]))
except subprocess.TimeoutExpired:
    raise SystemExit("HimmPat 调用超时")
raise SystemExit(result.returncode)
'@
    $json = $runner | & $pythonExe -X utf8 - $seconds $nodeExe $himmPatTool @CliArgs
    if ($LASTEXITCODE -ne 0) { throw "HimmPat 调用失败，退出码 $LASTEXITCODE" }
    ($json -join "`n") | ConvertFrom-Json -ErrorAction Stop
}

$phrase = '车辆转向控制方法'
$searchResult = Invoke-HimmPat -CliArgs @('search', $phrase, '--raw')
$searchResult | ConvertTo-Json -Depth 30
# 需要补充著录项时执行 Invoke-HimmPat -CliArgs @('brief', $publicationNumber)
```

## 分章撰写、审校与交付

1. 依序保存 `draft-一` 至 `draft-四`。技术领域为一个自然段。背景技术说明相关做法与局限。发明内容依次写发明目的、技术方案、有益效果。具体实施方式展开正常流程、异常分支、边界、实施例及可执行的验证方法。后章承接前文术语、记号和步骤号。
2. 保存 `artifacts`。摘要为至少 100 个非空白字符的单一自然段，覆盖技术问题、手段和效果。系统架构图和流程图归入第四章。图里的模块名与方案一致，流程图保留 S1、S2 等编号和判断分支。Mermaid 优先使用逐行声明的矩形、菱形和 `-->` 连线，分支写作 `A -->|条件| B`，这样浏览器不可用时 Pillow 也能绘制。参数表逐列给出名称、符号、含义、值或范围和依据。必要公式使用基础 LaTeX，同时解释符号和材料出处。图源、参数和公式与正文逐项核对。
3. 对照方案、来源、已审校前文与全部附件，依序保存 `review-一` 至 `review-四`。逐章检查输入与输出、数据与控制流、图文对应、参数属性、公式、实施例、异常路径及效果依据。审校稿保持该章结构，直接保存修订后的章内容。
4. 运行 `export --work WORK`。命令返回已核验的 DOCX、附图目录和诊断路径。按主题和阶段定点修订脚本报告的问题，再试一次。图文阶段修订后仍缺个别图且正文可用时，用 `save --stage artifacts --review-draft` 保存剩余有效图文。正文结构完整而仍有方案一致性或符号说明问题时，用 `export --review-draft` 保留具体诊断。人工识别的未决事项可用可重复的 `--issue` 记录。对材料无据的实测或查新陈述，先改正文再交付。
5. 从 `export` 的 JSON 保存 `docx` 与 `assets`。`docx` 是润色原稿，`assets` 是随后要交付的附图目录。立即执行[润色工作流](polish.md)的提取、编辑、应用和文件核验。导出后需要续跑时，从已有原稿接着润色。按润色工作流的完成条件交付 Word 和可编辑附图。稿件如有工程审阅事项，简要报告待核实内容。

```powershell
$exported = Invoke-Disclosure -CliArgs @('export', '--work', $workDir)
$draftDocx = $exported.docx
$assetsDir = $exported.assets
$exported | ConvertTo-Json -Depth 10
# 接着执行润色工作流中的命令。
```
