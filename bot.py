"""Vera merchant engagement bot for the Magicpin AI Challenge.
Deterministic, context-grounded composer and five-endpoint FastAPI service.
"""
from __future__ import annotations
import re, time, uuid
from datetime import datetime, timezone
from typing import Any, Optional
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Vera Merchant AI", version="1.0.0")
@app.get("/")
async def root():
    return {
        "service": "Vera Merchant AI",
        "status": "running",
        "message": "Vera API is live and ready!",
        "docs": "/docs",
        "health": "/v1/healthz"
    }
STARTED = time.time()
contexts: dict[tuple[str, str], dict[str, Any]] = {}
conversations: dict[str, dict[str, Any]] = {}
sent_suppressions: set[str] = set()
auto_reply_counts: dict[str, int] = {}

class ContextPush(BaseModel):
    scope: str
    context_id: str
    version: int = Field(ge=1)
    payload: dict[str, Any]
    delivered_at: str

class TickRequest(BaseModel):
    now: str
    available_triggers: list[str] = []

class ReplyRequest(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str = "merchant"
    message: str
    received_at: str
    turn_number: int = 1


def _first_name(merchant: dict) -> str:
    ident = merchant.get("identity", {})
    return ident.get("owner_first_name") or ident.get("name", "there").split()[0].strip("'s,")

def _fmt_pct(value: Any) -> str:
    try: return f"{float(value)*100:.1f}%"
    except (TypeError, ValueError): return str(value)

def _active_offer(merchant: dict, category: dict) -> Optional[str]:
    offers = merchant.get("offers", [])
    for offer in offers:
        if offer.get("status") == "active": return offer.get("title")
    catalog = category.get("offer_catalog", [])
    return catalog[0].get("title") if catalog else None

def _digest_item(category: dict, trigger: dict) -> Optional[dict]:
    payload = trigger.get("payload", {})

    wanted = (
        payload.get("top_item_id")
        or payload.get("digest_item_id")
    )

    digest = category.get("digest", [])

    if wanted:
        for item in digest:
            if item.get("id") == wanted:
                return item

        # Do not silently substitute an unrelated digest item.
        return None

    return None

def _language(merchant: dict, customer: Optional[dict] = None) -> bool:
    pref = (customer or {}).get("identity", {}).get("language_pref", "")
    langs = merchant.get("identity", {}).get("languages", [])
    return "hi" in langs or "hindi" in pref.lower() or "mix" in pref.lower()

def compose(category: dict, merchant: dict, trigger: dict, customer: Optional[dict] = None) -> dict:
    """Create one concise, factual message from the supplied context."""
    kind = trigger.get("kind", "")
    payload = trigger.get("payload", {}) or {}
    ident = merchant.get("identity", {})
    name = ident.get("name", "your business")
    first = _first_name(merchant)
    cat = category.get("slug", merchant.get("category_slug", "business"))
    perf = merchant.get("performance", {})
    offer = _active_offer(merchant, category)
    cta = "open_ended"
    send_as = "vera"
    suppression_key = trigger.get("suppression_key", trigger.get("id", ""))
    rationale = f"{kind} trigger composed using {cat} voice and supplied merchant context."

    # Customer-facing messages require a customer-scoped trigger and matching consent.
    if customer is not None and trigger.get("scope") == "customer":
        consent = set(customer.get("consent", {}).get("scope", []))
        send_as = "merchant_on_behalf"

        def suppress(reason: str) -> dict:
            return {
                "body": "",
                "cta": "none",
                "send_as": send_as,
                "suppression_key": suppression_key,
                "rationale": reason,
            }

        if payload.get("placeholder"):
            return suppress("Customer trigger contains placeholder data; suppress outreach.")

        required_consent = {
            "recall_due": {"recall_alerts", "recall_reminders"},
            "customer_lapsed_soft": {"winback_offers"},
            "customer_lapsed_hard": {"winback_offers"},
            "chronic_refill_due": {"refill_reminders"},
            "appointment_tomorrow": {"appointment_reminders", "reminder_notifications"},
        }
        required = required_consent.get(kind)
        if required and not consent.intersection(required):
            return suppress("No matching customer outreach consent; suppress customer message.")

        ci = customer.get("identity", {})
        rel = customer.get("relationship", {})
        cname = ci.get("name", "there")

        if kind == "chronic_refill_due":
            # Never disclose medication names or health conditions in an outreach message.
            body = f"Hi {cname}, a refill reminder from {name}."
            stock_date = payload.get("stock_runs_out_iso")
            if stock_date:
                body += f" Your next refill may be due around {str(stock_date)[:10]}."
            body += " Would you like help arranging your refill?"
            rationale = "Refill reminder based on supplied refill timing and refill-specific consent; medication details are not disclosed."

        elif kind in {"customer_lapsed_soft", "customer_lapsed_hard"}:
            body = f"Hi {cname}, we would love to welcome you back to {name}."
            last = rel.get("last_visit")
            if last:
                body += f" Your last visit was {last}."
            body += " Would you like to hear about options for returning?"
            rationale = "Winback message based on customer relationship history and explicit winback consent."

        elif kind in {"recall_due", "winback_eligible", "trial_followup", "wedding_package_followup"}:
            if kind == "recall_due" and not (
                payload.get("service_due")
                or payload.get("last_service_date")
                or rel.get("last_visit")
            ):
                return suppress("Insufficient verified recall information; suppress outreach.")

            service = str(payload.get("service_due", "")).replace("_", " ").strip()
            if service.lower().endswith(" follow-up"):
                service = service[:-len(" follow-up")].strip()

            body = f"Hi {cname}, a reminder from {name}."
            if service:
                body += f" It may be time for your {service}."
            last = payload.get("last_service_date") or rel.get("last_visit")
            if last:
                body += f" Your last visit was {last}."
            due = payload.get("due_date")
            if due:
                body += f" Your suggested recall date is {due}."

            # Promotional content is separate from service reminders.
            if offer and "promotional_offers" in consent:
                body += f" Current offer: {offer}."

            slots = payload.get("available_slots", [])
            slot_text = "; ".join(
                slot.get("label", "") for slot in slots[:2]
                if isinstance(slot, dict) and slot.get("label")
            )
            if slot_text:
                body += f" Available options: {slot_text}."
            body += " Would you like us to help arrange a visit?"
            rationale = "Customer recall message based on recorded relationship information and consent-scoped outreach."

        elif kind == "appointment_tomorrow":
            body = (
                f"Hi {cname}, a reminder from {name} about your appointment tomorrow. "
                "Please reply if you need to confirm or change it."
            )
            rationale = "Appointment reminder based on the supplied trigger and appointment-reminder consent."

        else:
            body = (
                f"Hi {cname}, {name} wanted to share a quick update with you. "
                "Reply if you would like the team to follow up."
            )

        return {
            "body": body,
            "cta": cta,
            "send_as": send_as,
            "suppression_key": suppression_key,
            "rationale": rationale,
        }

    body = ""

    if kind in {"research_digest", "category_research_digest_release"}:
        item = _digest_item(category, trigger)
        if item:
            source = item.get("source", "This week's category digest")
            title = item.get("title", "a category finding")
            body = f"{first}, {source} has a relevant update: {title}."
            summary = item.get("summary")
            if summary:
                body += f" {str(summary)[:220]}"
            body += " Want me to turn this into one practical action for your listing?"
        else:
            body = (
                f"{first}, I couldn't match this digest alert to a specific research item "
                f"for {cat}. Want me to check the available category updates?"
            )
            rationale = "No matching digest item was found; the message avoids inventing a research finding."

    elif kind in {"perf_dip", "perf_spike"}:
        metric = payload.get("metric", "views")
        delta = payload.get("delta_pct")
        if delta is None:
            delta = perf.get("delta_7d", {}).get(f"{metric}_pct")
        direction = (
            "dropped" if kind == "perf_dip"
            else "rose"
        )
        amount = _fmt_pct(abs(float(delta))) if isinstance(delta, (int, float)) else ""
        window = payload.get("window", "the latest period")
        body = (
            f"{first}, your {metric} {direction} {amount} over {window}"
            if amount else f"{first}, your {metric} {direction} over {window}"
        )
        baseline = payload.get("vs_baseline")
        if baseline is not None:
            body += f" (baseline: {baseline})."
        else:
            body += "."
        body += " Want me to check the listing changes that may explain it?"

    elif kind in {"renewal_due", "subscription_expiring"}:
        subscription = merchant.get("subscription", {})
        plan = subscription.get("plan", "current")
        days = payload.get("days_remaining", subscription.get("days_remaining"))
        body = f"{first}, your {plan} plan is due for renewal"
        if days is not None:
            body += f" in {days} days"
        amount = payload.get("renewal_amount")
        if amount is not None:
            body += f" (₹{amount:,})"
        body += ". Want me to share the renewal steps?"

    elif kind in {"festival_upcoming", "festival"}:
        festival = payload.get("festival")
        if payload.get("placeholder") or not festival:
            return {
                "body": "",
                "cta": "none",
                "send_as": "vera",
                "suppression_key": suppression_key,
                "rationale": "Festival name is missing or marked as placeholder data; suppress the message.",
            }
        days = payload.get("days_until")
        offer_text = offer or (
            category.get("offer_catalog", [{}])[0].get("title")
            if category.get("offer_catalog") else None
        )
        body = f"{first}, {festival} is coming up"
        if days is not None:
            body += f" in {days} days"
        body += f". For {cat}, a service-led campaign may work better than a flat discount"
        if offer_text:
            body += f"; one available catalog option is {offer_text}"
        body += ". Want me to draft a WhatsApp and Google post?"

    elif kind == "active_planning_intent":
        topic = str(payload.get("intent_topic", "the requested campaign")).replace("_", " ")
        body = (
            f"{first}, got it. You mentioned {topic}. I can shape the next step "
            "using your current menu and offers. Want me to draft the plan?"
        )
        rationale = "Merchant has expressed planning intent; advances to a concrete draft."

    elif kind in {"curious_ask_due", "scheduled_recurring"}:
        ask = str(payload.get("ask_template", "")).lower()
        if "service" in ask or cat in {"salons", "dentists", "gyms"}:
            body = (
                f"Quick question, {first}: which service are customers asking for most "
                f"this week at {name}? I can turn your answer into a focused offer or Google post."
            )
        else:
            body = (
                f"Quick question, {first}: what are customers asking for most this week? "
                "I can turn your answer into a useful listing update."
            )
    elif kind == "milestone_reached":
        if payload.get("placeholder"):
            body = ""
            cta = "none"
            rationale = "Milestone information is placeholder data; suppress unsupported celebration."
        else:
            metric = payload.get("metric")
            current = payload.get("value_now")
            target = payload.get("milestone_value")
            imminent = payload.get("is_imminent", False)

            if metric == "review_count" and current is not None and target is not None:
                remaining = max(0, target - current)

                if imminent and remaining > 0:
                    body = (
                        f"{first}, {name} is just {remaining} reviews away "
                        f"from reaching {target} reviews! "
                        f"You currently have {current}. "
                        "Let's encourage more happy customers to share their experience. "
                        "Would you like me to draft a review request?"
                    )
                else:
                    body = (
                        f"{first}, congratulations! {name} has reached "
                        f"{current} reviews. "
                        "Would you like me to draft a Google post celebrating this milestone?"
                    )

                rationale = "Milestone message based on supplied review count and target."
            else:
                body = ""
                cta = "none"
                rationale = "Insufficient milestone details; suppress unsupported celebration."
    elif kind in {"review_theme_emerged", "review_pattern"}:
        theme = payload.get("theme")
        if not theme:
            return {
                "body": "",
                "cta": "none",
                "send_as": "vera",
                "suppression_key": suppression_key,
                "rationale": "Review theme is missing; suppress unsupported review insight.",
            }
        count = payload.get("occurrences_30d", payload.get("count"))
        body = f"{first}, {count if count is not None else 'Several'} recent reviews mention {theme}."
        quote = payload.get("common_quote")
        if quote:
            body += f" One example: ‘{quote}’."
        body += " Want me to draft a response that acknowledges it professionally?"

    elif kind == "competitor_opened":
        if payload.get("placeholder"):
            body = ""
            cta = "none"
            rationale = "Competitor information is placeholder data; suppress unsupported claim."
        else:
            competitor = payload.get("competitor_name")
            distance = payload.get("distance_km")
            their_offer = payload.get("their_offer")
            opened = payload.get("opened_date")

            if not competitor:
                body = ""
                cta = "none"
                rationale = "Competitor name is missing; suppress unsupported claim."
            else:
                body = f"{first}, {competitor} has opened nearby"
                if distance is not None:
                    body += f", approximately {distance} km from your business"
                if opened:
                    body += f" (opened {opened})"
                body += "."

                if their_offer:
                    body += f" Their advertised offer is {their_offer}."

                body += (
                    " This may be worth reviewing when positioning your services. "
                    "Would you like me to suggest a competitive listing strategy?"
                )
                rationale = "Uses supplied competitor details without inventing market claims."

    elif kind == "category_trend_movement":
        title = payload.get("title") or payload.get("query")
        if title:
            body = f"{first}, a local category signal worth watching: {title}."
            body += " Want me to show how your profile can respond?"
        else:
            body = ""
            cta = "none"
            rationale = "No specific category trend supplied; suppress unsupported claim."

    elif kind == "category_seasonal":
        trends = payload.get("trends", [])
        readable_trends = []
        for trend in trends:
            if isinstance(trend, str) and "_demand_" in trend:
                product, change = trend.split("_demand_", 1)
                readable_trends.append(f"{product.replace('_', ' ')} demand {change}%")
        if readable_trends:
            body = (
                f"{first}, seasonal demand is shifting for {name}. "
                f"The category data shows {', '.join(readable_trends[:3])}. "
                "Would you like me to suggest a shelf and listing update?"
            )
        else:
            body = (
                f"{first}, I have a seasonal demand update for {name}, "
                "but the trigger does not include the trend details. Want me to check them?"
            )

    elif kind == "ipl_match_today":
        match = payload.get("match")
        venue = payload.get("venue")
        match_time = payload.get("match_time_iso")
        if not match:
            return {
                "body": "",
                "cta": "none",
                "send_as": "vera",
                "suppression_key": suppression_key,
                "rationale": "Match details are missing; suppress an unsupported event message.",
            }
        body = f"{first}, {match} is scheduled today"
        if venue:
            body += f" at {venue}"
        if match_time:
            try:
                time_part = datetime.fromisoformat(match_time).strftime("%I:%M %p").lstrip("0")
                body += f" ({time_part})"
            except (TypeError, ValueError):
                pass
        body += ". This could be an opportunity for a match-day offer. Want me to draft one?"

    elif kind in {"regulation_change", "cde_opportunity"}:
        item = _digest_item(category, trigger)
        if item:
            body = (
                f"{first}, a relevant {kind.replace('_', ' ')} update for {name}: "
                f"{item.get('title', 'a category update')}."
            )
            summary = item.get("summary")
            if summary:
                body += f" {str(summary)[:220]}"
            deadline = payload.get("deadline_iso")
            if deadline:
                body += f" Relevant deadline: {deadline}."
            body += " Want me to outline the practical next step?"
        else:
            return {
                "body": "",
                "cta": "none",
                "send_as": "vera",
                "suppression_key": suppression_key,
                "rationale": "No matching digest item was found for this alert; suppress unsupported details.",
            }

    elif kind in {"weather_heatwave", "local_news_event", "supply_alert", "seasonal_perf_dip"}:
        title = (
            payload.get("title") or payload.get("headline")
            or payload.get("event") or payload.get("summary")
        )
        if not title:
            return {
                "body": "",
                "cta": "none",
                "send_as": "vera",
                "suppression_key": suppression_key,
                "rationale": "Event details are missing; suppress unsupported event message.",
            }
        body = f"{first}, here's a relevant update for {name}: {title}."
        deadline = payload.get("deadline_iso")
        if deadline:
            body += f" Relevant deadline: {deadline}."
        body += " Would you like me to suggest a practical next step?"

    elif kind in {"dormant_with_vera", "profile_incomplete", "stale_posts", "gbp_unverified"}:
        signals = merchant.get("signals", [])
        signal = next(
            (item for item in signals if "stale" in item or "incomplete" in item),
            None,
        )
        body = f"{first}, I spotted a profile task worth fixing for {name}"
        if signal:
            body += f": {signal.replace('_', ' ')}"
        elif kind == "gbp_unverified":
            body += ": your Google Business Profile may need verification"
        elif kind == "stale_posts":
            body += ": your recent posts may need refreshing"
        body += ". I can prepare the update for your review. Shall I?"

    else:
        body = (
            f"{first}, I have a {cat}-specific update for {name}. "
            "Want me to share the most useful next step?"
        )

    return {
        "body": body,
        "cta": cta,
        "send_as": send_as,
        "suppression_key": suppression_key,
        "rationale": rationale,
    }


def _auto_reply(message: str, history: list[dict]) -> bool:
    msg = re.sub(r"\s+", " ", message.strip().lower())

    canned = [
        "thank you for contacting",
        "thanks for contacting",
        "hamari team tak",
        "team tak pahuncha",
        "automated assistant",
        "we will get back to you",
        "aapki jaankari ke liye",
        "office hours",
        "currently unavailable"
    ]

    if any(x in msg for x in canned):
        return True

    recent = [
        re.sub(r"\s+", " ", x.get("message", "").strip().lower())
        for x in history
        if x.get("role") == "merchant"
    ]

    return len(recent) >= 2 and recent[-1] == recent[-2]


def _intent(message: str) -> bool:
    m = message.lower()
    return bool(re.search(r"\b(yes|yeah|yep|go ahead|let'?s do it|do it|sign me up|join|register|start|proceed|please update|update my profile|kar do|haan|hanji|chalo|shuru)\b", m))

def _negative(message: str) -> bool:
    m = message.lower().strip()
    return any(x in m for x in ["stop", "unsubscribe", "not interested", "don't contact", "do not contact", "no thanks", "leave me alone", "mat bhejo"])

@app.get("/v1/healthz")
async def healthz():
    counts = {s: 0 for s in ["category", "merchant", "customer", "trigger"]}
    for (scope, _), _entry in contexts.items(): counts[scope] = counts.get(scope, 0) + 1
    return {"status": "ok", "uptime_seconds": int(time.time()-STARTED), "contexts_loaded": counts}

@app.get("/v1/metadata")
async def metadata():
    return {"team_name": "Vera Builder", "team_members": ["Mansoor Alam"], "model": "deterministic-context-engine",
            "approach": "Rule-based, context-grounded composer with category-specific message routing, deduplication and multi-turn intent handling",
            "contact_email": "", "version": "1.0.0", "submitted_at": datetime.now(timezone.utc).isoformat()}

@app.post("/v1/context")
async def push_context(body: ContextPush):
    if body.scope not in {"category", "merchant", "customer", "trigger"}:
        return {"accepted": False, "reason": "invalid_scope", "details": "scope must be category, merchant, customer, or trigger"}
    key = (body.scope, body.context_id)
    current = contexts.get(key)
    if current and current["version"] >= body.version:
        return {"accepted": False, "reason": "stale_version", "current_version": current["version"]}
    contexts[key] = {"version": body.version, "payload": body.payload}
    return {"accepted": True, "ack_id": f"ack_{body.context_id}_v{body.version}", "stored_at": datetime.now(timezone.utc).isoformat()}

@app.post("/v1/tick")
async def tick(body: TickRequest):
    actions = []
    for trigger_id in body.available_triggers:
        entry = contexts.get(("trigger", trigger_id))
        if not entry: continue
        trg = entry["payload"]
        merchant_id = trg.get("merchant_id")
        merchant_entry = contexts.get(("merchant", merchant_id))
        if not merchant_entry: continue
        merchant = merchant_entry["payload"]
        cat_entry = contexts.get(("category", merchant.get("category_slug")))
        if not cat_entry: continue
        category = cat_entry["payload"]
        customer_id = trg.get("customer_id")
        customer_entry = contexts.get(("customer", customer_id)) if customer_id else None
        customer = customer_entry["payload"] if customer_entry else None
        result = compose(category, merchant, trg, customer)
        if not result["body"]: continue
        skey = result["suppression_key"]
        if skey and skey in sent_suppressions: continue
        if len(actions) >= 20: break
        conv_id = "conv_" + uuid.uuid4().hex[:16]
        actions.append({"conversation_id": conv_id, "merchant_id": merchant_id, "customer_id": customer_id,
            "send_as": result["send_as"], "trigger_id": trigger_id,
            "template_name": "vera_customer_update_v1" if customer else "vera_merchant_update_v1",
            "template_params": [merchant.get("identity", {}).get("name", "there"), trg.get("kind", "update"), result["body"][:120]],
            "body": result["body"], "cta": result["cta"], "suppression_key": skey, "rationale": result["rationale"]})
        sent_suppressions.add(skey)
        conversations[conv_id] = {"merchant_id": merchant_id, "customer_id": customer_id, "history": [{"role": "vera", "message": result["body"]}], "ended": False}
    return {"actions": actions}

@app.post("/v1/reply")
async def reply(body: ReplyRequest):
    state = conversations.setdefault(body.conversation_id, {"merchant_id": body.merchant_id, "customer_id": body.customer_id, "history": [], "ended": False})
    history = state["history"]
    history.append({"role": body.from_role, "message": body.message})
    if state.get("ended") or _negative(body.message):
        state["ended"] = True
        return {"action": "end", "rationale": "Respecting the explicit opt-out or conversation end signal."}
    
    
    if _auto_reply(body.message, history):
        merchant_key = body.merchant_id or body.conversation_id

        auto_reply_counts[merchant_key] = (
            auto_reply_counts.get(merchant_key, 0) + 1
        )

        auto_count = auto_reply_counts[merchant_key]

        if auto_count >= 2:
            state["ended"] = True
            return {
                "action": "end",
                "rationale": "Repeated automated responses detected for this merchant. Ending conversation."
            }

        return {
            "action": "wait",
            "wait_seconds": 900,
            "rationale": "Automated response detected. Waiting before retrying."
        }


    
    if _intent(body.message):
        response = (
            "Great! Let's get started. I'll first review your existing "
            "merchant profile and identify the details needed for setup. "
            "I'll only ask you to confirm anything that's missing."
        )

        m = body.message.lower()

        if any(x in m for x in ["join", "register", "sign me"]):
            response = (
                "Great! Let's start your magicpin onboarding. "
                "I'll guide you through registration and verify the "
                "required business details before proceeding."
            )

        elif any(x in m for x in ["profile", "update", "google"]):
            response = (
                "Perfect! I'll prepare your Google Business Profile "
                "update using the details already available. "
                "I'll show you the proposed changes for confirmation "
                "before publishing."
            )

        history.append({"role": "vera", "message": response})

        return {
            "action": "send",
            "body": response,
            "cta": "open_ended",
            "rationale": "Explicit action intent detected; moving to a concrete next step."
        }

    if re.search(r"\b(price|cost|how much|what is|which|when|where|why|kaise|kitna)\b", body.message.lower()):
        response = "Good question. I don't want to guess: I'll check the exact details available in your account before confirming. Is there one specific service or profile change you mean?"
        history.append({"role": "vera", "message": response})
        return {"action": "send", "body": response, "cta": "open_ended", "rationale": "Acknowledges the question and avoids inventing unsupported facts."}
    if len(history) >= 8:
        state["ended"] = True
        return {"action": "end", "rationale": "Conversation reached the interaction limit; ending politely."}
    response = "Understood. I can help with the profile, offers or customer follow-ups. What would be the most useful next step?"
    history.append({"role": "vera", "message": response})
    return {"action": "send", "body": response, "cta": "open_ended", "rationale": "Keeps the conversation on the merchant-growth mission with one clear next step."}

@app.post("/v1/teardown")
async def teardown():
    contexts.clear()
    conversations.clear()
    sent_suppressions.clear()
    auto_reply_counts.clear()

    return {"accepted": True, "cleared": True}
