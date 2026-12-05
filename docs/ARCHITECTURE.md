# 架构与扩展点

## 1. 分层与职责

| 层 | 文件 | 职责 | 禁止 |
|----|------|------|------|
| 入口 | `server.py` / `cli.py` | HTTP/终端 I/O、会话注册表 | 写推荐逻辑 |
| Agent | `core/agent.py` | 工具循环、trace、会话状态 | 编造分数/风险 |
| 人设 | `core/prompts.py` | 访谈顺序、语气、安全边界 | 塞事实数据 |
| 引擎 | `core/scoring.py` `faceshape.py` | 判型、硬约束、打分、多样化 | 依赖网络/DOM |
| 知识 | `data/styles.json` | 发型与剪发规格 | 写代码特判 |
| 呈现 | `core/brief.py` `card.py` | 沙龙卡、护理、HTML/Markdown | 改分数结论 |
| 客户端 | `web/` | 表单、对话、结果注入 | 自行计算推荐 |

依赖方向单向：入口 → agent → 引擎 → 数据；`card.py` 只被入口调用。

## 2. 脸型量化

输入四个厘米测量：脸长（发际线中点→下巴尖）、脸宽（颧骨最宽）、额宽（额角）、下颌宽（下颌角），可选下颌角。

```
r_len = 脸长/脸宽   r_fore = 额宽/脸宽   r_jaw = 下颌宽/脸宽
```

六个原型的典型比例：

| 原型 | r_len | r_fore | r_jaw | 下颌角 |
|------|-------|--------|-------|--------|
| 鹅蛋 | 1.42 | 0.88 | 0.78 | 120° |
| 圆 | 1.24 | 0.90 | 0.88 | 118° |
| 方 | 1.34 | 0.93 | 0.93 | 128° |
| 长 | 1.72 | 0.88 | 0.80 | 119° |
| 心形 | 1.44 | 0.97 | 0.70 | 112° |
| 菱形 | 1.55 | 0.79 | 0.75 | 116° |

每个原型的相似度 = 各维度高斯核的乘积（σ = 0.12 / 0.07 / 0.08 / 7°），归一化成概率。

- **不假装确定**：top1 与 top2 概率差 < 0.07（或 top1 < 0.32）时标 `mixed`，打分对两种轮廓按概率加权。
- **合理性校验**：测量超范围直接报字段级错误，不做「差不多就行」的猜测。
- 自报脸型走 `face_source=self_report`，卡片会明确没有置信度。

**诚实边界**：原型与容差来自造型师常用经验比例，不是临床标准；只用于发型建议。

## 3. 匹配引擎

### 3.1 硬约束

见 README 表格。每条 reason 都是稳定的机器可读字符串（`face_mismatch`、`avoided:厚重刘海`…），用于 UI 解释与测试断言。

硬约束命中后不会静默丢弃：仍参与打分，但只能作为「备选」进入结果，并在卡片上写明冲突。合格方案不足 3 个时才补入备选。

### 3.2 软打分

`score = clamp(5, 98, 50 + 0.5 × raw)`，raw 由 README 的权重表相加。分数不是概率，不跨用户比较。

### 3.3 多样化

1. 主方案 = 最高分**剪发**（kind=cut）。刘海/造型不能当主方案。
2. 其余按分数补 family 不重复的方案。
3. 不足才放宽 family，并返回 `diversity_note`。
4. 主方案置顶，其余按分数降序。

## 4. Agent 工具契约

7 个工具：`update_profile` / `measure_face` / `search_styles` / `evaluate_style` / `recommend` / `salon_brief` / `finish`。

- 所有工具返回 `{"ok": bool, ...}`；失败带 `reason` 与可执行的 `hint`。
- `update_profile` 原子更新：任一字段非法整批拒绝（`ProfileError` 带字段名）。
- `recommend` 会写入 `session.result`；`finish` 在无结果时返回 `no_result`，不允许假装完成。
- 循环上限 8 轮，超出抛 `AgentError(max_rounds)`，不做无限空转。
- 每轮工具调用写 `session.trace`，前端只展示工具名序列（连续同名合并为 ×N）。

### 失败模式

| 失败 | 表现 | 处理 |
|------|------|------|
| 无 API key | `LLMError` | 服务返回 503 `llm_unavailable`；自测路径不受影响 |
| 模型空回复（推理预算耗尽） | `LLMError(finish_reason)` | 瞬时故障有界重试；耗尽后显式报错，不把空串交给修复 |
| 工具参数非法 | `{ok:false, field, reason}` | 作为 tool 消息回灌，模型可修正 |
| 超出轮数 | `AgentError` | 422 + trace，UI 显示失败原因 |
| 知识库损坏 | `KnowledgeError` | 启动即失败（fail loud），不降级成假推荐 |

## 5. 如何扩展

### 加一个发型（不需要改代码）

1. 在 `data/styles.json` 的 `styles` 里加条目，填齐 `REQUIRED_STYLE_KEYS`（校验在 `knowledge.py`）。
2. `face_fit` / `texture_fit` / `density_fit` 权重取 −2…2；至少写一条 `risk`。
3. `cut` 六个字段必须能直接读给发型师听。
4. 跑 `pytest tests/test_knowledge.py`，完整性检查会拦住缺字段与重复 id。

### 加一个「明确不要」选项

1. `core/types.py` 的 `AVOIDS` 加词。
2. `core/scoring.py` 的 `_avoid_rules` 加映射条件。
3. `tests/test_scoring.py` 加一条断言。

### 加一个脸型

1. `FACES` / `FACE_ZH` / `FACE_TRAITS` 加条目。
2. `PROTOTYPES` 加比例原型。
3. 每个 style 的 `face_fit` 加权重（缺失默认 0，但完整性测试会提醒覆盖度）。
4. `tests/test_faceshape.py` 参数化测试自动覆盖新原型。

### 加一种视觉输出

`core/card.py` 的 `render_*` 函数返回完整片段，入口只负责注入。新增输出（如图片海报）复用 `brief` + `care_plan`，不要重算分数。

## 6. 打包与验收

- `pyproject.toml` 声明 `package-data`：`data/styles.json` + `web/*`。**只验证 editable install 不够**，必须 `pip wheel` 后在独立 venv 验证静态资源与示例数据存在。
- CI：Python 3.11 与 3.13，`pip install -e ".[dev]"` → `pytest` → `hairmuse demo` 冒烟。
- 前端验收：桌面 1200、手机 390、手表 280 三个视口断言 `scrollWidth == innerWidth`，并截图目检。

## 7. 已知遗留

- 会话只在内存中，服务重启丢失；落盘在 M2。
- 照片量测未做；当前靠四测量或自测。
- Android APK 未打包：产品依赖服务端，直接打壳没有意义；M2 需要先有可部署的 API 地址。
- 知识库 28 条，覆盖常见轮廓；未覆盖黑人卷发/接发/假发等专门场景。
