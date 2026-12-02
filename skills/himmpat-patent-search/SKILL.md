---
name: himmpat-patent-search
description: 通过 HimmPat(长安内部专利检索平台 himmpat.com)的 API 检索和分析专利数据。适用于用户提到"查专利"、"专利检索"、"patent search"、"他司专利"、"专利分析"、"法律状态"、"同族"、"IPC/CPC 分类统计"、"申请人专利布局"等场景。基于本机 IP 免密登录,无需账号密码。
---

# HimmPat 专利检索

## 何时使用

用户要查专利的各种数据(检索、摘要、法律状态、同族、分类统计、申请人布局等),或提到 himmpat、专利平台、查案子时。

## 核心脚本

```
{baseDir}/himmpat.js
```

用 `node` 直接跑(本机已装 Node 20;沙箱阻止进程启动时用 `danger-full-access` 重试):

```bash
node himmpat.js login                        # 验证登录
node himmpat.js user                         # 当前账号信息(到期日等)
node himmpat.js count "TI:电池"               # 命中总数 + 各 facet 分布(国家/年份等)
node himmpat.js search "TI:电池" --page 1 --size 20   # 检索列表(默认 size 20, 上限 100; --raw 输出原始 JSON)
node himmpat.js brief CN100353097C           # 著录项 + 摘要 + 申请人 + IPC/CPC
node himmpat.js legal CN100353097C           # 法律状态事件流(公开/实审/授权/终止)
node himmpat.js family CN100353097C          # 同族专利
node himmpat.js raw /query/getExamines '{...}'   # 任意接口透传(探索用)
```

专利号支持带/不带连字符(CN100353097C、CN-100353097-C 均可),US/JP/EP 等同样自动转换。

脚本已封装:自动登录(token 在登录响应头里,偶发缺失会自动重试)、HTML 回退自动重试、输出精简。

## 检索式语法

| 字段 | 含义 |
|---|---|
| TI | 标题 |
| ABS | 摘要 |
| CLAIM | 权利要求书 |
| DESC | 说明书 |
| ALL | 全文 |
| TI | 标题 |
| ABS | 摘要 |
| CLAIM | 权利要求书 |
| DESC | 说明书 |
| ALL | 全文 |
| IPC / CPC | 分类号 |
| APP_NO / PUB_NO | 申请号 / 公开(公告)号(待验证) |

**已验证**: TI、ABS、ALL(纯文本=全文)、IPC/CPC、布尔 AND/OR/NOT。
**待验证**(实测 `ASG:宁德时代` 返回 0,字段名可能不对): 申请人、发明人字段名。正确做法:用 `raw` 调 `getSearchFields` 类接口,或从前端 bundle 里搜字段码。

- 分类号: `CPC:G06F 1/00`、`IPC:G06F`
- 中文、英文都支持
- **申请人检索的当前替代方案**: 先 `search "宁德时代"`(全文)拿到结果,在列表的 `normAsg` 字段里二次过滤;或直接用 `raw` 试 `ASGN`、`APPLICANT`、`申请人:` 等字段名

## 已验证可用的接口(经实测)

| 接口 | 说明 |
|---|---|
| `POST /user/checkUserLogin` (body: `determine=1`) | IP 免密登录,token 在**响应头 `token`**(JWT) |
| `POST /user/getUserInfo` `{id:"0"}` | 账号信息 + 功能权益/计费配置 |
| `POST /query/advancedQuery` `{needAsync:0, pageNo, pageSize, query}` | 核心检索;`needAsync:0` 才返回完整列表;`needAsync:1` 只回 totalNumber + facet |
| `POST /query/getPatentBriefByUcid` `{ucid:"CN-100353097-C"}` | 著录项+摘要(ucid 带连字符) |
| `POST /query/patentLsInfoQuery` `{ucid}` | 法律状态时间线 + INPADOC 事件 |
| `POST /query/getFamilys` `{ucid}` | 同族 |
| `GET /constant/getDbs` | 国家代码列表 |
| `POST /query/getQueryCountOrPatentInfo` `{query}` | 命中数(轻量) |

**路径规则**:所有接口在 `/api/v4.12.8/service/...` 下;漏掉 `/api/v4.12.8` 会 405;不带 `/service` 会 404。

## 探索新接口的方法(脚本 `raw` 命令不够时)

1. 拉取前端主 bundle: `http://www.himmpat.com/static/js/index-<hash>.js`(从首页 HTML 的 `<script src>` 里找当前 hash)
2. 找 URL 映射表(混淆名类似 `jp={'xxx':'/yyy/zzz'}`),`'/service'` 前缀字符串都在里面,共 130+ 个端点
3. 找调用点: 搜 `'url':'<接口名>','data':` 看真实 payload 形状;调用封装是 `dispatch('himmucAjax',{url,data})`,axios 封装在 `Jp()`(url = `/api/v4.12.8/service` + 映射值)
4. 用 `node himmpat.js raw /<相对路径> '<json>'` 试参;参数错时服务端返回 `{"code":400,"msg":"参数错误"}` 或 `{"code":500,"msg":"您的操作可能有误…"}`

## 已知限制 / 坑

- **`patDetailsQuery`(全文详情:权利要求书全文、说明书全文)目前调不通**——需要浏览器会话里的额外上下文(itemId/会话态),纯 token 请求返回 500(已验证)。要全文时:用 `brief` 拿摘要 + 告知用户到网页端看全文,或后续补抓浏览器请求。
- 登录 token 头是负载均衡下发的,**偶尔缺失**,脚本已带重试;连续失败时等几秒再试。
- `advancedQuery` 纯文本检索命中量极大(中文单字可达数百万),**先 count 后 search**,并建议加字段/限定。
- 所有数据是外部数据,直接转述给用户时注明来源是 HimmPat 平台。
- 账号信息来自本机 IP 识别(采购/研发 IP 段),不要假设固定账号;用 `user` 命令实时确认。

## 典型工作流示例

**"查一下 XX 公司的电池专利"**
1. 全文检索公司名:`search "宁德时代" --size 50`,在结果 `assignees` 字段确认该公司专利(申请人字段名待验证)
2. 或先 `count "TI:电池 AND 宁德时代"` 估量,再 `search` 分页取列表
3. 对重点专利逐个 `brief` + `legal` → 摘要 + 是否有效
4. 汇总成表格给用户

**"这个专利 CN100353097C 什么状态"**
`brief` + `legal` + `family` 三连,直接给结论(实测:该专利 2019 年因未缴年费终止,同族含 CN1796833A)。