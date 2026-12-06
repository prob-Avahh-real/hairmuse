# HairMuse

发型参谋：先量脸型比例和打理预算，再用确定性引擎排序，并给出能递给发型师的沟通卡。

## 用途与 Target 判定

| 平台 | 需要? | 方式 |
|------|-------|------|
| 移动端 | 可选 | 手机浏览器打开本地页面；`/watch` 是窄屏视图，不是独立穿戴协议 |
| 智能硬件 | 不适用 | 无戒指/手杖输入 |

## 命令

```bash
python3 -m pytest
```

## Harness / Loop（助手）

- 遵循根 `/Users/skat/AGENTS.md` Harness + Loop
- Guide = 本文件；Sensor = `python3 -m pytest`
- 同类失误第二次 → 规则或测试（棘轮）

## 验证环 / Done

```bash
python3 -m pytest
```

**Done 示例**：上面的验证命令通过。目标表里标成可选或未实现的壳可以搁置。
