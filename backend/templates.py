"""Only these reviewed task instructions may reach a model."""

ANALYST_TASKS = (
    "Select material facts about the alert, KYC and transaction window.",
    "Lead with the observed vendor trigger, then support it with reported transaction activity.",
    "Lead with evidence gaps and conflicting records, then support the review with available facts.",
)
CRITIC_TASKS = (
    "Check source linkage, completeness of limitations, and whether the selection is misleading.",
    "Check the observed trigger and threshold against canonical facts, then check supporting context.",
)


def vetted(config):
    return config["analyst"] in ANALYST_TASKS and config["critic"] in CRITIC_TASKS
