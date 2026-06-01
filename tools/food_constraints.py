from __future__ import annotations


GENERAL_ELIGIBILITY_TAGS = {"open", "resident_area"}
IGNORED_DOCUMENT_REQUIREMENTS = {"none", "unknown", "varies"}


def user_eligibility_satisfies_resource(user_tags, resource_tags=None, resource_logic: dict | None = None) -> bool:
    """Return true when user facts satisfy all specific resource requirements.

    Specific tags are conjunctive. For example, a senior user does not satisfy a
    resource that requires both senior and child/student eligibility. General
    eligibility tags are handled by other constraints: resident_area is covered
    by location matching, and open imposes no user-specific requirement.
    """
    user = normalized_set(user_tags) | GENERAL_ELIGIBILITY_TAGS
    if resource_logic:
        required = normalized_set(resource_logic.get("all_of")) - GENERAL_ELIGIBILITY_TAGS
        if not required.issubset(user):
            return False
        for group in resource_logic.get("any_of") or []:
            if not (normalized_set(group) & user):
                return False
        return True
    required = normalized_set(resource_tags) - GENERAL_ELIGIBILITY_TAGS
    return required.issubset(user)


def minimal_user_eligibility_for_resource(resource_logic: dict, fallback_tags=()) -> tuple[str, ...]:
    tags = []
    for tag in resource_logic.get("all_of") or ():
        append_unique(tags, tag)
    for group in resource_logic.get("any_of") or ():
        if group:
            append_unique(tags, sorted(group)[0])
    if not tags:
        for tag in fallback_tags or ():
            if normalize_value(tag) not in GENERAL_ELIGIBILITY_TAGS:
                append_unique(tags, tag)
    if not tags:
        tags.append("resident_area")
    return tuple(tags)


def available_documents_satisfy_resource(available_documents, resource_documents) -> bool:
    available = normalized_set(available_documents)
    required = normalized_set(resource_documents) - IGNORED_DOCUMENT_REQUIREMENTS
    return required.issubset(available)


def normalized_set(values) -> set[str]:
    return {normalize_value(value) for value in values or () if str(value).strip()}


def normalize_value(value: object) -> str:
    return str(value).lower().strip().replace(".", "").replace("-", "_").replace(" ", "_")


def append_unique(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)
