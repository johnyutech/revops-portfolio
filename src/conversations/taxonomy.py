"""Shared vocabulary for Week 5: the categories the planted spec, the extractor, the labels and the
evaluation all use. One list, so a category can never be spelled two ways."""
from __future__ import annotations

# Objection categories. The first three are the planted recurring objections.
PRICE = "price"
INTEGRATION = "integration_effort"       # QuickBooks / NetSuite integration work
MISSING_FEATURE = "missing_feature"      # planted: no customer-facing SMS arrival (ETA) notifications
OBJECTION_CATEGORIES = [PRICE, INTEGRATION, MISSING_FEATURE, "timing_budget", "security_compliance",
                        "change_management", "other"]

# Fictional competitors (searched: no field-service product uses either name).
TRUVANE = "Truvane"        # cheap, SMB-focused dispatch tool; wins on price
CREWMETRIC = "Crewmetric"  # Mid-Market/Enterprise suite; ships customer SMS ETAs
COMPETITORS = [TRUVANE, CREWMETRIC]
COMPETITOR_CONTEXTS = ["evaluating", "incumbent", "former"]   # only "evaluating" counts as a live competitor

# What actually lost the deal, as the call tells it (compare with the CRM's loss_reason).
LOSS_DRIVERS = [PRICE, INTEGRATION, MISSING_FEATURE, "competitor", "no_decision", "timing_budget", "champion_left"]
CRM_REASON_TO_DRIVER = {
    "Price": PRICE, "Missing Feature": MISSING_FEATURE, "Lost to Competitor": "competitor",
    "No Decision / Status Quo": "no_decision", "Timing / Budget": "timing_budget", "Champion Left": "champion_left",
}

# Product feedback themes. offline_sync is the planted churn theme; time_off_calendar is the control
# (requested equally in won and lost deals, so it must NOT come out as a loss driver).
OFFLINE_SYNC = "offline_sync"
CONTROL_FEATURE = "time_off_calendar"
FEEDBACK_THEMES = [OFFLINE_SYNC, "sms_eta_notifications", "integrations", CONTROL_FEATURE, "reporting",
                   "route_optimization", "mobile_app_other", "billing", "other"]

RISK_SIGNALS = ["champion_leaving", "budget_freeze", "evaluating_competitor", "low_adoption",
                "unresolved_product_issue", "executive_escalation"]
CHURN_RISK = ["low", "medium", "high"]


def effective_loss_driver(insight: dict) -> str | None:
    """The loss driver as the CRM picklist defines it: a lost deal with a competitor under evaluation was lost
    to that competitor, whatever reason the customer gave for choosing it (that reason stays in loss_driver)."""
    if insight.get("deal_outlook") == "likely_loss" and any(
            c["context"] == "evaluating" for c in insight.get("competitors_mentioned", [])):
        return "competitor"
    return insight.get("loss_driver")
