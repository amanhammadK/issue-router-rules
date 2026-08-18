interface ClassificationResult {
  category: string;
  urgency: "high" | "medium" | "low";
  sentiment: "positive" | "negative" | "neutral";
  sentimentScore: number;
  complexityScore: number;
  suggestedAssigneeTeam: string;
  categoryScores: Record<string, number>;
}

interface CategoryConfig {
  keywords: string[];
  phrases: string[];
  weight: number;
}

const CATEGORY_KEYWORDS: Record<string, CategoryConfig> = {
  billing: {
    keywords: [
      "bill", "invoice", "charge", "payment", "refund", "subscription",
      "plan", "pricing", "cost", "fee", "transaction", "receipt", "credit",
      "debit", "overcharge", "double charge", "prorate", "upgrade", "downgrade",
    ],
    phrases: [
      "wrong amount", "not authorized", "unexpected charge", "billing cycle",
      "payment failed", "credit card", "bank account", "cancel plan",
    ],
    weight: 1.0,
  },
  technical: {
    keywords: [
      "error", "bug", "crash", "broken", "not working", "fail", "exception",
      "issue", "problem", "glitch", "timeout", "404", "500", "stack trace",
      "log", "debug", "install", "setup", "configure", "deploy", "server",
      "database", "api", "endpoint", "request", "response",
    ],
    phrases: [
      "not loading", "can't connect", "connection refused", "permission denied",
      "service unavailable", "internal error",
    ],
    weight: 1.0,
  },
  account: {
    keywords: [
      "account", "login", "password", "email", "profile", "settings",
      "preferences", "signup", "register", "verify", "authentication",
      "2fa", "mfa", "sso", "oauth", "reset", "locked", "suspended", "banned",
    ],
    phrases: [
      "can't log in", "forgot password", "change email", "update profile",
      "account locked", "verify email", "two factor",
    ],
    weight: 1.0,
  },
  feature_request: {
    keywords: [
      "feature", "request", "suggestion", "idea", "would be nice", "wish",
      "need", "want", "add", "improve", "enhancement", "proposal", "roadmap",
    ],
    phrases: [
      "would love", "can you add", "it would be great", "please consider",
      "any plans to", "looking for",
    ],
    weight: 0.8,
  },
  bug: {
    keywords: [
      "bug", "defect", "regression", "inconsistency", "unexpected", "wrong",
      "incorrect", "misaligned", "display", "render", "layout", "visual",
      "css", "style", "format",
    ],
    phrases: [
      "looks wrong", "not as expected", "broken layout", "misaligned",
      "doesn't display", "shows incorrect",
    ],
    weight: 1.2,
  },
  security: {
    keywords: [
      "security", "vulnerability", "breach", "hack", "phishing", "malware",
      "exploit", "xss", "injection", "csrf", "data leak", "privacy",
      "compliance", "gdpr", "ssl", "encryption", "suspicious", "unauthorized",
    ],
    phrases: [
      "data breach", "security concern", "privacy issue", "unauthorized access",
      "potential vulnerability", "security incident",
    ],
    weight: 1.5,
  },
  performance: {
    keywords: [
      "slow", "latency", "timeout", "lag", "performance", "speed",
      "response time", "load time", "optimization", "memory", "cpu",
      "bandwidth", "throttle", "bottleneck",
    ],
    phrases: [
      "very slow", "takes forever", "high latency", "poor performance",
      "loading slowly",
    ],
    weight: 1.0,
  },
};

const URGENCY_SIGNALS: Record<string, { keywords: string[]; weight: number }> = {
  high: {
    keywords: [
      "urgent", "critical", "down", "outage", "blocked", "emergency",
      "immediately", "asap", "showstopper", "p0", "p1", "sev0", "sev1",
      "production down", "system down", "data loss", "security breach",
    ],
    weight: 1.0,
  },
  medium: {
    keywords: [
      "soon", "when possible", "important", "priority", "as soon as",
      "timely", "deadline", "scheduled", "moderate",
    ],
    weight: 0.6,
  },
  low: {
    keywords: [
      "question", "curious", "wondering", "when you get a chance", "no rush",
      "minor", "cosmetic", "nice to have", "suggestion",
    ],
    weight: 0.3,
  },
};

const SENTIMENT_POSITIVE = [
  "thanks", "thank", "appreciate", "great", "excellent", "love", "awesome",
  "fantastic", "wonderful", "helpful", "perfect", "amazing", "happy",
  "pleased", "satisfied", "good", "nice", "best",
];

const SENTIMENT_NEGATIVE = [
  "angry", "frustrated", "terrible", "awful", "horrible", "hate", "worst",
  "unacceptable", "disappointed", "annoyed", "furious", "ridiculous",
  "useless", "broken", "pathetic", "waste", "scam",
];

const SENTIMENT_INTENSIFIERS = [
  "very", "extremely", "absolutely", "totally", "completely", "utterly",
  "so", "really", "incredibly",
];

const SENTIMENT_NEGATORS = [
  "not", "no", "never", "neither", "nor", "hardly", "barely", "doesn't",
  "don't", "didn't", "won't", "wouldn't", "couldn't", "shouldn't",
];

const TEAM_MAPPING: Record<string, string> = {
  billing: "Billing & Payments",
  technical: "Engineering",
  account: "Account Management",
  feature_request: "Product",
  bug: "Engineering",
  security: "Security",
  performance: "Engineering",
};

const COMPLEXITY_KEYWORDS = [
  "api", "database", "server", "deploy", "infrastructure", "integration",
  "migration", "algorithm", "architecture", "distributed", "microservice",
  "kubernetes", "docker", "aws", "cloud", "security", "encryption",
  "authentication", "oauth", "webhook", "sdk", "graphql", "websocket",
];

export class TicketClassifierAI {
  classify(ticketText: string): ClassificationResult {
    const textLower = ticketText.toLowerCase();
    const words = textLower.match(/\b[a-z][a-z0-9]*\b/g) || [];

    const { category, scores: categoryScores } = this.classifyCategory(textLower, words);
    const urgency = this.detectUrgency(textLower);
    const { sentiment, score: sentimentScore } = this.analyzeSentiment(textLower);
    const complexityScore = this.computeComplexity(textLower, words);
    const team = TEAM_MAPPING[category] || "General Support";

    return {
      category,
      urgency,
      sentiment,
      sentimentScore: round(sentimentScore, 2),
      complexityScore: round(complexityScore, 2),
      suggestedAssigneeTeam: team,
      categoryScores: Object.fromEntries(
        Object.entries(categoryScores).map(([k, v]) => [k, round(v, 2)])
      ),
    };
  }

  private classifyCategory(
    text: string,
    words: string[]
  ): { category: string; scores: Record<string, number> } {
    const scores: Record<string, number> = {};

    for (const [cat, config] of Object.entries(CATEGORY_KEYWORDS)) {
      let score = 0;
      let keywordMatches = 0;

      for (const kw of config.keywords) {
        if (text.includes(kw)) {
          score += config.weight;
          keywordMatches++;
        }
      }
      for (const phrase of config.phrases) {
        if (text.includes(phrase)) {
          score += config.weight * 1.5;
          keywordMatches++;
        }
      }
      if (keywordMatches > 1) {
        score *= 1.2;
      }
      scores[cat] = score;
    }

    let best = "technical";
    let bestScore = 0;
    for (const [cat, score] of Object.entries(scores)) {
      if (score > bestScore) {
        bestScore = score;
        best = cat;
      }
    }

    return { category: best, scores };
  }

  private detectUrgency(text: string): "high" | "medium" | "low" {
    const levelScores = { high: 0, medium: 0, low: 0 };

    for (const [level, config] of Object.entries(URGENCY_SIGNALS)) {
      for (const kw of config.keywords) {
        if (text.includes(kw)) {
          levelScores[level as keyof typeof levelScores] += config.weight;
        }
      }
    }

    if (levelScores.high > 0) return "high";
    if (levelScores.medium > levelScores.low && levelScores.medium > 0) return "medium";
    if (levelScores.low > 0) return "low";

    if (/\?|how do|can you|what is|where/.test(text)) return "low";
    return "medium";
  }

  private analyzeSentiment(
    text: string
  ): { sentiment: "positive" | "negative" | "neutral"; score: number } {
    const words = text.match(/\b[a-z]+\b/g) || [];
    let posScore = 0;
    let negScore = 0;
    let negationActive = false;

    for (let i = 0; i < words.length; i++) {
      const word = words[i];

      if (SENTIMENT_NEGATORS.includes(word)) {
        negationActive = true;
        continue;
      }

      let intensifier = 1.0;
      if (i > 0 && SENTIMENT_INTENSIFIERS.includes(words[i - 1])) {
        intensifier = 1.5;
      }

      if (SENTIMENT_POSITIVE.includes(word)) {
        if (negationActive) {
          negScore += intensifier;
        } else {
          posScore += intensifier;
        }
        negationActive = false;
      } else if (SENTIMENT_NEGATIVE.includes(word)) {
        if (negationActive) {
          posScore += intensifier * 0.5;
        } else {
          negScore += intensifier;
        }
        negationActive = false;
      } else if (!SENTIMENT_INTENSIFIERS.includes(word)) {
        negationActive = false;
      }
    }

    const total = posScore + negScore;
    if (total === 0) return { sentiment: "neutral", score: 0 };

    const score = (posScore - negScore) / total;
    if (score > 0.2) return { sentiment: "positive", score };
    if (score < -0.2) return { sentiment: "negative", score };
    return { sentiment: "neutral", score };
  }

  private computeComplexity(text: string, words: string[]): number {
    const totalWords = words.length || 1;
    const techHits = COMPLEXITY_KEYWORDS.filter((kw) => text.includes(kw)).length;
    const techDensity = techHits / totalWords;
    const lengthFactor = Math.min(1, totalWords / 200);
    const sentences = text.split(/[.!?]+/).filter(Boolean);
    const avgSentenceLen = totalWords / Math.max(sentences.length, 1);

    const complexity =
      techDensity * 50 + lengthFactor * 20 + Math.min(1, avgSentenceLen / 30) * 30;
    return Math.min(1, complexity / 100);
  }
}

function round(value: number, decimals: number): number {
  return Math.round(value * 10 ** decimals) / 10 ** decimals;
}

const classifier = new TicketClassifierAI();
console.log(
  classifier.classify(
    "URGENT: Our production server is down and customers can't log in. " +
      "The authentication API is returning 500 errors. We need this fixed ASAP!"
  )
);
console.log(
  classifier.classify(
    "Hi, I was wondering if you could add dark mode to the dashboard? " +
      "It would be really nice to have. Thanks!"
  )
);
