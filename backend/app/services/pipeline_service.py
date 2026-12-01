from datetime import datetime
import uuid
from app.agents.base import CustomerContext
from app.agents.implementations import (
    SignalIngestionAgent,
    BehaviorShiftAgent,
    NextBestActionAgent,
    ChannelTimingAgent,
    SuppressionAgent,
    ResponseTrackingAgent,
    EscalationAgent,
    GuardrailComplianceAgent,
)
from app.services.ai import infer_with_groq, message_with_groq
from app.services.channel_delivery import dispatch_proactive_message
from app.services.guardrails import GuardrailFlag, log_guardrail_events
from app.services.twilio_whatsapp import twilio_service
from app.models.entities import AIDecision, AuditLog, Escalation, Customer
from app.rules.engine import derive_signals, channel_scores


async def run_pipeline(db, customer, signals, transactions, engagements):
    latest_signal = signals[0] if signals else {}
    context = CustomerContext(
        customer=customer,
        signals=signals,
        transactions=transactions,
        engagements=engagements,
    )

    signal_stage = SignalIngestionAgent().run(context)
    behavior_stage = BehaviorShiftAgent().run(context)

    derived = derive_signals(latest_signal)
    high_signal = any(x["severity"] == "High" for x in derived)
    save = float(latest_signal.get("savings_contribution_change_pct") or 0)
    spend = float(latest_signal.get("spending_change_pct") or 0)
    unusual = bool(latest_signal.get("unusual_withdrawal_flag"))
    investment_activity = any(
        str(t.get("merchant_category", "")).lower() == "investment"
        for t in transactions
    )

    if high_signal and (save <= -40 or unusual) and spend >= 30:
        possible_need = "Possible change in financial circumstances"
    elif investment_activity and save >= 15:
        possible_need = "Possible investment interest"
    elif save >= 25:
        possible_need = "Possible savings goal opportunity"
    elif spend >= 40:
        possible_need = "Possible need for spending or budgeting education"
    else:
        possible_need = "Possible need for general financial education"

    fallback = {
        "possible_need": possible_need,
        "confidence": float(latest_signal.get("inference_confidence") or behavior_stage["confidence"]),
        "reason": "Observed behavior supports a cautious hypothesis; it is not a confirmed life event",
        "sensitivity": "high" if high_signal and (save <= -40 or unusual) else "standard",
        "evidence": [x["type"] for x in derived],
    }

    context.need_inference = await infer_with_groq(
        customer,
        context.behavior_analysis,
        signals,
        engagements,
        fallback,
    )

    next_action_stage = NextBestActionAgent().run(context)

    if next_action_stage["action"] == "Human Relationship Manager":
        fallback_message = "No automated promotional message generated. A relationship manager should review this case."
    else:
        fallback_message = (
            "We noticed a recent change in your account activity. If useful, we can share "
            "general educational resources or help you review your options."
        )

    generated_message = await message_with_groq(
        customer,
        context.need_inference,
        context.next_best_action,
        fallback_message,
    )
    context.message = {
        "status": "completed",
        "message": generated_message,
        "tone": "cautious" if context.need_inference.get("confidence", 0) < 0.75 else "personalized",
        "provider": "Groq" if __import__("app.config", fromlist=["settings"]).settings.groq_api_key else "Rules fallback",
    }

    channel_stage = ChannelTimingAgent().run(context)
    suppression_stage = SuppressionAgent().run(context)
    guardrail_stage = GuardrailComplianceAgent().run(context)
    response_stage = ResponseTrackingAgent().run(context)
    escalation_stage = EscalationAgent().run(context)

    if context.escalation.get("required"):
        final_status = "ESCALATED TO HUMAN"
    elif context.suppression.get("suppressed"):
        final_status = "DO NOT CONTACT" if context.suppression.get("reason") == "OPT-OUT" else "SUPPRESSED"
    else:
        final_status = "READY FOR CUSTOMER ENGAGEMENT"

    decision = {
        "customer_id": customer["customer_id"],
        "observed": context.behavior_analysis.get("observed"),
        "possible_interpretation": context.need_inference.get("possible_need"),
        "confidence": context.need_inference.get("confidence", 0),
        "priority": context.next_best_action.get("priority"),
        "recommended_action": context.next_best_action.get("action"),
        "channel": context.channel.get("channel"),
        "message": context.message.get("message"),
        "suppression": context.suppression,
        "escalation": context.escalation,
        "final_status": final_status,
        "ai_reason": context.need_inference.get("reason"),
        "evidence": context.need_inference.get("evidence", []),
    }

    stages = [
        {"agent": "Signal Ingestion Agent", **signal_stage},
        {"agent": "Behavioral Shift Agent", **behavior_stage},
        {"agent": "Need Inference Agent", "status": "completed", **context.need_inference},
        {"agent": "Next Best Action Agent", **next_action_stage},
        {"agent": "Message Generation Agent", **context.message},
        {"agent": "Channel & Timing Agent", **channel_stage},
        {"agent": "Suppression & Consent Agent", **suppression_stage},
        {"agent": "Guardrail & Compliance Agent", **guardrail_stage},
        {"agent": "Response Tracking Agent", **response_stage},
        {"agent": "Sensitive Escalation Agent", **escalation_stage},
        {
            "agent": "Orchestrator Agent",
            "status": "completed",
            "final_status": final_status,
            "reason": "Combined agent outputs and governance rules",
        },
    ]

    case_id = None
    if final_status == "ESCALATED TO HUMAN":
        case_id = f"ESC-{uuid.uuid4().hex[:8].upper()}"
        db.add(
            Escalation(
                case_id=case_id,
                customer_id=customer["customer_id"],
                priority=decision["priority"],
                reason=decision["possible_interpretation"],
                confidence=decision["confidence"],
                assigned_to="Unassigned",
                status="Open",
                created_at=datetime.utcnow(),
            )
        )
        decision["case_id"] = case_id

    db.add(
        AIDecision(
            customer_id=customer["customer_id"],
            final_status=final_status,
            priority=decision["priority"],
            confidence=decision["confidence"],
            action=decision["recommended_action"],
            channel=decision["channel"],
            message=decision["message"],
            created_at=datetime.utcnow(),
        )
    )
    db.add(
        AuditLog(
            timestamp=datetime.utcnow(),
            customer_id=customer["customer_id"],
            signal=decision["observed"],
            agent="Orchestrator Agent",
            decision=final_status,
            confidence=decision["confidence"],
            channel=decision["channel"],
            suppression_reason=decision["suppression"].get("reason"),
            escalation=decision["escalation"].get("required", False),
            final_action=decision["recommended_action"],
        )
    )
    db.commit()

    # Log any output guardrail adjustments from the pipeline
    if guardrail_stage.get("flags"):
        log_guardrail_events(
            db,
            customer["customer_id"],
            [GuardrailFlag(**f) for f in guardrail_stage["flags"]],
        )

    # Send AI-generated message via WhatsApp if customer is eligible
    dispatch = None
    if final_status == "READY FOR CUSTOMER ENGAGEMENT" and decision.get("message"):
        # Get customer's WhatsApp number
        customer_obj = db.query(Customer).filter_by(customer_id=customer["customer_id"]).first()
        whatsapp_number = customer_obj.whatsapp_phone_number if customer_obj else None

        if whatsapp_number and not customer.get("marketing_opt_out"):
            dispatch_id = str(uuid.uuid4())

            # Strip any reply call-to-action sentences the AI may have added
            import re
            clean_message = decision["message"]
            # Remove sentences containing reply instructions
            clean_message = re.sub(
                r'[^.!?]*\b(reply|respond|text|say|send)\b[^.!?]*(yes|no|stop|more|start)[^.!?]*[.!?]',
                '', clean_message, flags=re.IGNORECASE
            )
            # Remove trailing "Thanks, Your Bank" or similar sign-offs
            clean_message = re.sub(
                r'\s*(thanks,?\s*(your\s+bank|team|us)[^.!?]*[.!?]?)\s*$',
                '', clean_message, flags=re.IGNORECASE
            )
            clean_message = clean_message.strip()

            delivery = twilio_service.send_message(
                to_number=whatsapp_number,
                message_body=clean_message,
                dispatch_id=dispatch_id
            )
            dispatch = {
                "dispatch_id": dispatch_id,
                "channel": "whatsapp",
                "to": whatsapp_number,
                "status": delivery.get("status"),
                "message_id": delivery.get("message_id")
            }
            decision["dispatch_id"] = dispatch_id
            decision["delivery_status"] = delivery.get("status")
        else:
            dispatch = {"status": "skipped", "reason": "No WhatsApp number or opted out"}
    else:
        dispatch = {"status": "skipped", "reason": f"Pipeline status: {final_status}"}

    return {
        "customer": customer,
        "stages": stages,
        "decision": decision,
        "dispatch": dispatch,
        "ai_mode": "Groq LLM" if __import__("app.config", fromlist=["settings"]).settings.groq_api_key else "Rules Fallback",
        "channel_scores": channel_scores(customer, engagements),
    }
