// Clash Verge Rev 的扩展脚本：把 Claude 的流量固定到一个出口，出口不通就断，不改走别处。
// 粘贴到「订阅」页当前配置的「编辑脚本」里，再点右上角的「重新激活」。
// 规则的先后顺序和理由见 docs/mac-routing.md。

const EXIT_GROUP = "Claude-Exit";
// 固定出口的节点名，按优先级排。节点本身写在你的配置里，这里不放地址和密码。
const EXIT_NODES = ["fixed-exit"];

const DOMAINS = ["claude.ai", "claude.com", "anthropic.com", "claudeusercontent.com"];
const KEYWORDS = ["anthropic", "claude"];
// Anthropic 自己的地址段（ARIN 登记，2026-10-28 核对）
const CIDR4 = ["160.79.104.0/21"];
const CIDR6 = ["2607:6bc0::/32"];

const DESKTOP_APP = "^/Applications/Claude[.]app/Contents/";
// Claude Code 的可执行文件以版本号命名（~/.local/share/claude/versions/x.y.z），只按进程名会漏
const CLAUDE_CODE = "^/Users/[^/]+/[.]local/(bin/claude$|share/claude/versions/)";

function main(config) {
  config.proxies = config.proxies || [];
  config["proxy-groups"] = config["proxy-groups"] || [];
  config.rules = config.rules || [];
  applyExitGroup(config);
  applyRules(config);
  applySniffer(config);
  applyDns(config);
  return config;
}

// 1. 出口组：里面只有固定出口。一个节点都找不到时放 REJECT，宁可断也不走默认出口。
function applyExitGroup(config) {
  const nodes = EXIT_NODES.filter((name) => config.proxies.some((p) => p.name === name));
  const group = nodes.length
    ? {
        name: EXIT_GROUP,
        type: "fallback",
        proxies: nodes,
        url: "https://www.gstatic.com/generate_204",
        interval: 120,
        timeout: 8000,
        "max-failed-times": 2,
        lazy: false,
      }
    : { name: EXIT_GROUP, type: "select", proxies: ["REJECT"] };
  config["proxy-groups"] = [...config["proxy-groups"].filter((g) => g.name !== EXIT_GROUP), group];
}

// 2. 规则：UDP 拦截 > 域名 > 地址段 > 你原有的规则 > 进程兜底 > 国内直连和 MATCH
function applyRules(config) {
  const byName = [
    ...DOMAINS.map((d) => `DOMAIN-SUFFIX,${d},${EXIT_GROUP}`),
    ...KEYWORDS.map((k) => `DOMAIN-KEYWORD,${k},${EXIT_GROUP}`),
  ];
  const byAddress = [
    ...CIDR4.map((c) => `IP-CIDR,${c},${EXIT_GROUP},no-resolve`),
    ...CIDR6.map((c) => `IP-CIDR6,${c},${EXIT_GROUP},no-resolve`),
  ];
  const byProcess = [
    `PROCESS-PATH-REGEX,${DESKTOP_APP},${EXIT_GROUP}`,
    `PROCESS-PATH-REGEX,${CLAUDE_CODE},${EXIT_GROUP}`,
    `PROCESS-NAME,claude,${EXIT_GROUP}`,
  ];

  // 固定出口只走 TCP（udp: false）。mihomo 遇到不支持 UDP 的出口会跳过这条规则继续往下匹配，
  // 于是 Claude 的 QUIC 会落到 MATCH，从默认出口出去。所以先把这些 UDP 拒掉，让客户端退回 TCP。
  // 逻辑规则的子规则里不能带括号，CLAUDE_CODE 那条正则放不进来，用 PROCESS-NAME 代替。
  const udpMatchers = [
    ...DOMAINS.map((d) => `(DOMAIN-SUFFIX,${d})`),
    ...KEYWORDS.map((k) => `(DOMAIN-KEYWORD,${k})`),
    ...CIDR4.map((c) => `(IP-CIDR,${c},no-resolve)`),
    ...CIDR6.map((c) => `(IP-CIDR6,${c},no-resolve)`),
    `(PROCESS-PATH-REGEX,${DESKTOP_APP})`,
    "(PROCESS-NAME,claude)",
  ];
  const udpGuard = `AND,((NETWORK,UDP),(OR,(${udpMatchers.join(",")}))),REJECT`;

  const managed = new Set([udpGuard, ...byName, ...byAddress, ...byProcess]);
  const rest = config.rules.filter((r) => !managed.has(r));
  // 进程兜底排在局域网、Tailscale 等规则后面，免得把本地 MCP 之类的连接也送出去；
  // 但要排在国内直连前面，否则 Claude 进程访问国内 CDN 会直连。
  let at = rest.findIndex((r) => /^(GEOSITE|GEOIP),cn,/i.test(r));
  if (at < 0) at = rest.findIndex((r) => r.startsWith("MATCH,"));
  if (at < 0) at = rest.length;
  config.rules = [udpGuard, ...byName, ...byAddress, ...rest.slice(0, at), ...byProcess, ...rest.slice(at)];
  config["find-process-mode"] = "strict";
}

// 3. 嗅探：应用直接连 IP、没带域名时，从 TLS/HTTP/QUIC 里认出域名，域名规则才匹配得上
function applySniffer(config) {
  config.sniffer = Object.assign({}, config.sniffer, {
    enable: true,
    "force-dns-mapping": true,
    "parse-pure-ip": true,
    "override-destination": false,
    sniff: {
      HTTP: { ports: [80], "override-destination": false },
      TLS: { ports: [443, 8443], "override-destination": false },
      QUIC: { ports: [443, 8443], "override-destination": false },
    },
  });
}

// 4. DNS：Claude 的域名从固定出口查，和连接走同一条路；其他域名从默认出口查
function applyDns(config) {
  const match = config.rules.find((r) => r.startsWith("MATCH,"));
  const main = match ? match.split(",")[1] : "DIRECT";
  const via = (target) =>
    ["https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query"].map((s) => (target === "DIRECT" ? s : `${s}#${target}`));
  const dns = (config.dns = Object.assign({}, config.dns));
  dns.enable = true;
  dns["enhanced-mode"] = "fake-ip";
  dns["respect-rules"] = true;
  // respect-rules 要求必须有 proxy-server-nameserver；它只用来解析节点自己的域名，节点写 IP 就用不到
  if (!(dns["proxy-server-nameserver"] || []).length) {
    dns["proxy-server-nameserver"] = ["https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query"];
  }
  dns.nameserver = via(main);
  const policy = Object.assign({}, dns["nameserver-policy"]);
  for (const d of DOMAINS) policy[`+.${d}`] = via(EXIT_GROUP);
  dns["nameserver-policy"] = policy;
}
