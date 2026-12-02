# 润色工作流

适用于新四章交底书。`export` 成功后立即开始，以返回 JSON 的 `docx` 为原稿。继续到下面的文件核验再交付。单独润色时将 `$draftDocx` 设为用户指定的 DOCX 绝对路径，并先核对正文在文题后有“摘要”，随后依次有“第一章 技术领域”“第二章 背景技术”“第三章 发明内容”“第四章 具体实施方式”。旧六章稿、旧版“摘要／发明内容”稿或缺章文件，提示用户提供新四章稿后再润色。

保持正式、自然的工程文体。先读随包 [Humanizer-zh](humanizer-zh.md) 的规则和示例，以下技术约束优先于一般文风建议。

## 1. 提取原稿段落

从[技能入口](../SKILL.md#windows-powershell)初始化 PowerShell。成文时 `$draftDocx` 使用导出回执中的绝对路径。运行提取命令，读取完整的 `polish-source.json`。标题、编号、图表公式、链接、样式，以及含有这些特殊结构的段落由脚本保留。

```powershell
$polishDir = Join-Path $env:TEMP ('patent-polish-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $polishDir -ErrorAction Stop | Out-Null
$sourceJson = Join-Path $polishDir 'polish-source.json'
$editsJson = Join-Path $polishDir 'polish-edits.json'
$extracted = Invoke-Disclosure -CliArgs @('polish-extract', '--input', $draftDocx, '--output', $sourceJson)
[ordered]@{ draftDocx = $draftDocx; sourceJson = $extracted.extracted; editsJson = $editsJson } |
    ConvertTo-Json
Get-Content -Raw -LiteralPath $extracted.extracted -Encoding UTF8
```

## 2. 逐段审阅并保存改稿

读取提取文件，逐批审阅所有段落。将完整改稿保存到 `$editsJson`，使用 UTF-8 JSON。保留 `sha256`、`batches`、每个批次的 `chapter` 与段落 `id`，只编辑 `text`，保持批次、段落和编号顺序。逐段比较原文与改稿，保留术语、对象、信号、数值、单位、标识、图表公式引用、步骤、条件、范围、否定、比较关系、归因和验证状态。保持推测、预期和实测的区别。通顺或容易因改写变义的段落保留原文。每段输出单行纯文本，保持原段边界。即使逐段审阅后没有适宜改动的内容，也要保存审阅后的编辑 JSON 并执行下一步。

## 3. 应用改稿、核验并交付

应用命令默认在原稿旁另存。用户指定输出目录时，在参数数组末尾追加 `'--output-dir', $outputDir`。使用回执中的 `output`，由脚本决定实际文件名。

```powershell
$polished = Invoke-Disclosure -CliArgs @('polish-apply', '--input', $draftDocx, '--edits', $editsJson)
if (-not $polished.output -or
    $polished.output -eq $draftDocx -or
    -not (Test-Path -LiteralPath $polished.output -PathType Leaf)) {
    throw '润色回执未指向有效的 DOCX 副本'
}
$polished | ConvertTo-Json -Depth 10
```

结构或编号错误修正后重试一次。原稿指纹变化时重新提取。发生技术标记改变的段落由脚本保留原文，回执返回 `eligible`、`changed` 与 `rejected`。逐段审阅后 `changed` 为零时，如实报告原文保留情况。

取得并核验润色副本后，在最终回复中交付该副本。成文工作同时交付 `export` 返回的 `assets` 目录。遇到实际执行故障时先修复并重试，确认无法完成润色后，才可交付明确标注为“未润色”的已导出原稿，并说明失败步骤和原因。
