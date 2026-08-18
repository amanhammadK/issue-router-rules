# Ticket Classifier AI

<p align="center">
  <img src="https://img.shields.io/badge/version-1.0.0-blue.svg" alt="Version">
  <img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License">
  <img src="https://img.shields.io/badge/node-20.x-brightgreen.svg" alt="Node.js">
  <img src="https://img.shields.io/badge/MCP-Server-orange.svg" alt="MCP">
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/ML-DistilBERT-red.svg" alt="ML">
</p>

<p align="center">
  <b>Automated Support Ticket Classification & Routing</b><br>
  <i>Multi-signal NLP classification with category detection, urgency scoring, sentiment analysis, and team routing — exposed as an MCP tool.</i>
</p>

---

## What It Does

Ticket Classifier AI is an MCP server that classifies incoming support tickets across multiple dimensions simultaneously. It analyzes subject and description text to determine category, urgency, and sentiment, then routes the ticket to the appropriate team with a confidence score and auto-reply.

### Core Capabilities

| Capability | Description |
|-----------|-------------|
| **Multi-Category Classification** | Classifies into bug, feature request, billing, account, technical support, security, and performance categories |
| **Urgency Detection** | Three-tier urgency: high / medium / low — based on weighted keyword signals |
| **Sentiment Analysis** | Positive / negative / neutral detection with negation handling and intensifier support |
| **Complexity Scoring** | Rates technical complexity of the ticket (0–1) based on vocabulary density |
| **Team Routing** | Automatically suggests the responsible team (Engineering, Finance, Product, Security, etc.) |
| **Confidence Scoring** | Returns classification confidence based on signal strength |
| **Auto-Reply Generation** | Produces an automatic acknowledgment response |
| **Dual Implementation** | JavaScript classifier + optional Python ML inference pipeline |

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│              MCP Client / Host                   │
└──────────────────────┬──────────────────────────┘
                       │ MCP Protocol
┌──────────────────────▼──────────────────────────┐
│           Ticket Classifier AI Server            │
│                                                  │
│  ┌─────────────┐  ┌──────────────┐  ┌────────┐  │
│  │  Category    │  │  Urgency     │  │ Team   │  │
│  │  Classifier  │  │  Detector    │  │ Router │  │
│  └──────┬──────┘  └──────┬───────┘  └───┬────┘  │
│         │                │              │        │
│  ┌──────▼────────────────▼──────────────▼────┐   │
│  │         Confidence Calculator            │   │
│  └──────────────────────────────────────────┘   │
│                                                  │
│  ┌──────────────────────────────────────────┐   │
│  │  Python ML Pipeline (optional)           │   │
│  │  DistilBERT fine-tuned sentiment model   │   │
│  └──────────────────────────────────────────┘   │
└─────────────────────────────────────────────────┘
```

---

## Quick Start

### Prerequisites

- Node.js 18+ or 20+
- npm 9+
- Python 3.11+ (optional, for ML inference)

### Installation

```bash
git clone https://github.com/your-org/ticket-classifier-ai.git
cd ticket-classifier-ai
npm install
cp .env.example .env
```

### Run the Server

```bash
node index.js
```

---

## MCP Tools

### `classify_ticket`

Classify an IT support ticket by category, urgency, and routing.

**Input:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `subject` | string | Yes | Ticket subject line |
| `description` | string | Yes | Ticket description body |
| `priorityHint` | enum | No | `low`, `medium`, `high`, or `critical` — overrides detected urgency |

**Output:**

```json
{
  "subject": "Production server returning 500 errors",
  "category": "technical",
  "urgency": "high",
  "confidence": 0.92,
  "suggested_team": "Engineering",
  "routing_group": "L2_Engineering",
  "auto_reply": "We have received your technical ticket regarding \"Production server returning 500 errors\". Priority: high. Our Engineering team will respond shortly.",
  "analyzedAt": "2026-08-15T10:30:00Z"
}
```

### Classification Categories

| Category | Keywords | Team |
|----------|----------|------|
| `bug` | crash, error, broken, fail, exception, regression | Engineering |
| `feature_request` | feature, request, suggest, enhancement, roadmap | Product |
| `billing` | invoice, charge, refund, payment, subscription | Finance |
| `account` | login, password, access, locked, MFA, SSO | Identity & Access |
| `technical_support` | setup, install, configure, how to, guide | Customer Success |
| `security` | breach, vulnerability, hack, phishing, exploit | Security |
| `performance` | slow, latency, timeout, lag, bottleneck | Engineering |

### Urgency Levels

| Level | Keywords | Weight |
|-------|----------|--------|
| **Critical** | urgent, down, outage, production, data loss, security breach | 1.0 |
| **High** | blocker, blocking, cannot, critical, degraded | 0.8 |
| **Medium** | intermittent, sometimes, slow, performance | 0.5 |
| **Low** | minor, cosmetic, nice to have, suggestion | 0.3 |

### Routing Groups

Urgency determines routing tier:

- **Critical** → L3_Support
- **High** → L2_Engineering
- **Medium / Low** → L1_Helpdesk

---

## Python ML Pipeline

The repo includes a Python-based training and inference pipeline for fine-tuned sentiment classification.

### Training

```bash
python src/train.py
```

Trains a DistilBERT model on financial sentiment data, saved to `./models/finance_model`.

### Inference

```python
from src.inference import predict_sentiment

result = predict_sentiment("Revenue exceeded expectations this quarter.")
# Returns: "Positive"
```

### Dependencies

```
torch
transformers
datasets
```

Install with `pip install -r requirements.txt`.

---

## Configuration

### Environment Variables

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `NODE_ENV` | string | `development` | Environment mode |
| `PORT` | number | `8080` | HTTP server port |
| `LOG_LEVEL` | string | `info` | Logging verbosity |

---

## Docker

```bash
docker build -t ticket-classifier-ai:latest .
docker run -p 8080:8080 --env-file .env ticket-classifier-ai:latest
```

---

## Testing

```bash
npm test
```

Covers classifier logic, MCP protocol compliance, edge cases, and schema validation.

---

## Development

### Scripts

| Command | Description |
|---------|-------------|
| `npm start` | Start the MCP server |
| `npm test` | Run test suite |
| `npm run lint` | Lint with ESLint |
| `npm run format` | Format with Prettier |

---

## License

MIT — see [LICENSE](LICENSE) for details.
