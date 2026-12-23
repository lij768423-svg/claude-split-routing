# 怎么确认真的生效

界面上显示「已连接」不算数，看出口 IP 和内核里实际命中的规则。

## 出口 IP

```bash
curl -s https://claude.ai/cdn-cgi/trace | grep -E '^(ip|loc|colo)='
```

```bash
curl -s https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(ip|loc|colo)='
```

第一条应该是固定出口，第二条是默认出口，两个 IP 应该不同。虚拟机里两条都应该是固定出口。

## 实际命中的规则（Mac）

Clash Verge 的内核控制口是一个 Unix socket。`clash-verge.yaml` 里写的路径可能不存在，服务模式下实际在这里：

```bash
S=/var/run/clash-verge-service/users/$(id -u)/verge-mihomo.sock
```

```bash
curl -s --unix-socket $S http://localhost/connections | python3 -c '
import json, sys, collections
c = collections.Counter()
for x in json.load(sys.stdin)["connections"]:
    m = x["metadata"]
    if "claude" in (m.get("processPath", "") + m.get("host", "")).lower() or "anthropic" in m.get("host", ""):
        c[m.get("host") or m["destinationIP"], x["rule"], x["chains"][-1]] += 1
for k, n in c.most_common(): print(n, *k)'
```

最后一列应该全是 `Claude-Exit`。如果出现别的，看第二列是哪条规则，它排在了进程规则前面。

规则顺序也从内核里看，别只看文件：

```bash
curl -s --unix-socket $S http://localhost/rules | python3 -c '
import json, sys
for i, r in enumerate(json.load(sys.stdin)["rules"]): print(i, r["type"], r["payload"][:60], r["proxy"])' | head -30
```

## 断了会不会漏

在能承受断网的时候做：

- **Mac：** 把 `EXIT_NODES` 临时改成不存在的名字，重新激活。`claude.ai` 应该打不开，其他网站正常。
- **虚拟机：** `sudo systemctl stop sing-box`，`curl -m 5 https://example.com` 应该超时。再启动 sing-box 恢复。

不想动线上配置，就跑仓库里的测试，它用假出口验证同样的事。
