# Infinity AI: free LLM API providers (source of truth)

Last checked: 2026-12-19. Free tiers change often: confirm limits in each provider console before you rely on them. Rows marked (unconfirmed) were seen in only one source.

## Summary

Many companies offer free API keys. Each stone switches to the next free provider when the current one returns “limit reached” (HTTP 429). Two caveats:

- Free limits change often. The numbers below come from the sources linked, checked on 19 Dec 2026. Groq and Google no longer print free numbers in their docs; they show them in your own dashboard after signup. So treat each number as a guide and confirm it in the console after you make the key.
- Switch between different companies, not between many accounts at the same company. The second pattern can break terms of service (see “Risks”).

## The six roles (stones)

The source doc had coding, reasoning, research, images/documents, math and long documents. You also asked for image, prompting and testing. My proposal:

| # | Role | What it does | Why this split |
| --- | --- | --- | --- |
| 1 | Coding | Writes and fixes code | Clear job, good free coding models exist |
| 2 | Reasoning and math | Step-by-step thinking, maths, planning | Math and reasoning use the same “thinking” models, so one stone is enough |
| 3 | Research | Answers with live web search | Needs a model with search built in, different from the rest |
| 4 | Images | Makes pictures from text | Needs image models, not chat models |
| 5 | Long documents | Reads big PDFs, files, screenshots | Needs a very large context window (how much text the model can read at once) |
| 6 | Prompting and testing | Improves the user’s prompt before other stones run, then checks their answers | Your two asks fit one fast, cheap model that acts as a helper and judge |

Infinity AI itself is the router: it reads the request, picks the stone, and handles switching.

Name note: “Thanos” and “Infinity Stones” are Marvel trademarks. Fine as private code names; use your own name if you publish on GitHub.

## Best five to start

These five give a key in minutes with no card and cover all six stones. Checked 19 Dec 2026.

| Rank | Provider | Why | Stones |
| --- | --- | --- | --- |
| 1 | Google AI Studio (Gemini) | Strongest free models, 1M-token context, built-in Google Search | 2, 3, 5 |
| 2 | Groq | Very fast, simple key page | 1, 2, 6 |
| 3 | OpenRouter | One key, about 17 free models, built-in fallback list | backup for all |
| 4 | Cloudflare Workers AI | Only solid free image generator (FLUX) plus chat models | 4, 6 |
| 5 | Tavily | 1,000 free web searches a month for the research stone | 3 |

## Fallback order per stone

Infinity AI moves down each row when a provider returns a 429 (limit reached) or fails. Keyless services sit at the end because anyone can use them, so they are slow and can stop without notice.

| Stone | 1st | 2nd | 3rd | 4th | 5th |
| --- | --- | --- | --- | --- | --- |
| 1 Coding | Groq gpt-oss-120b | OpenRouter Nemotron 3 Ultra :free | NVIDIA NIM GLM-5.3 Flash | Cloudflare gpt-oss-120b | Kilo Gateway kilo-auto/free (no key) |
| 2 Reasoning and math | Gemini 3.8 Flash | Groq gpt-oss-120b | NVIDIA NIM | Z.AI GLM-4.7-Flash | OpenRouter :free |
| 3 Research | Gemini Flash with Google Search grounding | Tavily search + Groq model | Exa or Firecrawl search + OpenRouter model | You.com free search (100/day) + any model | Cohere Command A |
| 4 Images | Cloudflare FLUX | CLōD (5 images/day) | Pollinations (key, earned credit) | none confirmed | none |
| 5 Long documents | Gemini Flash (1M) | OpenRouter Nemotron 3.5 Super VL :free (1M) | Kilo Gateway Nemotron (1M, no key) | Z.AI GLM-4.7-Flash (200K) | Cohere Command A (256K) |
| 6 Prompting and testing | Groq gpt-oss-20b | Cloudflare Gemma 4 or Llama | Requesty :free | Vaaya gpt-oss-20b | OVH (no key, 2 per minute) |

Weak spots: images (one strong free source) and research (search quotas are monthly).

## Full catalogue: providers that are free today

“Training” means whether the free tier may use your prompts to improve its products. “Not stated” means no clear statement was found. Sources: the Free-LLM directory (rebuilt nightly, last sync 19 Dec 2026), the awesome-free-llm-apis list, OmniRoute’s free-tier audit (16 Dec 2026), and the provider pages linked in Sources. Items marked (unconfirmed) were seen in one list only.

### Chat and code models

| Provider | Key page | Free limits | Card | Training | Best free models | Stones |
| --- | --- | --- | --- | --- | --- | --- |
| Google AI Studio | https://aistudio.google.com/apikey | About 5 to 30 per minute by model; daily numbers only shown in AI Studio | No | Yes, outside EU/UK/Switzerland; humans may read | Gemini 3.8 Flash, 3.6 Flash, 3.5 Flash-Lite, Gemma 4 31B | 2, 3, 5 |
| Groq | https://console.groq.com/keys | Free-LLM says 30/min, 1,000/day; another list says 10/min, 100/day, 200K tokens/day. Check your console. | No | Not stated | gpt-oss-120b, gpt-oss-20b, Qwen3.8 27B (reads images), Whisper | 1, 2, 6 |
| OpenRouter | https://openrouter.ai/keys | 20/min, 50/day across all free models; 1,000/day after a one-time $10 purchase | No | Some free providers may log prompts | Nemotron 3 Ultra 550B, Nemotron 3.5 Super VL, Gemma 4 31B, openrouter/free router | all |
| Cloudflare Workers AI | https://dash.cloudflare.com (AI > Workers AI) | 10,000 neurons/day shared, resets 00:00 UTC; going over fails, it does not bill | No | Not stated | gpt-oss-120b, Qwen3.8 27B, Gemma 4 26B, Llama 4 Scout, FLUX image | 1, 4, 6 |
| NVIDIA NIM | https://build.nvidia.com | About 40/min per model, not published | No, phone check | Yes: logged to improve NVIDIA products; testing only | GLM-5.3 Flash, Nemotron 3 Ultra, Gemma 4 31B, MiniMax M3.1 Flash | 1, 2 |
| Z.AI (GLM) | https://z.ai (API keys in account) | About 1 per second, about 1,000/day on Flash models | No, email | Not stated | GLM-4.7-Flash (200K), GLM-4.6V-Flash (images) | 2, 5 |
| Cohere | https://dashboard.cohere.com/api-keys | 20/min, 1,000 calls/month; non-commercial only | No | Not stated | Command A, Command A Reasoning, Command A Vision | 3, 5 |
| Kilo AI Gateway | No key needed (https://kilo.ai) | 200/hour per IP address | No | May route to providers that log prompts | kilo-auto/free, Nemotron 3 Ultra :free (1M) | 1, 5 |
| OVH AI Endpoints | No key needed (https://endpoints.ai.cloud.ovh.net) | 2/min per IP per model | No | Not stated; hosted in the EU | gpt-oss-120b, Qwen3.5 397B, Llama 3.3 70B | 6 |
| Requesty | https://app.requesty.ai | 20/min, 200/day for new accounts | No | Not stated | Gemma 4 31B, Nemotron 3.5 Lightning | 6, backup |
| Vaaya | https://vaaya.ai | 30/min, 200K tokens/day; needs a GitHub account 90+ days old | No | No (provider says) | gpt-oss-120b, DeepSeek V4 Flash (1M) | 1, 6 |
| CLōD | https://app.clod.io | 50/day, 200K tokens/day, plus 5 images/day | No | No (zero retention, provider says) | Gemma 4 31B, Qwen3.5 9B | 4, 6 |
| OrcaRouter (unconfirmed) | https://free-llm.com/provider/orcarouter | 10/min, 50/day | No | Not stated | GLM 5.3 Flash, DeepSeek V4.1 Flash | backup |
| AIHubMix (unconfirmed) | https://free-llm.com/provider/aihubmix | 5/min, 100/day, 1M tokens/day | No, email | Not stated | GLM 4.7 Flash, Gemma 4 31B | backup |
| Vercel AI Gateway | https://vercel.com (AI Gateway) | $5 credit every month | No, email | Depends on the model’s provider | gpt-oss-120b, GLM-4.7 Flash | backup |
| Ollama (on your own computer) | https://ollama.com | No limits except your hardware | No | No, nothing leaves your PC | gpt-oss-20b, Qwen3.8 27B, Gemma 4 | last resort for all text stones |

No-card but awkward (left out of fallback lists): Inpherio (25 calls/day, 2FA), Gonka Broker (about 1M tokens/month, real phone number), Plugsky, LLM.kiwi, GrexLabs, Kado, Routeway and other small new services in the Free-LLM directory. They are real today but new, with unclear terms, so use them only if the main ones are not enough.

Card required but never charged: Aion Labs (20K tokens/day, roleplay models), AxForge (3M tokens/30 days, EU, no logging), IBM watsonx Lite (300K tokens/month).

### Image generation

| Provider | Free amount | Card | Notes |
| --- | --- | --- | --- |
| Cloudflare Workers AI | Shares the 10,000 neurons/day; about 230 FLUX.1 schnell images a day (one test); FLUX.2 Dev also listed as free | No | Best option; same key as stones 1 and 6 |
| CLōD | 5 images/day, 3 videos/day, 5 premium images per lifetime | No | Same key as its chat models |
| Pollinations.ai | Free use paid from “Pollen” credit earned in the dashboard; key now required | No | Slow; anonymous use was removed |
| Agnes AI (unconfirmed) | About 30/min per third-party listings | No | Has an image model; not checked |

Gemini image models gave “limit reached” on the first request on a free key in a Sept 2026 test, so they are not counted as free.

### Web search (for the research stone)

These return search results that you then give to any chat model.

| Service | Free amount | Renews | Card |
| --- | --- | --- | --- |
| Tavily | 1,000 credits/month (basic search = 1 credit) | Monthly | No |
| Exa | About 2,500 Lite searches/month | Monthly | No |
| Firecrawl | 1,000 credits/month (2 credits per 10 results) | Monthly | No |
| You.com | 100 searches/day via its MCP server, no key | Daily | No |
| Jina Reader (s.jina.ai) | 10M tokens per new key (about 1,000 searches) | One-time | Not stated |
| Serper | 2,500 searches | One-time | No |
| SerpApi | 250 searches/month | Monthly | Not stated |
| Brave Search API | About 1,000 searches/month | Monthly | Yes |
| Gemini grounding | Google Search inside Gemini (default 1,500/day per project, not labelled free-only) | Daily | No |

Gone: Google Custom Search (closed to new users) and Bing Web Search API (retired).

### Embeddings (for searching your own documents later)

Gemini embedding models (same free key), Cloudflare Workers AI (BGE models, same neurons), Cohere Embed (trial key), Jina Embeddings (free tokens per key), Gonka Broker (BGE-M3). Voyage AI gives 200M free tokens per model, but only once.

### Dropped: no longer free

| Service | What happened |
| --- | --- |
| GitHub Models | Retired on 30 July 2026 |
| Mistral (La Plateforme) | Free mode no longer includes API access (Nov 2026) |
| Hugging Face Inference | Free accounts get no credits now (Nov 2026) |
| Cerebras | Now only $5 for 30 days, and only after adding a card |
| SambaNova | Must buy credits first |
| Together AI | $15 minimum purchase |
| Chutes | Paid plan for new signups |
| DeepSeek, xAI (Grok), DeepInfra, Nebius, AI21, Ollama Cloud, LLM7, Yi, Hetzner, Venice, Inference.net | Free tier ended |
| Runcrate | Most free models removed in Dec 2026 |

Trial-only, so left out: Fireworks, Scaleway (1M tokens once), Qwen/Alibaba (1M per model, 90 days), Hyperbolic ($1), Regolo (30 days), Inception Labs (100M tokens once), Vertex AI express (90 days), Upstage, Sarvam, Novita.

Left out because they need Chinese real-name ID: ModelScope, SiliconFlow, Zhipu BigModel China, Moark, iFlytek Spark, SenseNova, Volcengine.

## Signup checklists

Ranked by how fast you get a working key. The .env names match what LiteLLM reads, so the gateway finds them by itself. Steps are from the providers’ pages and community guides; screens can change a little.

1. **OpenRouter** (about 2 minutes): open https://openrouter.ai, sign in with Google or GitHub, open https://openrouter.ai/keys, click Create key, copy it once (it is shown only once). `.env`: `OPENROUTER_API_KEY=`
2. **Google AI Studio** (about 2 minutes): open https://aistudio.google.com/apikey, sign in with a Google account (18+), accept the terms, click Create API key, pick or create a project, copy the key. `.env`: `GEMINI_API_KEY=`
3. **Groq** (about 3 minutes): open https://console.groq.com, sign up with email or Google, go to API Keys (https://console.groq.com/keys), click Create API Key, name it, copy it once. Check your real limits under Settings > Limits. `.env`: `GROQ_API_KEY=`
4. **Tavily** (about 3 minutes): sign up at https://app.tavily.com, the dashboard shows a key straight away, copy it. `.env`: `TAVILY_API_KEY=`
5. **Cloudflare Workers AI** (about 5 minutes): sign up at https://dash.cloudflare.com and verify your email. Copy your Account ID (shown on the account home page or in the Workers AI section). Then go to My Profile > API Tokens > Create Token, use the “Workers AI” template, create it and copy the token once. `.env`: `CLOUDFLARE_ACCOUNT_ID=` and `CLOUDFLARE_API_KEY=`
6. **Z.AI** (about 5 minutes): sign up with email at https://z.ai, open API Keys in your account, create a key. `.env`: `ZAI_API_KEY=`
7. **Cohere** (about 3 minutes): sign up at https://dashboard.cohere.com, a trial key is made for you under API Keys. `.env`: `COHERE_API_KEY=`
8. **Exa / Firecrawl** (about 3 minutes each): sign up at https://dashboard.exa.ai or https://www.firecrawl.dev, copy the key from the dashboard. `.env`: `EXA_API_KEY=`, `FIRECRAWL_API_KEY=`
9. **NVIDIA NIM** (about 7 minutes): sign in at https://build.nvidia.com, join the free Developer Program, verify your phone, open any model and click Get API Key. `.env`: `NVIDIA_NIM_API_KEY=`
10. **Requesty, Vaaya, CLōD** (about 5 minutes each): sign up on their sites (Vaaya needs a GitHub account older than 90 days), create a key in the dashboard. `.env`: `REQUESTY_API_KEY=`, `VAAYA_API_KEY=`, `CLOD_API_KEY=`
11. **Kilo Gateway and OVH**: no signup. Use their base URLs with no key, as the last fallback.

Put every key in one `.env` file in the project folder, add `.env` to `.gitignore`, and never paste keys into code.

## Automatic switching: build or use a tool?

Use a tool. Writing your own switcher means handling errors, waiting periods and retries; these tools already do it.

**Option A: LiteLLM (recommended).** Free, open-source program you run yourself. You write one settings file: list each provider key, group them by stone, and set fallbacks. On a rate-limit error it retries, puts the tired provider on a short “cooldown” (for example 30 seconds after 3 failures), and moves to the next one. Your app talks to one address and never sees the switch. Source: https://docs.litellm.ai/docs/proxy/reliability

Rough shape of the settings file (one stone shown):

```yaml
model_list:
  - model_name: coding-groq
    litellm_params: {model: groq/openai/gpt-oss-120b, api_key: os.environ/GROQ_API_KEY}
  - model_name: coding-openrouter
    litellm_params: {model: openrouter/<free model>:free, api_key: os.environ/OPENROUTER_API_KEY}
router_settings:
  fallbacks: [{"coding-groq": ["coding-openrouter"]}]
  allowed_fails: 3
  cooldown_time: 30
```

**Option B: OpenRouter alone.** One key, one account. You send a “models” list in priority order, and OpenRouter tries the next one on any error, including rate limits. List only “:free” models or you may be charged. Simplest to set up, but the free budget is small: 50 requests a day in total, or 1,000 a day after a one-time $10 purchase. Source: https://openrouter.ai/docs/guides/routing/model-fallbacks

**Best mix:** LiteLLM in front, with OpenRouter as one of the providers in each stone’s list.

## Design notes

- **One format for every stone.** Many services copy the OpenAI request format, so one piece of code works with any of them: only the base URL, key and model name change. Groq, Gemini, OpenRouter, Cloudflare and most providers in the catalogue offer this format too, so each stone can be just three settings. LiteLLM already uses this idea.
- **Big models use up a free budget faster.** Some services count large models at 2 to 4 times the cost of small ones. So stone 6 (prompting and testing) and simple requests should use small, fast models, and big models should be kept for coding and reasoning.
- **Watch the daily allowance.** Show how much free budget each stone has left, so a long task does not stop halfway. LiteLLM can log usage for each key.
- **Test small first, free for learning only.** Send one tiny “say hello” request to each new key before using it, and plan to move a stone to a paid, trusted provider if the project becomes real.

Further lists of free APIs: https://github.com/nejib1/Free-LLM and https://github.com/mnfst/awesome-free-llm-apis

**Left out: APInex** (apinex.bond), It claims about 21 free models, a daily token budget and about 5 requests per minute, with no card. Not used because it does not explain what it does with prompts, no independent review was found, and 5 requests per minute is lower than the providers above. If you want to try it, use it only as the last fallback in a stone, and only for test data.

## Risks

- **Many accounts or projects at one company:** likely against the rules. Community answers on Google’s forum point to the Google APIs Terms (section 2(d)) that ban getting around documented limits, and say rotating several free projects “should not be assumed compliant”; Google staff gave no clear yes. OpenRouter says more accounts or keys do not raise limits. Safe pattern: one account per company, switch between companies.
- **Sharing Infinity AI with other people:** some free tiers ban acting as a proxy or giving third parties access through your key (for example Fireworks, FriendliAI, NLP Cloud and Modal, per OmniRoute’s terms audit). Keep Infinity AI for your own use unless each user brings their own keys.
- **Data privacy on free tiers:** Google may use free-tier prompts and answers to improve its products, and human reviewers may read them; Google says not to send sensitive or personal data. Rule: never send passwords, personal data or private client files through free stones.
- **Age and use rules (Gemini):** you must be 18+, the API is meant for business or developer use, and apps for users in the EU, UK or Switzerland must use the paid tier.
- **Rate limits and change:** free limits can drop overnight (Google cut free quotas during 2025 to 2026). Keep every provider list at least two deep, and expect research and images to run out first.
- **Quality differences:** a fallback model can be weaker than the main one, so answers may change in quality when Infinity AI switches. Stone 6 (testing) helps catch that.
- **Keys are secrets:** keep them in a .env file or environment variables, never in code you push to GitHub.

## Recommendation: simplest first version

1. Make the five starter keys yourself: Google AI Studio, Groq, OpenRouter, Cloudflare and Tavily (see Signup checklists).
2. Run LiteLLM on your computer with one settings file that defines the six stones and their fallback lists above.
3. Write a tiny “Infinity AI” script that sends each request to the right stone name. Start with the user choosing the stone from a menu; add automatic stone picking later.
4. Test by forcing a failure (for example, put a wrong key first) and check that the next provider answers.

This gives real automatic switching with almost no custom code. Skip paid credits until you hit the free limits in normal use.

## Sources

- OpenRouter, Free LLM APIs compared (updated 24 Sep 2026): https://openrouter.ai/blog/tutorials/free-llm-apis-compared/
- OpenRouter limits: https://openrouter.ai/docs/api/reference/limits
- OpenRouter FAQ: https://openrouter.ai/docs/faq
- OpenRouter model fallbacks: https://openrouter.ai/docs/guides/routing/model-fallbacks
- Gemini rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
- Gemini API Additional Terms: https://ai.google.dev/gemini-api/terms
- Google forum, multiple projects as fallback: https://discuss.ai.google.dev/t/subject-question-about-multiple-projects-and-fallback-keys-in-a-gemini-powered-app/203894
- Groq rate limits: https://console.groq.com/docs/rate-limits
- Free LLM API resources list (cheahjs): https://www.mintlify.com/cheahjs/free-llm-api-resources/introduction
- LiteLLM fallbacks: https://docs.litellm.ai/docs/proxy/reliability
- Free image generation APIs tested (Sep 2026): https://toolfreebie.com/free-image-generation-api/
- Free-LLM directory, rebuilt nightly (synced 19 Dec 2026): https://github.com/nejib1/Free-LLM and its changelog https://github.com/nejib1/Free-LLM/blob/main/FREE-TIER-CHANGELOG.md
- awesome-free-llm-apis: https://github.com/mnfst/awesome-free-llm-apis
- OmniRoute free-tier audit (16 Dec 2026), removed providers and terms notes: https://github.com/diegosouzapw/OmniRoute/blob/main/docs/reference/FREE\_TIERS.md
- GitHub Models retirement notice: https://docs.github.com/en/github-models/use-github-models/prototyping-with-ai-models
- Free search APIs compared (3 Dec 2026): https://costbench.com/best/free-search-apis-for-ai-agents/
- Tavily credits: https://docs.tavily.com/guides/api-credits
- Free-LLM provider pages: https://free-llm.com/provider/groq-cloud, https://free-llm.com/provider/cloudflare-workers-ai, https://free-llm.com/provider/google-ai-studio, https://free-llm.com/provider/chutes-ai
