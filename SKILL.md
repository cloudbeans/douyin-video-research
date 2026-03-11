---
name: douyin-video-research
description: 在用户要找抖音视频推荐、筛选某个主题的优质抖音内容，或要对某条抖音视频做详细内容介绍时使用。适用于“帮我看看抖音上有什么好的……视频”“推荐几个讲……的抖音”“总结这条抖音讲了什么”“提取这条抖音的字幕/转写/要点”等场景。该 skill 固化了抖音候选搜索、视频元数据解析、官方字幕检测、帧抽取、OCR 或语音转写回退、以及输出推荐清单与详细摘要的流程。
---

# Douyin Video Research

## 概览

这个 skill 用来把“找抖音视频”和“讲清楚视频内容”做成可复用流程。

优先级顺序：
- 先给用户高质量推荐清单
- 推荐清单自动生成评分和推荐等级
- 再对指定视频做证据化摘要
- 对路亚类视频，自动生成可读性更高的结构化教学笔记
- 明确区分是官方字幕、语音转写、画面 OCR，还是基于画面与元数据的保守推断

## 触发条件

出现下面任一类请求时使用：
- 用户要找某个主题的抖音优质视频
- 用户要你推荐“值得看”的抖音教学内容
- 用户给了一条抖音链接，让你总结内容
- 用户要字幕、转写、逐段要点、详细摘要
- 用户要比较多条抖音视频并给出选题价值或学习价值

## 工作流

### 1. 推荐视频

先用网页搜索找候选，不要只报第一条结果。

推荐搜索方式：
- `site:douyin.com/video 主题词`
- `site:jingxuan.douyin.com/m/video 主题词`
- `主题词 抖音 路亚 教学`

候选拿到后，用 `scripts/resolve_douyin_video.py` 统一解析链接，补齐：
- 视频标题
- 作者
- 发布时间
- 点赞 / 收藏 / 评论等基础热度
- 时长
- 是否存在官方字幕字段

推荐时按下面维度打分：
- 是否明显是教学向，而不是纯展示或带货
- 是否和用户主题强相关
- 标题与文案是否能看出具体技法
- 是否是系列内容的一部分
- 是否足够新
- 是否有值得复看的收藏价值

输出时每条至少给：
- 视频标题与链接
- 为什么值得看
- 主要讲什么
- 适合谁看
- 你对内容价值的判断依据
- 自动评分与推荐等级

### 2. 总结单条视频

先跑：

```bash
python3 scripts/resolve_douyin_video.py "<抖音链接或 aweme_id>"
```

如果用户要详细摘要，再跑：

```bash
python3 scripts/prepare_douyin_video.py "<抖音链接或 aweme_id>"
```

这个脚本会：
- 下载视频
- 提取关键帧
- 生成联系图
- 抽取音频
- 按需执行 ASR 转写
- 产出一个 `manifest.json`

然后按下面顺序取证：

1. 官方字幕  
   看 `subtitle_infos` / `caption_infos`

2. 语音转写  
   现在支持两级回退：
   - 优先 `DashScope / Qwen-3-ASR-Flash`
   - 其次本地 `faster-whisper`
   - 如果检测到路亚钓鱼语境，会自动做一层术语纠错，并保留 `raw_text/raw_segments`

3. 画面 OCR  
   如果视频带烧录字幕，尝试从关键帧识别

4. 保守推断  
   如果没有字幕也没有 ASR，就基于标题、文案、关键帧、讲解场景做摘要，并明确标注“推断”

5. 路亚摘要生成  
   如果识别出路亚钓鱼语境，默认直接把纠错后的转写交给 OpenAI 兼容接口上的大模型摘要链路整理成固定 JSON 结构。当前默认模型是豆包 `doubao-seed-2-0-pro-260215`。只有显式传 `--summary-provider rule` 时，才会走规则摘要。最终输出 `summary.json` 与 `summary.md`

6. 推荐清单自动评分  
   对每个候选视频自动生成 `score.json` 与 `score.md`，给出总分、推荐等级、维度分和评分依据

### 3. 输出规范

摘要必须显式标注信息来源：
- `来源：官方字幕`
- `来源：语音转写`
- `来源：语音转写 + 术语纠错`
- `来源：语音转写 + 术语纠错 + 摘要润色`
- `来源：画面 OCR`
- `来源：元数据 + 关键帧推断`

如果用户要“完整字幕 / 完整逐字稿”，不要直接给整段原文。
改为：
- 提供短摘录
- 提供详细摘要
- 提供结构化笔记

## 常用命令

解析单条视频：

```bash
python3 scripts/resolve_douyin_video.py "https://www.iesdouyin.com/share/video/7472304205315820851"
```

准备视频证据：

```bash
python3 scripts/prepare_douyin_video.py "7472304205315820851"
```

带转写和摘要的调用方式：

```bash
python3 scripts/prepare_douyin_video.py "7472304205315820851" \
  --transcribe \
  --asr-provider auto \
  --summary-provider openai \
  --asr-context "路亚、标点、翘嘴、鳜鱼、米诺、VIB、亮片"
```

确保本地抖音 MCP 已运行：

```bash
bash scripts/start_douyin_service.sh
```

## ASR 环境

### DashScope

如果环境里已配置：

```bash
export DASHSCOPE_API_KEY="..."
```

则 `prepare_douyin_video.py --transcribe` 会优先调用阿里百炼。

### 本地 faster-whisper

如果没密钥，就走本地 `faster-whisper`。

可选环境变量：

```bash
export DOUYIN_ASR_LOCAL_MODEL=large-v3
export DOUYIN_ASR_DEVICE=cpu
export DOUYIN_ASR_COMPUTE_TYPE=int8
```

默认模型现在就是 `large-v3`。如果你显式传 `--asr-model`，它会覆盖默认值。

### 路亚术语纠错

如果标题、话题、上下文或转写文本里检测到路亚钓鱼语境，转写结果会自动执行一层术语纠错。

当前重点修正常见误识别：
- `陆亚 -> 路亚`
- `滑尖/花间/华尖 -> 铧尖`
- `摇口 -> 咬口`
- `做雕/作料 -> 作钓`
- `重鱼 -> 中鱼`
- `赢风 -> 迎风`

纠错结果会保留：
- `raw_text`
- `raw_segments`
- `corrections_applied`

### 路亚摘要润色器

路亚语境下，skill 会继续把转写整理成：
- 一句话总结
- 核心要点
- 实操步骤
- 注意点
- 带时间戳的证据片段

摘要链路当前默认是：
- `OpenAI 兼容接口摘要`

如果你只想排查问题或离线验证，可显式传：
- `--summary-provider rule`

这一步不会伪装成“官方字幕”，而是明确标注为基于转写整理出的教学笔记。

当前已做场景分流：
- `标点复现 / 模式复制`
- `翘嘴炸水 / 窗口回访`

如果暂时识别不出更细的子场景，会退回通用路亚摘要模式，并保留证据边界说明。

可选环境变量：

```bash
export DOUYIN_GLM_API_KEY="..."
export OPENAI_API_KEY="..."
export OPENAI_MODEL="doubao-seed-2-0-pro-260215"
export OPENAI_BASE_URL="https://ark.cn-beijing.volces.com/api/v3"
```

也支持从本地私有配置文件读取同样的字段，不建议把 key 写进仓库。

### 推荐清单自动评分器

评分器当前会输出这些维度：
- `teaching_value`
- `beginner_friendliness`
- `technique_density`
- `credibility`
- `freshness`
- `engagement`

并生成：
- `total_score`
- `recommendation_level`
- `score_reasons`

评分是启发式的，用于排序和解释，不是平台官方数据。

## 输出模板

### 推荐清单

- 标题 + 链接
- 推荐理由
- 主要内容
- 适合人群
- 可信度说明

### 单视频摘要

- 视频基础信息
- 内容主线
- 关键技巧 / 观点
- 适用场景
- 我能确认的内容
- 我只能推断的内容

## 注意事项

- 抖音页经常没有官方字幕，先检查，不要默认存在
- `yt-dlp` 对抖音直链提取常常需要 cookies，优先走页面 JSON 解析
- 如果只有关键帧，没有字幕或 ASR，要明确说明摘要的证据边界
- 对教学类视频，优先总结“方法、步骤、适用条件、常见误区”，不要只复述标题
