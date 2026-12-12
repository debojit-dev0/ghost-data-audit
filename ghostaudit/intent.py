"""Does the request text actually ask for deletion?

Requests come in English, Spanish, Portuguese, French, Japanese and Korean.
The check is deliberately two-sided: explicit refusals and non-deletion asks
(access, correction, marketing opt-out ...) are looked for first, because they
often reuse words like 'account' or 'remove'.
"""

import re

NOT_DELETION = [
    r"not (?:asking|requesting|a request)\b.{0,30}\b(?:delet|erase|erasure|clos)",
    r"\b(?:don'?t|do not|please don'?t)\b.{0,25}\b(?:delete|close|remove|erase)",
    r"\bkeep the account\b",
    r"\bleave (?:my|the) (?:profile|account)\b",
    r"\bonly\b.{0,40}\b(?:marketing|newsletter|promotional)|marketing (?:lists?|emails?)\b.{0,15}\bonly",
    r"\b(?:stop|unsubscribe|opt[- ]?out)\b.{0,30}\b(?:promotional|marketing|newsletter|emails)",
    r"\bdownload my (?:account )?(?:information|data)\b|\bportable format\b|\bcopy of (?:last year|the information|my (?:data|information))",
    r"\bwhat personal information\b|\binformation (?:we |you )?hold\b|\binformation held\b|\bcopy of the information\b",
    r"\b(?:out of date|misspelled|correct it|replace it|change the email|update my|reset(?:ting)? the login|can'?t access)\b",
    r"\b(?:continue using|still (?:need|use|want)|leave the account active)\b",
]

DELETION = [
    r"\bdelet", r"\berase", r"\berasure", r"\bremov", r"\bclose (?:my|this|the) account",
    r"\bclosed\b.{0,20}account", r"\bclosing\b.{0,20}account", r"\bde-?identif", r"\bexclus[ãa]o", r"\bexcluir",
    r"\bapagar", r"\belimin", r"\bborrar", r"\bsuppression", r"\bsupprim", r"削除", r"消去", r"삭제",
    r"\bclosed\b", r"\bclose\b", r"\bis gone\b", r"\bwas (?:deleted|removed|erased)\b", r"\bthe deletion\b",
]

_neg = [re.compile(p, re.I) for p in NOT_DELETION]
_pos = [re.compile(p, re.I) for p in DELETION]


def classify(text):
    """'DELETE', 'NOT_DELETE', or 'UNSURE' when the text has no cue either way."""
    if any(p.search(text) for p in _neg):
        return "NOT_DELETE"
    if any(p.search(text) for p in _pos):
        return "DELETE"
    return "UNSURE"


def requests_deletion(text, fallback=None):
    """True when the person authorises deletion.

    `fallback` is an optional callable (see llm_intent) consulted only for
    texts the rules could not place. Without it, unplaced texts do not
    authorise anything, which is the safe direction for a destructive action.
    """
    verdict = classify(text)
    if verdict == "UNSURE" and fallback is not None:
        return bool(fallback(text))
    return verdict == "DELETE"
