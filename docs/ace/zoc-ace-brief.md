# ACE work for ZOC: brief for the ACE session

Written 23 Nov 2026 from ZOC's "ZOC Business Workflow" PDF (13 pages, in the Core repo root) and `docs/plans/zoc-plan.md`. Read `docs/ace/ACE-and-Core.md` first: **Core runs and records everything; ACE thinks and replies.** ACE talks to Core only through Core's REST API and signed webhooks.

Nothing below is built. **Plan first, Suyog approves, then build.** No prices here.

## Who does what for ZOC

| Owner | What |
|---|---|
| **Core** | The CRM and money: CR-01 to CR-16, CR-22 (chat intake), CR-23, CR-24 (enrichment connector). See `docs/plans/zoc-plan.md`. |
| **ACE** (this brief) | Everything that listens, reads, summarises, writes or speaks with AI: CR-17 to CR-21, plus the AI voice items below. |
| **New project** (websites and marketing) | What neither Core nor ACE does: `docs/plans/zoc-web-brief.md`. |

## ACE tasks, in order

### A1. Speech-to-text on our own server (CR-20 base)
- Swap Sarvam for **NVIDIA Nemotron 3.5 ASR Streaming** (sherpa-onnx int8, Hindi + English). Licence OpenMDW-1.1 allows commercial use. The model is already on the server at `/opt/models/sherpa-onnx-nemotron-3.5-…`.
- Keep Sarvam only as an optional extra. No per-minute API by default.
- Marathi only if a client asks (reserve: AI4Bharat IndicConformer).
- **Test on 2–3 real phone recordings** from Suyog before calling it done.

### A2. Call summaries and red flags (CR-20)
- Listen for `call.recorded` → fetch the recording → transcript → summary, intent, next step, red flags, positive/negative mood → `PUT /api/v1/calls/{id}/analysis`. The Core side is already built.
- Summaries: test a small local model first (llama.cpp needs Suyog's OK); a paid model only with his approval.

### A3. Fireflies meetings into Core (CR-17)
- ZOC records meetings on Fireflies. ACE receives Fireflies' "transcript ready" webhook (with ZOC's own Fireflies key) and matches attendees to Core leads by email.
- It writes the key points and action items as a note on the lead, creates tasks for next steps, and fills agreed fields. Unknown attendees become new leads only if ZOC turns that on.

### A4. Minutes of meeting emailed to the client (CR-18)
- ACE drafts the MoM email from A3. **The rep approves it** in Core's draft flow (C13/C14), and Core sends it from the rep's mailbox.
- A follow-up reminder is set as a Core task.

### A5. Voice notes to update contacts (CR-19)
- The rep records a voice note in the app ("Rahul paid half, call him Friday, he moved to Pune"). ACE transcribes it (A1), turns it into field updates, a note and a task, and shows them for the rep to confirm before writing to Core.
- **Core side needed:** a "voice note" upload in the Android app and web app that ACE can fetch (small Core CR, to be planned).

### A6. AI red flags on leads (CR-21)
- Daily: no reply, a stalled deal, an EMI at risk, a lead untouched after assignment. Each flag is written back to Core as a lead note or tag, with a task for the owner.
- Uses Core's lead-loss report (CR-14) once it's built.

### A7. Later (not committed; plan only when Suyog says)
- **WhatsApp voice notes instead of text:** ACE writes the message, a voice model speaks it (ZOC uses ElevenLabs), and Core sends it as audio inside the 24-hour window or as an approved template. **Core side needed:** sending audio on WhatsApp (not built).
- **AI voice agents** for screening interviews, discovery calls, progress check-ins, testimonials and performance discussions. These run on a voice platform (Bolna, Vapi, Retell or ElevenLabs Agents) with a per-minute cost; the result goes back to Core as a call with its summary.
- "AI-driven lead management / audio instructions" (p. 1): one AI assistant for the rep, built from A3–A6.

## What ZOC wrote about WhatsApp (pp. 1, 10, 12), and who owns each

| ZOC wrote | Owner | Status |
|---|---|---|
| Compare WhatsApp Business app vs Cloud API | Core (advice) | Answer: the Cloud API for automation and many users; the Business app plus our extension for reps' own numbers |
| Broadcasting, automation, display names, number management, message control | Core | Cloud API, templates, sequences, opt-outs built; waits on Meta verification |
| Real-time communication tracking | Core | Built (delivery and read receipts; the extension for reps' own chats) |
| Automated follow-ups | Core | Built (WhatsApp steps in sequences) |
| Instant touch-base at onboarding from the +1 WhatsApp number | Core | Built (any country's number); switch on |
| WhatsApp alerts to the rep on new lead / payment | Core | CR-08 |
| EMI reminder with a payment link | Core | CR-09 |
| Automated WhatsApp **voice notes** instead of text | **ACE** + Core | A7 (later) |
| **Voice agents** for screening, discovery calls, check-ins, testimonials | **ACE** | A7 (later) |
| WhatsApp Business app and API on one number | Core | Not built; needs Meta Tech Provider |

## Rules for this work
- One tenant's data never reaches another's. ZOC's keys (Fireflies, ElevenLabs) are stored encrypted, per company.
- Anything sent to a client (email, WhatsApp) goes through a person's approval unless ZOC turns on auto-send for that kind.
- Don't present anything here as available until it's built, tested and tried by Suyog.
