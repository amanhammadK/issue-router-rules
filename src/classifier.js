const CATEGORIES = {
    bug: {
        keywords: ["crash", "error", "broken", "fail", "exception", "stack trace", "segfault", "freeze", "hang", "bug", "defect", "regression"],
        weight: 1.0,
    },
    feature_request: {
        keywords: ["feature", "request", "add support", "would be nice", "suggest", "enhancement", "improvement", "wish list", "roadmap"],
        weight: 0.9,
    },
    billing: {
        keywords: ["billing", "invoice", "charge", "refund", "payment", "subscription", "price", "cost", "fee", "receipt", "overcharge"],
        weight: 0.95,
    },
    account: {
        keywords: ["login", "password", "access", "locked out", "account", "authentication", "mfa", "2fa", "reset", "username", "sso"],
        weight: 0.9,
    },
    technical_support: {
        keywords: ["setup", "install", "configure", "how to", "guide", "help", "documentation", "tutorial", "onboard", "integrate"],
        weight: 0.8,
    },
};

const URGENCY_SIGNALS = {
    critical: {
        keywords: ["urgent", "down", "outage", "production", "severity 1", "sev1", "p0", "data loss", "security breach", "compromised"],
        weight: 1.0,
    },
    high: {
        keywords: ["blocker", "blocking", "cannot", "unable", "critical", "major", "impacted", "degraded", "workaround needed"],
        weight: 0.8,
    },
    medium: {
        keywords: ["intermittent", "sometimes", "occasional", "annoying", "inconsistent", "slow", "performance"],
        weight: 0.5,
    },
    low: {
        keywords: ["minor", "cosmetic", "nice to have", "enhancement", "suggestion", "low priority", "when possible"],
        weight: 0.3,
    },
};

const TEAM_MAP = {
    bug: "Engineering",
    feature_request: "Product",
    billing: "Finance",
    account: "Identity & Access",
    technical_support: "Customer Success",
};

function scoreCategory(text) {
    const scores = {};
    for (const [cat, config] of Object.entries(CATEGORIES)) {
        let score = 0;
        for (const kw of config.keywords) {
            const regex = new RegExp(`\\b${kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "gi");
            const matches = text.match(regex);
            if (matches) score += matches.length;
        }
        scores[cat] = score * config.weight;
    }
    return scores;
}

function scoreUrgency(text) {
    const scores = {};
    for (const [level, config] of Object.entries(URGENCY_SIGNALS)) {
        let score = 0;
        for (const kw of config.keywords) {
            const regex = new RegExp(`\\b${kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "gi");
            const matches = text.match(regex);
            if (matches) score += matches.length;
        }
        scores[level] = score * config.weight;
    }
    return scores;
}

function pickTop(scores) {
    let best = null;
    let bestScore = -Infinity;
    for (const [key, score] of Object.entries(scores)) {
        if (score > bestScore) {
            bestScore = score;
            best = key;
        }
    }
    return { key: best, score: bestScore };
}

function computeConfidence(scores, totalWeight) {
    if (totalWeight === 0) return 0.1;
    return Math.min(0.99, Math.round((totalWeight / (totalWeight + 1)) * 100) / 100);
}

export function classifyTicket({ subject, description }) {
    const text = `${subject} ${description}`.toLowerCase();

    const catScores = scoreCategory(text);
    const urgScores = scoreUrgency(text);

    const topCat = pickTop(catScores);
    const topUrg = pickTop(urgScores);

    const totalCatWeight = Object.values(catScores).reduce((a, b) => a + b, 0);
    const totalUrgWeight = Object.values(urgScores).reduce((a, b) => a + b, 0);

    const category = topCat.score > 0 ? topCat.key : "technical_support";
    const urgency = topUrg.score > 0 ? topUrg.key : "medium";
    const confidence = computeConfidence(totalCatWeight, totalUrgWeight);
    const suggested_team = TEAM_MAP[category] || "General Support";

    return {
        subject,
        category,
        urgency,
        confidence,
        suggested_team,
        model: "Ticket-Classifier-AI",
        analyzedAt: new Date().toISOString(),
    };
}
