#!/usr/bin/env node
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const config = JSON.parse(fs.readFileSync(args.config || "config/projects.json", "utf8"));
  const projectKey = required(args.project, "--project");
  const month = required(args.month, "--month");
  const output = required(args.output, "--output");
  const port = args.port || process.env.CHROME_MCP_PORT || "9223";
  const project = config.projects?.[projectKey];
  if (!project) throw new Error(`project not found: ${projectKey}`);
  const workspace = config.slack_workspaces?.[project.slack_workspace];
  if (!workspace) throw new Error(`slack workspace not found: ${project.slack_workspace}`);
  if (!project.slack_team_id) throw new Error(`${projectKey}: slack_team_id is required for chrome_cdp export`);
  if (!project.slack_channel_id) throw new Error(`${projectKey}: slack_channel_id is required for chrome_cdp export`);
  if (!project.slack_channel_name) throw new Error(`${projectKey}: slack_channel_name is required for chrome_cdp export`);

  const monthStart = `${month}-01`;
  const monthEnd = nextMonth(month);
  const queryTemplate = project.slack_search_query || 'in:#{channel_name} "{keyword}" after:{month_start} before:{month_end}';
  const keyword = project.slack_search_keyword || project.report_keywords?.[0] || "";
  const query = queryTemplate
    .replaceAll("{channel_name}", project.slack_channel_name)
    .replaceAll("{channel_id}", project.slack_channel_id)
    .replaceAll("{keyword}", keyword)
    .replaceAll("{month_start}", monthStart)
    .replaceAll("{month_end}", monthEnd);

  const target = await ensureSlackTarget(port, project.slack_team_id, project.slack_channel_id);
  const cdp = await Cdp.connect(target.webSocketDebuggerUrl);
  try {
    await waitForSlackToken(cdp, project.slack_team_id);
    const token = await evalValue(cdp, tokenExpression(project.slack_team_id));
    const cookies = await cdp.send("Network.getCookies", {
      urls: [
        `https://${workspace.team_domain}.slack.com`,
        "https://app.slack.com",
        "https://slack.com",
      ],
    });
    const cookieHeader = cookies.cookies.map((cookie) => `${cookie.name}=${cookie.value}`).join("; ");
    const body = new URLSearchParams({ token, query, count: String(args.count || 100) });
    const response = await fetch(`https://${workspace.team_domain}.slack.com/api/search.messages`, {
      method: "POST",
      headers: {
        "content-type": "application/x-www-form-urlencoded",
        cookie: cookieHeader,
      },
      body,
    });
    const data = await response.json();
    if (!data.ok) throw new Error(`Slack browser search failed: ${data.error || "unknown_error"}`);
    const rows = (data.messages?.matches || []).map((match) => ({
      type: "message",
      source: "chrome_cdp_search",
      channel_id: match.channel?.id || project.slack_channel_id,
      user: match.user || "",
      username: match.username || "",
      ts: String(match.ts || ""),
      permalink: match.permalink || "",
      text: String(match.text || "").replace(/^•\s*/gm, ""),
    })).filter((row) => row.ts && row.permalink && row.text);
    fs.mkdirSync(path.dirname(output), { recursive: true });
    fs.writeFileSync(output, rows.map((row) => JSON.stringify(row)).join("\n") + (rows.length ? "\n" : ""), "utf8");
    console.log(JSON.stringify({ project: projectKey, month, output, count: rows.length }, null, 2));
  } finally {
    cdp.close();
  }
}

async function ensureSlackTarget(port, teamId, channelId) {
  let targets = await jsonGet(`http://127.0.0.1:${port}/json/list`);
  let target = targets.find((item) => item.type === "page" && item.url.includes(`app.slack.com/client/${teamId}`));
  if (target) return target;
  const url = `https://app.slack.com/client/${teamId}/${channelId}`;
  await jsonGet(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(url)}`);
  await sleep(2000);
  targets = await jsonGet(`http://127.0.0.1:${port}/json/list`);
  target = targets.find((item) => item.type === "page" && item.url.includes(`app.slack.com/client/${teamId}`));
  if (!target) throw new Error(`Chrome target not found for Slack team: ${teamId}`);
  return target;
}

async function waitForSlackToken(cdp, teamId) {
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    const found = await evalValue(cdp, `(() => !!(${tokenExpression(teamId)}))()`);
    if (found) return;
    await sleep(1000);
  }
  throw new Error(`Slack login/token not available in Chrome Canary for team: ${teamId}`);
}

function tokenExpression(teamId) {
  return `(() => {
    const cfg = JSON.parse(localStorage.getItem("localConfig_v2") || "{}");
    return cfg.teams?.[${JSON.stringify(teamId)}]?.token || "";
  })()`;
}

async function evalValue(cdp, expression) {
  const result = await cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || "Runtime.evaluate failed");
  return result.result.value;
}

function jsonGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let body = "";
      res.setEncoding("utf8");
      res.on("data", (chunk) => body += chunk);
      res.on("end", () => {
        try {
          resolve(JSON.parse(body));
        } catch (error) {
          reject(error);
        }
      });
    }).on("error", reject);
  });
}

class Cdp {
  static async connect(url) {
    const ws = new WebSocket(url);
    await new Promise((resolve, reject) => {
      ws.onopen = resolve;
      ws.onerror = reject;
    });
    return new Cdp(ws);
  }

  constructor(ws) {
    this.ws = ws;
    this.nextId = 0;
    this.pending = new Map();
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.id && this.pending.has(message.id)) {
        this.pending.get(message.id)(message);
        this.pending.delete(message.id);
      }
    };
  }

  send(method, params = {}) {
    return new Promise((resolve) => {
      const id = ++this.nextId;
      this.pending.set(id, resolve);
      this.ws.send(JSON.stringify({ id, method, params }));
    }).then((message) => {
      if (message.error) throw new Error(`${method}: ${message.error.message}`);
      return message.result || {};
    });
  }

  close() {
    this.ws.close();
  }
}

function parseArgs(raw) {
  const parsed = {};
  for (let i = 0; i < raw.length; i += 1) {
    const key = raw[i];
    if (!key.startsWith("--")) continue;
    parsed[key.slice(2).replaceAll("-", "_")] = raw[i + 1];
    i += 1;
  }
  return parsed;
}

function required(value, name) {
  if (!value) throw new Error(`${name} is required`);
  return value;
}

function nextMonth(month) {
  const [yearRaw, monthRaw] = month.split("-").map(Number);
  const year = monthRaw === 12 ? yearRaw + 1 : yearRaw;
  const next = monthRaw === 12 ? 1 : monthRaw + 1;
  return `${year.toString().padStart(4, "0")}-${next.toString().padStart(2, "0")}-01`;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

await main();
