# ticket-classifier-ai

AI agent for multi-category ticket classification with urgency detection

## Quick Start

```bash
npm install
cp .env.example .env
# Edit .env with your credentials
npm run dev
```

## Environment Variables

| Variable | Required |
|----------|----------|
| `OPENAI_API_KEY` | Required |

Copy `.env.example` to `.env` and fill in values.


## Tools

- **classify_ticket** — Classify ticket category and urgency
- **batch_classify** — Classify multiple tickets at once

## Docker

```bash
docker build -t ticket-classifier-ai .
docker run -p 8080:8080 --env-file .env ticket-classifier-ai
```

## Health Check

```bash
curl http://localhost:8080/health
```

## API

Connect via MCP protocol:
- **SSE endpoint:** `http://localhost:8080/sse`
- **Message endpoint:** `http://localhost:8080/message`

## License

MIT
