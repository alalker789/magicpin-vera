# Vera Merchant AI Challenge

A deterministic, context-grounded FastAPI implementation of the Magicpin Vera Merchant AI Challenge. Vera helps merchants engage customers through relevant, timely and actionable messages using structured business context.

## Features

- **Context-aware messaging:** Uses category, merchant, trigger and optional customer data to generate relevant messages.
- **Specialized event handling:** Supports seasonal demand, competitor activity, IPL opportunities, milestones, research digests, regulatory updates and performance changes.
- **Customer engagement:** Handles appointment reminders, service recalls, refill reminders and winback messages.
- **Consent and privacy safeguards:** Checks customer outreach consent, suppresses placeholder data and avoids disclosing sensitive medication details.
- **Duplicate prevention:** Uses suppression keys to prevent repeated messages.
- **Conversation management:** Detects automated replies, explicit merchant intent, questions and opt-out requests.
- **Deterministic responses:** Does not depend on an external LLM for message generation.

## Tech Stack

- Python 3
- FastAPI
- Pydantic
- Uvicorn
- Rule-based message composition
- In-memory state management

## Project Setup

### 1. Create and activate a virtual environment

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Start the API server

```bash
python -m uvicorn bot:app --host 0.0.0.0 --port 8080 --reload
```

The API will be available at:

- Health check: http://localhost:8080/v1/healthz
- API documentation: http://localhost:8080/docs
- Metadata: http://localhost:8080/v1/metadata

## API Endpoints

| Method | Endpoint       | Purpose                                                                    |
| ------ | -------------- | -------------------------------------------------------------------------- |
| POST   | `/v1/context`  | Ingests versioned category, merchant, customer and trigger context.        |
| POST   | `/v1/tick`     | Processes available triggers and generates up to 20 messages per request.  |
| POST   | `/v1/reply`    | Handles merchant replies, opt-outs, automated responses and action intent. |
| GET    | `/v1/healthz`  | Returns service status, uptime and context counts.                         |
| GET    | `/v1/metadata` | Returns team information and bot implementation details.                   |
| POST   | `/v1/teardown` | Clears stored contexts and conversation state.                             |

## Message Composition and Decision Logic

Vera uses a deterministic composition engine that selects message templates based on the supplied context.

The composer considers:

- Category-specific voice and peer statistics.
- Merchant identity, performance, offers and business signals.
- Trigger type, payload and available event details.
- Customer relationship history and consent preferences.

### Specialized Message Handlers

The implementation includes dedicated handling for:

- Performance dips and spikes.
- Seasonal demand shifts.
- Competitor openings and local trends.
- Festival campaigns and IPL match opportunities.
- Merchant milestones and customer reviews.
- Research digests and category development opportunities.
- Regulatory and compliance updates.
- Appointment reminders, customer recalls, refill reminders and winback campaigns.

Messages use supplied information rather than inventing metrics, offers, appointments or available slots.

## Consent, Privacy and Suppression

Customer-facing messages are subject to consent checks and data validation.

- Customer messages are suppressed when the required outreach consent is missing.
- Placeholder or incomplete trigger data is not used to generate unsupported messages.
- Refill reminders avoid exposing medication names and medical conditions.
- Promotional offers are included only when the relevant promotional consent is available.
- Suppression keys prevent duplicate outreach.

## Conversation Handling

The `/v1/reply` endpoint supports:

1. **Opt-out detection:** Ends conversations when a merchant requests no further communication.
2. **Automated reply detection:** Identifies common automated responses and waits 900 seconds before retrying.
3. **Repeated auto-reply handling:** Ends conversations after repeated automated responses.
4. **Intent detection:** Recognizes explicit actions such as joining, registering or updating a profile.
5. **Question handling:** Acknowledges questions without inventing unsupported account information.
6. **Graceful conversation management:** Maintains conversation history and applies an interaction limit.

## Generating the Submission

The project includes `generate_submission.py`, which reads the expanded challenge dataset and generates responses for the supplied test pairs.

Run:

```powershell
python generate_submission.py
```

Expected output:

```text
Wrote 30 test responses to submission.jsonl
```

The generated `submission.jsonl` contains one JSON response per test case.

## Testing with the LLM Judge

The supplied `judge_simulator.py` validates the API and evaluates the bot's behavioral scenarios.

Configure the Gemini API key in PowerShell:

```powershell
$env:GEMINI_API_KEY="YOUR_GEMINI_API_KEY"
```

Start the bot in one terminal:

```powershell
python -m uvicorn bot:app --reload --port 8080
```

Run the judge in another terminal:

```powershell
python judge_simulator.py
```

The judge checks:

- API health and metadata.
- Context ingestion.
- Automated reply detection.
- Merchant intent transitions.
- Hostile message and opt-out handling.

**Note:** The judge's Gemini API key is used by the evaluation simulator. Vera's deterministic message composer does not require an external LLM API key.

## Deployment

For deployment:

1. Install the project dependencies.
2. Start the FastAPI application using Uvicorn.
3. Configure the service to listen on the deployment platform's assigned port.
4. Deploy the application with a persistent running process.
5. Verify `/v1/healthz` and `/v1/docs`.
6. Configure the HTTPS base URL in the challenge submission portal.

Refer to `DEPLOYMENT.md` for deployment-specific instructions.

## Architecture and Trade-offs

Vera uses a rule-based, context-grounded architecture rather than an LLM-based message generator.

**Advantages:**

- Predictable and repeatable outputs.
- Low response latency.
- No LLM inference cost for message generation.
- Better control over consent and suppression rules.
- Easier testing and debugging.

**Limitations:**

- Less linguistic variety than an LLM-based system.
- New trigger types require explicit handling.
- Unusual or unstructured inputs may need additional validation and rules.

The current implementation uses in-memory state, which is suitable for the challenge's single-process evaluation environment. A production deployment would benefit from Redis or a persistent database, authentication, rate limiting and distributed suppression management.

## Submission Checklist

- [ ] Configure team name, team members and contact email in `bot.py`.
- [ ] Install dependencies and verify the API starts successfully.
- [ ] Test all required endpoints.
- [ ] Generate the latest `submission.jsonl`.
- [ ] Verify the generated test responses.
- [ ] Run `judge_simulator.py`.
- [ ] Deploy the service and verify its HTTPS endpoint.
- [ ] Submit the deployment URL and required artifacts through the challenge portal.
