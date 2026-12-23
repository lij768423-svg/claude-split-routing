# Mac 上的分流规则

Clash Verge Rev 开 TUN 模式接管全部流量，[`claude-guard.js`](../mac/clash-verge/claude-guard.js) 在每次生成配置时改写规则。用脚本而不是手写规则，是因为订阅一更新，手写的就可能被冲掉或挤到后面。

## 规则顺序

mihomo 从上往下匹配，第一条命中的生效，所以顺序就是策略：

| 顺序 | 匹配 | 去向 | 为什么在这个位置 |
|---|---|---|---|
| 1 | Claude 的 UDP | `REJECT` | 固定出口只走 TCP，见下文 |
| 2 | `claude.ai`、`claude.com`、`anthropic.com`、`claudeusercontent.com`，以及含 `claude`、`anthropic` 的域名 | `Claude-Exit` | 压过后面所有直连规则 |
| 3 | `160.79.104.0/21`、`2607:6bc0::/32` | `Claude-Exit` | 直接连 IP、没带域名的连接 |
| 4 | 局域网、Tailscale、你自己的规则 | 各自的去向 | 本地 MCP、内网服务不该送出去 |
| 5 | Claude 桌面端和 Claude Code 的进程 | `Claude-Exit` | 兜住它们访问的第三方域名 |
| 6 | 国内域名和 IP | `DIRECT` | |
| 7 | 其余 | `PROXY` | |

第 5 层是兜底。桌面端和 Claude Code 还会连 `api.github.com`、各种 MCP 服务器、插件的接口，这些域名里没有 `claude`，靠进程规则才跟着走同一个出口。

它也有边界：**写在第 4 层的规则优先于进程规则。** 比如你给 `ghcr.io` 单独指定了出口，Claude Code 访问 `ghcr.io` 时走的是你指定的那个。

## 出口组

```yaml
- name: Claude-Exit
  type: fallback
  proxies: [fixed-exit]
```

组里没有 `DIRECT`，也没有默认出口。固定出口不通时连接失败，不会换一个 IP 继续。节点名写错、订阅里找不到节点时，脚本会放一个 `REJECT` 进去，效果一样是断开。

要备路，加在到中继的那一段（`Relay-Auto`），别加在 `Claude-Exit`：

```
Mac ──Relay-Auto（几条路自动切换）──> 中继 ──> 固定出口
```

中间怎么换路，Claude 看到的 IP 都不变。

## 为什么要拦 UDP

固定出口节点是 `udp: false`。mihomo 遇到不支持 UDP 的出口时，不会拒绝，而是**跳过这条规则接着往下匹配**。结果 Claude 的 QUIC（UDP 443）越过第 2 层，一路落到 `MATCH,PROXY`，从默认出口出去：同一个会话，TCP 和 UDP 用了两个 IP。

所以第一条规则先把 Claude 的 UDP 拒掉，客户端会退回 TCP。测试 `test_udp_is_rejected_and_would_leak_without_the_guard` 复现了拦和不拦两种情况。

逻辑规则（`AND`、`OR`）的子规则里不能带括号，所以 Claude Code 那条带括号的路径正则没有放进来，用 `PROCESS-NAME,claude` 代替。

## 进程规则

```
PROCESS-PATH-REGEX,^/Applications/Claude[.]app/Contents/
PROCESS-PATH-REGEX,^/Users/[^/]+/[.]local/(bin/claude$|share/claude/versions/)
PROCESS-NAME,claude
```

`~/.local/bin/claude` 是个符号链接，指向 `~/.local/share/claude/versions/<版本号>`。系统报告的是真实路径，进程名于是成了版本号（例如 `2.1.355`），只写 `PROCESS-NAME,claude` 匹配不到。

需要 `find-process-mode: strict`，脚本会设置。

## DNS

- fake-ip 模式，应用拿到的是假地址，域名在出口那头解析。
- Claude 的四个域名用 `1.1.1.1`、`8.8.8.8` 的 DoH 查，并且查询本身也走 `Claude-Exit`（`#Claude-Exit` 后缀）。
- 其他域名的查询走默认出口；只有 `geosite:cn` 的域名问国内 DoH。
- 节点的 `server` 尽量写 IP。写域名的话，会用 `proxy-server-nameserver` 直连去查。

嗅探（sniffer）也要开：有些连接到 mihomo 时只剩 IP，要从 TLS 的 SNI 里认出域名，第 2 层才匹配得上。

## 终端里的 Claude Code

shell 里设了代理变量，指向 mihomo 的混合端口：

```bash
export https_proxy=http://127.0.0.1:7897 http_proxy=http://127.0.0.1:7897
```

开着 TUN 时不是必需的，好处是 Clash 退出后命令行工具会直接报错，而不是改走直连。

本地 MCP 服务器不该经过代理，在 `~/.claude/settings.json` 里排除：

```json
{
  "env": {
    "NO_PROXY": "localhost,127.0.0.1,::1,.local",
    "no_proxy": "localhost,127.0.0.1,::1,.local"
  }
}
```

## 防不住什么

「不通就断」靠的是 mihomo 在运行。Clash Verge 退出或重启时 TUN 会消失一会儿，这段时间没走代理变量的程序会直连。要求更严就用[虚拟机那套](vm-routing.md)，它由防火墙兜底。

## 安装

1. 在你的配置里加好 `fixed-exit` 节点，参考 [`profile.yaml`](../mac/clash-verge/profile.yaml)。
2. 「订阅」页，右键当前配置，编辑扩展脚本，粘贴 `claude-guard.js`，按需改 `EXIT_NODES`。
3. 点右上角的「重新激活」。直接改磁盘上的文件不会自动生效。
4. 按 [verify.md](verify.md) 检查。
