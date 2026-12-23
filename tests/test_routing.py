#!/usr/bin/env python3
"""用真的 mihomo 内核验证 claude-guard.js，不碰系统代理和 TUN。

需要 python3、node 和 mihomo。mihomo 不在 PATH 里时：
  MIHOMO=/Applications/Clash\\ Verge.app/Contents/MacOS/verge-mihomo python3 tests/test_routing.py

两个出口都换成本机假代理，它们只记录收到的 CONNECT 目标，不会真的连外网。
"""
import copy
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "mac/clash-verge/claude-guard.js"
MIHOMO = os.environ.get("MIHOMO") or shutil.which("mihomo")

BASE = {
    "mode": "rule",
    "log-level": "debug",
    "ipv6": False,
    "proxy-groups": [{"name": "PROXY", "type": "select", "proxies": ["main"]}],
    "rules": ["IP-CIDR,127.0.0.0/8,DIRECT,no-resolve", "DOMAIN-SUFFIX,example.cn,DIRECT", "MATCH,PROXY"],
}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeProxy:
    """HTTP CONNECT 代理：记下目标，回 200，然后关掉。"""

    def __init__(self):
        self.targets = []
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(3)
                try:
                    line = conn.recv(4096).split(b"\r\n")[0].decode()
                    self.targets.append(line.split()[1])
                    conn.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                except (OSError, IndexError):
                    pass

    def close(self):
        # 先 shutdown 才能叫醒阻塞在 accept 里的线程，否则端口还会再接一个连接
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def saw(self, host):
        return any(t.startswith(host + ":") for t in self.targets)


def guard(config):
    out = subprocess.run(["node", str(ROOT / "tests/apply-guard.mjs"), str(GUARD)],
                         input=json.dumps(config), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class Core:
    def __init__(self, config):
        self.dir = tempfile.mkdtemp()
        self.port = free_port()
        config = dict(config, **{"mixed-port": self.port})
        # 测试不需要 DNS 监听；fake-ip 只在 TUN 下有意义
        path = Path(self.dir, "config.yaml")
        path.write_text(json.dumps(config))
        self.log = open(Path(self.dir, "log"), "w+")
        self.proc = subprocess.Popen([MIHOMO, "-d", self.dir, "-f", str(path)], stdout=self.log, stderr=self.log)
        for _ in range(100):
            if self.proc.poll() is not None:
                break
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError(self.text())

    def text(self):
        self.log.flush()
        return Path(self.dir, "log").read_text()

    def tcp(self, host, port=443):
        with socket.create_connection(("127.0.0.1", self.port), 5) as s:
            s.settimeout(6)
            s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
            try:
                s.recv(200)
                s.sendall(b"x")
                s.recv(200)
            except OSError:
                pass
        time.sleep(0.3)

    def udp(self, host, port=443):
        """SOCKS5 UDP ASSOCIATE，发一个包。"""
        with socket.create_connection(("127.0.0.1", self.port), 5) as s:
            s.settimeout(5)
            s.sendall(b"\x05\x01\x00")
            s.recv(2)
            s.sendall(b"\x05\x03\x00\x01" + b"\0" * 6)
            relay = struct.unpack(">H", s.recv(10)[8:10])[0]
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
                name = host.encode()
                u.sendto(b"\0\0\0\x03" + bytes([len(name)]) + name + struct.pack(">H", port) + b"x",
                         ("127.0.0.1", relay))
            time.sleep(0.6)

    def stop(self):
        self.proc.terminate()
        self.proc.wait(10)
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)


@unittest.skipUnless(MIHOMO, "没找到 mihomo，设置 MIHOMO=/path/to/mihomo")
class Routing(unittest.TestCase):
    def setUp(self):
        self.exit, self.main = FakeProxy(), FakeProxy()
        self.addCleanup(self.exit.close)
        self.addCleanup(self.main.close)

    def config(self, with_exit=True):
        c = copy.deepcopy(BASE)
        c["proxies"] = [{"name": "main", "type": "http", "server": "127.0.0.1", "port": self.main.port}]
        if with_exit:
            c["proxies"].append({"name": "fixed-exit", "type": "http", "server": "127.0.0.1", "port": self.exit.port})
        return c

    def core(self, config):
        core = Core(config)
        self.addCleanup(core.stop)
        return core

    def test_claude_uses_fixed_exit_and_rest_uses_main(self):
        core = self.core(guard(self.config()))
        for host in ("claude.ai", "api.anthropic.com", "platform.claude.com", "x.claudeusercontent.com", "160.79.104.10"):
            core.tcp(host)
            self.assertTrue(self.exit.saw(host), host)
            self.assertFalse(self.main.saw(host), host)
        core.tcp("example.com")
        self.assertTrue(self.main.saw("example.com"))
        self.assertFalse(self.exit.saw("example.com"))

    def test_dead_exit_fails_closed(self):
        config = guard(self.config())
        self.exit.close()
        core = self.core(config)
        core.tcp("claude.ai")
        self.assertIn("claude.ai:443", core.text())
        self.assertFalse(self.main.saw("claude.ai"))

    def test_missing_exit_node_rejects(self):
        config = guard(self.config(with_exit=False))
        group = next(g for g in config["proxy-groups"] if g["name"] == "Claude-Exit")
        self.assertEqual(group["proxies"], ["REJECT"])
        core = self.core(config)
        core.tcp("claude.ai")
        self.assertFalse(self.main.saw("claude.ai"))

    def test_udp_is_rejected_and_would_leak_without_the_guard(self):
        # 默认出口换成支持 UDP 的 SS，才看得出 UDP 会不会落到它上面
        def with_udp_main(c):
            c["proxies"][0] = {"name": "main", "type": "ss", "server": "127.0.0.1", "port": self.main.port,
                               "cipher": "aes-128-gcm", "password": "test", "udp": True}
            return c

        config = guard(with_udp_main(self.config()))
        core = self.core(config)
        core.udp("claude.ai")
        line = next(l for l in core.text().splitlines() if "[UDP]" in l and "claude.ai:443" in l)
        self.assertIn("REJECT", line)

        config["rules"] = [r for r in config["rules"] if not r.startswith("AND,((NETWORK,UDP)")]
        core = self.core(config)
        core.udp("claude.ai")
        line = next(l for l in core.text().splitlines() if "[UDP]" in l and "claude.ai:443" in l)
        # 没有拦截规则时，Claude-Exit 的规则被跳过，落到了 MATCH,PROXY
        self.assertRegex(line, r"PROXY.*Match|Match.*PROXY")

    def test_rule_order_and_idempotence(self):
        config = self.config()
        config["rules"].insert(2, "GEOSITE,cn,DIRECT")
        once = guard(config)
        self.assertEqual(guard(once), once)
        rules = once["rules"]
        first = lambda prefix: next(i for i, r in enumerate(rules) if r.startswith(prefix))
        self.assertEqual(first("AND,((NETWORK,UDP)"), 0)
        self.assertLess(first("DOMAIN-SUFFIX,claude.ai,"), first("IP-CIDR,127.0.0.0/8,"))
        self.assertLess(first("IP-CIDR,127.0.0.0/8,"), first("PROCESS-"))
        self.assertLess(first("PROCESS-"), first("GEOSITE,cn,"))
        self.assertEqual(once["dns"]["nameserver-policy"]["+.claude.ai"][0], "https://1.1.1.1/dns-query#Claude-Exit")
        self.assertEqual(once["dns"]["nameserver"][0], "https://1.1.1.1/dns-query#PROXY")


if __name__ == "__main__":
    unittest.main()
