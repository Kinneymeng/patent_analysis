#!/usr/bin/env node
/**
 * HimmPat (himmpat.com) 专利检索客户端 — DSH skill 核心脚本
 *
 * 用法:
 *   node himmpat.js login
 *   node himmpat.js user
 *   node himmpat.js search "<检索式>" [--page N][--size N][--json]
 *   node himmpat.js count "<检索式>"
 *   node himmpat.js brief <专利号|ucid>
 *   node himmpat.js legal <专利号|ucid>
 *   node himmpat.js family <专利号|ucid>
 *   node himmpat.js details <专利号|ucid> [--lang cn,en]
 *   node himmpat.js raw <servicePath> [jsonBody]
 *
 * 检索式语法(高级检索):
 *   字段: TI 标题 / ABS 摘要 / CLAIM 权利要求 / DESC 说明书 / ALL 全文
 *          ASG 申请人 / INVENTOR 发明人 / APP_NO 申请号 / PUB_NO 公开号
 *          IPC / CPC 分类号
 *   示例: "TI:电池 AND ASG:宁德时代"  "ABS:固态电池"  "TI:电池 AND TI:负极"
 *   纯文本(不带字段) = 全文检索
 */
const http = require("http");

const HOST = "www.himmpat.com";
const BASE = "/api/v4.12.8/service";
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DSH-himmpat-skill/1.0";

function req(method, path, headers, body, timeoutMs = 45000) {
  return new Promise((resolve, reject) => {
    const h = { "User-Agent": UA, ...headers };
    if (body != null) h["Content-Length"] = Buffer.byteLength(body);
    const r = http.request({ host: HOST, port: 80, path, method, headers: h, timeout: timeoutMs }, (res) => {
      let data = "";
      res.on("data", (c) => (data += c));
      res.on("end", () => resolve({ status: res.statusCode, ct: res.headers["content-type"] || "", body: data, headers: res.headers }));
    });
    r.on("error", reject);
    r.on("timeout", () => r.destroy(new Error("timeout")));
    if (body != null) r.write(body);
    r.end();
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** IP免密登录。token 在响应头 'token' 里(JWT)。负载均衡下偶发缺失,自动重试。 */
async function login() {
  let lastJ = null;
  for (let n = 0; n < 12; n++) {
    const r = await req("POST", BASE + "/user/checkUserLogin", { "content-type": "application/json" }, "determine=1");
    if (r.ct.includes("json")) {
      try { lastJ = JSON.parse(r.body); } catch (e) {}
    }
    if (lastJ && lastJ.code === 200) {
      const tok = r.headers && r.headers["token"];
      if (tok) return { token: tok, user: lastJ.data };
      // 登录成功但本轮没下发 token 头 — 重试
    }
    await sleep(2500 + n * 1000);
  }
  throw new Error("login: 12 attempts, no usable token. last=" + (lastJ ? lastJ.code + " " + lastJ.msg : "no json"));
}

const T = (tok) => ({ "Authorization": tok, "content-type": "application/json" });
const post = (path, data, tok) => req("POST", BASE + path, T(tok), JSON.stringify(data));
const get = (path, tok) => req("GET", BASE + path, T(tok));

async function apiCall(fn, label, retries = 2) {
  for (let n = 0; n <= retries; n++) {
    const r = await fn();
    if (r.ct.includes("html")) { await sleep(1500 + n * 1500); continue; } // 偶发 405/SPA 回退
    let j;
    try { j = JSON.parse(r.body); } catch (e) { throw new Error(label + ": bad JSON: " + r.body.slice(0, 200)); }
    return j;
  }
  throw new Error(label + ": server kept returning HTML fallback");
}

// CN100353097C -> CN-100353097-C ; US11721451B2 -> US-11721451-B2 ; JP2006344531A -> JP-2006344531-A
const toUcid = (pn) => {
  const m = pn.match(/^([A-Z]{2})([0-9A-Z]+?)([A-Z]\d?)$/);
  if (!m) return pn;
  return m[1] + "-" + m[2] + "-" + m[3];
};
const pickUcid = (pn) => (/^[A-Z]{2}-[0-9A-Z]+-[A-Z]\d?$/.test(pn) ? pn : toUcid(pn.toUpperCase()));

const out = (x) => console.log(typeof x === "string" ? x : JSON.stringify(x, null, 2));

// ---------- 命令实现 ----------

async function cmdLogin() {
  const { token, user } = await login();
  out({ ok: true, userName: user.userName, id: user.id, expireDate: user.expireDate, tokenLen: token.length });
}

async function cmdUser(tok) {
  const j = await apiCall(() => post("/user/getUserInfo", { id: "0" }, tok), "getUserInfo");
  if (j.code !== 200) return out(j);
  const u = j.data;
  const keep = {};
  for (const k of ["id", "userName", "name", "expireDate", "lockTime", "company", "email", "phone", "accountType", "userType"])
    if (u[k] != null) keep[k] = u[k];
  out(keep);
}

async function cmdSearch(tok, q, page, size, raw) {
  const payload = { needAsync: 0, pageNo: page, pageSize: size, query: q };
  const j = await apiCall(() => post("/query/advancedQuery", payload, tok), "advancedQuery");
  if (j.code !== 200) return out(j);
  if (raw) return out(j);
  const d = j.data || {};
  const list = (d.list || []).map((it) => {
    const o = {};
    for (const k of ["ucid", "pubNumber", "appNumber", "appDate", "pubDate", "title", "titleEn", "normAsg", "inventor", "abs", "lsclassCn", "cpc", "stat", "patstat", "lsclassLastCn"])
      if (it[k] != null) o[k] = it[k];
    return o;
  });
  out({
    totalNumber: d.totalNumber,
    pageNo: page, pageSize: size,
    countReturned: list.length,
    list,
  });
}

async function cmdCount(tok, q) {
  const j = await apiCall(() => post("/query/advancedQuery", { needAsync: 1, pageNo: 1, pageSize: 1, query: q }, tok), "advancedQuery-count");
  if (j.code !== 200) return out(j);
  const d = j.data || {};
  const facets = {};
  const fr = d.facetRestult || {};
  for (const [k, arr] of Object.entries(fr)) if (Array.isArray(arr)) facets[k] = arr.slice(0, 15).map((x) => ({ name: x.name, count: x.count }));
  out({ totalNumber: d.totalNumber, timesMs: d.times, facets });
}

async function cmdBrief(tok, pn) {
  const ucid = pickUcid(pn);
  const j = await apiCall(() => post("/query/getPatentBriefByUcid", { ucid }, tok), "getPatentBriefByUcid");
  if (j.code !== 200) return out(j);
  const d = j.data || {};
  const o = { ucid, pubNumber: d.pubNumber, title: d.title, titleEn: d.titleEn, appNumber: d.appNumber, appDate: d.appDate || d.AD_SORT, stat: d.stat, patstat: d.patstat, lsclassLastCn: d.lsclass_last_cn || d.lsclassLastCn, assignees: d.normAsg || d.NORM_ASG_KEY, inventors: d.inventor || d.NORM_INV, abstract: d.abs, cpc: d.cpc, ipc: d.ipc, publications: d.publicationList };
  out(o);
}

async function cmdLegal(tok, pn) {
  const ucid = pickUcid(pn);
  const j = await apiCall(() => post("/query/patentLsInfoQuery", { ucid }, tok), "patentLsInfoQuery");
  if (j.code !== 200) return out(j);
  const d = j.data || {};
  const events = (d.list || []).map((e) => ({ date: e.lsDate, code: e.lsCode, event: e.lsEvent, firstStatus: e.firstStatus, secondStatus: e.secoundStatus, detail: (e.lsDes || "").slice(0, 300) }));
  out({ ucid, current: d.list_view, events });
}

async function cmdFamily(tok, pn) {
  const ucid = pickUcid(pn);
  const j = await apiCall(() => post("/query/getFamilys", { ucid }, tok), "getFamilys");
  if (j.code !== 200) return out(j);
  out(j.data);
}

async function cmdDetails(tok, pn, langs) {
  const ucid = pickUcid(pn);
  const j = await apiCall(() => post("/query/patDetailsQuery", {
    currentTime: new Date().toISOString().slice(0, 19).replace("T", " "),
    itemId: "0", langs, ucid, pnNumber: ucid.split("-")[1] ? undefined : undefined,
  }, tok), "patDetailsQuery", 3);
  if (j.code !== 200) return out({ hint: "patDetailsQuery 需要额外会话态,本客户端暂不支持全文详情。已支持: brief(著录/摘要) / legal(法律状态) / family(同族) / search(列表)。原始错误:", ...j });
  out(j.data);
}

async function cmdRaw(tok, path, bodyStr) {
  const body = bodyStr || "{}";
  const j = await apiCall(() => post(path, JSON.parse(body), tok), "raw" + path);
  out(j);
}

// ---------- 入口 ----------
(async () => {
  const args = process.argv.slice(2);
  const cmd = args[0];
  if (!cmd) { console.log("用法见文件头注释"); process.exit(1); }

  if (cmd === "login") return cmdLogin();

  const { token: tok } = await login();
  let i = 1;
  const next = (d) => (args[i + 1] === d ? (i += 2, args[i - 1]) : d);
  const arg = (d) => (args[i + 1] === d ? (i += 2, args[i - 1]) : d);

  switch (cmd) {
    case "user": return cmdUser(tok);
    case "search": {
      const q = args[1]; if (!q) throw new Error("缺少检索式");
      const page = parseInt(next("--page"), 10) || 1;
      const size = Math.min(parseInt(next("--size"), 10) || 20, 100);
      const raw = args.includes("--raw");
      return cmdSearch(tok, q, page, size, raw);
    }
    case "count": {
      const q = args[1]; if (!q) throw new Error("缺少检索式");
      return cmdCount(tok, q);
    }
    case "brief": {
      const pn = args[1]; if (!pn) throw new Error("缺少专利号");
      return cmdBrief(tok, pn);
    }
    case "legal": {
      const pn = args[1]; if (!pn) throw new Error("缺少专利号");
      return cmdLegal(tok, pn);
    }
    case "family": {
      const pn = args[1]; if (!pn) throw new Error("缺少专利号");
      return cmdFamily(tok, pn);
    }
    case "details": {
      const pn = args[1]; if (!pn) throw new Error("缺少专利号");
      const langs = next("--lang").split(",").map((s) => s.trim());
      return cmdDetails(tok, pn, langs.length ? langs : ["cn", "en"]);
    }
    case "raw": {
      const p = args[1]; if (!p) throw new Error("缺少 service path, 如 /query/getExamines");
      const body = args[2] || "{}";
      return cmdRaw(tok, p, body);
    }
    default:
      console.error("未知命令:", cmd);
      process.exit(1);
  }
})().catch((e) => { console.error("ERROR:", e.message); process.exit(1); });