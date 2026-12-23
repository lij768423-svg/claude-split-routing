# 踩过的坑

**Claude 的 UDP 从默认出口漏出去。** 固定出口不支持 UDP 时，mihomo 会跳过那条规则往下匹配，不会拒绝。见 [mac-routing.md](mac-routing.md#为什么要拦-udp)。

**改了脚本不生效。** Clash Verge 直接改 `profiles/` 下的文件不会重载，要在「订阅」页重新激活。激活后用 `/rules` 确认，别信文件内容。

**重新激活后，手动选过的节点又回来了。** 开着 `store-selected` 时，Verge 会把以前手动固定的选择套回去，`fallback` 组也一样，自动切换就失效了。激活后看一眼 `/proxies` 里各组的 `fixed` 字段，应该是空的。

**`alive: true` 不代表节点能通。** 这是内核刚启动时的默认值。用 `/proxies/<名字>/delay` 实测。

**虚拟机时钟越走越慢。** 出站 UDP 全拦，NTP 就不通。我这边慢了约 20 秒，才发现网页界面把消息显示了两遍。[`https-time-sync`](../vm/sbin/https-time-sync) 改用 HTTPS 响应里的 `Date` 头校时。

**在虚拟机里扫端口，全部显示开放。** TUN 会替对方完成 TCP 握手，连不存在的地址也显示连上了。要看真实响应（HTTP 状态码、TLS 证书），并用 `192.0.2.1` 这种保留地址做对照。Mac 开着 TUN 时同理。

**重启宿主机的转发，虚拟机跟着断网。** 虚拟机的全部出网都经过它，没有备路。这是有意的，动它之前要知道。

**noVNC 偶尔断一下。** Mac 换网络或睡眠后，旧的 SSH 连接要等心跳超时才退出，最多约一分钟，之后 launchd 重连。刷新网页即可。

**以为只听回环就不用设 VNC 密码。** 见 [remote-desktop.md](remote-desktop.md#一定要设-vnc-密码)。
