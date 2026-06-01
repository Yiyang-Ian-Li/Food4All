from __future__ import annotations

import re
import json


FOOD_SERVICE_TYPE_PATTERNS = {
    "township_assistance_food": (
        r"\btownship assistance\b",
        r"\btrustee assistance\b",
    ),
    "food_pantry_groceries": (
        r"\bfood pantry\b",
        r"\bfood cabinet\b",
        r"\bgrocer",
        r"\bcommodity supplemental\b",
        r"\bcommodit(?:y|ies)\b",
        r"\bfood box\b",
        r"\bfood distribution\b",
        r"\bemergency food\b",
        r"\bfood bag\b",
        r"\bessentials pantry\b",
        r"\bfood center\b",
        r"\bfood and .*pantry\b",
        r"\bpantry\b",
        r"\bblessing box\b",
        r"\bcommunity refrigerator\b",
    ),
    "prepared_meal": (
        r"\bsoup kitchen\b",
        r"\bcommunity meal\b",
        r"\bcongregate meal\b",
        r"\bprepared meal\b",
        r"\bhot meal\b",
        r"\bmeal site\b",
        r"\bmeal sites\b",
        r"\bfree meal\b",
        r"\bsenior meals?\b",
        r"\blunch program\b",
        r"\bmeals? and more\b",
        r"\bneighborhood meals\b",
        r"\bcommunity breakfast\b",
        r"\bcarryout meals\b",
        r"\bpacked lunches\b",
        r"\bsack lunches\b",
        r"\bsnack attack\b",
        r"\bafter school meal\b",
        r"\bveterans luncheon\b",
        r"\bsenior meal\b",
        r"\bjacob.s table\b",
        r"\bfood truck meal\b",
        r"\bmeal distribution\b",
    ),
    "mobile_pantry": (
        r"\bmobile food pantry\b",
        r"\bmobile pantry\b",
    ),
    "home_delivered_meals": (
        r"\bhome delivered meals?\b",
        r"\bmeals on wheels\b",
        r"\bhomebound\b",
        r"\bdelivered meal\b",
        r"\bmeal delivering\b",
    ),
    "benefit_food_support": (
        r"\bsnap\b",
        r"\bwic\b",
        r"\bfood stamps?\b",
        r"\bdouble up\b",
        r"\bdollar matching\b",
        r"\bbenefit",
    ),
    "baby_food_formula": (
        r"\bbaby supplies\b",
        r"\bemergency assistance baby package\b",
        r"\bformula\b",
        r"\binfant food\b",
        r"\bdiaper\b",
        r"\bmaternity services\b",
        r"\bmaternity outreach\b",
        r"\bpregnancy\b",
    ),
    "food_voucher": (
        r"\bvouchers?\b",
    ),
    "farmers_market": (
        r"\bfarmers market\b",
    ),
}

ELIGIBILITY_TAG_PATTERNS = {
    "open": (r"^open$",),
    "resident_area": (
        r"\bliving in\b",
        r"\bresident\b",
        r"\bmust live\b",
        r"\bcounty\b",
        r"\btownship\b",
        r"\bzip\b",
    ),
    "low_income": (
        r"\blow[- ]income\b",
        r"\bincome\b",
        r"\bpoverty\b",
        r"\bfinancial need\b",
        r"\bsnap\b",
        r"\bebt\b",
        r"\bmedicaid\b",
    ),
    "senior": (
        r"\bsenior\b",
        r"\bolder adult\b",
        r"\bage 60\b",
        r"\bage 55\b",
        r"\belderly\b",
    ),
    "child_or_student": (
        r"\bchild\b",
        r"\bchildren\b",
        r"\bkid\b",
        r"\bstudent\b",
        r"\bschool\b",
        r"\byouth\b",
        r"\bgrades?\b",
    ),
    "pregnant_or_wic": (
        r"\bpregnan",
        r"\bwic\b",
        r"\bbreastfeeding\b",
    ),
    "homebound_or_disabled": (
        r"\bhomebound\b",
        r"\bdisab",
        r"\blimited mobility\b",
        r"\bmedicaid waiver\b",
    ),
    "medical_condition": (
        r"\bhiv\b",
        r"\baids\b",
        r"\bdiabetes\b",
        r"\bcancer\b",
        r"\bmedical\b",
    ),
    "veteran": (
        r"\bveteran\b",
        r"\bmilitary\b",
    ),
}

LOCATION_PATTERNS = (
    r"\bliving in\b",
    r"\bresident\b",
    r"\bmust live\b",
    r"\bcounty\b",
    r"\btownship\b",
    r"\bzip(?: code)?s?\b",
    r"\bschool district\b",
    r"\bschool corporation\b",
)

ELIGIBILITY_LOGIC_PATTERNS = {
    "low_income": (
        r"\blow[- ]income\b",
        r"\bincome\b",
        r"\bpoverty\b",
        r"\bfinancial need\b",
        r"\bsnap\b",
        r"\bebt\b",
        r"\bmedicaid\b",
        r"\bfederal poverty\b",
    ),
    "senior": (
        r"\bsenior\b",
        r"\bolder adult\b",
        r"\bage 60\b",
        r"\bage 55\b",
        r"\belderly\b",
        r"\b60 and older\b",
    ),
    "child_or_student": (
        r"\bage 0[- ]?18\b",
        r"\bage 0[- ]?11\b",
        r"\bage 8[- ]?18\b",
        r"\bgrades? \d",
        r"\byouth\b",
        r"\bstudent(?:s)?\b",
        r"\bchild(?:ren)? age\b",
        r"\bparents? with (?:young )?children\b",
        r"\bchildren \\d",
        r"\bchild \\d",
        r"\bfor each child\b",
        r"\bfamily member\b",
    ),
    "pregnant_or_wic": (
        r"\bpregnan",
        r"\bwic\b",
        r"\bbreastfeeding\b",
        r"\bmothers?-to-be\b",
        r"\bexpectant mothers?\b",
    ),
    "homebound_or_disabled": (
        r"\bhomebound\b",
        r"\bdisab",
        r"\blimited mobility\b",
        r"\bmedicaid waiver\b",
        r"\bchoice waiver\b",
        r"\bunable to leave home\b",
        r"\bconfined to home\b",
    ),
    "medical_condition": (
        r"\bhiv\b",
        r"\baids\b",
        r"\bdiabetes\b",
        r"\bcancer\b",
        r"\bmedical\b",
    ),
    "veteran": (
        r"\bveteran\b",
        r"\bmilitary\b",
    ),
}

DOCUMENT_AMBIGUOUS_PATTERNS = (
    r"\bvar(?:y|ies)\b",
    r"\bcall for\b",
    r"\bcall .*information\b",
    r"\bcall .*details\b",
    r"\bmay be requested\b",
    r"\bif applicable\b",
    r"\bif available\b",
    r"\bencouraged\b",
    r"\badditional documents?\b",
    r"\bother items may be requested\b",
)

DOCUMENT_NONE_PATTERNS = (
    r"\bnothing needed\b",
    r"\bnothing required\b",
    r"\bno documentation is required\b",
    r"\bno documents? (?:needed|required)\b",
    r"^none$",
    r"^n/a$",
)

INTAKE_ACCESS_ACTIONS = (
    r"\bapply\b",
    r"\bapplication\b",
    r"\bassessment\b",
    r"\bcheck in\b",
    r"\bcheck eligibility\b",
    r"\bcomplete .*form\b",
    r"\bcomplete .*required information\b",
    r"\benrollment\b",
    r"\bintake\b",
    r"\border(?:s|ing)?\b",
    r"\bpick[ -]?up\b",
    r"\bpre[- ]?register\b",
    r"\bregister\b",
    r"\brequest\b",
    r"\breserv(?:ation|e)\b",
    r"\bschedule\b",
    r"\bsign[ -]?up\b",
)

INTAKE_INFO_ONLY_PATTERNS = (
    r"\bcall (?:ahead )?(?:for|to confirm|to verify|with|if|and ask)\b.*\b(?:information|info|details|hours|availability|questions?|location|dates?|times?)\b",
    r"\bcall .* for more information\b",
    r"\bcall .* with (?:any )?questions\b",
    r"\bvisit (?:the )?(?:web ?site|facebook|link)\b.*\b(?:hours|locations?|details|dates?|times?|list|map)\b",
    r"\bcheck (?:facebook|web ?site)\b.*\b(?:hours|locations?|details|dates?|times?)\b",
)

INTAKE_NEGATED_WALK_IN_PATTERNS = (
    r"\bno walk[ -]?ins?\b",
    r"\bwalk[ -]?ins? accepted for pregnancy tests only\b",
)


def food_service_types(row: dict) -> tuple[str, ...]:
    text = searchable_text(row, "service_name", "site_eligibility", "site_details")
    tags = pattern_tags(FOOD_SERVICE_TYPE_PATTERNS, text)
    return tags or ("food_other",)


def eligibility_tags(row: dict) -> tuple[str, ...]:
    logic = eligibility_logic(row)
    tags = []
    if logic["location_scope"]:
        tags.append("resident_area")
    for tag in logic["all_of"]:
        if tag not in tags:
            tags.append(tag)
    for group in logic["any_of"]:
        for tag in group:
            if tag not in tags:
                tags.append(tag)
    if not tags and logic["open"]:
        tags.append("open")
    return tuple(tags) if tags else ("eligibility_other",)


def eligibility_logic(row: dict) -> dict:
    raw = clean(row.get("site_eligibility", ""))
    if not raw:
        return empty_eligibility_logic()
    if raw.strip().lower() == "open":
        logic = empty_eligibility_logic()
        logic["open"] = True
        return logic

    logic = empty_eligibility_logic()
    for clause in eligibility_clauses(raw):
        clause_tags = tuple(tag for tag in pattern_tags(ELIGIBILITY_LOGIC_PATTERNS, clause.lower()) if not school_scope_child_false_positive(tag, clause))
        if any(re.search(pattern, clause, re.IGNORECASE) for pattern in LOCATION_PATTERNS):
            logic["location_scope"] = True
            # School-district clauses are service-area constraints, not child eligibility.
            if re.search(r"\bschool (?:district|corporation)\b", clause, re.IGNORECASE):
                clause_tags = tuple(tag for tag in clause_tags if tag != "child_or_student")
        if not clause_tags:
            continue
        if clause_has_or_logic(clause) and len(clause_tags) > 1:
            append_group(logic["any_of"], clause_tags)
        else:
            for tag in clause_tags:
                append_unique(logic["all_of"], tag)
    if not logic["all_of"] and not logic["any_of"] and not logic["location_scope"] and not logic["open"]:
        logic["unknown"] = True
    return logic


def empty_eligibility_logic() -> dict:
    return {
        "open": False,
        "location_scope": False,
        "all_of": [],
        "any_of": [],
        "unknown": False,
    }


def eligibility_logic_json(row: dict) -> str:
    return json.dumps(eligibility_logic(row), sort_keys=True)


def eligibility_clauses(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"\s+--\s+", clean(text)) if part.strip()]


def clause_has_or_logic(clause: str) -> bool:
    return bool(re.search(r"\b-OR-\b|\bor\b|and/or|,", clause, re.IGNORECASE))


def school_scope_child_false_positive(tag: str, clause: str) -> bool:
    return tag == "child_or_student" and bool(re.search(r"\bschool (?:district|corporation)\b", clause, re.IGNORECASE))


def append_unique(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)


def append_group(groups: list[list[str]], values: tuple[str, ...]) -> None:
    group = sorted(set(values))
    if group and group not in groups:
        groups.append(group)


def service_track(types: tuple[str, ...]) -> str:
    if "township_assistance_food" in types:
        return "food_financial_assistance"
    if set(types) & {"benefit_food_support", "food_voucher", "farmers_market"}:
        return "food_benefits_or_vouchers"
    return "direct_food"


def intake_methods(text: object) -> tuple[str, ...]:
    value = clean(text).lower()
    methods = []
    for clause in intake_clauses(value):
        append_if(methods, "drive_through", access_by_vehicle(clause))
        append_if(methods, "walk_in", walk_in_access(clause))
        append_if(methods, "call", call_access(clause))
        append_if(methods, "appointment", appointment_or_reservation(clause))
    return tuple(methods) if methods else ("unknown",)


def intake_clauses(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?:\.\s+|;\s+|\s+--\s+)", text) if part.strip()]


def access_by_vehicle(clause: str) -> bool:
    return bool(
        re.search(
            r"\bdrive[ -]?(?:through|thru|up|in)\b|\bdrive to door\b|\bcurbside\b|\bstay in car\b|\bwait in vehicle\b|\bvolunteer(?:s)? will (?:load|bring) food to vehicle\b",
            clause,
            re.IGNORECASE,
        )
    )


def walk_in_access(clause: str) -> bool:
    if any_match(INTAKE_NEGATED_WALK_IN_PATTERNS, clause):
        return False
    return bool(
        re.search(
            r"\bwalk[ -]?(?:in|up)\b|\bwalk or drive\b|\bin person\b|\benter through\b|\bwalk in door\b",
            clause,
            re.IGNORECASE,
        )
    )


def call_access(clause: str) -> bool:
    if not re.search(r"\bcall\b|\bphone\b|\bvoicemail\b", clause, re.IGNORECASE):
        return False
    if any_match(INTAKE_INFO_ONLY_PATTERNS, clause):
        return False
    return bool(
        re.search(r"\bmust call\b", clause, re.IGNORECASE)
        or any_match(INTAKE_ACCESS_ACTIONS, clause)
        or re.search(r"\b(?:at least|one day|24 hours|48 hours|two business days).*\badvance\b", clause, re.IGNORECASE)
        or re.search(r"\bleave (?:a )?(?:message|voicemail)\b.*\b(?:name|phone|contact|assistance|food)\b", clause, re.IGNORECASE)
    )


def appointment_or_reservation(clause: str) -> bool:
    return bool(
        re.search(
            r"\bappointment(?:s)?\b|\breserv(?:ations?|e)\b|\bby appointment\b|\bappointments? preferred\b|\bpre[- ]?register\b|\bregister by\b",
            clause,
            re.IGNORECASE,
        )
    )


def document_requirements(text: object) -> tuple[str, ...]:
    raw = clean(text).lower()
    tags = []
    append_if(tags, "none", bool(raw) and any_match(DOCUMENT_NONE_PATTERNS, raw))
    append_if(tags, "varies", any_match(DOCUMENT_AMBIGUOUS_PATTERNS, raw))
    append_if(tags, "photo_id", "photo id" in raw or "identification" in raw or "government-issued" in raw)
    append_if(tags, "proof_of_income", "proof of income" in raw or "pay stub" in raw or "income documentation" in raw or "income and expense" in raw)
    append_if(tags, "proof_of_address", "proof of address" in raw or "current address" in raw or "residency" in raw)
    append_if(tags, "lease", "lease" in raw)
    append_if(tags, "insurance_card", "insurance card" in raw)
    append_if(tags, "social_security", "social security" in raw)
    append_if(tags, "birth_certificate", "birth certificate" in raw)
    append_if(tags, "utility_bill", "utility bill" in raw)
    return tuple(tags) if tags else ("unknown",)


def pattern_tags(patterns_by_tag: dict[str, tuple[str, ...]], text: str) -> tuple[str, ...]:
    tags = [
        tag
        for tag, patterns in patterns_by_tag.items()
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
    ]
    return tuple(tags)


def searchable_text(row: dict, *fields: str) -> str:
    return " ".join(clean(row.get(field, "")).lower() for field in fields)


def split_semicolon(value: object) -> tuple[str, ...]:
    return tuple(part.strip() for part in str(value or "").split(";") if part.strip())


def pipe_join(values: tuple[str, ...] | list[str]) -> str:
    return "|".join(str(value) for value in values if str(value))


def clean(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def append_if(values: list[str], value: str, condition: bool) -> None:
    if condition and value not in values:
        values.append(value)


def any_match(patterns: tuple[str, ...], text: str) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
