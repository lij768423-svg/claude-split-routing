# 虚拟机的出网

Mac 上的分流靠规则写得对，虚拟机这套靠防火墙：除了隧道，没有别的路能出去。

## 路径

```
虚拟机里的程序
  → sing-box TUN（singtun0）
  → 虚拟机 127.0.0.1:19443
  → ssh -R 反向隧道（宿主机发起）
  → 宿主机 127.0.0.1:19446，mihomo 的 HTTP 入站，带账号
  → 中继
  → 固定出口
```

隧道由宿主机主动连进虚拟机。虚拟机里没有宿主机的登录凭据，也不知道中继和出口的地址密码，只有本机 HTTP 入站的一组账号。

## 三道保险

| | 文件 | 挡什么 |
|---|---|---|
| nftables | [`nftables.conf`](../vm/nftables.conf) | 出入站默认丢弃。物理网卡上只留宿主机发起的 SSH |
| sing-box | [`config.json`](../vm/sing-box/config.json) | `strict_route` 接管全部路由；`default_interface: lo` 让它自己的连接也只能走回环 |
| 宿主机 mihomo | [`config.yaml`](../host/mihomo/config.yaml) | 主规则是 `MATCH,REJECT`；入站的子规则先拒绝私网、回环、tailnet，再送固定出口 |

sing-box 崩溃、隧道断开、中继挂掉，结果都是断网。第三道还保证虚拟机不能借代理反过来访问你的内网。

UDP 全部拒绝，DNS 除外：53 端口被 sing-box 劫持，改成经固定出口的 DoH 查询。

## 同一台机器上还有别的用户

[`config.multi-user.json`](../vm/sing-box/config.multi-user.json) 按 Linux 用户分流：UID 1001 只有 Claude 的域名和地址段走固定出口，其余走另一个出口（示例里是 `127.0.0.1:19447`，要自己在宿主机上再开一个入站，再加一条 `ssh -R`）；其他用户仍然全部走固定出口。适合在同一台虚拟机里跑别的机器人，又不想占用固定出口的流量。

DNS 对两类用户都走固定出口。

## 安装顺序

顺序错了会把自己锁在外面，或者装到一半没网。

1. **先装软件。** 防火墙一生效，隧道没通之前虚拟机就没网了。
2. **宿主机：** 渲染好的 `host/mihomo/` 放好，`docker compose up -d`。
3. **宿主机：** 给隧道生成一把专用密钥，公钥加进虚拟机的 `authorized_keys`，启用 `claude-vm-exit-tunnel.service`（用户级 unit，记得 `loginctl enable-linger`）。
4. **虚拟机：** 确认入站通了。把账号换成你自己的，应该返回固定出口的 IP：

   ```bash
   curl -x http://127.0.0.1:19443 -U 'vm:密码' https://claude.ai/cdn-cgi/trace
   ```

5. **虚拟机：** 放好 `/etc/sing-box/config.json`（权限 600）和 `/etc/systemd/resolved.conf.d/90-tun-dns.conf`，启动 sing-box。
6. **虚拟机：** 最后才放 `/etc/nftables.conf` 并启用 `nftables`。留一个控制台窗口（`virsh console`）以防 SSH 断开。
7. 启用 `https-time-sync.timer`。UDP 全拦意味着 NTP 不通，时钟会慢慢走偏。

## 中继

[`relay/sing-box.json`](../relay/sing-box.json) 只做一件事：收 Mac 来的 SS-2022，转给固定出口。宿主机不经过它，而是把中继当跳板，自己直接拨固定出口。
