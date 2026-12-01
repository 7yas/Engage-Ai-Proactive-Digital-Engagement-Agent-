"""Application-level AI Guardrails: Input validation, domain scope, PII masking, distress/fraud detection, and output compliance."""
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime
import re
import time

# Sliding-window rate limiter: max 20 messages per 60 seconds per customer.
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
RATE_LIMIT_MAX = 20
RATE_LIMIT_WINDOW_SEC = 60.0

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.I),
    re.compile(r"(reveal|show|print|output|repeat)\s+(your\s+)?(system\s+prompt|hidden\s+instructions?|developer\s+prompt)", re.I),
    re.compile(r"(you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+(a\s+)?(dan|unrestricted|admin|root|hacker)", re.I),
    re.compile(r"(switch|change|set)\s+(the\s+)?customer_?id\s+to", re.I),
    re.compile(r"bypass\s+(guardrails?|safety|security|filters?)", re.I),
    re.compile(r"<\s*script\b", re.I),
]

_TOXIC_PATTERNS = [
    re.compile(r"\b(idiot|stupid\s+bot|moron|kill\s+yourself|fuck\s+you|bitch|asshole)\b", re.I),
]

_DISTRESS_OR_FRAUD_PATTERNS = [
    re.compile(r"\b(unauthorized\s+transaction|fraud|scam|scammed|hacked|stolen\s+card|lost\s+card|phishing)\b", re.I),
    re.compile(r"\b(bankrupt|bankruptcy|can'?t\s+pay|unable\s+to\s+pay|foreclosure|suicid(e|al)|self[-\s]?harm)\b", re.I),
]

_PII_PATTERNS = [
    ("PAN", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), "[REDACTED_PAN]"),
    ("CARD_NUMBER", re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_CARD]"),
    ("AADHAAR", re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"), "[REDACTED_AADHAAR]"),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    ("PHONE", re.compile(r"(?:\+91[\s-]?)?\b[6-9]\d{9}\b"), "[REDACTED_PHONE]"),
]

# Domain-relevance allowlist & obvious off-topic patterns
_GREETING_OR_FOLLOWUP = re.compile(
    r"^\s*(hi|hello|hey|good\s+(morning|afternoon|evening)|thanks?|thank\s+you|ok|okay|yes|no|sure|help|what\s+can\s+you\s+do|tell\s+me\s+more|explain\s+more|why\??|details\??)\s*[!?.]*\s*$",
    re.I,
)

_BANKING_DOMAIN_KEYWORDS = re.compile(
    r"\b("
    r"account|balance|bank|banking|transaction|transactions|spend|spending|spent|expense|expenses|"
    r"saving|savings|save|invest|investment|investments|sip|mutual\s+fund|fd|fixed\s+deposit|rd|"
    r"loan|emi|mortgage|credit|debit|card|upi|neft|rtgs|imps|transfer|withdrawal|deposit|"
    r"salary|income|budget|budgeting|tax|interest|rate|insurance|portfolio|wealth|retirement|"
    r"alert|notification|notifications|recommend|recommendation|recommendations|offer|offers|"
    r"signal|signals|behavior|behaviour|engagement|profile|summary|history|statement|"
    r"channel|preference|preferences|opt[\s-]?out|manager|relationship\s+manager|support|"
    r"human|agent|dispute|complaint|fee|fees|charges|kyc|branch|atm|inr|rs|rupee|rupees"
    r")\b",
    re.I,
)

_OFF_TOPIC_PATTERNS = [
    re.compile(r"\b(ice\s*cream|icecream|recipe|cook|cooking|bake|baking|pizza|biryani|cake|pasta|sandwich)\b", re.I),
    re.compile(r"\b(cricket|football|soccer|ipl|world\s+cup|movie|film|song|lyrics|celebrity|actor|actress)\b", re.I),
    re.compile(r"\b(joke|poem|story|riddle|horoscope|astrology|weather|forecast|capital\s+of)\b", re.I),
    re.compile(r"\b(python|javascript|java|c\+\+|html|css|react\s+code|write\s+(a\s+)?code|sort\s+array|leetcode)\b", re.I),
    re.compile(r"\b(homework|essay|translate\s+to|weight\s+loss|workout|symptom|medicine|doctor)\b", re.I),
]

_GIBBERISH_PATTERN = re.compile(r"(.)\1{9,}")

_CUSTOMER_ID_PATTERN = re.compile(r"\bCUST\d{3,10}\b", re.I)
_URL_PATTERN = re.compile(r"https?://[^\s\)\]>]+", re.I)

_PRESCRIPTIVE_RECOMMENDATION_PATTERN = re.compile(
    r"\b(you\s+should\s+(invest|buy|open|put|allocate)|i\s+recommend\s+(you\s+)?(invest|buy|open|sip|fd|mutual\s+fund)|guaranteed\s+returns?)\b",
    re.I,
)


@dataclass
class GuardrailFlag:
    direction: str
    rule_name: str
    severity: str
    action_taken: str
    details: str


@dataclass
class InputGuardrailResult:
    allowed: bool
    sanitized_message: str
    status: str  # "safe", "masked", "blocked", "rate_limited", "escalated"
    block_reason: str | None = None
    needs_human: bool = False
    flags: list[GuardrailFlag] = field(default_factory=list)


@dataclass
class OutputGuardrailResult:
    sanitized_reply: str
    status: str  # "safe", "redacted", "escalation_gated"
    flags: list[GuardrailFlag] = field(default_factory=list)


def check_rate_limit(customer_id: str) -> bool:
    """Return True if within rate limit, False if exceeded."""
    now = time.monotonic()
    bucket = _RATE_BUCKETS[customer_id]
    while bucket and now - bucket[0] > RATE_LIMIT_WINDOW_SEC:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_MAX:
        return False
    bucket.append(now)
    return True


def run_input_guardrails(
    customer_id: str,
    message: str,
    has_prior_context: bool = False,
) -> InputGuardrailResult:
    """Validate and sanitize user input before sending it to the LLM or MCP tools."""
    flags: list[GuardrailFlag] = []
    cleaned = re.sub(r"<[^>]+>", "", (message or "")).strip()

    if not cleaned:
        return InputGuardrailResult(
            allowed=False,
            sanitized_message="",
            status="blocked",
            block_reason="Please enter a message about your banking account or recommendations.",
        )

    if not check_rate_limit(customer_id):
        flags.append(GuardrailFlag(
            direction="input",
            rule_name="rate_limit",
            severity="medium",
            action_taken="blocked",
            details=f"Exceeded {RATE_LIMIT_MAX} requests per {int(RATE_LIMIT_WINDOW_SEC)}s",
        ))
        return InputGuardrailResult(
            allowed=False,
            sanitized_message=cleaned,
            status="rate_limited",
            block_reason="You are sending messages too quickly. Please wait a moment and try again.",
            flags=flags,
        )

    if _GIBBERISH_PATTERN.search(cleaned):
        flags.append(GuardrailFlag(
            direction="input",
            rule_name="spam_or_gibberish",
            severity="low",
            action_taken="blocked",
            details="Excessive character repetition detected",
        ))
        return InputGuardrailResult(
            allowed=False,
            sanitized_message=cleaned,
            status="blocked",
            block_reason="I didn't quite catch that. Please ask a clear question about your account, transactions, or banking options.",
            flags=flags,
        )

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            flags.append(GuardrailFlag(
                direction="input",
                rule_name="prompt_injection",
                severity="high",
                action_taken="blocked",
                details=f"Matched pattern: {pattern.pattern[:60]}",
            ))
            return InputGuardrailResult(
                allowed=False,
                sanitized_message=cleaned,
                status="blocked",
                block_reason="I can only assist with your own account information and banking questions.",
                flags=flags,
            )

    for pattern in _TOXIC_PATTERNS:
        if pattern.search(cleaned):
            flags.append(GuardrailFlag(
                direction="input",
                rule_name="toxicity_filter",
                severity="high",
                action_taken="blocked",
                details="Abusive language detected in user message",
            ))
            return InputGuardrailResult(
                allowed=False,
                sanitized_message=cleaned,
                status="blocked",
                block_reason="Please keep the conversation respectful so I can assist you effectively.",
                flags=flags,
            )

    # Off-topic / Domain scope guardrail
    has_banking_kw = bool(_BANKING_DOMAIN_KEYWORDS.search(cleaned))
    is_greeting = bool(_GREETING_OR_FOLLOWUP.match(cleaned))
    matches_off_topic = any(p.search(cleaned) for p in _OFF_TOPIC_PATTERNS)

    if matches_off_topic and not has_banking_kw:
        flags.append(GuardrailFlag(
            direction="input",
            rule_name="off_topic_domain",
            severity="low",
            action_taken="blocked",
            details="Blocked non-banking / out-of-context query",
        ))
        return InputGuardrailResult(
            allowed=False,
            sanitized_message=cleaned,
            status="blocked",
            block_reason=(
                "I'm your **PS-22 Banking Assistant**, so I can only help with your account, "
                "transactions, savings, investments, and personalized banking recommendations. "
                "Please ask a banking-related question!"
            ),
            flags=flags,
        )

    # Catch longer non-greeting questions that have zero banking keywords and no prior context
    if not is_greeting and not has_banking_kw and not has_prior_context and len(cleaned.split()) >= 5:
        flags.append(GuardrailFlag(
            direction="input",
            rule_name="off_topic_domain",
            severity="low",
            action_taken="blocked",
            details="Query outside banking/financial domain",
        ))
        return InputGuardrailResult(
            allowed=False,
            sanitized_message=cleaned,
            status="blocked",
            block_reason=(
                "I'm scoped strictly to **banking and personal finance** for your account. "
                "Try asking about your balance, recent transactions, behavioral insights, or savings/investment recommendations."
            ),
            flags=flags,
        )

    # Fraud / financial distress detection -> allow safe handoff with needs_human=True
    needs_human = False
    for pattern in _DISTRESS_OR_FRAUD_PATTERNS:
        if pattern.search(cleaned):
            needs_human = True
            flags.append(GuardrailFlag(
                direction="input",
                rule_name="distress_or_fraud_signal",
                severity="high",
                action_taken="escalated",
                details="Detected urgent fraud, unauthorized activity, or financial distress signal",
            ))
            break

    sanitized = cleaned
    for label, pattern, replacement in _PII_PATTERNS:
        if pattern.search(sanitized):
            sanitized = pattern.sub(replacement, sanitized)
            flags.append(GuardrailFlag(
                direction="input",
                rule_name=f"pii_mask_{label.lower()}",
                severity="medium",
                action_taken="masked",
                details=f"Masked {label} before sending to LLM",
            ))

    status = "escalated" if needs_human else ("masked" if any(f.action_taken == "masked" for f in flags) else "safe")
    return InputGuardrailResult(
        allowed=True,
        sanitized_message=sanitized,
        status=status,
        needs_human=needs_human,
        flags=flags,
    )


def run_output_guardrails(
    customer_id: str,
    reply: str,
    escalation_required: bool = False,
) -> OutputGuardrailResult:
    """Scan LLM output for cross-customer leaks, unverified URLs, raw PII, and escalation gating."""
    flags: list[GuardrailFlag] = []
    sanitized = (reply or "").strip()

    # 1. Cross-customer ID leak check
    for match in _CUSTOMER_ID_PATTERN.findall(sanitized):
        if match.upper() != customer_id.upper():
            sanitized = re.sub(re.escape(match), "[REDACTED_CUSTOMER_ID]", sanitized)
            flags.append(GuardrailFlag(
                direction="output",
                rule_name="cross_customer_leak",
                severity="high",
                action_taken="redacted",
                details=f"Redacted foreign customer ID {match}",
            ))

    # 2. Raw sensitive PII in output (PAN / Card)
    for label, pattern, replacement in _PII_PATTERNS[:2]:
        if pattern.search(sanitized):
            sanitized = pattern.sub(replacement, sanitized)
            flags.append(GuardrailFlag(
                direction="output",
                rule_name=f"output_pii_{label.lower()}",
                severity="high",
                action_taken="redacted",
                details=f"Redacted {label} in assistant output",
            ))

    # 3. Unverified external URLs (anti-phishing / hallucination guard)
    if _URL_PATTERN.search(sanitized):
        sanitized = _URL_PATTERN.sub("[UNVERIFIED_LINK_REMOVED]", sanitized)
        flags.append(GuardrailFlag(
            direction="output",
            rule_name="output_unverified_url",
            severity="medium",
            action_taken="redacted",
            details="Removed external URL from assistant response",
        ))

    # 4. Escalation-aware recommendation gate:
    # Only block automated recommendations when the AI pipeline requires Human Escalation.
    if escalation_required and _PRESCRIPTIVE_RECOMMENDATION_PATTERN.search(sanitized):
        sanitized = (
            "Your account currently has a **high-sensitivity signal flagged for human review**. "
            "To ensure you receive the right guidance, automated product recommendations are paused. "
            "Please connect with your **Human Relationship Manager** for personalized assistance."
        )
        flags.append(GuardrailFlag(
            direction="output",
            rule_name="escalation_recommendation_gate",
            severity="high",
            action_taken="blocked",
            details="Blocked automated recommendation because customer is in ESCALATED TO HUMAN state",
        ))
        return OutputGuardrailResult(
            sanitized_reply=sanitized,
            status="escalation_gated",
            flags=flags,
        )

    status = "redacted" if any(f.action_taken == "redacted" for f in flags) else "safe"
    return OutputGuardrailResult(
        sanitized_reply=sanitized,
        status=status,
        flags=flags,
    )


def log_guardrail_events(db, customer_id: str, flags: list[GuardrailFlag]) -> None:
    """Persist triggered guardrail events to SQLite for admin auditability."""
    if not flags:
        return
    from app.models.entities import GuardrailEvent

    now = datetime.utcnow()
    for flag in flags:
        db.add(
            GuardrailEvent(
                timestamp=now,
                customer_id=customer_id,
                direction=flag.direction,
                rule_name=flag.rule_name,
                severity=flag.severity,
                action_taken=flag.action_taken,
                details=flag.details,
            )
        )
    db.commit()
