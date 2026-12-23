// 用法：node tests/apply-guard.mjs claude-guard.js < config.json > config.json
// Clash Verge 是把脚本里的 main() 拿出来调用的，这里照做。
import fs from "node:fs";
const source = fs.readFileSync(process.argv[2], "utf8");
const main = new Function(`${source}\nreturn main;`)();
process.stdout.write(JSON.stringify(main(JSON.parse(fs.readFileSync(0, "utf8")))));
