# Podcast & Interview Indexer

CS 345 / CSC 645 Azure AI Speech semester project (Product 7).
**Track 1:** Azure AI Search. **Track 2:** Terraform. **Part H (graduate):** confidence-aware retry.

Upload or record an audio file. The app transcribes it (Azure AI Speech), finds people, topics and sentiment (Azure AI Language), cuts it into timed segments, reads a short summary aloud (neural text to speech), and adds every segment to an Azure AI Search index so you can search all episodes and filter by person, topic or sentiment.

Live app: https://cs345-speech-surendra.azurewebsites.net
Same app built by Terraform: https://cs345-tf-surendra.azurewebsites.net

## Architecture

```
browser (upload / record)
   |  POST /process
   v
Flask app on Azure App Service (F1, Linux, Python 3.11)
   1. stage.speech_to_text    Azure AI Speech, continuous recognition
        -> Part H: low-confidence words flagged, retry with another language hint, scores to SQLite
   2. stage.language_analysis Azure AI Language: entities, key phrases, sentiment per segment
   3. stage.search_index      Azure AI Search index "podcast-segments" (one document per segment)
   4. stage.text_to_speech    Azure AI Speech neural voice reads a summary
   |
   +--> OpenTelemetry --> Application Insights / Log Analytics (spans, custom metrics)
```

Audio is converted in a temp folder and deleted. Only text is stored (`data/episodes/*.json` is the source of truth; the search index can be rebuilt from it with `POST /reindex`).

## Endpoints

| Endpoint | What it does |
|---|---|
| `POST /transcribe` | audio in, JSON out: `transcript`, `language`, `duration_seconds`, `confidence`, `words` (plus Part H flags) |
| `POST /analyze` | `{"text": "..."}` in, key phrases / entities / sentiment out |
| `POST /process` | main endpoint: transcribe, analyze, index, speak a summary. Returns 201 |
| `GET /search?q=&person=&topic=&episode=` | Azure AI Search with facets (falls back to local search if Search is not configured) |
| `POST /reindex` | rebuild the search index from stored episodes |
| `GET /episodes`, `GET /episodes/<id>` | list and read stored episodes |
| `GET /voices` | available neural voices |
| `GET /telemetry-summary` | in-memory summary of recent pipeline calls (G8) |
| `GET /stats` | Part H: aggregate confidence statistics from SQLite |
| `GET /health` | `{"status":"ok"}` |

Errors: unsupported or unreadable audio is **415**. File over 25 MB is **413**. No speech found is **422**. Missing file is **400**.

## Setup (local)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill in your own values
PORT=5001 python app.py            # http://localhost:5001
```

You also need **ffmpeg** (`brew install ffmpeg` or `sudo apt install ffmpeg`).
`.env` is in `.gitignore`. Never commit it. Environment variables are listed in `.env.example`.

```bash
python -m pytest -q                # tests use fakes for Azure, so no keys are needed
curl -F "audio=@my-recording.m4a" -F "title=Glacier basics" http://localhost:5001/process
python -m indexer.reindex          # load stored episodes into Azure AI Search
```

## Provision the Azure resources (CLI)

Region notes: Azure for Students allows only a few regions, and App Service F1 had quota 0 in North Central US, so the web app and search service are in Sweden Central.

```bash
az group create -n cs345-speech-rg -l northcentralus
az cognitiveservices account create -n cs345-speech   -g cs345-speech-rg --kind SpeechServices --sku F0 -l northcentralus --yes
az cognitiveservices account create -n cs345-language -g cs345-speech-rg --kind TextAnalytics   --sku F0 -l northcentralus --yes
az monitor log-analytics workspace create -g cs345-speech-rg -n cs345-logs -l northcentralus
az monitor app-insights component create --app cs345-insights -g cs345-speech-rg -l northcentralus --workspace cs345-logs
az search service create -n cs345-search-surendra -g cs345-speech-rg --sku free -l swedencentral
az appservice plan create -n cs345-speech-plan -g cs345-speech-rg -l swedencentral --sku F1 --is-linux
az webapp create -n cs345-speech-surendra -g cs345-speech-rg -p cs345-speech-plan --runtime "PYTHON:3.11"
az webapp config set -n cs345-speech-surendra -g cs345-speech-rg --startup-file startup.sh
# then set the values from .env.example as app settings, and deploy:
az webapp deploy -g cs345-speech-rg -n cs345-speech-surendra --src-path deploy.zip --type zip
```

`startup.sh` installs ffmpeg on cold start and runs gunicorn (`app:app`).

## Track 1: Azure AI Search

Each transcript segment is one search document (`id`, `episodeId`, `episodeTitle`, `startSec`, `endSec`, `text`, `people`, `topics`, `sentiment`). `GET /search` runs the query with OData filters and returns results, facet counts, `latency_ms` and the `backend` that answered. Code: `indexer/azsearch.py`. Search latency is recorded as the custom metric `search_latency_ms`, and indexing has its own span (`stage.search_index`).

## Track 2: Terraform

`terraform/` creates a second, complete environment with one command: resource group `cs345-tf-rg`, Log Analytics, Application Insights, App Service plan and web app. The one-per-subscription free services (Speech, Language, Search) are read as data sources.

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # fill in your own values (git-ignored)
./up.sh        # init, apply, zip deploy
./down.sh      # destroy everything this configuration created
```

## Part H: confidence-aware retry (graduate)

`indexer/confidence.py`:
- Words with confidence below **0.70** are flagged and highlighted in the page.
- If the overall confidence is below **0.85**, the audio is sent to Azure Speech again with another language hint (en-US to en-GB, and back). The better result is kept.
- Every attempt, every word score and every retry decision is written to SQLite (`data/confidence.db`).
- `GET /stats` returns the aggregates: average, min and max confidence, retries triggered and improved, and the share of low-confidence words.

## Observability

`indexer/telemetry.py` sends OpenTelemetry spans and custom metrics (`stt_confidence`, per-stage latency, entity counts, `search_latency_ms`) to Application Insights. `GET /telemetry-summary` shows the same data without the portal. Alert rule: `low-stt-confidence` (average `stt_confidence` below 0.8).

## Cleanup

```bash
cd terraform && ./down.sh
az group delete --name cs345-speech-rg --yes --no-wait
```

## Test recordings

Scripts and expected answers are in `test-data/`. All recordings are self-recorded. Audio files are not committed.
