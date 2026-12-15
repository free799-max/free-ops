"""模型供应商目录。

一处维护：后端用它做 choices、前端通过 /api/assistant/models/providers/
拉取同一份清单。所有供应商都要求提供 OpenAI 兼容接口（Azure OpenAI 走
LiteLLM 的 azure/ 前缀），因此配置里只需要 base_url + model + key。

模型名不预置：各家模型迭代很快，写死就会过期。前端提供「拉取模型」按钮，
直接调供应商的 GET {base_url}/models 取当前可用模型；拉不到或供应商不提供
该接口时手工填写即可。

参数策略：温度、最大输出、超时是独立字段；其余厂商特有参数（top_p、
frequency_penalty、api_version、extra_headers 等）统一放 extra_params，
调用时原样透传给 LiteLLM。
"""

CATALOG = [
    # ---------- 国内云厂商 ----------
    {
        "value": "deepseek",
        "label": "深度求索 DeepSeek",
        "group": "国内云厂商",
        "base_url": "https://api.deepseek.com/v1",
        "key_required": True,
        "note": "deepseek-chat 通用对话，deepseek-reasoner 带推理过程。",
    },
    {
        "value": "qwen",
        "label": "阿里云百炼（通义千问）",
        "group": "国内云厂商",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "key_required": True,
        "note": "百炼控制台创建 API Key，走 compatible-mode 兼容接口。",
    },
    {
        "value": "moonshot",
        "label": "月之暗面 Kimi",
        "group": "国内云厂商",
        "base_url": "https://api.moonshot.cn/v1",
        "key_required": True,
        "note": "长上下文模型按 128k/32k 命名，注意与业务上下文匹配。",
    },
    {
        "value": "zhipu",
        "label": "智谱 GLM",
        "group": "国内云厂商",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "key_required": True,
        "note": "GLM 的 v4 接口即 OpenAI 兼容层。",
    },
    {
        "value": "doubao",
        "label": "火山方舟（豆包）",
        "group": "国内云厂商",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "key_required": True,
        "note": "模型名可填模型 ID，也可填推理接入点 ID（ep-xxx）。",
    },
    {
        "value": "minimax",
        "label": "MiniMax",
        "group": "国内云厂商",
        "base_url": "https://api.minimaxi.com/v1",
        "key_required": True,
        "note": "部分账号需在控制台开通 OpenAI 兼容接口。",
    },
    {
        "value": "hunyuan",
        "label": "腾讯混元",
        "group": "国内云厂商",
        "base_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "key_required": True,
        "note": "使用混元 API Key，不是腾讯云 SecretId。",
    },
    {
        "value": "baidu",
        "label": "百度文心（千帆）",
        "group": "国内云厂商",
        "base_url": "https://qianfan.baidubce.com/v2",
        "key_required": True,
        "note": "千帆 v2 接口使用 Bearer 鉴权，兼容 OpenAI 协议。",
    },
    {
        "value": "stepfun",
        "label": "阶跃星辰 StepFun",
        "group": "国内云厂商",
        "base_url": "https://api.stepfun.com/v1",
        "key_required": True,
        "note": "step-1v 系列支持图片理解。",
    },
    {
        "value": "sensenova",
        "label": "商汤日日新",
        "group": "国内云厂商",
        "base_url": "https://api.sensenova.cn/compatible-mode/v1",
        "key_required": True,
        "note": "需使用 compatible-mode 路径。",
    },
    {
        "value": "baichuan",
        "label": "百川智能",
        "group": "国内云厂商",
        "base_url": "https://api.baichuan-ai.com/v1",
        "key_required": True,
        "note": "",
    },
    {
        "value": "siliconflow",
        "label": "硅基流动 SiliconFlow",
        "group": "国内云厂商",
        "base_url": "https://api.siliconflow.cn/v1",
        "key_required": True,
        "note": "一个 Key 可调多家开源模型，模型名带组织前缀。",
    },
    # ---------- 海外模型服务 ----------
    {
        "value": "openai",
        "label": "OpenAI",
        "group": "海外模型服务",
        "base_url": "https://api.openai.com/v1",
        "key_required": True,
        "note": "国内访问通常需要代理或中转网关。",
    },
    {
        "value": "azure_openai",
        "label": "Azure OpenAI",
        "group": "海外模型服务",
        "base_url": "https://<资源名>.openai.azure.com",
        "key_required": True,
        "note": "模型名填部署名；高级参数里必须带 api_version，如 2024-10-21。",
    },
    {
        "value": "anthropic",
        "label": "Anthropic Claude",
        "group": "海外模型服务",
        "base_url": "https://api.anthropic.com/v1",
        "key_required": True,
        "note": "使用 Anthropic 的 OpenAI 兼容端点，模型名不要带 anthropic/ 前缀。",
    },
    {
        "value": "gemini",
        "label": "Google Gemini",
        "group": "海外模型服务",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_required": True,
        "note": "走 Google 的 OpenAI 兼容入口，Key 来自 AI Studio。",
    },
    {
        "value": "xai",
        "label": "xAI Grok",
        "group": "海外模型服务",
        "base_url": "https://api.x.ai/v1",
        "key_required": True,
        "note": "",
    },
    {
        "value": "mistral",
        "label": "Mistral AI",
        "group": "海外模型服务",
        "base_url": "https://api.mistral.ai/v1",
        "key_required": True,
        "note": "codestral 适合代码场景。",
    },
    {
        "value": "groq",
        "label": "Groq",
        "group": "海外模型服务",
        "base_url": "https://api.groq.com/openai/v1",
        "key_required": True,
        "note": "推理速度快，适合低延迟场景。",
    },
    {
        "value": "together",
        "label": "Together AI",
        "group": "海外模型服务",
        "base_url": "https://api.together.xyz/v1",
        "key_required": True,
        "note": "",
    },
    {
        "value": "fireworks",
        "label": "Fireworks AI",
        "group": "海外模型服务",
        "base_url": "https://api.fireworks.ai/inference/v1",
        "key_required": True,
        "note": "模型名带 accounts/... 前缀。",
    },
    {
        "value": "deepinfra",
        "label": "DeepInfra",
        "group": "海外模型服务",
        "base_url": "https://api.deepinfra.com/v1/openai",
        "key_required": True,
        "note": "",
    },
    {
        "value": "perplexity",
        "label": "Perplexity",
        "group": "海外模型服务",
        "base_url": "https://api.perplexity.ai",
        "key_required": True,
        "note": "自带联网检索，接口不支持 function calling。",
    },
    {
        "value": "cerebras",
        "label": "Cerebras",
        "group": "海外模型服务",
        "base_url": "https://api.cerebras.ai/v1",
        "key_required": True,
        "note": "",
    },
    # ---------- 聚合与网关 ----------
    {
        "value": "openrouter",
        "label": "OpenRouter",
        "group": "聚合与网关",
        "base_url": "https://openrouter.ai/api/v1",
        "key_required": True,
        "note": "模型名带厂商前缀，一个 Key 聚合多家模型。",
    },
    {
        "value": "modelscope",
        "label": "魔搭 ModelScope",
        "group": "聚合与网关",
        "base_url": "https://api-inference.modelscope.cn/v1",
        "key_required": True,
        "note": "社区托管推理，模型名带组织前缀。",
    },
    {
        "value": "oneapi",
        "label": "One API / New API 网关",
        "group": "聚合与网关",
        "base_url": "https://gateway.example.com/v1",
        "key_required": True,
        "note": "自建或企业统一网关，模型名以网关配置为准。",
    },
    {
        "value": "compatible",
        "label": "自定义 OpenAI 兼容",
        "group": "聚合与网关",
        "base_url": "",
        "key_required": False,
        "note": "任何实现了 /v1/chat/completions 的服务都可接。",
    },
    # ---------- 本地部署 ----------
    {
        "value": "ollama",
        "label": "本地 Ollama",
        "group": "本地部署",
        "base_url": "http://127.0.0.1:11434/v1",
        "key_required": False,
        "note": "无需 API Key，确保 ollama serve 已启动并已 pull 模型。",
    },
    {
        "value": "vllm",
        "label": "本地 vLLM",
        "group": "本地部署",
        "base_url": "http://127.0.0.1:8000/v1",
        "key_required": False,
        "note": "模型名与 vLLM 启动时的 --served-model-name 一致。",
    },
    {
        "value": "lmstudio",
        "label": "LM Studio",
        "group": "本地部署",
        "base_url": "http://127.0.0.1:1234/v1",
        "key_required": False,
        "note": "打开 Local Server 后即可使用。",
    },
    {
        "value": "xinference",
        "label": "Xinference",
        "group": "本地部署",
        "base_url": "http://127.0.0.1:9997/v1",
        "key_required": False,
        "note": "模型名填 Xinference 中注册的 model uid。",
    },
    {
        "value": "localai",
        "label": "LocalAI",
        "group": "本地部署",
        "base_url": "http://127.0.0.1:8080/v1",
        "key_required": False,
        "note": "",
    },

]

PROVIDER_MAP = {item["value"]: item for item in CATALOG}


def provider_choices():
    """Django choices，标签保持简短，避免表格里过长。"""
    return [(item["value"], item["label"]) for item in CATALOG]


def provider_catalog():
    return CATALOG


def provider_label(value):
    item = PROVIDER_MAP.get(value)
    return item["label"] if item else value
