# noVNC 远程桌面是怎么连上的

```
http://127.0.0.1:16081/vnc.html?autoconnect=1&resize=remote
```

地址是本机的，桌面在另一台机器的虚拟机里，中间是一条 SSH 隧道。

## 每一跳

```mermaid
flowchart LR
  B[浏览器] --> P[Mac<br/>127.0.0.1:16081]
  P -- "ssh -L -J 宿主机" --> W[虚拟机 127.0.0.1:6080<br/>websockify + noVNC]
  W --> T[127.0.0.1:5901<br/>TigerVNC :1]
  T --> D[XFCE 桌面]
```

| 位置 | 谁在监听 | 文件 |
|---|---|---|
| Mac `127.0.0.1:16081` | launchd 拉起的 `ssh -L` | [`local.claude-desktop-tunnel.plist`](../mac/launchd/local.claude-desktop-tunnel.plist) |
| 虚拟机 `127.0.0.1:6080` | websockify，兼做 noVNC 静态网页 | [`claude-novnc.service`](../vm/systemd/claude-novnc.service) |
| 虚拟机 `127.0.0.1:5901` | TigerVNC | [`claude-desktop.service`](../vm/systemd/claude-desktop.service) |

三个端口都只听回环，局域网里扫不到。能不能连上由 SSH 密钥决定。

## 地址里的参数

| 部分 | 作用 |
|---|---|
| `vnc.html` | noVNC 自带的完整界面，左侧有工具条和剪贴板 |
| `autoconnect=1` | 打开就连，不用点「连接」 |
| `resize=remote` | 让远端桌面改成浏览器窗口的大小，字不会糊。`scale` 是缩放画面，`off` 是原样 |

`-geometry 1600x1000` 只是初始大小，连上以后 `resize=remote` 会改掉它。

## 安装

虚拟机里：

```bash
sudo apt install tigervnc-standalone-server tigervnc-tools novnc websockify xfce4 dbus-x11
```

```bash
mkdir -p ~/.vnc && tigervncpasswd ~/.vnc/passwd
```

VNC 密码只有前 8 位有效。把渲染好的 `vm/vnc/xstartup` 放到 `~/.vnc/xstartup`，两个 unit 放到 `/etc/systemd/system/`，然后：

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now claude-desktop claude-novnc
```

Mac 上先确认 `ssh -J 宿主机 用户@虚拟机` 能免密登录，再把渲染好的 plist 放到 `~/Library/LaunchAgents/`：

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.claude-desktop-tunnel.plist
```

隧道由 launchd 看着：断线后最多约 60 秒发现（20 秒一次心跳，3 次没回就退出），然后自动重连。

## 一定要设 VNC 密码

端口只在回环上，看起来用 `-SecurityTypes None` 不设密码也行。**其实不行。**

浏览器允许任何网页向 `ws://127.0.0.1:16081` 发起 WebSocket，而 websockify 默认不检查 `Origin`。实测把 `Origin` 设成 `https://evil.example`，照样返回 `101 Switching Protocols` 和 VNC 的握手内容。也就是说，如果浏览器自己不拦（新版 Chrome 会对访问本地网络弹授权，行为因浏览器和版本而异），你打开的某个网页就能连上这个桌面，看屏幕、敲键盘。

模板因此默认用 `VncAuth`。检查自己的有没有设：

```bash
python3 -c "
import socket
s = socket.create_connection(('127.0.0.1', 5901)); v = s.recv(12); s.sendall(v)
print(list(s.recv(s.recv(1)[0])))"
```

在虚拟机里跑，输出 `[2]` 是要密码，出现 `1` 就是不要密码。

## 从其他设备打开

可以在宿主机上把端口再转到 Tailscale 地址，手机和其他电脑就能开。这样一来，tailnet 里的每台设备都碰得到这个桌面，没设密码之前不要做。

做的话从宿主机直接 `ssh -L` 到虚拟机。别从 Mac 用 `ssh -R` 把 16081 再送回宿主机，那样多绕一圈，Mac 一睡眠别的设备就打不开。
