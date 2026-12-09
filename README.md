# AI-Based Early Detection of Online Child Predators Using NLP and Explainable AI

CSD415 Group 2 · Vimal Jyothi Engineering College, Chemperi

Arjun Pramod Yadhav, Adithya Krishnan, Devapriya Suresh, Job Tony

Project guide: Adarsh Dilip Kumar T P

Conversation Review is a moderator dashboard for authorized text chats. It accepts ordered turns, highlights advisory alerts, and records a reviewer-scoped analysis history. The app never takes enforcement action.

## Quick start

Use Docker with Compose. Copy `.env.example` to `.env`. Set `REVIEW_USERS_JSON` to a JSON object mapping reviewer usernames to unique strong passwords. Docker Compose accepts a single-quoted value, for example `REVIEW_USERS_JSON='{"moderator":"replace-this-before-running"}'`.

```sh
docker compose up --build
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), sign in, and select **Try example**. The synthetic fixture demonstrates one alert at turn 4 with a score of 0.65. It is a functional example with illustrative rules and carries no accuracy claim.

For development without Docker, use Python 3.11 or 3.12 and Node 22:

```sh
python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
python -m unittest discover -s tests -v
python -m uvicorn review.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Export `REVIEW_USERS_JSON` in the launch shell or pass a configured dotenv file with `--env-file .env` after installing `python-dotenv`. PowerShell syntax is `$env:REVIEW_USERS_JSON = '{"moderator":"your-own-password"}'`.

## Input and API

Use UTF-8. Order is the file's row order. An optional timestamp must be an ISO 8601 datetime. Limits are 512 KiB, 150 turns, and 2,000 characters per message.

| Format | Input |
| --- | --- |
| TXT | One `Speaker: message` per nonempty line |
| CSV | Header with `speaker,text` and optional `timestamp` |
| JSON | Array of objects with `speaker`, `text`, and optional `timestamp`, or a `messages` wrapper |

`POST /api/login` creates an HTTP-only session. Send multipart uploads as `file` to `/api/demo/analyses` or `/api/model/analyses`. See `/docs` for the API contract and `/health` for readiness. Trained-model mode returns 503 while a checkpoint is unavailable. The dashboard offers SHAP on request after a fresh model upload. Demo indicators and model attributions have separate labels.

## Architecture and deployment

[Deploy the synthetic demo to Render](https://render.com/deploy?repo=https%3A%2F%2Fgithub.com%2Farjunyadhav%2FChildPredator). The Blueprint uses Render's free Docker plan and prompts for `REVIEW_USERS_JSON` during setup. Use synthetic data on this deployment. The service sleeps when idle, and the SQLite history resets on restart, spin-down, or redeploy. See [Render free-tier limits](https://render.com/docs/free).

The React/TypeScript app and FastAPI API share an origin. FastAPI normalizes the input, scores each prefix, and stores output metadata in SQLite. The hosted Docker image uses a non-root process. Deploy it on a Docker service that provides HTTPS, a persistent writable volume at `/data` for UID 10001, and a secret environment variable named `REVIEW_USERS_JSON`. Configure a health probe for `/health`, one service instance, HTTPS-only access, and host-side rate limiting for sign-in and model requests. The container listens on the platform's `PORT` or on 8000. Set `REVIEW_SECURE_COOKIE=1` on HTTPS. Keep account secrets out of logs and rotate sign-in secrets through the hosting provider. Local Compose binds only to loopback. To use an approved checkpoint, build with `--build-arg INSTALL_ML=1`, mount its directory read-only, and set `REVIEW_CHECKPOINT`.

Saved records contain reviewer identity, time, model metadata, speaker aliases, scores and indicator names. Flagged turns retain their message text for the reviewer’s Incidents view. Unflagged text, original files, speaker identifiers, and SHAP tokens are excluded from saved history. Uploaded files can be temporarily spooled by the HTTP parser and are closed when the request ends. The browser keeps the current file in memory for attribution requests. History expires after 30 days and is purged on authenticated access. Delete removes the SQLite record immediately. Hosting backups and external upload copies have their own retention. Sessions expire after eight hours.

## Training and evaluation

`requirements-ml.txt` installs the optional research stack. Provide a local JSONL manifest with one object per conversation. Fields are a unique `id`, a preassigned `split` (train, validation, test), ordered `messages`, optional globally stable `participants`, one `turn_labels` entry per turn (0, 1, or null for unannotated), and optional one-based `actionable_onset`.

```sh
python -m pip install -r requirements-ml.txt
python -m review.research train --dataset data/authorized.jsonl --checkpoint models/hybrid --architecture hybrid --version hybrid-1
python -m review.research train --dataset data/authorized.jsonl --checkpoint models/distilbert --architecture distilbert --version distilbert-1
python -m review.research train --dataset data/authorized.jsonl --checkpoint models/svm --architecture svm --version svm-1
python -m review.research evaluate --dataset data/authorized.jsonl --checkpoint models/svm --architecture svm --output data/svm-results.json
python -m review.research evaluate --dataset data/authorized.jsonl --checkpoint models/hybrid --output data/hybrid-results.json
python -m review.research evaluate --dataset data/authorized.jsonl --checkpoint models/distilbert --output data/distilbert-results.json
```

An independent DistilBERT encoder embeds individual turns. The hybrid head runs its BiLSTM over each observed prefix and uses both final hidden states. The baseline uses the newest turn's embedding. Scores are sigmoid-transformed model outputs. Calibration has not been established. The SVM baseline uses a transformed decision margin. Load only SVM checkpoint files you created or trust. The threshold is selected by validation F1. The test runner reports metrics for annotated turns with the same incoming conversations for all models. Fully annotated negative conversations supply the false-alert denominator. Independently annotated actionable onset is needed for alert-delay measurements. Timings cover full-conversation scoring on CPU, including tokenization, with the recorded conversation lengths.

Create participant-disjoint splits before forming any prefixes. Supply globally consistent aliases wherever identities are known. The loader rejects exact duplicates after case/whitespace normalization and participant overlap. Review near-duplicates and overlapping source corpora upstream. Unknown labels stay unknown. In particular, avoid expanding a participant or conversation label into positive labels on every message. Stage prediction remains unavailable. To add it, establish a documented stage codebook, have two trained reviewers label turns independently using observable context, record adjudication and agreement, and validate the resulting stage model independently. Onset should be independently annotated, using one-based indices and a documented intervention policy.

| Benchmark | Status |
| --- | --- |
| DistilBERT + BiLSTM | Training path implemented. Held-out metrics pending authorized turn annotations. |
| DistilBERT baseline | Training path implemented. Held-out metrics pending the same split. |
| TF–IDF SVM | Training path implemented. Held-out metrics pending the same split. |
| Synthetic workflow | Fixture demonstrates a rule-based advisory alert at turn 4, with secrecy and private channel indicators. |

### Dataset provenance

- [PAN12 archive](https://zenodo.org/records/3713280) and [task documentation](https://pan.webis.de/clef12/pan12-web/sexual-predator-identification.html). The archive is accessible and the task documents participant identification and distinctive lines. Review release terms and annotation suitability locally before use.
- [Perverted Justice provenance and overlap](https://aclanthology.org/2021.acl-long.386/). PAN12 draws from PJ conversations. Confirm reuse rights and stable provenance before working with a separate PJ copy.
- [PANC construction and access](https://gitlab.com/early-sexual-predator-detection/eSPD-datasets). Reconstructing PANC requires PAN12 and by-request ChatCoder2 access. Conversation-level labels alone cannot support the annotated-turn benchmark.

No research corpus is bundled. Submit only data you have authorization to analyze. Do not combine overlapping corpora as independent validation.

## Integrations

**WhatsApp Web and Discord extension.** Start the local dashboard at http://127.0.0.1:8000/. In Chrome or Edge, open the extensions page, enable Developer mode, and use **Load unpacked** to select the `extension/` folder. If it is already installed, reload it there.

1. Open an authorized conversation at `web.whatsapp.com` or a channel or DM at `discord.com/channels/…`.
2. In the extension popup, select **Capture visible messages** and review the preview.
3. Select **Open in dashboard**, sign in if prompted, and select **Analyze upload**. Use **Synthetic demo** when no trained message-level checkpoint is configured.

Capture runs only when triggered. It reads rendered text in the active conversation, uses speaker aliases, and caps the preview at 150 turns and 2,000 characters per turn. The popup holds the capture in memory and transfers it to the local dashboard only when requested. Attachments, off-screen history, and background monitoring are outside the capture scope. The extension uses `activeTab`, `scripting`, and loopback access for the handoff. WhatsApp Web and Discord interface changes can affect capture. Local fixture tests exercise the capture logic. A signed-in browser test is needed to verify the live interfaces.

**Discord.** Install `requirements-discord.txt`, set `DISCORD_TOKEN` and `DISCORD_GUILD_ID`, and run `python -m review.discord_bot`. Install in an authorized test server with the bot and application command scopes. Moderators with Manage Messages can use `/review_chat` with explicitly submitted `Speaker: message` text. Replies are ephemeral. The adapter reads no channel history and stores no Discord submissions. The synthetic command handler has a local mock check. Live Discord needs a test server and bot credentials.

## Research references

- An et al. [Revisiting Early Detection of Sexual Predators via Turn-level Optimization](https://arxiv.org/abs/2503.06627) motivates turn-level detection.
- Chehbouni et al. [Enhancing Privacy in the Early Detection of Sexual Predators Through Federated Learning and Differential Privacy](https://arxiv.org/abs/2501.12537) discusses privacy trade-offs. This app runs centralized inference.
- Waezi and Fani, *Enhancing Online Grooming Detection via Backtranslation Augmentation*, COLING 2025, discusses class imbalance. Any future augmentation belongs exclusively in the training split.
- Leiva-Bianchi et al., *Effectiveness of Machine Learning Methods in Detecting Grooming: A Systematic Meta-Analytic Review*, Scientific Reports 2025, motivates evaluating simpler baselines.
- Hamm and McKeever, [Comparing Machine Learning Models with a Focus on Tone in Grooming Chat Logs](https://pmc.ncbi.nlm.nih.gov/articles/PMC12222207/), motivates error analysis.
- Street et al., *Enhanced Online Grooming Detection Employing Context Determination and Message-Level Analysis*, Intelligent Systems with Applications 2025, motivates evaluating conversation context.

### Manglish chat analysis

Dashboard uploads and the browser extension apply a local phrase glossary to Romanized Malayalam before scoring. Mixed messages can contain untranslated words. Message Review shows the original and English rendering when text changes. Incidents retains the original and rendering for flagged turns. Nonflagged translated text is available in the immediate upload response only.

For broader dashboard translation, run Ollama locally with a Malayalam-capable model installed, set REVIEW_MANGLISH_MODEL to that installed model name, then restart the API. This mode submits each message to the loopback Ollama service before scoring. It needs a local model and can increase analysis time. The browser popup always uses its bundled glossary. The translated-message pipeline has no Malayalam accuracy benchmark.
