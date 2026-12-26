"""How each step page leads on to the next, worked out without Qt (INT-086, GUI-01).

Every step page carries one Continue button in the same place, naming the next step. It
stays off until the step is done and its tooltip says, in one line, what is left. Every
step stays open, like the rail: a step opened before the work it needs shows one line
naming what is missing, with a button to that step.

What counts as done comes from the workspace's progress (its stored artifacts and saved
mappings, ``home_view.progress``) and, for Map and Validate, from what the page holds now:
a mapping with unsaved changes or columns to review, and the blocked rows of the last run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from dataloaderpp.ui.home_view import STEPS, Progress, Step, StepState

#: The step each Continue leads to. Load is the last step: it has Run in that place
#: (INT-088), not Continue.
NEXT: Final = {step: STEPS[i + 1] for i, step in enumerate(STEPS[:-1])}

#: What the next step does with this one's work, when Continue is on.
_ON: Final = {
    Step.IMPORT: "Opens Profile for the imported table.",
    Step.PROFILE: "Opens Prepare.",
    Step.PREPARE: "Opens Map with the prepared table.",
    Step.MASK: "Opens Map with the masked table the gate approved.",
    Step.MAP: "Opens Validate with the saved mapping.",
    Step.VALIDATE: "Opens Load to plan the load.",
}

#: Prepare's Continue with no recipe steps (INT-094).
NO_RECIPE: Final = "Opens Map with the imported table."
#: With strict privacy on, Prepare leads to Mask, not Map (INT-144).
TO_MASK: Final = "Opens Mask: strict privacy is on, so a load needs a masked table."
TO_MASK_NO_RECIPE: Final = "Opens Mask with the imported table: strict privacy is on."
#: Mask's Continue without strict privacy: masking is optional, so Map can take the table.
MASK_OPTIONAL: Final = "Opens Map. Masking is optional for this client."
#: Validate's last run was made with an older mapping version than the newest saved (INT-097).
STALE_CHECKS: Final = "The mapping changed after these checks. Run the checks again."

#: What is left, when Continue is off for a reason the stored progress shows.
_OFF: Final = {
    Step.IMPORT: "Import a table first.",
    Step.PROFILE: "Run Profile now first.",
    Step.PREPARE: "Replay all first, so Map gets the prepared rows.",
    Step.MASK: "Approve a masked table in the privacy gate first.",
    Step.MAP: "Save the mapping first.",
    Step.VALIDATE: "Run checks first.",
}

#: The earlier step each step needs, and how the note names the missing work.
_NEEDS: Final = {
    Step.PROFILE: (Step.IMPORT, "an imported table"),
    Step.PREPARE: (Step.IMPORT, "an imported table"),
    Step.MASK: (Step.IMPORT, "an imported table"),
    Step.MAP: (Step.IMPORT, "an imported table"),
    Step.VALIDATE: (Step.MAP, "a saved mapping"),
}


@dataclass(frozen=True, slots=True)
class PageFacts:
    """What the open step page knows that the stored progress doesn't.

    ``unsaved`` and ``to_review`` are Map's; ``blocked`` is Validate's blocked rows in the
    last run, None before a run; ``recipe_steps`` is how many steps Prepare shows, None when
    the page doesn't say (INT-094); ``stale`` is True when Validate's last run was made with
    an older mapping version than the newest saved (INT-097); ``parents_to_pick`` is Map's
    lookup rows whose values are keys with no Match parent by yet (INT-116); ``prepared`` is
    False when Prepare's steps on screen are not the ones the last Replay all ran, so Map
    would get the unprepared table (review fix), None when the page doesn't say."""

    unsaved: bool = False
    to_review: int = 0
    blocked: int | None = None
    recipe_steps: int | None = None
    stale: bool = False
    parents_to_pick: int = 0
    prepared: bool | None = None


@dataclass(frozen=True, slots=True)
class Lead:
    """A step page's Continue button: its words, the step it opens, and whether it is on."""

    target: Step
    enabled: bool
    reason: str

    @property
    def label(self) -> str:
        return f"Continue to {self.target.value}"


@dataclass(frozen=True, slots=True)
class Gap:
    """The one-line note on a step opened before the work it needs."""

    needs: Step
    text: str

    @property
    def button(self) -> str:
        return f"Go to {self.needs.value}"


def _plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def _done(progress: Progress, step: Step) -> bool:
    return progress.states[STEPS.index(step)] is StepState.DONE


def _past(progress: Progress, step: Step) -> bool:
    """Done, or skipped because a later step is done: either way Continue can lead on."""
    return progress.states[STEPS.index(step)] in {StepState.DONE, StepState.SKIPPED}


def _map_reason(progress: Progress, facts: PageFacts) -> str | None:
    """Why Map can't lead on yet, naming the next move (INT-095): suggestions to keep come
    before Save, since Save stays off while any wait."""
    if facts.to_review == 1:
        return "Review the suggested column first: pick it and press Keep this suggestion."
    if facts.to_review:
        return (
            f"Review the {facts.to_review:,} suggested columns first: press Keep all "
            "suggestions, or pick each and press Enter."
        )
    if facts.parents_to_pick:
        rows = _plural(facts.parents_to_pick, "lookup row still needs", "lookup rows still need")
        return f"{rows} Match parent by: pick Record ID or the parent's key."
    if facts.unsaved or not _done(progress, Step.MAP):
        return _OFF[Step.MAP]
    return None


def _validate_reason(facts: PageFacts) -> str | None:
    if facts.stale:
        return STALE_CHECKS
    if facts.blocked is None:
        return _OFF[Step.VALIDATE]
    if facts.blocked:
        rows = _plural(facts.blocked, "row is", "rows are")
        return f"{rows} blocked. Fix them in Prepare or exclude them first."
    return None


def _next(step: Step, progress: Progress) -> Step | None:
    """The step Continue opens: without strict privacy, Prepare skips Mask (INT-144)."""
    target = NEXT.get(step)
    if target is Step.MASK and not progress.strict:
        return Step.MAP
    return target


def lead(step: Step, progress: Progress, facts: PageFacts | None = None) -> Lead | None:
    """The Continue button for ``step``'s page; None on Load, the last step."""
    target = _next(step, progress)
    if target is None:
        return None
    facts = facts or PageFacts()
    if step is Step.MASK and not progress.strict:
        return Lead(target=target, enabled=True, reason=MASK_OPTIONAL)
    if step is Step.PREPARE and target is Step.MASK:
        return _prepare_to_mask(progress, facts)
    if step is Step.MAP:
        reason = _map_reason(progress, facts)
    elif step is Step.VALIDATE:
        reason = _validate_reason(facts)
    elif step is Step.MASK:
        # Strict privacy: a skipped Mask doesn't count; only an approved table does.
        reason = None if _done(progress, Step.MASK) else _OFF[step]
    elif step is Step.PREPARE and facts.recipe_steps == 0 and _past(progress, Step.IMPORT):
        # Prepare is optional (INT-094): with no steps, Map gets the imported table as is.
        return Lead(target=target, enabled=True, reason=NO_RECIPE)
    elif step is Step.PREPARE and facts.recipe_steps and facts.prepared is False:
        # Steps changed since Replay all (or none ran yet): Map would get the raw table.
        reason = _OFF[step]
    else:
        reason = None if _past(progress, step) else _OFF[step]
    if reason is None:
        return Lead(target=target, enabled=True, reason=_ON[step])
    return Lead(target=target, enabled=False, reason=reason)


def _prepare_to_mask(progress: Progress, facts: PageFacts) -> Lead:
    if facts.recipe_steps == 0 and _past(progress, Step.IMPORT):
        return Lead(target=Step.MASK, enabled=True, reason=TO_MASK_NO_RECIPE)
    if facts.recipe_steps and facts.prepared is False:
        return Lead(target=Step.MASK, enabled=False, reason=_OFF[Step.PREPARE])
    if _past(progress, Step.PREPARE):
        return Lead(target=Step.MASK, enabled=True, reason=TO_MASK)
    return Lead(target=Step.MASK, enabled=False, reason=_OFF[Step.PREPARE])


def reopen(progress: Progress, step: Step) -> Progress:
    """``progress`` with ``step`` shown as the one to do again (INT-097): checks made with an
    older mapping don't count as Validate done."""
    states = list(progress.states)
    states[STEPS.index(step)] = StepState.CURRENT
    return Progress(states=tuple(states), strict=progress.strict)


def gap(step: Step, progress: Progress) -> Gap | None:
    """The note for a step opened before the work it needs; None when nothing is missing."""
    found = _NEEDS.get(step)
    if found is None:
        return None
    needs, what = found
    if _done(progress, needs):
        return None
    return Gap(needs=needs, text=f"{step.value} needs {what}.")
