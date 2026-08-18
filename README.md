# ticket-classifier-ai

**Version:** 2.0.0 | **Kind:** Agent | **Runtime:** Node.js

A production-ready MCP (Model Context Protocol) server that provides intelligent ticket classification capabilities. This service analyzes support tickets and categorizes them into predefined classes using a combination of rule-based logic and machine learning models.

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [API Reference](#api-reference)
- [Development](#development)
- [Testing](#testing)
- [Docker](#docker)
- [CI/CD](#cicd)
- [Deployment](#deployment)
- [Monitoring](#monitoring)
- [Security](#security)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

The Ticket Classifier AI is an enterprise-grade MCP server that exposes a `classify_ticket` tool. It accepts raw ticket text as input and returns a structured classification including category, priority, sentiment, and suggested action. The system is designed to integrate seamlessly into existing helpdesk workflows via the MCP protocol.

---

## Features

- **Ticket Classification** — Categorizes support tickets into predefined categories (bug, feature request, billing, general inquiry, etc.)
- **Priority Detection** — Automatically assigns priority levels (low, medium, high, critical) based on content analysis
- **Sentiment Analysis** — Detects customer sentiment (positive, neutral, negative) from ticket language
- **MCP Protocol Support** — Fully compliant with the Model Context Protocol specification
- **Schema Validation** — Input/output validation using Zod schemas
- **Extensible Pipeline** — Modular architecture allows adding new classifiers or ML models
- **Comprehensive Logging** — Structured logging for observability and debugging
- **Graceful Error Handling** — Consistent error responses with meaningful messages
- **Health Check Endpoint** — Built-in health monitoring for container orchestration

---

## Architecture

```
                    ┌─────────────────────────────┐
                    │     MCP Client / Host        │
                    └──────────┬──────────────────┘
                               │ MCP Protocol
                    ┌──────────▼──────────────────┐
                    │     MCP Server (index.js)    │
                    └──────────┬──────────────────┘
                               │
                    ┌──────────▼──────────────────┐
                    │     Classifier Engine       │
                    │  ┌──────────────────────┐  │
                    │  │  Rule-based Classifier│  │
                    │  ├──────────────────────┤  │
                    │  │  ML Inference Pipeline│  │
                    │  ├──────────────────────┤  │
                    │  │  Priority Calculator │  │
                    │  ├──────────────────────┤  │
                    │  │  Sentiment Analyzer  │  │
                    │  └──────────────────────┘  │
                    └────────────────────────────┘
```

The system follows a modular pipeline architecture. Incoming ticket data flows through the MCP server layer, which delegates to the classifier engine. The engine runs multiple analyzers in sequence and aggregates results into a unified classification response.

---

## Prerequisites

- [Node.js](https://nodejs.org/) v18 or later
- [npm](https://www.npmjs.com/) v9 or later
- [Git](https://git-scm.com/) for version control
- [Docker](https://www.docker.com/) (optional, for containerized deployment)

---

## Installation

Clone the repository and install dependencies:

```bash
git clone https://github.com/amanhammadK/ticket-classifier-ai.git
cd ticket-classifier-ai
npm install
```

---

## Configuration

Copy the environment template and adjust values:

```bash
cp .env.example .env
```

### Environment Variables

| Variable     | Description                | Default       |
|-------------|----------------------------|---------------|
| `NODE_ENV`  | Environment mode           | `development` |
| `PORT`      | HTTP server port           | `8080`        |
| `LOG_LEVEL` | Logging verbosity          | `info`        |

---

## Usage

Start the server:

```bash
npm start
```

The server will start on the configured port (default 8080) and listen for MCP connections.

### Classify a Ticket

```json
{
  "ticket_id": "TKT-1234",
  "subject": "Unable to process payment",
  "description": "Getting error 500 when trying to checkout with credit card",
  "customer_email": "user@example.com",
  "product": "checkout-service",
  "priority_hint": "high"
}
```

### Example Response

```json
{
  "category": "billing",
  "priority": "high",
  "sentiment": "negative",
  "confidence": 0.92,
  "suggested_action": "Escalate to billing team",
  "processing_time_ms": 45
}
```

---

## API Reference

### `classify_ticket`

Classifies a support ticket into a structured category.

**Input Schema:**
| Field            | Type   | Required | Description                              |
|------------------|--------|----------|------------------------------------------|
| `ticket_id`      | string | Yes      | Unique identifier for the ticket         |
| `subject`        | string | Yes      | Ticket subject line                      |
| `description`    | string | Yes      | Detailed ticket description              |
| `customer_email` | string | No       | Email of the reporting customer          |
| `product`        | string | No       | Affected product or service              |
| `priority_hint`  | string | No       | Customer-provided priority indication    |

**Output Schema:**
| Field               | Type   | Description                              |
|---------------------|--------|------------------------------------------|
| `category`          | string | Classified ticket category               |
| `priority`          | string | Assigned priority level                  |
| `sentiment`         | string | Detected customer sentiment              |
| `confidence`        | number | Classification confidence score (0-1)    |
| `suggested_action`  | string | Recommended next step                    |
| `processing_time_ms`| number | Time taken to classify (milliseconds)    |

---

## Development

### Available Scripts

| Command             | Description                                    |
|---------------------|------------------------------------------------|
| `npm start`         | Start the production server                    |
| `npm test`          | Run the test suite                             |
| `npm run lint`      | Lint code with ESLint                          |
| `npm run format`    | Format code with Prettier                      |
| `npm run dev`       | Start development server with hot reload       |

### Code Style

This project uses ESLint for static analysis and Prettier for code formatting. Configuration files are included in the repository root. Run linting before committing:

```bash
npm run lint
```

---

## Testing

The test suite uses Jest and covers unit tests, integration tests, and MCP protocol compliance tests.

```bash
npm test
```

Tests are located in the `tests/` directory and follow the naming convention `*.test.js`.

---

## Docker

### Building

```bash
docker build -t ticket-classifier-ai:latest .
```

### Running

```bash
docker run -p 8080:8080 --env-file .env ticket-classifier-ai:latest
```

The Docker image uses a multi-stage build for reduced size and improved security. The production stage runs as a non-root user.

---

## CI/CD

Continuous integration is configured via GitHub Actions. The CI pipeline:

1. Checks out the repository
2. Sets up Node.js v20 with npm caching
3. Installs dependencies with `npm ci`
4. Runs ESLint for code quality
5. Executes the test suite
6. Builds the project (if a build script is defined)

Workflow configuration is located in `.github/workflows/ci.yml`.

---

## Deployment

### Kubernetes

Deploy to Kubernetes using the provided Docker image:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ticket-classifier-ai
spec:
  replicas: 2
  selector:
    matchLabels:
      app: ticket-classifier-ai
  template:
    metadata:
      labels:
        app: ticket-classifier-ai
    spec:
      containers:
      - name: app
        image: ticket-classifier-ai:latest
        ports:
        - containerPort: 8080
        env:
        - name: NODE_ENV
          value: "production"
```

### Docker Compose

```yaml
version: "3.9"
services:
  app:
    build: .
    ports:
      - "8080:8080"
    environment:
      - NODE_ENV=production
```

---

## Monitoring

The server supports health checks for container orchestrators:

- **Health Endpoint:** `GET /health` returns `200 OK` when the server is ready

Structured logging via console output can be collected by standard log aggregation tools (ELK, Datadog, Splunk). Set `LOG_LEVEL` to `debug` for verbose output during troubleshooting.

---

## Security

- The Docker production image runs as a non-root user
- Input validation is performed using Zod schemas before processing
- No secrets or credentials are hardcoded; all configuration comes from environment variables
- The `.env` file is gitignored to prevent accidental exposure
- Dependency vulnerabilities can be checked with `npm audit`

---

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Commit changes (`git commit -m 'feat: add my feature'`)
4. Push to the branch (`git push origin feature/my-feature`)
5. Open a Pull Request

Please ensure all tests pass and linting is clean before submitting.

---

## License

Proprietary — All rights reserved. This project is intended for authorized use only.