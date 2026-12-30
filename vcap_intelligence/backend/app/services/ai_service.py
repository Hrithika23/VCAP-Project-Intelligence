

# import json
# import re

# from google import genai


# ENTITY_GUIDES = {
#     "software": [
#         "Completed",
#         "Pending",
#         "Dependency/Blocker",
#         "Commitments",
#         "Risks",
#         "Next Action",
#         "Decision",
#         "Discussion",
#     ],
#     "construction": [
#         "Completed",
#         "Pending",
#         "Delayed",
#         "Material/Delivery",
#         "Blocker",
#         "Discussion",
#     ],
#     "manufacturing": [
#         "Incident",
#         "Cause/Action",
#         "Quality Issue",
#         "Decision",
#         "Material Dependency",
#         "Recurring Risk/Discussion",
#     ],
# }

# MODEL_NAME = "gemini-3.5-flash-lite"

# # These categories commonly represent actions or unresolved work.
# ACTION_ENTITIES = {
#     "Pending",
#     "Dependency/Blocker",
#     "Commitments",
#     "Next Action",
#     "Delayed",
#     "Material/Delivery",
#     "Blocker",
#     "Cause/Action",
#     "Material Dependency",
#     "Incident",
#     "Quality Issue",
#     "Recurring Risk/Discussion",
# }


# def get_gemini_client(api_key: str):
#     if not api_key:
#         raise ValueError("Gemini API key is missing.")
#     return genai.Client(api_key=api_key)


# def extract_json(response_text: str):
#     if not response_text:
#         raise ValueError("Gemini returned an empty response.")

#     cleaned = response_text.strip()
#     cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
#     cleaned = re.sub(r"\s*```$", "", cleaned)

#     try:
#         return json.loads(cleaned)
#     except json.JSONDecodeError as exc:
#         raise ValueError(
#             f"Gemini returned invalid JSON: {exc}"
#         ) from exc


# def normalize_review_decision(item: dict):
#     """
#     Apply consistent backend review rules after Gemini analysis.

#     Clear completed work and clear decisions are not automatically
#     sent for review. Ambiguous actions and low-confidence extraction
#     are flagged.
#     """

#     entity = str(item.get("entity") or "").strip()
#     content = str(item.get("extracted_content") or "").strip()
#     responsible = item.get("responsible_person")
#     confidence = item.get("confidence")

#     try:
#         confidence = float(confidence)
#     except (TypeError, ValueError):
#         confidence = 0.0

#     item["confidence"] = max(0.0, min(1.0, confidence))

#     current_review = item.get("requires_review", False)
#     if isinstance(current_review, str):
#         current_review = current_review.strip().lower() in {
#             "true", "yes", "1"
#         }
#     else:
#         current_review = current_review is True

#     reasons = []

#     # Preserve Gemini's own review decision.
#     if current_review:
#         reasons.append(
#             item.get("review_reason")
#             or "Gemini identified information requiring verification."
#         )

#     # Low confidence means the extracted information needs checking.
#     if item["confidence"] < 0.60:
#         reasons.append(
#             "AI confidence is below 0.60; extracted information needs verification."
#         )

#     # Action-oriented records without a clearly identified owner
#     # should be checked by the original sender.
#     if entity in ACTION_ENTITIES and not responsible:
#         reasons.append(
#             "The responsible person for this action or unresolved item is unclear."
#         )

#     # Explicit uncertainty in the extracted statement.
#     uncertainty_patterns = [
#         r"\bnot sure\b",
#         r"\bunclear\b",
#         r"\bnot confirmed\b",
#         r"\bto be confirmed\b",
#         r"\bmay be\b",
#         r"\bmight be\b",
#         r"\bpossibly\b",
#         r"\bprobably\b",
#         r"\bapproximately\b",
#         r"\bsomeone\b",
#         r"\banyone\b",
#         r"\bnot decided\b",
#         r"\bnot finalized\b",
#     ]

#     if any(
#         re.search(pattern, content, re.IGNORECASE)
#         for pattern in uncertainty_patterns
#     ):
#         reasons.append(
#             "The extracted information contains uncertain or unconfirmed details."
#         )

#     item["requires_review"] = bool(reasons)
#     item["review_reason"] = (
#         " ".join(dict.fromkeys(str(reason) for reason in reasons if reason))
#         if reasons else None
#     )

#     return item


# def analyze_message(
#     api_key: str,
#     industry: str,
#     message: dict,
#     previous_messages: list[dict] | None = None,
# ):
#     industry = industry.lower().strip()

#     if industry not in ENTITY_GUIDES:
#         raise ValueError(f"Unsupported industry: {industry}")

#     client = get_gemini_client(api_key)
#     allowed = ENTITY_GUIDES[industry]
#     previous_messages = previous_messages or []

#     valid_previous_ids = {
#         str(msg.get("zulip_message_id"))
#         for msg in previous_messages
#         if msg.get("zulip_message_id") is not None
#     }

#     context = [
#         {
#             "zulip_message_id": msg.get("zulip_message_id"),
#             "sender_name": msg.get("sender_name"),
#             "message_content": msg.get("message_content"),
#             "previous_analysis": msg.get("previous_analysis"),
#         }
#         for msg in previous_messages
#     ]

#     prompt = f"""
# You are VCAP, a careful project intelligence and verification assistant.

# INDUSTRY:
# {industry}

# ALLOWED ENTITY LABELS:
# {json.dumps(allowed)}

# CURRENT ZULIP MESSAGE:
# Message ID: {message.get("zulip_message_id")}
# Sender: {message.get("sender_name")}
# Content:
# {message.get("message_content")}

# EARLIER PROJECT MESSAGES:
# {json.dumps(context, default=str, ensure_ascii=False)}

# TASK:

# Extract project information from the current message only.
# Use earlier messages to understand context and relationships.

# REVIEW DECISION RULES — FOLLOW CAREFULLY:

# Set requires_review to TRUE when any of these apply:

# 1. A task, commitment, or next action is mentioned but its owner
#    cannot be identified.
# 2. A deadline is mentioned ambiguously or is not clear enough to
#    determine when the task is due.
# 3. A message says a task is blocked, delayed, pending, or dependent
#    on something, but the reason or required next step is unclear.
# 4. A person says "I will do it", "we will complete it", or similar,
#    but the actual task or commitment cannot be determined from context.
# 5. The message conflicts with an earlier project update.
# 6. The message refers to "it", "that task", "the issue", or another
#    unclear reference that cannot be resolved using earlier messages.
# 7. A completion claim is uncertain, conditional, or not confirmed.
# 8. The extracted information has important missing or contradictory
#    details that could change the project record.

# Set requires_review to FALSE when:
# - A task is clearly completed and its meaning is unambiguous.
# - A decision is clearly stated.
# - A discussion contains no uncertain actionable information.
# - A clear status update has enough context to be recorded accurately.

# IMPORTANT:
# - Do not flag every message just because due_date is null.
# - Do not invent names, owners, deadlines, or commitments.
# - A sender is not automatically the responsible person.
# - Explain why verification is required in review_reason.
# - Keep extracted_content faithful to the message.
# - If there is no actionable project information, return items=[].

# RELATIONSHIPS:
# - continues: continues an earlier task or discussion.
# - depends_on: needs an earlier decision, task, or clarification.
# - related: same subject, but no direct dependency.
# - independent: unrelated to earlier messages.
# - Use only earlier Zulip message IDs supplied above.
# - Set previous_message_dependency only for depends_on.
# - Never invent message IDs.

# Return only valid JSON. No Markdown.

# REQUIRED STRUCTURE:
# {{
#   "items": [
#     {{
#       "entity": "One allowed entity label",
#       "extracted_content": "Faithful extracted information",
#       "responsible_person": null,
#       "due_date": null,
#       "status": null,
#       "confidence": 0.0,
#       "requires_review": true,
#       "review_reason": "Specific reason verification is needed",
#       "related_message_ids": [],
#       "relationship_type": "independent",
#       "previous_message_dependency": null
#     }}
#   ]
# }}
# """

#     response = client.models.generate_content(
#         model=MODEL_NAME,
#         contents=prompt,
#     )

#     result = extract_json(response.text)

#     if not isinstance(result, dict):
#         raise ValueError("Gemini response must be a JSON object.")

#     if not isinstance(result.get("items"), list):
#         raise ValueError("Gemini response must contain an items array.")

#     for item in result["items"]:
#         if not isinstance(item, dict):
#             raise ValueError("Gemini returned an invalid analysis item.")

#         if item.get("entity") not in allowed:
#             item["entity"] = "Discussion"

#         related_ids = item.get("related_message_ids", [])
#         if not isinstance(related_ids, list):
#             related_ids = []

#         item["related_message_ids"] = [
#             str(value)
#             for value in related_ids
#             if str(value) in valid_previous_ids
#         ]

#         relationship = item.get("relationship_type", "independent")
#         if relationship not in {
#             "continues",
#             "depends_on",
#             "related",
#             "independent",
#         }:
#             relationship = "independent"

#         item["relationship_type"] = relationship

#         dependency = item.get("previous_message_dependency")
#         if (
#             dependency is None
#             or str(dependency) not in valid_previous_ids
#             or relationship != "depends_on"
#         ):
#             item["previous_message_dependency"] = None
#         else:
#             item["previous_message_dependency"] = str(dependency)

#         # Backend-side review validation.
#         normalize_review_decision(item)

#     return result


# def answer_project_question(
#     api_key: str,
#     question: str,
#     evidence: list[dict],
# ):
#     client = get_gemini_client(api_key)

#     prompt = (
#         "Answer only from the project evidence below. "
#         "If evidence is insufficient, say so. "
#         f"QUESTION:\n{question}\n\n"
#         "Do not display message IDs or internal database IDs in your answer. "
#         "PROJECT EVIDENCE:\n"
#         f"{json.dumps(evidence, default=str, ensure_ascii=False)}"
#     )

#     response = client.models.generate_content(
#         model=MODEL_NAME,
#         contents=prompt,
#     )

#     if not response.text:
#         raise ValueError("Gemini returned an empty answer.")

#     return response.text.strip()


# def generate_project_mom(api_key, project_name, report_date, evidence):
#     """
#     Generate concise Minutes of Meeting using only messages
#     from the selected project and meeting date.
#     """

#     if not evidence:
#         return ""

#     client = get_gemini_client(api_key)

#     # Do not send internal Zulip message IDs to the MoM generator.
#     clean_evidence = [
#         {
#             "sender": item.get("sender") or "Unknown",
#             "message": item.get("message") or "",
#         }
#         for item in evidence
#         if item.get("message")
#     ]

#     if not clean_evidence:
#         return ""

#     prompt = f"""
# You are preparing professional Minutes of Meeting (MoM).

# Project: {project_name}
# Meeting date: {report_date}

# Use ONLY the conversation evidence supplied below.

# STRICT FORMATTING RULES:
# 1. Never display Zulip message IDs, database IDs, source IDs,
#    or numeric references.
# 2. Include only information explicitly supported by the messages.
# 3. Do not invent decisions, completed work, owners, deadlines,
#    commitments, risks, or next actions.
# 4. Do not create empty sections.
# 5. If a section has no supporting evidence, omit it completely.
# 6. Never write phrases such as:
#    - Evidence insufficient to determine.
#    - No information available.
#    - Not mentioned.
#    - No updates.
# 7. Avoid repeating the same information in multiple sections.
# 8. Combine related messages into one clear point.
# 9. Preserve the actual meaning of the conversation.
# 10. Use concise, professional language.
# 11. Do not include greetings, introductions, or explanations.
# 12. Return only the final MoM in Markdown.

# Use only relevant sections from this list:
# - Discussion
# - Decisions
# - Completed
# - Pending
# - Blockers
# - Commitments
# - Risks
# - Next Actions

# CONVERSATION EVIDENCE:
# {json.dumps(clean_evidence, ensure_ascii=False, indent=2)}

# Generate the final Minutes of Meeting now.
# """

#     response = client.models.generate_content(
#         model=MODEL_NAME,
#         contents=prompt,
#     )

#     result = (response.text or "").strip()

#     return result


import json
import re

from google import genai


ENTITY_GUIDES = {
    "software": [
        "Completed",
        "Pending",
        "Dependency/Blocker",
        "Commitments",
        "Risks",
        "Next Action",
        "Decision",
        "Discussion",
    ],
    "construction": [
        "Completed",
        "Pending",
        "Delayed",
        "Material/Delivery",
        "Blocker",
        "Discussion",
    ],
    "manufacturing": [
        "Incident",
        "Cause/Action",
        "Quality Issue",
        "Decision",
        "Material Dependency",
        "Recurring Risk/Discussion",
    ],
}

MODEL_NAME = "gemini-3.5-flash-lite"

ACTION_ENTITIES = {
    "Pending",
    "Dependency/Blocker",
    "Commitments",
    "Next Action",
    "Delayed",
    "Material/Delivery",
    "Blocker",
    "Cause/Action",
    "Material Dependency",
    "Incident",
    "Quality Issue",
    "Recurring Risk/Discussion",
}


def get_gemini_client(api_key: str):
    if not api_key:
        raise ValueError("Gemini API key is missing.")

    return genai.Client(api_key=api_key)


def extract_json(response_text: str):
    if not response_text:
        raise ValueError("Gemini returned an empty response.")

    cleaned = response_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Gemini returned invalid JSON: {exc}"
        ) from exc


def normalize_review_decision(item: dict):
    entity = str(item.get("entity") or "").strip()
    content = str(item.get("extracted_content") or "").strip()
    responsible = item.get("responsible_person")
    confidence = item.get("confidence")

    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        confidence = 0.0

    item["confidence"] = max(0.0, min(1.0, confidence))

    current_review = item.get("requires_review", False)

    if isinstance(current_review, str):
        current_review = current_review.strip().lower() in {
            "true", "yes", "1"
        }
    else:
        current_review = current_review is True

    reasons = []

    if current_review:
        reasons.append(
            item.get("review_reason")
            or "Gemini identified information requiring verification."
        )

    if item["confidence"] < 0.60:
        reasons.append(
            "AI confidence is below 0.60; extracted information needs verification."
        )

    if entity in ACTION_ENTITIES and not responsible:
        reasons.append(
            "The responsible person for this action or unresolved item is unclear."
        )

    uncertainty_patterns = [
        r"\bnot sure\b",
        r"\bunclear\b",
        r"\bnot confirmed\b",
        r"\bto be confirmed\b",
        r"\bmay be\b",
        r"\bmight be\b",
        r"\bpossibly\b",
        r"\bprobably\b",
        r"\bapproximately\b",
        r"\bsomeone\b",
        r"\banyone\b",
        r"\bnot decided\b",
        r"\bnot finalized\b",
    ]

    if any(
        re.search(pattern, content, re.IGNORECASE)
        for pattern in uncertainty_patterns
    ):
        reasons.append(
            "The extracted information contains uncertain or unconfirmed details."
        )

    item["requires_review"] = bool(reasons)

    item["review_reason"] = (
        " ".join(dict.fromkeys(
            str(reason)
            for reason in reasons
            if reason
        ))
        if reasons else None
    )

    return item


def analyze_message(
    api_key: str,
    industry: str,
    message: dict,
    previous_messages: list[dict] | None = None,
):
    industry = industry.lower().strip()

    if industry not in ENTITY_GUIDES:
        raise ValueError(f"Unsupported industry: {industry}")

    client = get_gemini_client(api_key)
    allowed = ENTITY_GUIDES[industry]
    previous_messages = previous_messages or []

    # Only these IDs may be used for relationships.
    valid_previous_ids = {
        str(msg.get("zulip_message_id"))
        for msg in previous_messages
        if msg.get("zulip_message_id") is not None
    }

    context = [
        {
            "zulip_message_id": msg.get("zulip_message_id"),
            "sender_name": msg.get("sender_name"),
            "message_content": msg.get("message_content"),
            "previous_analysis": msg.get("previous_analysis"),
        }
        for msg in previous_messages
    ]

    prompt = f"""
You are VCAP, a project intelligence assistant.

INDUSTRY:
{industry}

ALLOWED ENTITY LABELS:
{json.dumps(allowed)}

CURRENT MESSAGE:
Zulip Message ID: {message.get("zulip_message_id")}
Sender: {message.get("sender_name")}
Content: {message.get("message_content")}

EARLIER PROJECT MESSAGES:
{json.dumps(context, default=str, ensure_ascii=False)}

TASK:
Extract project information from the CURRENT message only.
Use earlier messages only to understand context and relationships.

ENTITY RULES:
- Use only the allowed entity labels.
- Do not invent tasks, decisions, owners or deadlines.
- Keep extracted content faithful to the message.
- If there is no actionable project information, return items=[].

REVIEW RULES:
Set requires_review=true when:
- An action has no identifiable owner.
- A deadline or commitment is ambiguous.
- A task is blocked or delayed for an unclear reason.
- A completion claim is uncertain.
- The message conflicts with an earlier update.
- Important information is missing or contradictory.
- A reference such as "it" or "that issue" cannot be understood.

Set requires_review=false for clear completed work,
clear decisions and unambiguous discussion.

Do not flag every message merely because due_date is null.
The sender is not automatically the responsible person.
Explain the reason in review_reason.

RELATIONSHIP RULES:

Compare the current message with the earlier messages.

Use:
- continues: follow-up or progress update about the SAME specific issue.
- depends_on: current issue needs an earlier task or decision.
- related: same specific issue without a direct dependency.
- independent: a different task, issue or activity.

Examples:
- Steel order not confirmed + request for steel order confirmation:
  same issue.
- Steel order + electrical cable delivery:
  different issues.
- Foundation inspection + follow-up about that inspection:
  same issue.

Do not group messages just because they have the same entity label.
Do not group messages just because they belong to the same project.

MESSAGE ID RULES:
- Use only actual earlier Zulip Message IDs listed above.
- For continues, depends_on and related, include the matching
  earlier message ID in related_message_ids.
- For depends_on, also set previous_message_dependency to the
  earlier message ID.
- The dependency ID must also be in related_message_ids.
- Never invent IDs.
- Never return Review IDs, Item IDs or database IDs.
- If no specific earlier message matches, use independent
  and an empty related_message_ids list.

Return only valid JSON.

REQUIRED STRUCTURE:
{{
  "items": [
    {{
      "entity": "One allowed entity label",
      "extracted_content": "Extracted project information",
      "responsible_person": null,
      "due_date": null,
      "status": null,
      "confidence": 0.90,
      "requires_review": false,
      "review_reason": null,
      "related_message_ids": [],
      "relationship_type": "independent",
      "previous_message_dependency": null
    }}
  ]
}}
"""

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
    )

    result = extract_json(response.text)

    if not isinstance(result, dict):
        raise ValueError("Gemini response must be a JSON object.")

    if not isinstance(result.get("items"), list):
        raise ValueError("Gemini response must contain an items array.")

    for item in result["items"]:

        if not isinstance(item, dict):
            raise ValueError("Gemini returned an invalid analysis item.")

        if item.get("entity") not in allowed:
            item["entity"] = "Discussion"

        # --------------------------------------
        # RELATIONSHIP VALIDATION
        # --------------------------------------

        relationship = item.get(
            "relationship_type",
            "independent",
        )

        allowed_relationships = {
            "continues",
            "depends_on",
            "related",
            "independent",
        }

        if relationship not in allowed_relationships:
            relationship = "independent"

        related_ids = item.get("related_message_ids", [])

        if not isinstance(related_ids, list):
            related_ids = []

        # Accept only actual earlier Zulip message IDs.
        related_ids = list(dict.fromkeys(
            str(value)
            for value in related_ids
            if str(value) in valid_previous_ids
        ))

        dependency = item.get("previous_message_dependency")

        if (
            dependency is not None
            and str(dependency) in valid_previous_ids
            and relationship == "depends_on"
        ):
            dependency = str(dependency)

            if dependency not in related_ids:
                related_ids.append(dependency)
        else:
            dependency = None

        # A relationship without a valid earlier message
        # must not merge an unrelated review group.
        if not related_ids:
            relationship = "independent"
            dependency = None

        if relationship == "independent":
            related_ids = []
            dependency = None

        item["relationship_type"] = relationship
        item["related_message_ids"] = related_ids
        item["previous_message_dependency"] = dependency

        # --------------------------------------
        # REVIEW VALIDATION
        # --------------------------------------

        normalize_review_decision(item)

    return result


def answer_project_question(
    api_key: str,
    question: str,
    evidence: list[dict],
):
    client = get_gemini_client(api_key)

    prompt = (
        "Answer only from the project evidence below. "
        "If evidence is insufficient, say so. "
        "Do not display message IDs or internal database IDs. "
        f"QUESTION:\n{question}\n\n"
        "PROJECT EVIDENCE:\n"
        f"{json.dumps(evidence, default=str, ensure_ascii=False)}"
    )

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
    )

    if not response.text:
        raise ValueError("Gemini returned an empty answer.")

    return response.text.strip()


def generate_project_mom(
    api_key,
    project_name,
    report_date,
    evidence,
):
    if not evidence:
        return ""

    client = get_gemini_client(api_key)

    clean_evidence = [
        {
            "sender": item.get("sender") or "Unknown",
            "message": item.get("message") or "",
        }
        for item in evidence
        if item.get("message")
    ]

    if not clean_evidence:
        return ""

    prompt = f"""
Prepare professional Minutes of Meeting.

Project: {project_name}
Meeting date: {report_date}

Use only the supplied conversation.

Rules:
- Never display Zulip message IDs or internal IDs.
- Do not invent decisions, owners, deadlines or commitments.
- Do not repeat information.
- Do not create empty sections.
- Omit sections without supporting evidence.
- Use concise professional language.
- Return only the final MoM in Markdown.

Use relevant sections from:
Discussion, Decisions, Completed, Pending,
Blockers, Commitments, Risks and Next Actions.

CONVERSATION:
{json.dumps(clean_evidence, ensure_ascii=False, indent=2)}
"""

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
    )

    return (response.text or "").strip()
