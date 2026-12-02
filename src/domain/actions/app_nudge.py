"""APP_NUDGE injection logic.

Ported faithfully from freshchat-bot src/pipeline/action-executor.ts injectAppNudge().

The TS bot injects APP_NUDGE based on TERMINAL ACTIONS (escalate/resolve),
NOT based on intent.  The nudge is appended to the last send_message
BEFORE the terminal action.

Rules (from TS):
  a. If a send_message exists before the terminal action -> append APP_NUDGE to it.
  b. If no send_message exists -> insert a synthetic send_message containing
     ONLY APP_NUDGE directly before the first escalate/resolve action.
"""

from __future__ import annotations

from typing import Any

from src.config.constants import app_nudge

# Terminal action types that trigger APP_NUDGE injection
_TERMINAL_TYPES = frozenset(["escalate", "resolve"])


def inject_app_nudge(
    actions: list[dict[str, Any]],
    customer_name: str | None = None,
) -> list[dict[str, Any]]:
    """Mutate the actions list so APP_NUDGE appears before terminal actions.

    Returns a new list (does not mutate the input).

    Args:
        actions: The action plan from the LLM handler.
        customer_name: Customer's first name for personalization (optional).

    Returns:
        New actions list with APP_NUDGE injected (or original if no terminal action).
    """
    has_terminal = any(a.get("type") in _TERMINAL_TYPES for a in actions)
    if not has_terminal:
        return actions

    # Find the index of the first terminal action
    terminal_idx = next(
        i for i, a in enumerate(actions) if a.get("type") in _TERMINAL_TYPES
    )

    # Find the last send_message BEFORE the terminal action
    last_send_idx = None
    for i in range(terminal_idx):
        if actions[i].get("type") == "send_message":
            last_send_idx = i

    nudge_text = app_nudge(customer_name)

    if last_send_idx is not None:
        # Case a: append APP_NUDGE to the existing send_message
        result = []
        for i, a in enumerate(actions):
            if i == last_send_idx and a.get("type") == "send_message":
                content = a.get("content", "") or a.get("message", "")
                result.append({
                    **a,
                    "content": content + "\n\n" + nudge_text,
                })
            else:
                result.append(a)
        return result

    # Case b: no send_message before terminal -> synthesize one with ONLY APP_NUDGE
    synthetic = {"type": "send_message", "content": nudge_text}
    result = list(actions)
    result.insert(terminal_idx, synthetic)
    return result
