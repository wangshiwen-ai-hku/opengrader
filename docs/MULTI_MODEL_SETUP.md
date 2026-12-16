# 🔑 多模态 AI 模型 API Key 获取与配置教程 (API Keys Setup)

OpenGrader 支持主流国内外多模态大模型，您可以自由选择任一厂商或多个厂商的模型，并可在 Web 工作台中随时切换。

---

## 快速配置流程

在项目根目录下创建 `.env` 文件（或从 `.env.example` 复制）：

```bash
cp .env.example .env
```

用任意文本编辑器打开 `.env`，填入您拥有的 API Key 即可。无需全部填写，**只需填入您想使用的那个厂商即可**。

---

## 1. Google Gemini (推荐，极速多模态)

### 方式一：Google AI Studio API Key（最推荐，简单个人账号）
1. 访问 [Google AI Studio](https://aistudio.google.com/app/apikey)。
2. 点击 **Get API key**，创建一个新的 API Key。
3. 在 `.env` 中填入：
   ```ini
   GEMINI_API_KEY=AIzaSyYourGeminiApiKeyHere...
   DEFAULT_AI_MODEL=gemini-2.5-flash
   ```

### 方式二：Google Cloud Vertex AI（企业/学术机构服务账号）
1. 在 GCP 控制台中为项目启用 Vertex AI API。
2. 创建 Service Account（服务账号）并授予 `Vertex AI User` 权限。
3. 生成并下载 JSON 密钥文件，重命名为 `credentials.json` 放置在项目根目录（或设置 `GOOGLE_APPLICATION_CREDENTIALS` 环境变量）。
4. 在 `.env` 中设置（**注意：使用服务账号时请将 `GEMINI_API_KEY` 留空或注释掉**）：
   ```ini
   GOOGLE_APPLICATION_CREDENTIALS=/path/to/credentials.json
   GOOGLE_CLOUD_PROJECT=your-gcp-project-id
   GOOGLE_CLOUD_LOCATION=global
   ```

### 方式三：Google Cloud Vertex AI Express Mode（API Key 直连 Vertex AI）
如果你使用的是 Vertex AI Express Mode 生成的 API Key，可在 `.env` 中设置：
```ini
GEMINI_API_KEY=your_vertex_express_api_key
GOOGLE_GENAI_USE_VERTEXAI=true
DEFAULT_AI_MODEL=gemini-2.5-flash
```

---

## 2. OpenAI (GPT-4o mini / GPT-4o)

1. 访问 [OpenAI Platform](https://platform.openai.com/api-keys)。
2. 点击 **Create new secret key** 并保存生成的密钥。
3. 在 `.env` 中填入：
   ```ini
   OPENAI_API_KEY=sk-proj-YourOpenAIApiKeyHere...
   DEFAULT_AI_MODEL=gpt-4o-mini
   ```
4. *可选*：如果您使用 OneAPI / NewAPI / 代理中转，可自定义 Base URL：
   ```ini
   OPENAI_BASE_URL=https://your-api-proxy.com/v1
   ```

---

## 3. Anthropic Claude (Claude 3.5 Sonnet / Haiku)

1. 访问 [Anthropic Console](https://console.anthropic.com/settings/keys)。
2. 点击 **Create Key**。
3. 在 `.env` 中填入：
   ```ini
   ANTHROPIC_API_KEY=sk-ant-api03-YourClaudeApiKeyHere...
   DEFAULT_AI_MODEL=claude-3-5-sonnet-20241022
   ```

---

## 4. 智谱 AI (GLM-4V / GLM-4V-Plus，国内直连无需翻墙)

1. 访问 [智谱开放平台](https://open.bigmodel.cn/usercenter/apikeys)。
2. 注册并领取新用户免费算力包，复制生成的 API Key。
3. 在 `.env` 中填入：
   ```ini
   ZHIPUAI_API_KEY=your_zhipu_api_key_here
   DEFAULT_AI_MODEL=glm-4v-plus
   ```

---

## 5. 月之暗面 Kimi (Moonshot Vision，国内直连)

1. 访问 [Moonshot 开放平台](https://platform.moonshot.cn/console/api-keys)。
2. 创建并复制 API Key。
3. 在 `.env` 中填入：
   ```ini
   MOONSHOT_API_KEY=sk-your_moonshot_api_key_here
   DEFAULT_AI_MODEL=moonshot-v1-8k-vision-preview
   ```

---

## 6. DeepSeek / 自定义聚合路由 (OneAPI / NewAPI / Ollama)

任何兼容 OpenAI Vision 格式的接口均可直接接入：
```ini
CUSTOM_API_KEY=sk-your-custom-key
CUSTOM_BASE_URL=https://your-router-endpoint.com/v1
DEFAULT_AI_MODEL=deepseek-chat
```

---

## 验证配置是否生效

配置完成后，在终端运行以下命令测试连接：

```bash
# 测试特定学生的 AI 评分
python grade.py ai-grade "张三" -m "gpt-4o-mini"
```

终端将打印大模型的各题分析结果与评级推荐。
