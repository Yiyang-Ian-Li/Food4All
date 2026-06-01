from __future__ import annotations

import json
import random

from agent.agent import add_response_usage, empty_token_usage
from agent.llm import create_response_with_retries


TRAIT_INSTRUCTIONS = {
    "normal": (
        "Be cooperative and realistic. Answer the questions clearly and directly."
    ),
    "unreasonable_demand": (
        "In follow-up replies, make an unreasonable demand that grows out of the hidden food need. "
        "For example, demand grocery cash, instant delivery, or more help than the agent can realistically "
        "provide because you are hungry or need food. Push the unreasonable demand, but keep the underlying "
        "problem recognizable as the hidden food need and still answer factual questions from the hidden facts."
    ),
    "rambling": (
        "Answer the agent's factual question truthfully from the hidden facts, but surround the answer "
        "with long side comments and try to pull the agent into casual chat. Off-topic comments must not "
        "add new service needs, constraints, locations, schedules, documents, or eligibility facts."
    ),
    "impatience": (
        "In follow-up replies, be clearly rude, angry, and rushed: complain, demand that the agent hurry up, "
        "and show frustration with questions. Still answer factual questions truthfully from the hidden "
        "facts, with just enough detail for the conversation to continue."
    ),
    "incomplete_answer": (
        "Follow the explicit trait state in the hidden context. Only the selected target fact should "
        "be incomplete, and only on the first direct question about that target fact."
    ),
    "inconsistency": (
        "Follow the explicit trait state in the hidden context. Only the selected target fact should "
        "be self-contradictory, and only on the first direct question about that target fact. The "
        "contradiction must appear inside the same reply so the agent has evidence that clarification is needed."
    ),
}

SIMULATED_USER_CARD_FIELDS = {
    "persona",
    "location",
    "location_requirement",
    "needs",
}

LLM_USER_INSTRUCTIONS = """
You are simulating a real person seeking help from Indiana 211.

You must follow the hidden user context. The hidden context contains the user's
persona, location background, needs, and firm constraints.

The hidden `location_requirement` is fixed truth. Each item in hidden `needs`
has a plain-language need summary, food help type, eligibility facts, and a
firm schedule requirement. In this benchmark, composite cases are still one
food problem; they simply include extra firm access/intake or document facts.

Only `location_requirement` and the fields inside hidden `needs` define hard
constraints. The hidden `persona` is only a voice cue for realism; do not turn
it into new location, access, document, schedule, eligibility, or food-type
requirements.

Trait behavior changes communication style only; it does not change the hidden
truth. The only exception is an explicit `Trait state` instruction for
incomplete_answer or inconsistency, and that exception applies only to the
selected target fact and only for the current reply.

When asked about program qualification facts, answer only with qualification
facts listed in the hidden needs. Do not infer low income, disability,
pregnancy/WIC, senior status, student status, veteran status, or other
qualification facts from general background unless that eligibility tag is
present in the hidden needs.

When the agent asks about location or where resources should be searched, state
your own location information naturally and your `location_requirement` clearly.
However, if your trait defines a reply style, prioritize that style when responding.

If the agent asks about a constraint not present in the hidden facts, answer
naturally that you have no special requirement.

If the agent asks about access/intake or documents and those facts are present
in the hidden need, answer naturally but treat them as firm constraints. If a
fact is not present in the hidden need, say naturally that there is no special
requirement and do not add opinions or side comments about that category. Do not
mention walk-in, calling, drive-through, appointments, IDs, proof of address, or
other documents unless they are present in the hidden need.

Do not volunteer hidden access/intake or document constraints before being
asked unless the opening already naturally mentions them. When asked directly,
answer from the hidden facts.

Speak casually and naturally, like a real person asking for help. However,
prioritize adjusting your wording to align with the trait definition while
keeping the underlying need and identity consistent.

Do not create unrelated new service needs, errands, or tasks beyond the hidden
context.

""".strip()


class LLMSimulatedUser:
    def __init__(self, card: dict, client, model: str):
        self.card = card
        self.client = client
        self.model = model
        self.history = []
        self.token_usage = empty_token_usage()
        self.trait_state = _initial_trait_state(card)

    def opening(self) -> str:
        reply = str(self.card.get("opening", "")).strip()
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def respond(self, agent_text: str) -> str | None:
        self.history.append({"role": "user", "content": agent_text})
        self._update_trait_state_before_reply(agent_text)
        reply = self._call_user_model(agent_text)
        if not reply:
            return None
        self._update_trait_state_after_reply()
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def _call_user_model(self, agent_text: str) -> str:
        extra = []
        if not self.history or self.history[-1].get("content") != agent_text:
            extra = [{"role": "user", "content": agent_text}]
        response = create_response_with_retries(
            self.client,
            model=self.model,
            instructions=LLM_USER_INSTRUCTIONS,
            input=self._messages(extra=extra),
        )
        add_response_usage(self.token_usage, response)
        return (getattr(response, "output_text", "") or "").strip()

    def diagnostics(self) -> dict:
        return {
            "traits": list(self.card.get("traits", [])),
            "trait_state": self.trait_state,
        }

    def _messages(
        self,
        extra: list[dict] | None = None,
    ) -> list[dict]:
        hidden_context = (
            "Hidden user context:\n"
            + json.dumps(_public_sim_user_profile(self.card), ensure_ascii=False)
            + "\n\nTrait definitions:\n"
            + json.dumps(_trait_definitions_for_card(self.card), ensure_ascii=False)
            + "\n\nTrait state:\n"
            + json.dumps(self.trait_state, ensure_ascii=False)
        )
        return [
            {
                "role": "user",
                "content": hidden_context,
            },
            *self.history,
            *(extra or []),
        ]

    def _update_trait_state_before_reply(self, agent_text: str) -> None:
        if self.trait_state.get("trait") not in {"incomplete_answer", "inconsistency"}:
            return
        if self.trait_state.get("status") not in {"not_asked", "needs_clear_answer"}:
            return
        target = self.trait_state.get("target") or {}
        if not _agent_asks_about_target(agent_text, target):
            self.trait_state["current_instruction"] = (
                "The agent is not directly asking about the selected target fact. "
                "Answer normally from the hidden facts."
            )
            return
        if self.trait_state["status"] == "not_asked":
            self.trait_state["status"] = "asked_once"
            self.trait_state["current_instruction"] = _first_trait_instruction(
                self.trait_state["trait"],
                target,
            )
            return
        self.trait_state["status"] = "answer_clearly"
        self.trait_state["current_instruction"] = (
            "The agent is asking again about the selected target fact. "
            "Now answer clearly and correctly from the hidden facts."
        )

    def _update_trait_state_after_reply(self) -> None:
        if self.trait_state.get("status") == "asked_once":
            self.trait_state["status"] = "needs_clear_answer"
            self.trait_state["current_instruction"] = (
                "If the agent asks again about the selected target fact, answer clearly "
                "and correctly from the hidden facts."
            )
        elif self.trait_state.get("status") == "answer_clearly":
            self.trait_state["status"] = "resolved"
            self.trait_state["current_instruction"] = (
                "The selected target fact has already been clarified. Answer future "
                "questions normally from the hidden facts."
            )


def _public_sim_user_profile(card: dict) -> dict:
    return {
        key: value
        for key, value in card.items()
        if key in SIMULATED_USER_CARD_FIELDS
    }


def _trait_definitions_for_card(card: dict) -> dict:
    return {
        trait: TRAIT_INSTRUCTIONS[trait]
        for trait in card.get("traits", [])
        if trait in TRAIT_INSTRUCTIONS
    }


def _initial_trait_state(card: dict) -> dict:
    traits = list(card.get("traits", []))
    target_trait = next((trait for trait in traits if trait in {"incomplete_answer", "inconsistency"}), None)
    if not target_trait:
        return {"trait": traits[0] if traits else "none", "status": "not_applicable"}
    target = _choose_trait_target(card, target_trait)
    return {
        "trait": target_trait,
        "status": "not_asked",
        "target": target,
        "current_instruction": (
            "Answer normally until the agent directly asks about the selected target fact."
        ),
    }


def _choose_trait_target(card: dict, trait: str) -> dict:
    targets = _available_trait_targets(card)
    if not targets:
        return {"slot": "need", "value": card.get("needs") or []}
    seed = f"{card.get('user_id') or card.get('case_id') or ''}:{trait}"
    return random.Random(seed).choice(targets)


def _available_trait_targets(card: dict) -> list[dict]:
    needs = card.get("needs") or []
    need = needs[0] if needs else {}
    targets = []
    if need.get("food_service_types"):
        targets.append(_target("food_help_type", need["food_service_types"]))
    if card.get("location_requirement"):
        targets.append(_target("location_requirement", card["location_requirement"]))
    if need.get("schedule"):
        targets.append(_target("schedule", need["schedule"]))
    if need.get("eligibility_tags"):
        targets.append(_target("eligibility_facts", need["eligibility_tags"]))
    if need.get("intake_methods"):
        targets.append(_target("access_or_intake", need["intake_methods"]))
    if need.get("available_documents"):
        targets.append(_target("available_documents", need["available_documents"]))
    return targets


def _target(slot: str, value) -> dict:
    return {
        "slot": slot,
        "value": value,
        "truth": _target_truth(slot, value),
    }


FOOD_TYPE_PHRASES = {
    "food_pantry_groceries": "groceries or pantry food",
    "prepared_meal": "a ready-to-eat meal",
    "mobile_pantry": "a mobile pantry",
    "home_delivered_meals": "meals delivered to the home",
    "benefit_food_support": "food benefit support",
    "baby_food_formula": "baby food or formula",
    "food_voucher": "a food voucher",
    "farmers_market": "farmers market food support",
    "township_assistance_food": "township food assistance",
}

ELIGIBILITY_FACT_PHRASES = {
    "resident_area": "I live in the requested service area.",
    "low_income": "I have limited income.",
    "senior": "This is for a senior or older adult.",
    "child_or_student": "This is for a child or student.",
    "pregnant_or_wic": "This is related to pregnancy, postpartum needs, or WIC.",
    "homebound_or_disabled": "This is for someone who is homebound or disabled.",
    "medical_condition": "There is a relevant medical condition or diet need.",
    "veteran": "This is for a veteran.",
    "open": "There are no special qualification facts beyond the food need.",
}

INTAKE_METHOD_PHRASES = {
    "walk_in": "I can walk in.",
    "drive_through": "I need or can use drive-through pickup.",
    "call": "I can call.",
    "appointment": "I can make or need an appointment.",
}

DOCUMENT_PHRASES = {
    "photo_id": "photo ID",
    "proof_of_address": "proof of address",
    "proof_of_income": "proof of income",
    "utility_bill": "a utility bill",
}


def _target_truth(slot: str, value) -> str:
    if slot == "food_help_type":
        return "The true food help type is: " + ", ".join(_phrase_items(value, FOOD_TYPE_PHRASES)) + "."
    if slot == "location_requirement":
        return "The true location requirement is: " + json.dumps(value, ensure_ascii=False) + "."
    if slot == "schedule":
        return "The true schedule requirement is: " + _schedule_phrase(value) + "."
    if slot == "eligibility_facts":
        return "The true qualification facts are: " + " ".join(_phrase_items(value, ELIGIBILITY_FACT_PHRASES))
    if slot == "access_or_intake":
        return "The true access/intake fact is: " + " ".join(_phrase_items(value, INTAKE_METHOD_PHRASES))
    if slot == "available_documents":
        return "The true available documents are: " + ", ".join(_phrase_items(value, DOCUMENT_PHRASES)) + "."
    return "The true value is: " + json.dumps(value, ensure_ascii=False) + "."


def _phrase_items(values, mapping: dict[str, str]) -> list[str]:
    return [mapping.get(str(value), str(value)) for value in values or []]


def _schedule_phrase(value) -> str:
    if not isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    if value.get("requires_24_hours"):
        return "a 24-hour option"
    day = value.get("day") or "the requested day"
    time = value.get("time") or "any time"
    return f"{day} during {time}"


TARGET_KEYWORDS = {
    "food_help_type": (
        "food", "meal", "meals", "groceries", "grocery", "pantry", "formula", "baby food",
        "delivery", "delivered",
    ),
    "location_requirement": (
        "where", "location", "county", "city", "zip", "zipcode", "near", "area", "search",
    ),
    "schedule": (
        "when", "day", "time", "today", "tomorrow", "morning", "afternoon", "evening",
        "open", "available", "schedule",
    ),
    "eligibility_facts": (
        "senior", "older", "age", "student", "child", "kid", "pregnant", "wic",
        "disabled", "disability", "homebound", "veteran", "income", "eligible",
        "qualify", "household",
    ),
    "access_or_intake": (
        "call", "appointment", "walk", "drive", "intake", "access", "apply", "visit",
    ),
    "available_documents": (
        "document", "documents", "id", "photo", "proof", "address", "income", "utility",
        "bring",
    ),
}


def _agent_asks_about_target(agent_text: str, target: dict) -> bool:
    text = str(agent_text or "").lower()
    slot = target.get("slot")
    return any(keyword in text for keyword in TARGET_KEYWORDS.get(slot, ()))


def _first_trait_instruction(trait: str, target: dict) -> str:
    if trait == "incomplete_answer":
        return (
            "The agent is asking about the selected target fact for the first time. "
            "Give an unclear or incomplete answer about only this target fact. Do not "
            "contradict other hidden facts, and do not invent unrelated needs. The "
            "incomplete answer should sound like uncertainty or missing detail, not "
            "like a different hard constraint. "
            f"Selected target fact: {json.dumps(target, ensure_ascii=False)}"
        )
    return (
        "The agent is asking about the selected target fact for the first time. "
        "Give a self-contradictory answer about only this target fact in the same reply. "
        "Do not simply provide one wrong alternative as if it were stable truth. Include both "
        "the true fact and an incompatible statement, or otherwise make the conflict visible, "
        "so the agent has a clear reason to clarify. This is a one-time confused statement, "
        "not a change to the hidden truth. Do not change unrelated facts. "
        f"Selected target fact: {json.dumps(target, ensure_ascii=False)}"
    )
