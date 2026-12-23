# claude-split-routing

让 Claude 的流量固定走一个出口，其他流量照常分流；固定出口不通时直接断开，不改走别处。

整理自两套实际在用的配置。地址和凭据都换成了占位符，个别地方收紧过：

| | 用在哪 | 怎么分流 |
|---|---|---|
| **Mac** | Claude 桌面端、Claude Code、浏览器 | Clash Verge（mihomo）按域名、地址段、进程三层匹配 |
| **虚拟机** | 隔离的 Linux 桌面，浏览器里打开 `http://127.0.0.1:16081/vnc.html` 就能用 | sing-box TUN 接管整机，nftables 堵住其他出路 |

> English: configs that pin Claude traffic to one fixed egress and fail closed, on macOS (Clash Verge / mihomo) and in an isolated Linux VM (sing-box + nftables) reached through noVNC over SSH. Docs are in Chinese.

## 全景

```mermaid
flowchart LR
  subgraph Mac
    A[Claude 桌面端 / Claude Code / 浏览器] --> B[mihomo TUN]
    N[浏览器<br/>127.0.0.1:16081]
  end
  subgraph 宿主机
    F[mihomo 转发<br/>127.0.0.1:19446]
  end
  subgraph 虚拟机
    V[noVNC :6080 → TigerVNC :5901] --- X[XFCE 桌面 / Claude Code]
    X --> S[sing-box TUN<br/>+ nftables]
  end
  R[中继]
  E((固定出口))
  M((默认出口))

  B -- Claude --> R
  B -- 其他 --> M
  N -. ssh -L，经宿主机跳转 .-> V
  S -- ssh -R --> F --> R
  R --> E
```

## 目录

| 路径 | 内容 |
|---|---|
| [`mac/clash-verge/claude-guard.js`](mac/clash-verge/claude-guard.js) | Clash Verge 扩展脚本，生成 Claude 的出口组、规则和 DNS |
| [`mac/clash-verge/profile.yaml`](mac/clash-verge/profile.yaml) | 配套的最小配置 |
| [`mac/launchd/`](mac/launchd) | 常驻的 noVNC 隧道 |
| [`vm/`](vm) | 虚拟机：VNC 桌面、sing-box、nftables、DNS、校时 |
| [`host/`](host) | 宿主机：给虚拟机供网的转发和反向隧道 |
| [`relay/`](relay) | 中继：把 Mac 来的流量转给固定出口 |

## 文档

- [Mac 上的分流规则](docs/mac-routing.md)
- [noVNC 远程桌面是怎么连上的](docs/remote-desktop.md)
- [虚拟机的出网](docs/vm-routing.md)
- [怎么确认真的生效](docs/verify.md)
- [踩过的坑](docs/pitfalls.md)

## 开始用

只想要 Mac 上的分流，用不着其余部分：把 `claude-guard.js` 粘进 Clash Verge 的扩展脚本，把 `EXIT_NODES` 改成你的节点名，重新激活订阅。

要整套：

```bash
cp values.example.env values.env
```

改好 `values.env`，再渲染到 `build/`：

```bash
python3 scripts/render.py
```

然后按 [vm-routing.md](docs/vm-routing.md) 和 [remote-desktop.md](docs/remote-desktop.md) 里的顺序安装。`values.env` 和 `build/` 都带凭据，已被 `.gitignore` 忽略。

## 测试

测试会启动一个真的 mihomo，把两个出口换成本机假代理，检查 Claude 走固定出口、固定出口断了不外漏、UDP 被拦：

```bash
MIHOMO="/Applications/Clash Verge.app/Contents/MacOS/verge-mihomo" python3 tests/test_routing.py
```

在 mihomo v1.19.32、sing-box 1.14.2、Ubuntu 24.04、TigerVNC 1.13.1、noVNC 1.3.0 上核对过。

## 范围

这里只管流量走哪条路，不涉及账号、设备标识、时区或浏览器指纹。请在 [Claude 支持的国家和地区](https://www.anthropic.com/legal/supported-regions)使用，并遵守 Anthropic 的服务条款。

本项目与 Anthropic 无关。[MIT](LICENSE) 许可。

## 友情链接

- [LINUX DO](https://linux.do) — 新的理想型社区
