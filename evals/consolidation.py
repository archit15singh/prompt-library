"""Synthetic examples with distinct actions inside one workflow family."""

CASES = {
    "activate": [
        "Create a goal and a repeating work loop for cleaning up the SDK examples. Start them now.",
        "The goal prompt is stale. Refresh it with the new milestones and launch the loop again.",
        "Set up and start the goal prompt plus the contribution loop in this session.",
    ],
    "handoff": [
        "Pause the active goal loop, record what is done, and leave a handoff so I can resume later.",
        "Stop running the loop and checkpoint the goal, progress, and next action for the next session.",
        "Suspend the goal and loop and write continuation notes for whoever picks it up.",
    ],
    "pr_queue": [
        "Triage my open pull requests and rank the follow-ups by likelihood of merge.",
        "Sort the active PR portfolio by next reviewer action. Flag stale and blocked changes.",
        "Prioritize the open PR queue and identify which author or maintainer action is due first.",
    ],
    "format": ["Make the previous answer a bullet list."],
    "acknowledgment": ["Okay, go ahead."],
}
FAMILIES = {
    "activate": "goal_loop",
    "handoff": "goal_loop",
    "pr_queue": "pr_queue",
    "format": None,
    "acknowledgment": None,
}
SKILLS = {
    "activate": ("goal-setup", "Set up, update and start a goal prompt and autonomous work loop."),
    "handoff": ("loop-handoff", "Pause a goal loop and write a reusable continuation checkpoint."),
    "pr_queue": ("pr-triage", "Rank open pull requests and identify the next reviewer or author action."),
}
QUERIES = {
    "activate": [
        "launch the recurring goal loop with revised milestones",
        "start the goal and loop prompts",
        "configure the objective and start the background work loop",
    ],
    "handoff": [
        "pause the running loop and leave a handoff",
        "checkpoint the goal loop before stopping",
        "save progress and leave continuation notes for the next session",
    ],
    "pr_queue": [
        "prioritize the pull request queue for reviewer follow-ups",
        "triage blocked PRs and rank next actions",
        "which merge requests are waiting on a reviewer",
    ],
    None: [
        "convert the previous answer into a bullet list",
        "size a photovoltaic battery charging loop",
        "find the orbital period of Neptune",
        "estimate mortgage closing costs",
    ],
}
